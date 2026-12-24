"""L61 punto 1 (Z2-11): al pasar de N colectores a M, un solo reparto escribe y lo que nadie escucho queda declarado."""
from __future__ import annotations

import asyncio
import signal
import subprocess
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest
from base_l61 import BTC, ETH, RAIZ, SIMBOLOS, SOL, Base, base_propia, con_base, reparto  # noqa: F401
from reloj_fijo import RelojFijo
from test_db import _test_settings

from app import db, relevo
from app import scalp_collector as sc
from app import ws_collector as ws
from app.db import ServiceOwnershipLost, acquire_service_lock, fenced_transaction
from app.sharding import assigned_symbols, symbol_shard

VENUES = ("binance", "bybit")
I2 = symbol_shard(BTC, 2)  # los tres simbolos del catalogo caen en el mismo shard de dos
S = timedelta(seconds=1)


async def _escribe(b: Base, dueno, testigo: str) -> None:
    async with fenced_transaction(b.conn, dueno):
        await b.conn.execute("INSERT INTO market_assets VALUES ($1) ON CONFLICT DO NOTHING", testigo)


async def _esta(b: Base, testigo: str) -> bool:
    return await b.conn.fetchval("SELECT EXISTS(SELECT 1 FROM market_assets WHERE base_asset=$1)", testigo)


async def _toma(b: Base, i: int, n: int, servicio: str = "ws", plazo: float = 5.0):
    """Lo que hace systemd: reintentar hasta que el reparto anterior suelte."""
    for _ in range(int(plazo / 0.05)):
        try:
            return await acquire_service_lock(b.cfg, servicio, i, n)
        except RuntimeError as exc:
            ultimo = exc
            await asyncio.sleep(0.05)
    raise ultimo


# ------------------------------------------------------------------------------------------------ un solo escritor
def test_un_cambio_de_reparto_no_permite_dos_escritores_para_btc(con_base):  # noqa: F811
    """La prueba original de Z2-11, con el rechazo afirmado y no solo admitido."""
    async def caso(b: Base) -> None:
        assert assigned_symbols((BTC,), I2, 2) == assigned_symbols((BTC,), 0, 1) == (BTC,)
        uno = await acquire_service_lock(b.cfg, "ws", 0, 1)
        with pytest.raises(RuntimeError, match=r"layout still active: coinanalyze:ws:1:2 waits for ws 0/1"):
            await acquire_service_lock(b.cfg, "ws", I2, 2)
        await _escribe(b, uno, "L61_UNO")  # el viejo sigue siendo el dueno
        assert await b.conn.fetchval("SELECT count(*) FROM service_ownership") == 1
        await uno.close()
        dos = await _toma(b, I2, 2)
        with pytest.raises(ServiceOwnershipLost):
            await _escribe(b, uno, "L61_VIEJO")
        await _escribe(b, dos, "L61_DOS")
        assert [await _esta(b, t) for t in ("L61_UNO", "L61_VIEJO", "L61_DOS")] == [True, False, True]
        await dos.close()
    con_base(caso)


def test_de_dos_a_uno_espera_a_los_dos_y_los_hermanos_no_se_estorban(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        cero, uno = await _toma(b, 0, 2), await _toma(b, 1, 2)
        otro = await _toma(b, 0, 1, "scalp")  # otro servicio: ni lo mira
        with pytest.raises(RuntimeError, match=r"waits for ws 0/2, 1/2"):
            await acquire_service_lock(b.cfg, "ws", 0, 1)
        await cero.close()
        await asyncio.sleep(0.2)
        with pytest.raises(RuntimeError, match=r"waits for ws 1/2$"):
            await acquire_service_lock(b.cfg, "ws", 0, 1)
        await _escribe(b, uno, "L61_HERMANO")
        await uno.close()
        solo = await _toma(b, 0, 1)
        await _escribe(b, solo, "L61_SOLO")
        await _escribe(b, otro, "L61_OTRO")
        for d in (solo, otro):
            await d.close()
    con_base(caso)


def test_arriendo_en_el_borde():
    assert db.arriendo_vigente(db.ARRIENDO_S)
    assert not db.arriendo_vigente(db.ARRIENDO_S + 1e-6)
    assert db.arriendo_vigente(None)  # sin dato no se da por vencido
    assert db.arriendo_vigente(-2.0)
    # monitor_service_lock usa la sesion cada 10 s y su consulta tiene 10 s de tope: tres vueltas caben
    assert db.ARRIENDO_S >= 3 * (10 + 10)


def test_el_arriendo_vencido_espera_la_escritura_a_medias_y_cierra_la_siguiente(con_base, monkeypatch):  # noqa: F811
    async def caso(b: Base) -> None:
        uno = await acquire_service_lock(b.cfg, "ws", 0, 1)
        with pytest.raises(RuntimeError, match="still active"):
            await acquire_service_lock(b.cfg, "ws", I2, 2)
        monkeypatch.setattr(db, "ARRIENDO_S", 0.3)
        async with fenced_transaction(b.conn, uno):
            await b.conn.execute("INSERT INTO market_assets VALUES ('L61_A_MEDIAS') ON CONFLICT DO NOTHING")
            await asyncio.sleep(0.5)  # el arriendo vence con la escritura abierta
            entrante = asyncio.create_task(acquire_service_lock(b.cfg, "ws", I2, 2))
            await asyncio.sleep(0.3)
            assert not entrante.done(), "el nuevo entro con una escritura del viejo abierta"
        dos = await asyncio.wait_for(entrante, 5)
        assert await _esta(b, "L61_A_MEDIAS")
        with pytest.raises(ServiceOwnershipLost):
            await _escribe(b, uno, "L61_TARDE")
        for d in (uno, dos):
            await d.close()
    con_base(caso)


HIJO = """
import asyncio, sys
from types import SimpleNamespace
import asyncpg
from app.db import ServiceOwnershipLost, acquire_service_lock, fenced_transaction
dsn, i, n, testigo = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
async def main():
    c = await asyncpg.connect(dsn)
    print("listo", flush=True)
    await asyncio.to_thread(sys.stdin.readline)
    try:
        own = await acquire_service_lock(SimpleNamespace(pg_dsn=dsn), "ws", i, n)
    except RuntimeError as exc:
        print("no", exc, flush=True)
        return
    print("si", flush=True)
    await asyncio.to_thread(sys.stdin.readline)
    try:
        async with fenced_transaction(c, own):
            await c.execute("INSERT INTO market_assets VALUES ($1) ON CONFLICT DO NOTHING", testigo)
        print("escrito", flush=True)
    except ServiceOwnershipLost:
        print("perdido", flush=True)
asyncio.run(main())
"""


class Hijo:
    """Un proceso de verdad: se le puede matar o congelar."""

    def __init__(self, dsn: str, i: int, n: int, testigo: str = "L61_HIJO") -> None:
        self.p = subprocess.Popen([sys.executable, "-B", "-c", HIJO, dsn, str(i), str(n), testigo], cwd=RAIZ, text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        assert self.lee() == "listo"

    def lee(self) -> str:
        return self.p.stdout.readline().strip()

    def sigue(self) -> None:
        self.p.stdin.write("\n")
        self.p.stdin.flush()

    def acaba(self) -> None:
        self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()


def test_un_proceso_muerto_sin_soltar_deja_paso(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        viejo = Hijo(b.dsn, 0, 1)
        try:
            viejo.sigue()
            assert viejo.lee() == "si"
            with pytest.raises(RuntimeError, match="still active"):
                await acquire_service_lock(b.cfg, "ws", I2, 2)
            viejo.p.send_signal(signal.SIGKILL)
            viejo.p.wait()
            nuevo = await _toma(b, I2, 2)  # sin esperar al arriendo: la sesion murio con el proceso
            await _escribe(b, nuevo, "L61_NUEVO")
            await nuevo.close()
        finally:
            viejo.acaba()
    con_base(caso)


def test_un_proceso_congelado_pierde_el_arriendo_y_no_escribe_al_despertar(con_base, monkeypatch):  # noqa: F811
    async def caso(b: Base) -> None:
        viejo = Hijo(b.dsn, 0, 1, "L61_CONGELADO")
        try:
            viejo.sigue()
            assert viejo.lee() == "si"
            viejo.p.send_signal(signal.SIGSTOP)
            with pytest.raises(RuntimeError, match="still active"):
                await acquire_service_lock(b.cfg, "ws", I2, 2)
            monkeypatch.setattr(db, "ARRIENDO_S", 0.2)
            nuevo = await _toma(b, I2, 2)
            viejo.p.send_signal(signal.SIGCONT)
            viejo.sigue()
            assert viejo.lee() == "perdido"
            assert not await _esta(b, "L61_CONGELADO")
            await _escribe(b, nuevo, "L61_DESPIERTO")
            await nuevo.close()
        finally:
            viejo.acaba()
    con_base(caso)


@pytest.mark.parametrize(("uno", "otro", "motivo"), [
    ((0, 1), (0, 1), "already active"), ((I2, 2), (I2, 2), "already active"), ((0, 1), (I2, 2), "still active")])
def test_dos_procesos_en_el_mismo_instante_entra_uno_y_solo_uno(con_base, uno, otro, motivo):  # noqa: F811
    async def caso(b: Base) -> None:
        for vuelta in range(4):
            hijos = [Hijo(b.dsn, *r, f"L61_{vuelta}_{k}") for k, r in enumerate((uno, otro))]
            try:
                for h in hijos:
                    h.sigue()
                dicho = [await asyncio.to_thread(h.lee) for h in hijos]
                assert sorted(d.split()[0] for d in dicho) == ["no", "si"], dicho
                assert motivo in next(d for d in dicho if d.startswith("no"))
                gana = next(h for h, d in zip(hijos, dicho, strict=True) if d == "si")
                gana.sigue()
                assert gana.lee() == "escrito"
            finally:
                for h in hijos:
                    h.acaba()
            await b.conn.fetchval("SELECT pg_sleep(0.1)")
    con_base(caso)


def test_un_solo_proceso_que_reinicia_solo_mueve_su_fila(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        for generacion in (1, 2, 3):
            own = await _toma(b, 0, 1)
            assert own.generation == generacion
            assert await relevo.declara(b.pool, own, relevo.SPOT, {BTC: "BTC"}) == {}
            await own.close()
        assert [tuple(f) for f in await b.conn.fetch(
            "SELECT service, shard_index, shard_count, generation FROM service_ownership")] == [("ws", 0, 1, 3)]
        assert await b.conn.fetchval("SELECT count(*) FROM data_gap") == 0
        assert await b.conn.fetchval("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND database="
                                     "(SELECT oid FROM pg_database WHERE datname=current_database())") == 0
    con_base(caso)


# ----------------------------------------------------------------------------------- lo que nadie escucho: operaciones
async def _cubo(b: Base, tabla: str, symbol: str, venue: str, ts) -> None:
    grandes = "inst" if tabla.startswith("spot") else "large"
    await b.conn.execute(
        f"INSERT INTO {tabla}(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,{grandes}_buy_usd,"
        f"{grandes}_sell_usd,trade_count,last_px,last_event_ms) VALUES($1,$2,$3,1,1,1,0,0,1,1,1)", ts, symbol, venue)


async def _late(b: Base, servicio: str, i: int, n: int) -> None:
    await b.conn.execute("INSERT INTO pipeline_heartbeat(service,updated_at,status) VALUES($1,now(),'ok') "
                         "ON CONFLICT(service) DO UPDATE SET updated_at=now()", f"{servicio}:{i}/{n}")


@pytest.mark.parametrize(("flujo", "tabla", "guardado"), [
    (relevo.SPOT, "spot_trades_realtime", {BTC: "BTC", ETH: "ETH"}),
    (relevo.FUTUROS, "futures_trades_realtime", {BTC: BTC, ETH: ETH})])
def test_el_relevo_declara_del_ultimo_dato_a_lo_primero_oido(con_base, monkeypatch, flujo, tabla, guardado):  # noqa: F811
    monkeypatch.setattr(relevo, "MIRA_CADA_S", 0.01)

    async def caso(b: Base) -> None:
        viejo = await _toma(b, 0, 1, flujo.servicio)
        await _late(b, flujo.servicio, 0, 1)
        ahora = await b.conn.fetchval("SELECT date_trunc('second', now())")
        ultimo = ahora - 20 * S
        for venue in VENUES:
            await _cubo(b, tabla, guardado[BTC], venue, ultimo)
        await _cubo(b, tabla, guardado[BTC], "binance", ultimo - 5 * S)  # fuera de orden: manda el ultimo
        await viejo.close()
        nuevo = await _toma(b, I2, 2, flujo.servicio)
        pendientes = await relevo.declara(b.pool, nuevo, flujo, guardado)
        # ETH no tiene ni una fila: no se inventa un inicio
        assert set(pendientes) == {(guardado[BTC], v) for v in VENUES}
        arranque = pendientes[guardado[BTC], "bybit"]
        fuente = f"{flujo.servicio}_collector.relevo"
        assert await b.huecos(flujo.feed) == [
            (guardado[BTC], v, ultimo + 5 * S, arranque, "collector_outage", fuente) for v in VENUES]

        oidos: set[str] = {"bybit"}
        cierre = asyncio.create_task(relevo.cierra(b.pool, nuevo, flujo, pendientes, lambda v: v in oidos))
        while len(await b.huecos(flujo.feed)) < 3:
            await asyncio.sleep(0.01)
        assert not cierre.done() and set(pendientes) == {(guardado[BTC], "binance")}
        oidos.add("binance")
        await asyncio.wait_for(cierre, 5)
        filas = await b.huecos(flujo.feed)
        for venue in VENUES:
            primero, segundo = [f for f in filas if f[1] == venue]
            assert primero[3] == segundo[2] == arranque and segundo[3] > arranque  # seguidos, sin un segundo mudo
        assert await b.conn.fetchval("SELECT count(DISTINCT market) FROM data_gap") == 1
        assert await b.conn.fetchval("SELECT min(market) FROM data_gap") == flujo.mercado
        await nuevo.close()
    con_base(caso)


def test_un_cierre_que_no_entra_se_reintenta_y_un_dueno_perdido_sale(con_base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(relevo, "MIRA_CADA_S", 0.01)

    async def caso(b: Base) -> None:
        own = await _toma(b, I2, 2)
        ahora = await b.conn.fetchval("SELECT now()")
        pendientes = {("BTC", "binance"): ahora - S}
        verdadero, veces = relevo._declara, []

        async def falla_una(*a):
            veces.append(1)
            if len(veces) == 1:
                raise OSError("la base no contesta")
            await verdadero(*a)
        monkeypatch.setattr(relevo, "_declara", falla_una)
        await asyncio.wait_for(relevo.cierra(b.pool, own, relevo.SPOT, pendientes, lambda _v: True), 5)
        assert len(veces) == 2 and len(await b.huecos("spot_trades")) == 1
        await b.conn.execute("UPDATE service_ownership SET generation=generation+1")
        with pytest.raises(ServiceOwnershipLost):
            await relevo.cierra(b.pool, own, relevo.SPOT, {("BTC", "bybit"): ahora - S}, lambda _v: True)
        await own.close()
    con_base(caso)


def test_quien_tuvo_el_simbolo_despues_en_el_borde(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        async def ve(i: int, n: int, simbolos=SIMBOLOS) -> tuple[str, ...]:
            return await relevo.relevados(b.conn, "ws", simbolos, i, n)

        assert await ve(0, 1) == ()  # nadie antes
        await b.conn.execute("INSERT INTO service_ownership VALUES('ws',0,3,1,'2026-10-10 10:00Z')")
        assert await ve(0, 1) == (BTC,)  # el shard 0 de 3 solo tuvo BTC
        for latido, relevo_ in (("09:59:59.999999", (BTC,)), ("10:00:00", ()), ("10:00:00.000001", ())):
            await b.conn.execute("DELETE FROM pipeline_heartbeat")
            await b.conn.execute("INSERT INTO pipeline_heartbeat(service,updated_at,status) "
                                 f"VALUES('ws:0/1','2026-10-10 {latido}Z','ok')")
            assert await ve(0, 1) == relevo_, latido
        await b.conn.execute("UPDATE service_ownership SET service='scalp'")
        assert await ve(0, 1) == ()  # otro servicio
    con_base(caso)


def test_si_cae_antes_de_latir_el_arranque_siguiente_lo_vuelve_a_declarar(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        viejo = await _toma(b, 0, 1)
        await _late(b, "ws", 0, 1)
        ultimo = await b.conn.fetchval("SELECT date_trunc('second', now()) - interval '30 seconds'")
        await _cubo(b, "spot_trades_realtime", "BTC", "binance", ultimo)
        await viejo.close()
        fines = []
        for _ in range(2):
            nuevo = await _toma(b, I2, 2)
            fines.append((await relevo.declara(b.pool, nuevo, relevo.SPOT, {BTC: "BTC"}))["BTC", "binance"])
            await nuevo.close()
        assert [f[2:4] for f in await b.huecos("spot_trades")] == [(ultimo + 5 * S, f) for f in fines]
        nuevo = await _toma(b, I2, 2)
        await _late(b, "ws", I2, 2)  # ya latio: desde aqui es un reinicio normal
        assert await relevo.declara(b.pool, nuevo, relevo.SPOT, {BTC: "BTC"}) == {}
        await nuevo.close()
    con_base(caso)


def test_con_los_cubos_podados_manda_el_ultimo_minuto(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        viejo = await _toma(b, 0, 1)
        minuto = await b.conn.fetchval("SELECT date_trunc('minute', now()) - interval '9 hours'")
        await b.conn.execute(
            "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
            "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds) "
            "VALUES($1,'BTC','binance',1,'1min',1,1,0,0,0,0,1,1,2,60)", minuto)
        await viejo.close()
        nuevo = await _toma(b, I2, 2)
        await relevo.declara(b.pool, nuevo, relevo.SPOT, {BTC: "BTC"})
        assert [f[2] for f in await b.huecos("spot_trades")] == [minuto + 60 * S]
        await nuevo.close()
    con_base(caso)


@pytest.mark.parametrize("desfase", [-2.0, 2.0])
def test_dos_segundos_de_desfase_no_mueven_ni_el_dueno_ni_el_hueco(con_base, monkeypatch, desfase):  # noqa: F811
    """El reloj del proceso (y el del exchange, que pone el ts de los cubos) va 2 s adelantado o atrasado."""
    monkeypatch.setattr(relevo, "MIRA_CADA_S", 0.01)

    async def caso(b: Base) -> None:
        verdadero = ws.time.time
        for modulo in (ws, sc):
            monkeypatch.setattr(modulo, "time", SimpleNamespace(
                time=lambda: verdadero() + desfase, monotonic=ws.time.monotonic))
        viejo = await _toma(b, 0, 1)
        with pytest.raises(RuntimeError, match="still active"):
            await acquire_service_lock(b.cfg, "ws", I2, 2)
        ahora = await b.conn.fetchval("SELECT now()")
        ultimo = ahora + timedelta(seconds=desfase) - 4 * S  # su cubo acaba en ahora + desfase + 1
        await _cubo(b, "spot_trades_realtime", "BTC", "binance", ultimo)
        await viejo.close()
        nuevo = await _toma(b, I2, 2)
        pendientes = await relevo.declara(b.pool, nuevo, relevo.SPOT, {BTC: "BTC"})
        assert ("BTC", "binance") in pendientes
        if desfase > 0:  # lo ultimo guardado va por delante de la base: aun no hay hueco, ni fila al reves
            assert await b.huecos("spot_trades") == []
            assert pendientes["BTC", "binance"] == ultimo + 5 * S
            await b.conn.execute("SELECT pg_sleep(3.2)")
        await asyncio.wait_for(relevo.cierra(b.pool, nuevo, relevo.SPOT, pendientes, lambda _v: True), 5)
        filas = await b.huecos("spot_trades")
        fin = await b.conn.fetchval("SELECT now()")
        assert filas[0][2] == ultimo + 5 * S and all(f[2] < f[3] <= fin for f in filas)
        assert all(a[3] == z[2] for a, z in zip(filas, filas[1:], strict=False))
        await nuevo.close()
    con_base(caso)


def test_el_cambio_a_mitad_de_minuto_deja_una_fila_con_sus_segundos_y_el_hueco(con_base, monkeypatch):  # noqa: F811
    """El viejo para en el segundo 20 del minuto M; el nuevo arranca en el 35. M lo escriben los dos (CAP-7) y queda el del nuevo,
    que oyo mas: 25 s; M-1, solo el viejo. Un volcado tardio del viejo no entra."""
    reloj = {"t": 0.0}
    monkeypatch.setattr(ws, "time", SimpleNamespace(time=lambda: reloj["t"], monotonic=lambda: reloj["t"]))
    monkeypatch.setattr(ws, "ESCUCHA", {})

    async def filas(b: Base) -> list[tuple]:
        return [tuple(f) for f in await b.conn.fetch(
            "SELECT ts, buy_vol_usd::float8, covered_seconds FROM spot_trades_agg WHERE exchange='binance' ORDER BY ts")]

    async def opera(almacen, t: float, precio: float) -> None:
        reloj["t"] = t + 0.1
        monkeypatch.setattr(ws, "STORE", almacen)
        await almacen.add("BTC", "binance", int(t * 1000), precio, 1.0, True)

    async def caso(b: Base) -> None:
        m = await b.conn.fetchval("SELECT date_trunc('minute', now()) - interval '3 minutes'")
        t = m.timestamp()
        uno, dos = ws.BucketStore(), ws.BucketStore()
        viejo = await _toma(b, 0, 1)
        monkeypatch.setattr(ws, "PROCESO_INICIADO", t - 600)
        await opera(uno, t - 30, 100.0)
        await opera(uno, t + 10, 7.0)
        await _cubo(b, "spot_trades_realtime", "BTC", "binance", m + 10 * S)
        reloj["t"] = t + 20
        with pytest.raises(RuntimeError, match="still active"):
            await acquire_service_lock(b.cfg, "ws", I2, 2)
        assert await ws.drain_closed_minutes(b.pool, viejo, fin=t + 20) == 2
        assert await filas(b) == [(m - 60 * S, 100.0, 60), (m, 7.0, 20)]
        await viejo.close()

        nuevo = await _toma(b, I2, 2)
        monkeypatch.setattr(ws, "PROCESO_INICIADO", t + 35)
        await relevo.declara(b.pool, nuevo, relevo.SPOT, {BTC: "BTC"})
        await opera(dos, t + 50, 11.0)
        reloj["t"] = t + 60
        assert await ws.drain_closed_minutes(b.pool, nuevo) == 1
        esperado = [(m - 60 * S, 100.0, 60), (m, 11.0, 25)]
        assert await filas(b) == esperado

        await opera(uno, t + 10, 900.0)  # el viejo tiene otra vez algo de M en memoria y lo intenta
        reloj["t"] = t + 60
        with pytest.raises(ServiceOwnershipLost):
            await ws.drain_closed_minutes(b.pool, viejo)
        assert await filas(b) == esperado
        assert [f[2] for f in await b.huecos("spot_trades")] == [m + 15 * S]
        await nuevo.close()
    con_base(caso)


# ----------------------------------------------------------------------------------- lo que nadie escucho: liquidaciones
async def _latido_liq(b: Base, i: int, n: int, hace: timedelta, estado: str = "ok"):
    return await b.conn.fetchval(
        "INSERT INTO market_feed_health_shard(feed,exchange,shard_index,shard_count,status,updated_at) "
        "SELECT 'liquidations', v, $1, $2, $3, now()-$4::interval FROM unnest(ARRAY['binance','bybit']) v "
        "ON CONFLICT(feed,exchange,shard_index,shard_count) DO UPDATE SET status=EXCLUDED.status,"
        "updated_at=EXCLUDED.updated_at RETURNING updated_at", i, n, estado, hace)


async def _conecta(b: Base) -> None:
    for venue in VENUES:
        await sc._write_liquidation_health(b.conn, venue, "ok", "subscription active")


async def _tramos(b: Base) -> dict[str, tuple]:
    """symbol -> (inicio, fin) del unico hueco de binance; bybit tiene que decir lo mismo de inicio."""
    filas = await b.huecos("liquidations")
    por = {v: {f[0]: f[2:4] for f in filas if f[1] == v} for v in VENUES}
    assert len(filas) == sum(map(len, por.values())), "dos huecos del mismo simbolo"
    assert {s: t[0] for s, t in por["binance"].items()} == {s: t[0] for s, t in por["bybit"].items()}
    return por["binance"]


def test_liquidaciones_de_uno_a_dos_se_declaran_aunque_quepan_en_el_tope(con_base, reparto):  # noqa: F811
    async def caso(b: Base) -> None:
        latido = await _latido_liq(b, 0, 1, 10 * S)
        assert reparto(I2, 2) == SIMBOLOS
        await sc.reset_liquidation_feed_health(b.conn)
        arranque = await _tramos(b)
        assert {s: t[0] for s, t in arranque.items()} == dict.fromkeys(SIMBOLOS, latido)
        await _conecta(b)  # la reconexion alarga la misma fila hasta el primer «ok»
        conectado = await _tramos(b)
        assert {s: t[0] for s, t in conectado.items()} == dict.fromkeys(SIMBOLOS, latido)
        assert all(conectado[s][1] > arranque[s][1] for s in SIMBOLOS)
        assert await b.conn.fetchval("SELECT count(DISTINCT detection_reason) FROM data_gap") == 1
        assert await b.conn.fetchval("SELECT min(detection_reason) FROM data_gap") == relevo.MOTIVO
        await _conecta(b)  # repetido: no abre otro
        assert await _tramos(b) == conectado
    con_base(caso)


def test_liquidaciones_de_tres_a_uno_cada_simbolo_desde_su_shard(con_base, reparto):  # noqa: F811
    """Uno solto hace 200 s, otro hace 20 s y el tercero cayo declarado: ninguno hereda el inicio de otro."""
    async def caso(b: Base) -> None:
        inicios = {BTC: await _latido_liq(b, 0, 3, 200 * S), ETH: await _latido_liq(b, 1, 3, 20 * S)}
        cortado = await _latido_liq(b, 2, 3, 50 * S, "degraded")
        caida = cortado - 300 * S
        for venue in VENUES:
            await sc.record_event_stream_loss(
                b.conn, feed="liquidations", exchange=venue, market="perpetual", symbol=SOL, start=caida, end=cortado,
                evidence_type="collector_outage", detection_reason="caida ya declarada", detection_source="prueba")
        reparto(0, 1)
        await sc.reset_liquidation_feed_health(b.conn)
        await _conecta(b)
        tramos = await _tramos(b)
        assert {s: t[0] for s, t in tramos.items()} == {**inicios, SOL: caida}
        assert len({t[1] for t in tramos.values()}) == 1
    con_base(caso)


def test_liquidaciones_un_latido_propio_viejo_no_tapa_ni_inventa(con_base, reparto):  # noqa: F811
    """1 -> 2 -> 1: el latido de «0 de 1» es de hace dias, y mientras tanto escucho el otro reparto."""
    async def caso(b: Base) -> None:
        await _latido_liq(b, 0, 1, timedelta(days=9))
        latido = await _latido_liq(b, I2, 2, 30 * S)
        reparto(0, 1)
        await sc.reset_liquidation_feed_health(b.conn)
        assert {s: t[0] for s, t in (await _tramos(b)).items()} == dict.fromkeys(SIMBOLOS, latido)
    con_base(caso)


@pytest.mark.parametrize(("hace", "declara"), [(80 * S, False), (91 * S, True)])
def test_liquidaciones_el_mismo_reparto_conserva_su_tope(con_base, reparto, hace, declara, monkeypatch):  # noqa: F811
    async def caso(b: Base) -> None:
        await RelojFijo(monkeypatch).en(b.conn)  # 80 s contra un tope de 90: una pausa de la maquina lo pasaba
        await _latido_liq(b, I2, 2, timedelta(days=9))  # otro reparto, de antes
        latido = await _latido_liq(b, 0, 1, hace)
        reparto(0, 1)
        await sc.reset_liquidation_feed_health(b.conn)
        tramos = await _tramos(b)
        assert {s: t[0] for s, t in tramos.items()} == (dict.fromkeys(SIMBOLOS, latido) if declara else {})
        if not declara:  # el latido se queda donde estaba: lo juzga entero el primer «ok»
            assert await b.conn.fetchval("SELECT updated_at FROM market_feed_health_shard WHERE shard_count=1 "
                                         "AND exchange='binance'") == latido
    con_base(caso)


def test_liquidaciones_sin_latido_de_nadie_no_se_inventa_un_inicio(con_base, reparto):  # noqa: F811
    async def caso(b: Base) -> None:
        await _latido_liq(b, 1, 3, 500 * S)  # solo se sabe de ETH
        reparto(0, 1)
        await sc.reset_liquidation_feed_health(b.conn)
        assert set(await _tramos(b)) == {ETH}
    con_base(caso)


# ------------------------------------------------------------------------------------------- los colectores enteros
async def _hasta(condicion, plazo: float = 20.0) -> None:
    for _ in range(int(plazo / 0.05)):
        if await condicion():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("no llego a pasar")


@pytest.mark.parametrize("n", [1, 2])
@pytest.mark.parametrize("servicio", ["ws", "scalp"])
def test_el_colector_arranca_tras_otro_reparto_y_declara_o_no(con_base, monkeypatch, reparto, servicio, n):  # noqa: F811
    """_corre entero, sin red: con el mismo reparto (n=1) ni un hueco de operaciones; con otro, los dos trozos."""
    monkeypatch.setattr(relevo, "MIRA_CADA_S", 0.02)
    guardia = SimpleNamespace(progreso=lambda: None, intento=lambda *_: None)
    i = I2 if n == 2 else 0
    flujo, tabla = {"ws": (relevo.SPOT, "spot_trades_realtime"),
                    "scalp": (relevo.FUTUROS, "futures_trades_realtime")}[servicio]
    symbol = "BTC" if servicio == "ws" else BTC

    async def calla(*_a, **_k):
        await asyncio.Event().wait()

    async def caso(b: Base) -> None:
        viejo = await _toma(b, 0, 1, servicio)
        ultimo = await b.conn.fetchval("SELECT date_trunc('second', now()) - interval '9 seconds'")
        for venue in VENUES:
            await _cubo(b, tabla, symbol, venue, ultimo)
        await _late(b, servicio, 0, 1)
        await viejo.close()
        await asyncio.sleep(0.2)
        cfg = _test_settings(b.dsn).model_copy(update={"COLLECTOR_SHARD_INDEX": i, "COLLECTOR_SHARD_COUNT": n})
        if servicio == "ws":
            monkeypatch.setattr(ws, "STORE", ws.BucketStore())
            oidos = {"binance": 0.0, "bybit": 0.0}
            monkeypatch.setattr(ws, "LAST_EVENT_MONOTONIC", oidos)
            for consumidor in ("binance_consumer", "bybit_consumer"):
                monkeypatch.setattr(ws, consumidor, calla)
            tarea = asyncio.create_task(ws._corre(cfg, guardia))
        else:
            reparto(i, n)
            monkeypatch.setattr(sc, "SETTINGS", cfg)
            oidos = {(BTC, "binance"): 0.0, (BTC, "bybit"): 0.0}
            monkeypatch.setattr(sc, "LAST_TRADE_EVENT", oidos)
            for bucle in ("binance_loop", "binance_libro_loop", "binance_market_loop", "bybit_loop", "persist_scalp_signals"):
                monkeypatch.setattr(sc, bucle, calla)
            tarea = asyncio.create_task(sc._corre(guardia))

        def son(cuantos: int):
            async def mira() -> bool:
                assert not tarea.done(), tarea.exception()
                return len(await b.huecos(flujo.feed)) == cuantos
            return mira

        if n == 2:
            await _hasta(son(2))
        else:
            await asyncio.sleep(3)
            assert await b.conn.fetchval("SELECT generation FROM service_ownership") == 2  # ya habia arrancado
        for k in oidos:
            oidos[k] = 1.0
        if n == 2:
            await _hasta(son(4))
        await asyncio.sleep(0.3)
        assert not tarea.done(), "acabar el relevo no puede parar el colector"
        signal.raise_signal(signal.SIGTERM)
        await asyncio.wait_for(tarea, 20)
        filas = await b.huecos(flujo.feed)
        assert len(filas) == (4 if n == 2 else 0)
        assert {f[2] for f in filas[::2]} == ({ultimo + 5 * S} if n == 2 else set())
    con_base(caso)
