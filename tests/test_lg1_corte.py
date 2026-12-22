"""LG1 · punto 2: un corte empieza en el ultimo mensaje recibido, no cuando se detecta, en el libro y en el order-flow, y
tampoco un minuto que se escribe antes de detectarlo dice que se oyo entero. Con el reloj de la prueba y, donde se
escribe, con Postgres de verdad."""

from __future__ import annotations

import asyncio
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from lg1_mundo import Venue, caida, corre
from test_orderflow import _dsn, _Pool, conn  # noqa: F401 -- la fixture con el esquema

from app import libro as lb
from app import orderflow as of


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global M, MEDIANOCHE
    ahora = datetime.now(UTC)
    # Un minuto de hoy (hay particion). El primero de su hora, para que un corte pueda cruzarla.
    M = int(ahora.replace(minute=0, second=0, microsecond=0).timestamp()) - 3600
    MEDIANOCHE = int(ahora.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


class BinanceOf(Venue):
    """aggTrade de USD-M: una operacion por segundo y activo, con la forma grabada el 2026-10-17 (test_orderflow.MUESTRAS).
    `mudo(t)`: el socket esta muerto (no llega nada, tampoco el pong)."""

    def __init__(self, reloj, mudo=lambda _t: False) -> None:
        super().__init__(reloj)
        self.mudo, self.n = mudo, 0

    def op(self, s: str, q: str) -> None:
        self.n += 1
        t = int(self.reloj.time() * 1000)
        if self.viva and not self.mudo(self.reloj.time()):
            self.viva.manda({"stream": f"{s.lower()}@aggTrade", "data": {
                "e": "aggTrade", "E": t, "a": self.n, "s": s, "p": q, "q": "0.004", "nq": "0.004", "f": self.n, "l": self.n,
                "T": t, "m": True, "st": 1}})

    async def late(self) -> None:
        while True:
            for s, q in (("BTCUSDT", "81508.80"), ("ETHUSDT", "2424.55"), ("SOLUSDT", "104.92")):
                self.op(s, q)
            await asyncio.sleep(1)


class BybitLb(Venue):
    """orderbook.1000 de Bybit: foto al suscribirse y un delta por segundo y activo."""

    def __init__(self, reloj, mudo=lambda _t: False) -> None:
        super().__init__(reloj)
        self.mudo, self.u = mudo, 10

    def _manda(self, s: str, tipo: str) -> None:
        self.viva.manda({"topic": f"orderbook.1000.{s}", "type": tipo, "ts": int(self.reloj.time() * 1000), "data": {
            "s": s, "b": [["100.0", "1"], ["99.0", "1"]], "a": [["100.1", "1"], ["101.0", "1"]], "u": self.u, "seq": self.u}, "cts": 0})

    async def recibe(self, c, texto) -> None:
        m = json.loads(texto)
        if m["op"] == "subscribe":
            for canal in m["args"]:
                self._manda(canal.rsplit(".", 1)[-1], "snapshot")

    async def late(self) -> None:
        while True:
            await asyncio.sleep(1)
            self.u += 1
            for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
                if self.viva and not self.mudo(self.reloj.time()):
                    self._manda(s, "delta")


def _alm(inicio: float) -> of.Almacen:
    return of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), inicio)


def _of(monkeypatch, inicio: float, dura: float, guion, mudo=lambda _t: False, foto=None):
    """El colector de binance_usdm desde `inicio`; `guion(venue, reloj)` a la vez; `foto(alm, reloj)` al acabar."""
    fuera = {}

    async def principal(reloj):
        venue, alm = BinanceOf(reloj, mudo), _alm(inicio)
        monkeypatch.setattr(of, "connect", venue.connect)
        salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
        fuera.update(alm=alm, v=venue, salud=salud)
        tareas = [asyncio.create_task(x) for x in (  # noqa: F841 -- que no se las lleve el recolector
            of.escucha("binance_usdm", alm, salud), venue.late(), guion(venue, reloj))]
        await asyncio.sleep(dura)
        if foto:
            foto(alm, reloj)

    corre(of, monkeypatch, inicio, principal)
    return fuera["alm"], fuera["v"], fuera["salud"]


async def _nada(*_a) -> None:
    return None


def _cae(*momentos):
    """Un guion: recv lanza la caida (1006) en cada segundo de `momentos`, contado desde el inicio."""
    async def guion(venue, reloj):
        t0 = reloj.bucle.time()
        for s in momentos:
            await asyncio.sleep(max(0.0, t0 + s - reloj.bucle.time()))
            if venue.viva:
                venue.viva.manda(caida())
    return guion


# --------------------------------------------------------------------------------------------- el order-flow
def test_un_socket_muerto_declara_lo_que_falto_y_no_los_3_s_de_reconectar(monkeypatch):
    """MED-5: por corte de Binance USD-M se declaraban 3 s y faltaban 37. Calla en +130 y se detecta en +170; la
    primera operacion de la conexion nueva llega en +172."""
    alm, _, _ = _of(monkeypatch, M, 400, _cae(170), lambda t: M + 130 < t < M + 170)
    assert [alm.segundos("binance_usdm", "BTC", M + 60 * k, M + 400) for k in range(1, 5)] == [60, 18, 60, 60]
    assert alm.coberturas["binance_usdm"].tramos[0][1] == pytest.approx(M + 130, abs=0.01)


@pytest.mark.parametrize("calla", [-0.5, 0.5])
def test_el_borde_del_minuto_con_el_corte_a_medio_segundo(monkeypatch, calla):
    """El ultimo mensaje medio segundo antes o despues de acabar el minuto: cae en un minuto o en el otro."""
    fin = M + 120
    alm, _, _ = _of(monkeypatch, M, 400, _cae(160), lambda t: fin + calla < t < M + 160)
    seg = [alm.segundos("binance_usdm", "ETH", M + 60 * k, M + 400) for k in (1, 2)]
    assert seg == ([59, 18] if calla < 0 else [60, 18])


def test_dos_cortes_en_el_mismo_minuto_se_restan_los_dos(monkeypatch):
    def mudo(t):
        return M + 65 < t < M + 75 or M + 90 < t < M + 105
    alm, _, _ = _of(monkeypatch, M, 300, _cae(75, 105), mudo)
    assert alm.segundos("binance_usdm", "BTC", M + 60, M + 300) == 60 - 10 - 15 - 4  # y 2 s en volver, cada vez


def test_un_venue_que_cae_y_vuelve_treinta_veces_no_resta_dos_veces_lo_mismo(monkeypatch):
    cortes = [(100 * k + 40, 100 * k + 70) for k in range(1, 31)]
    alm, venue, salud = _of(monkeypatch, M, 3300, _cae(*(b for _a, b in cortes)),
                            lambda t: any(M + a < t < M + b for a, b in cortes))
    total = sum(max(0, min(b, M + 3240) - max(a, M + 60)) for a, b in alm.coberturas["binance_usdm"].tramos)
    assert salud["caidas"]["binance_usdm"] == 30 and len(venue.conexiones) == 31
    assert total == pytest.approx(3180 - 30 * 32, abs=1)


def test_un_activo_quieto_no_es_un_corte(monkeypatch):
    """ETH no opera durante 50 s y luego la conexion se cae: lo que manda es el ultimo mensaje de la CONEXION. LR6: menos
    CRUCE_S. Las operaciones de dos activos llegan cruzadas (0,40 s de maximo medido), asi que la ultima leida, de SOL en +118,
    prueba que de ETH no falta nada hasta +117; antes decia 58."""
    real = BinanceOf.op
    monkeypatch.setattr(BinanceOf, "op", lambda self, s, q: None if s == "ETHUSDT" and M + 70 < self.reloj.time() < M + 125
                        else real(self, s, q))
    alm, _, _ = _of(monkeypatch, M, 300, _cae(118.5))
    assert [alm.segundos("binance_usdm", a, M + 60, M + 300) for a in ("BTC", "ETH")] == [58, 57]


@pytest.mark.parametrize("parada", [131, 145, 169])
def test_una_parada_durante_un_corte_sin_detectar_acaba_en_el_ultimo_mensaje(monkeypatch, parada):
    """Lo que hace el finally de _corre: cierra cada venue en el instante de la parada."""
    def para(alm, reloj):
        alm.cierra("binance_usdm", alm.hasta("binance_usdm", reloj.time()))
    alm, _, _ = _of(monkeypatch, M, parada, _nada, lambda t: t > M + 130, para)
    assert alm.coberturas["binance_usdm"].tramos == [[pytest.approx(M, abs=0.01), pytest.approx(M + 130, abs=0.01)]]


def test_el_reloj_hacia_atras_no_da_por_oido_lo_que_callo(monkeypatch):
    """En +130 el reloj retrocede 300 s y la conexion muere a la vez. Se detecta por el pong (reloj monotono) 40 s despues:
    los 40 s, en el reloj nuevo, no cuentan."""
    async def guion(venue, reloj):
        await asyncio.sleep(130)
        reloj.salta(-300)
        venue.mudo = lambda _t: True
        await asyncio.sleep(40)
        venue.mudo = lambda _t: False
        venue.viva.manda(caida())
    alm, _, _ = _of(monkeypatch, M + 300, 175, guion)
    seg = [alm.segundos("binance_usdm", "BTC", M + 60 * k, M + 175) for k in (2, 3)]
    assert seg[0] <= 10 + 5 and all(0 <= s <= 60 for s in seg)  # como mucho, los 5 s que tarda en mirar el reloj


async def _escribe(conn, alm, ahora, inicio):  # noqa: F811
    assert await of.vuelca(_Pool(conn), None, alm, ahora, inicio)
    return {(r["m"], r["symbol"]): (r["segundos"], r["definitivo"]) for r in await conn.fetch(
        "SELECT extract(epoch FROM ts)::bigint AS m, symbol, segundos, definitivo FROM orderflow_cobertura "
        "WHERE venue = 'binance_usdm'")}


async def test_el_minuto_escrito_antes_de_detectar_el_corte_no_dice_60_y_queda_bien_al_cerrarse(conn):  # noqa: F811
    """El ultimo mensaje llega en +40 y a los +70 toca la primera escritura, con el corte aun sin detectar (se vera en +85).
    Antes esa escritura decia 60 s y la definitiva, 60 tambien: el corte se apuntaba en el minuto siguiente."""
    alm = _alm(M)
    alm.coberturas["binance_usdm"].abre(M - 5)
    for t in range(41):
        alm.recibido["binance_usdm"] = M + t
        alm.anade("binance_usdm", [of.Op(a, (M + t) * 1000, D(100), D(1), D(100), True, f"{t}") for a in of.ACTIVOS], M + t)
    antes = await _escribe(conn, alm, M + 71, M - 300)
    assert antes[(M, "BTC")] == (40, False)
    alm.cierra("binance_usdm", alm.hasta("binance_usdm", M + 85.0))
    alm.coberturas["binance_usdm"].abre(M + 87)
    alm.recibido["binance_usdm"] = M + 131.0
    despues = await _escribe(conn, alm, M + 131, M - 300)
    assert despues[(M, "BTC")] == (40, True)
    g = await conn.fetch("SELECT start_ts, end_ts, detection_reason FROM data_gap WHERE exchange='binance_usdm' "
                         "AND symbol='BTC'")
    assert [(x["start_ts"], x["end_ts"]) for x in g] == [(of._ts(M), of._ts(M + 60))] and "40 s de 60" in g[0][2]


async def test_una_conexion_solo_quieta_al_cambiar_el_minuto_acaba_entera(conn):  # noqa: F811
    """Tarde pero vivo: nada entre +55 y +75. La primera escritura dice 55 (no se sabe mas) y la definitiva, 60, sin hueco."""
    alm = _alm(M)
    alm.coberturas["binance_usdm"].abre(M - 5)
    for t in (*range(56), *range(75, 131)):
        if t == 75:
            antes = await _escribe(conn, alm, M + 71, M - 300)
        alm.recibido["binance_usdm"] = M + t
        alm.anade("binance_usdm", [of.Op(a, (M + t) * 1000, D(100), D(1), D(100), True, f"{t}") for a in of.ACTIVOS], M + t)
    despues = await _escribe(conn, alm, M + 130, M - 300)
    assert antes[(M, "SOL")] == (55, False) and despues[(M, "SOL")] == (60, True)
    assert await conn.fetchval("SELECT count(*) FROM data_gap WHERE exchange='binance_usdm'") == 0


@pytest.mark.parametrize("cual", ["la hora", "el dia"])
async def test_un_corte_que_cruza_la_hora_y_el_dia_se_reparte(conn, cual):  # noqa: F811
    """De -20 a +25 alrededor del borde: el minuto de antes pierde 20 s y el de despues, 25."""
    borde = M if cual == "la hora" else MEDIANOCHE
    alm = _alm(borde - 120)
    cob = alm.coberturas["binance_usdm"]
    cob.abre(borde - 130)
    alm.recibido["binance_usdm"] = borde - 20.0
    for a in of.ACTIVOS:
        alm.oido[("binance_usdm", a)] = borde - 21.0
    alm.cierra("binance_usdm", alm.hasta("binance_usdm", borde + 24.0))
    cob.abre(borde + 25)
    alm.recibido["binance_usdm"] = borde + 200.0
    for a in of.ACTIVOS:
        alm.oido[("binance_usdm", a)] = borde + 190.0
    escrito = await _escribe(conn, alm, borde + 131, borde - 300)
    assert (escrito[(borde - 60, "BTC")], escrito[(borde, "BTC")]) == ((40, True), (35, True))


# --------------------------------------------------------------------------------------------- el libro
def _salud() -> dict:
    return {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": Counter(), "avisos": 0, "avisos_fallidos": 0}


def _lb(monkeypatch, dura: float, guion, mudo=lambda _t: False, inicio: float | None = None):
    """El colector de bybit_linear con su fotografo. Devuelve (libros, almacen, salud, minutos que se podian escribir y
    cuando, segun la regla de `vuelca`)."""
    fuera, inicio = {}, M if inicio is None else inicio

    async def principal(reloj):
        venue = BybitLb(reloj, mudo)
        monkeypatch.setattr(lb, "connect", venue.connect)
        libros, salud, alm = {a: lb.Libro("bybit_linear", a) for a in lb.ACTIVOS}, _salud(), lb.Almacen(inicio)
        monkeypatch.setattr(lb, "PASOS", dict.fromkeys(lb.ACTIVOS, D("0.01")))
        escritos = {}

        async def escribe_minuto(_conn, _alm, _libros, minuto, ahora, _inicio, salud, *, apagando=False):
            escritos[minuto] = (ahora - minuto, {x.activo: x.cob.segundos(minuto, lb._hasta(x, salud, ahora))
                                                 for x in libros.values()})

        real = lb.escribe_minuto
        monkeypatch.setattr(lb, "escribe_minuto", escribe_minuto)

        async def escritor():
            while True:
                await asyncio.sleep(1)
                await lb.vuelca(_SinBase(), None, alm, list(libros.values()), reloj.time(), inicio, salud)

        fuera.update(libros=libros, alm=alm, salud=salud, escritos=escritos)
        tareas = [asyncio.create_task(x) for x in (  # noqa: F841 -- que no se las lleve el recolector
            lb.escucha(lb.VENUES["bybit_linear"], libros, salud, None), venue.late(), guion(venue, reloj),
            lb.fotografo(list(libros.values()), alm), escritor())]
        await asyncio.sleep(dura)
        monkeypatch.setattr(lb, "escribe_minuto", real)

    monkeypatch.setattr(lb, "fenced_transaction", lambda c, _own: c)
    monkeypatch.setattr(lb, "_olvida", lambda *_a: None)
    corre(lb, monkeypatch, inicio, principal)
    return fuera["libros"], fuera["alm"], fuera["salud"], fuera["escritos"]


class _SinBase:
    """acquire() y la transaccion, sin nada detras: lo que se escribiria lo apunta la prueba."""

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False


def test_el_libro_de_un_socket_muerto_acaba_en_su_ultimo_mensaje(monkeypatch):
    """Calla en +100 y se da por muerto a los 30 s, en el minuto siguiente: el de antes pierde 20 s y el otro, ~12."""
    libros, _, salud, escritos = _lb(monkeypatch, 260, _nada, lambda t: M + 100 < t < M + 131)
    assert salud["caidas"]["bybit_linear"] == 1
    assert [escritos[M + 60 * k][1]["BTC"] for k in (1, 2)] == [40, pytest.approx(48, abs=1)]
    # y el minuto de antes no se escribio hasta saberlo: a los 31-32 s del ultimo mensaje y no a los 2 de cerrarse
    assert escritos[M + 60][0] == pytest.approx(131 - 60 + 1, abs=2) and escritos[M + 120][0] == pytest.approx(62, abs=1)


def test_sin_cortes_el_minuto_del_libro_se_escribe_a_los_2_s_como_siempre(monkeypatch):
    _, _, _, escritos = _lb(monkeypatch, 310, _nada)
    assert all(62 <= escritos[M + 60 * k][0] <= 63.1 and set(escritos[M + 60 * k][1].values()) == {60} for k in range(1, 4))


def test_una_conexion_del_libro_que_calla_10_s_y_sigue_no_pierde_nada(monkeypatch):
    _, _, salud, escritos = _lb(monkeypatch, 310, _nada, lambda t: M + 115 < t < M + 125)
    assert not salud["caidas"] and escritos[M + 60][1] == dict.fromkeys(lb.ACTIVOS, 60)
    assert 65 <= escritos[M + 60][0] <= 67  # espero al primer mensaje del minuto siguiente


@pytest.mark.parametrize(("lleva", "escribe"), [(lb.ESPERA_CORTE_S - 0.1, False), (lb.ESPERA_CORTE_S, True)])
async def test_el_minuto_del_libro_no_espera_para_siempre(conn, lleva, escribe):  # noqa: F811
    lib, alm = lb.Libro("bybit_linear", "BTC"), lb.Almacen(M - 300)
    lib.carga({D("81000.0"): D(1), D("80950.0"): D(2)}, {D("81000.1"): D(3), D("81100.0"): D(4)}, 1, M * 1000, 0)
    lib.valida(M - 30.0)
    alm.proximo = M
    for g in range(M, M + 60, lb.FOTO_S):
        lb.fotografia([lib], alm, g)
    salud = {**_salud(), "recibido": {"bybit_linear": M + 22.0}}
    assert await lb.vuelca(_Pool(conn), None, alm, [lib], M + 60 + lleva, M - 300, salud) is None
    f = await conn.fetchrow("SELECT segundos, fotos FROM libro_cobertura")
    assert (f is not None) is escribe
    if escribe:  # las fotos de un libro que ya no se actualizaba no se guardan (K110: ni una de mas para sus segundos)
        assert (f["segundos"], f["fotos"]) == (22, 5) and f["fotos"] <= f["segundos"] // lb.FOTO_S + 1
        assert await conn.fetchval("SELECT count(*) FROM libro_foto") == 5
        assert await conn.fetchval("SELECT detection_reason FROM data_gap") == \
            "libro: minuto con 22 s de 60 con libro valido de bybit_linear (ok)"


def test_el_fotografo_tarde_durante_un_corte_no_alarga_lo_oido():
    """El fotografo cerro en +20 y reabrio en +25; el corte, que se sabe en +40, empezo en +10."""
    lib = lb.Libro("bybit_linear", "BTC")
    lib.valida(M - 100.0)
    lib.cob.cierra(M + 20.0)
    lib.cob.abre(M + 25.0)
    lb._corta(lib, M + 10.0)
    lib.invalida(M + 10.0, "la conexion se cerro", "disconnect")
    assert lib.cob.segundos(M, M + 60) == 10 and lib.causas[M] == {"disconnect"} and lib.resyncs[M] == 1


def test_las_cuentas_de_un_corte_en_un_minuto_ya_escrito_no_se_quedan_en_memoria():
    lib, alm = lb.Libro("bybit_linear", "BTC"), lb.Almacen(M)
    lib.valida(M - 100.0)
    lib.invalida(M - 50.0, "la conexion se cerro", "disconnect")
    lb._olvida(alm, [lib], M, {"reconexiones": {}})
    assert not lib.causas and not lib.resyncs
