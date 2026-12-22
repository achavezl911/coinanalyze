"""L31 (Z2-08): el libro combinado tiene dos horas, cuando se conocio y la de su fuente mas lenta.

Hasta L31 la fila combinada llevaba ts = el de la fuente mas lenta y se REESCRIBIA mientras la otra se movia: «lo ultimo
hasta T» cambiaba despues de T. Ahora `ts` es el reloj del escritor, la fila no se toca y `oldest_source_ts` guarda la
hora de la fuente mas lenta, que es de donde sale la edad en todos los lectores.

Escritor y lectores de verdad contra la base, con un reloj plantado: un esquema con now() y clock_timestamp() propios va
delante de pg_catalog en el search_path. Todo en una transaccion que se deshace.
"""

from __future__ import annotations

import gzip
import json
import os
import random
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest
from test_archivo_libro_honda import (  # noqa: F401
    RESTAURA,
    ROOT,
    archivador,
    base,
    base_k115,
    iso,
    juzga,
    manifiesto,
)

from app import ai_context, scalp_collector
from app.partitioning import apply_temporal_retention
from app.rutas import operacion
from app.scalp_logic import price_barriers, scalp_context
from app.signal_ledger import classify_signal_observation

S = "BTCUSDT_PERP.A"
MS, US = timedelta(milliseconds=1), timedelta(microseconds=1)
# las claves de una fila servida, en el orden de siempre (el de la tabla antes de L31)
CLAVES = ["ts", "symbol", "exchange", "bid_px", "ask_px", "mid_px", "spread_bps", "bid_notional_l1", "ask_notional_l1",
          "bid_notional_l5", "ask_notional_l5", "bid_notional_l10", "ask_notional_l10", "imbalance_l1", "imbalance_l5",
          "imbalance_l10", "wall_up_pct", "wall_down_pct", "venue_count"]


def seg(s: float) -> timedelta:
    return timedelta(seconds=s)


class Libro:
    """La tabla, el escritor de verdad y los lectores de verdad, a la hora que se diga."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn
        # las 12:00Z de ayer: hay particion y quedan 12 h hasta la siguiente
        self.t0 = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)

    async def son(self, t: datetime) -> None:
        await self.conn.execute("SELECT set_config('l31.reloj', $1, true)", t.isoformat())

    async def venue(self, exchange: str, ts: datetime, hondo: float, *, spread: float = 2.0) -> None:
        """Una fila de un venue como la de flush_books: la misma clave otra vez no la cambia."""
        await self.conn.execute(
            "INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,bid_px,ask_px,mid_px,spread_bps,bid_notional_l1,"
            "ask_notional_l1,bid_notional_l5,ask_notional_l5,bid_notional_l10,ask_notional_l10,imbalance_l1,imbalance_l5,"
            "imbalance_l10,wall_up_pct,wall_down_pct) VALUES($1,$2,$3,1,99,101,100,$5,$4,10,$4,10,$4,10,0.5,0.5,0.5,1,1) "
            "ON CONFLICT(symbol,exchange,ts) DO NOTHING", ts, S, exchange, hondo, spread)

    async def vieja(self, ts: datetime, hondo: float) -> None:
        """Una combinada de antes de L31: ts es el de su fuente mas lenta y no hay segunda hora."""
        await self.conn.execute(
            "INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,bid_notional_l5) VALUES($1,$2,'combined',2,$3)",
            ts, S, hondo)

    async def vuelca(self, t: datetime) -> None:
        await self.son(t)
        await scalp_collector._write_combined_books(self.conn, [SimpleNamespace(symbol=S)])

    async def combinadas(self) -> list[tuple]:
        return [tuple(r) for r in await self.conn.fetch(
            "SELECT ts, oldest_source_ts, bid_notional_l5 FROM orderbook_snapshot WHERE exchange='combined' ORDER BY ts")]

    async def hasta(self, corte: datetime) -> float | None:
        """La lectura de la prueba original de Z2-08."""
        return await self.conn.fetchval(
            "SELECT bid_notional_l5 FROM orderbook_snapshot WHERE symbol=$1 AND exchange='combined' AND venue_count=2 "
            "AND ts <= $2 ORDER BY ts DESC LIMIT 1", S, corte)

    async def lee(self, corte: datetime) -> tuple:
        ctx = await scalp_context(self.conn, S, corte)
        return ctx["book_status"], ctx["book_lag_seconds"], ctx["imbalance_l5"], ctx["spread_bps"]


@pytest.fixture
async def libro():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute("""
            CREATE SCHEMA l31_reloj;
            CREATE FUNCTION l31_reloj.now() RETURNS timestamptz LANGUAGE sql STABLE
              AS $$SELECT current_setting('l31.reloj')::timestamptz$$;
            CREATE FUNCTION l31_reloj.clock_timestamp() RETURNS timestamptz LANGUAGE sql VOLATILE
              AS $$SELECT current_setting('l31.reloj')::timestamptz$$;
            SET LOCAL search_path = l31_reloj, public, pg_catalog;
            DELETE FROM orderbook_snapshot;
        """)
        b = Libro(conn)
        await b.son(b.t0)
        yield b
    finally:
        await tx.rollback()
        await conn.close()


# ---------------------------------------------------------------------------------------- la prueba de Z2-08, rehecha
async def test_un_libro_posterior_no_cambia_la_consulta_del_pasado(libro: Libro) -> None:
    """La de insumos/limpieza/hallazgos/Z2/pruebas/test_Z2_08.py con otro montaje y su misma asercion.

    Alli las filas tienen ya 6 s y se corta a T+2, antes de que el escritor corra: con su reloj como `ts`, a T+2 no se
    conocia nada. Aqui el escritor corre a T+1,5, como en vivo, y despues llegan los 900 de T+5.
    """
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t + seg(1), 20)
    await libro.vuelca(t + seg(1.5))
    corte = t + seg(2)
    assert await libro.hasta(corte) == 30
    await libro.venue("bybit", t + seg(5), 900)
    await libro.vuelca(t + seg(6))
    assert await libro.hasta(corte) == 30
    assert await libro.hasta(t + seg(6)) == 910
    assert await libro.combinadas() == [(t + seg(1.5), t, 30.0), (t + seg(6), t, 910.0)]


# -------------------------------------------------------------------------------------------- el caso del prototipo
def _cinta(s: float, calla_bybit: float, calla_binance: float) -> dict[str, float]:
    """El segundo del ultimo cambio de cada venue visto a los `s` segundos. Bybit calla ademas de 10 a 17."""
    return {"binance": min(s - 0.9, calla_binance), "bybit": 10.0 if 10 < s < 17 else min(s - 0.95, calla_bybit)}


@pytest.mark.parametrize(("calla_bybit", "calla_binance"), [(30.0, 50.0), (30.0, 30.0)], ids=["calla_uno", "callan_los_dos"])
async def test_72_segundos_288_cortes_ninguno_cambia_y_ninguno_dice_ok_con_una_fuente_vieja(
    libro: Libro, calla_bybit: float, calla_binance: float
) -> None:
    """La rejilla de L30 (scripts-l30/proto.py): volcado cada 2 s y un corte cada 0,25 s, leido en vivo y al final."""
    vivos, conocida = [], {}
    for paso in range(4 * 72):
        s = paso / 4
        t = libro.t0 + seg(s)
        if paso and paso % 8 == 0:
            ultimos = _cinta(s, calla_bybit, calla_binance)
            for v, e in ultimos.items():
                await libro.venue(v, libro.t0 + seg(e), 1000 * e)
            antes = len(await libro.combinadas())
            await libro.vuelca(t)
            if len(await libro.combinadas()) > antes:
                conocida[t] = libro.t0 + seg(min(ultimos.values()))
        vivos.append((t, await libro.hasta(t), await libro.lee(t)))
    cambian = falsos = oks = 0
    for t, hondo, leido in vivos:
        cambian += (await libro.hasta(t), await libro.lee(t)) != (hondo, leido)
        fila = max((k for k in conocida if k <= t), default=None)
        if fila is None:
            assert leido[:2] == ("missing", None)  # aun no hay nada: no es edad 0
            continue
        edad = (t - conocida[fila]).total_seconds()  # la verdad, contada aparte
        assert leido[1] == pytest.approx(edad)
        falsos += leido[0] == "ok" and edad > 10
        assert (leido[0] == "ok") == (edad <= 10)
        oks += leido[0] == "ok"
    assert (cambian, falsos) == (0, 0) and len(vivos) == 288
    assert 130 < oks < 200  # y no a base de no decir nunca ok: hay libro vivo hasta 30-40 s
    filas = await libro.combinadas()
    assert [f[0] for f in filas] == list(conocida) and all(o <= ts for ts, o, _ in filas)


async def test_con_los_dos_callados_no_nacen_filas_y_la_edad_corre(libro: Libro) -> None:
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t, 20)
    for s in range(2, 13, 2):
        await libro.vuelca(t + seg(s))
    assert await libro.combinadas() == [(t + seg(2), t, 30.0)]  # una, la primera; ni a los 10 s justos otra
    # el borde del umbral de siempre, sobre la fuente mas lenta y no sobre los 8 s que hace de la fila
    assert (await libro.lee(t + seg(10)))[:2] == ("ok", 10.0)
    assert (await libro.lee(t + seg(10) + US))[0] == "stale"


async def test_un_venue_ausente_o_a_mas_de_diez_segundos_no_da_combinada(libro: Libro) -> None:
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.vuelca(t + seg(1))
    assert await libro.combinadas() == []
    assert await libro.lee(t + seg(1)) == ("missing", None, None, None)
    await libro.venue("bybit", t + seg(9), 20)
    await libro.vuelca(t + seg(10) + US)
    assert await libro.combinadas() == []
    await libro.vuelca(t + seg(10))  # el borde: a los 10 s justos aun entra, y dice cuanto tiene
    assert await libro.combinadas() == [(t + seg(10), t, 30.0)]


async def test_una_fuente_que_vuelve_atras_no_mueve_ninguna_de_las_dos_horas(libro: Libro) -> None:
    t = libro.t0
    await libro.venue("binance", t + seg(3), 10)
    await libro.venue("bybit", t + seg(3.5), 20)
    await libro.vuelca(t + seg(4))
    # tras reconectar, Bybit fecha su libro 2 s antes: la fila entra como fila suya, pero no es lo ultimo que se sabe
    await libro.venue("bybit", t + seg(1.5), 999)
    await libro.vuelca(t + seg(6))
    assert await libro.combinadas() == [(t + seg(4), t + seg(3), 30.0)]
    await libro.venue("bybit", t + seg(7), 40)
    await libro.vuelca(t + seg(8))
    assert await libro.combinadas() == [(t + seg(4), t + seg(3), 30.0), (t + seg(8), t + seg(3), 50.0)]


async def test_dos_volcados_en_el_mismo_milisegundo(libro: Libro) -> None:
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t, 20)
    uno, otro = t + seg(1) + 100 * US, t + seg(1) + 900 * US
    await libro.vuelca(uno)
    await libro.venue("bybit", t + seg(0.5), 70)
    await libro.vuelca(otro)
    assert await libro.combinadas() == [(uno, t, 30.0), (otro, t, 80.0)]
    assert [await libro.hasta(c) for c in (uno - US, uno, otro - US, otro)] == [None, 30, 30, 80]
    # y en el mismo MICROSEGUNDO: la fila publicada no se toca y lo nuevo sale en el volcado siguiente
    await libro.venue("bybit", t + seg(0.75), 90)
    await libro.vuelca(otro)
    assert await libro.hasta(otro) == 80
    await libro.vuelca(otro + US)
    assert [await libro.hasta(c) for c in (otro, otro + US)] == [80, 100]


async def test_si_el_reloj_del_escritor_retrocede_el_pasado_no_cambia(libro: Libro) -> None:
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t, 20)
    await libro.vuelca(t + seg(2))
    await libro.venue("bybit", t + seg(0.5), 70)
    await libro.vuelca(t + seg(1))  # un segundo atras: publicar aqui cambiaria el corte T+1,5
    assert await libro.combinadas() == [(t + seg(2), t, 30.0)]
    await libro.vuelca(t + seg(2) + US)  # alcanzado: sale lo que faltaba
    assert (await libro.combinadas())[1:] == [(t + seg(2) + US, t, 80.0)]


async def test_un_volcado_deshecho_o_un_proceso_nuevo_no_pierden_el_cambio(libro: Libro) -> None:
    """La memoria de «lo ultimo publicado» es la propia tabla: si la transaccion cae, el siguiente lo publica."""
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t, 20)
    with pytest.raises(OSError):
        async with libro.conn.transaction():
            await libro.vuelca(t + seg(1))
            raise OSError("plantado")
    assert await libro.combinadas() == []
    await libro.vuelca(t + seg(3))
    assert await libro.combinadas() == [(t + seg(3), t, 30.0)]


async def test_cambia_algo_que_no_es_la_hora_mas_vieja_y_se_publica(libro: Libro) -> None:
    """Solo se calla la repeticion exacta: un spread distinto con la misma profundidad es una fila nueva."""
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t, 20)
    await libro.vuelca(t + seg(1))
    await libro.venue("bybit", t + seg(1.5), 20, spread=1.0)
    await libro.vuelca(t + seg(2))
    assert [f[0] for f in await libro.combinadas()] == [t + seg(1), t + seg(2)]
    assert (await libro.lee(t + seg(1)))[3] == 2.0 and (await libro.lee(t + seg(2)))[3] == 1.0


async def test_azar_ningun_corte_leido_cambia_con_los_volcados_que_vienen(libro: Libro) -> None:
    """60 corrientes: venues que callan, retroceden y repiten, y volcados a cualquier ritmo, contra un modelo en memoria."""
    azar = random.Random(20261222)
    publicadas = 0
    for n in range(60):
        await libro.conn.execute("DELETE FROM orderbook_snapshot")
        t, cinta, modelo, leidos = libro.t0, {"binance": {}, "bybit": {}}, [], []
        for _ in range(azar.randint(5, 25)):
            t += azar.choice([US, MS, seg(azar.uniform(0.1, 3)), seg(azar.uniform(3, 14))])
            for v in cinta:
                if azar.random() < 0.6:
                    e = t - seg(azar.choice([0, 0.05, azar.uniform(0, 12)]))
                    cinta[v].setdefault(e, azar.randrange(1, 9) * 10.0)
                    await libro.venue(v, e, cinta[v][e])
            await libro.vuelca(t)
            ultimos = [max((e for e in filas if t - seg(10) <= e <= t), default=None) for filas in cinta.values()]
            if None not in ultimos:
                fila = (min(ultimos), sum(cinta[v][e] for v, e in zip(cinta, ultimos, strict=True)))
                if not modelo or modelo[-1][1:] != fila:
                    modelo.append((t, *fila))
            leidos.append((t, await libro.hasta(t)))
        assert await libro.combinadas() == modelo, n
        for corte, valor in leidos:
            assert await libro.hasta(corte) == valor, (n, corte)
        publicadas += len(modelo)
    assert publicadas > 300, publicadas


# ------------------------------------------------------------------------------------------------ filas de antes de L31
async def test_las_filas_de_antes_conservan_su_edad_y_conviven_con_las_nuevas(libro: Libro) -> None:
    t = libro.t0
    await libro.vieja(t, 5)
    assert (await libro.lee(t + seg(10)))[:2] == ("ok", 10.0)
    assert (await libro.lee(t + seg(10) + US))[0] == "stale"
    await libro.venue("binance", t + seg(4), 10)
    await libro.venue("bybit", t + seg(11), 20)
    await libro.vuelca(t + seg(12))
    assert [await libro.hasta(t + seg(s)) for s in (0, 11.9, 12)] == [5, 5, 30]
    assert [(await libro.lee(t + seg(s)))[1] for s in (1, 11, 12, 14)] == [1.0, 11.0, 8.0, 10.0]


async def test_lo_que_publico_el_colector_anterior_no_se_repite(libro: Libro) -> None:
    """El relevo: la ultima fila vieja ya dice lo mismo. Con un dato nuevo, si nace la fila con sus dos horas."""
    t = libro.t0
    await libro.venue("binance", t, 10)
    await libro.venue("bybit", t + seg(1), 20)
    await libro.vuelca(t + seg(2))
    await libro.conn.execute("UPDATE orderbook_snapshot SET ts=oldest_source_ts, oldest_source_ts=NULL WHERE exchange='combined'")
    await libro.vuelca(t + seg(4))
    assert await libro.combinadas() == [(t, None, 30.0)]
    await libro.venue("bybit", t + seg(5), 40)
    await libro.vuelca(t + seg(6))
    assert await libro.combinadas() == [(t, None, 30.0), (t + seg(6), t, 50.0)]


# ------------------------------------------------------------------------------------------------------------ lectores
async def _un_lento(libro: Libro, lenta: float) -> datetime:
    """Bybit hace `lenta` s que no se mueve, Binance acaba de hacerlo y la fila se conocio hace 0,1 s."""
    ahora = libro.t0 + seg(60)
    await libro.venue("bybit", ahora - seg(lenta), 20)
    await libro.venue("binance", ahora - seg(0.2), 10)
    await libro.conn.execute(
        "INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,imbalance_l5,spread_bps,bid_notional_l5,oldest_source_ts) "
        "VALUES($1,$2,'combined',2,0.25,2,30,$3)", ahora - seg(0.1), S, ahora - seg(lenta))
    await libro.son(ahora)
    return ahora


@pytest.mark.parametrize(("lenta", "estado"), [(9.999999, "ok"), (10, "ok"), (10.000001, "stale"), (15, "stale")])
async def test_los_dos_estados_del_libro_miran_la_fuente_mas_lenta(libro: Libro, lenta: float, estado: str) -> None:
    ahora = await _un_lento(libro, lenta)
    leido = await libro.lee(ahora)
    assert leido[0] == estado and leido[1] == pytest.approx(lenta, abs=1e-6)
    assert await _estado_barreras(libro, S) == estado
    # y decide si una senal es evaluable
    resumen = {"state": "Long Momentum", "book_status": leido[0], "evidence_coverage_pct": 80.0}
    assert (classify_signal_observation(resumen)[0] == "not_evaluable") == (estado != "ok")


async def _estado_barreras(libro: Libro, simbolo: str) -> str:
    """El book_status que price_barriers le pasa a su lectura, visto en la frontera de price_barrier_read."""
    from app import scalp_logic

    visto: dict[str, Any] = {}
    original = scalp_logic.price_barrier_read
    try:
        scalp_logic.price_barrier_read = lambda *a: visto.update(a[3]) or original(*a)
        await price_barriers(libro.conn, simbolo)
    finally:
        scalp_logic.price_barrier_read = original
    return visto["book_status"]


@pytest.mark.parametrize(("lenta", "sale"), [(29.9, True), (30, True), (30.000001, False), (35, False)])
async def test_lo_que_se_sirve_mide_treinta_segundos_sobre_la_fuente_mas_lenta(libro: Libro, lenta: float, sale: bool) -> None:
    ahora = await _un_lento(libro, lenta)
    filas = {r["exchange"]: r for r in await libro.conn.fetch(ai_context.ORDERBOOK_FRESCAS_SQL, S, 30)}
    assert "binance" in filas and ("combined" in filas) == sale
    assert (await ai_context.data_confidence_row(libro.conn, S))["combined_book_lag_seconds"] == pytest.approx(lenta, abs=1e-6)
    tick = await _tick(libro)
    assert len(tick["books"]) == sale
    if sale:
        assert filas["combined"]["ts"] == ahora - seg(lenta)
        assert list(tick["books"][0]) == ["symbol", "ts", "spread_bps", "imbalance_l5"]
        assert datetime.fromisoformat(tick["books"][0]["ts"]) == ahora - seg(lenta)


async def _tick(libro: Libro) -> dict:
    class Pool:
        def acquire(self):
            return self

        async def __aenter__(self):
            return libro.conn

        async def __aexit__(self, *_e: object) -> None:
            return None

    async def sigue() -> bool:
        return False

    pet = SimpleNamespace(is_disconnected=sigue, app=SimpleNamespace(state=SimpleNamespace(pool=Pool())))
    trozo = await anext(operacion.stream_generator(pet))
    assert trozo.startswith(b"data: "), trozo
    return json.loads(trozo.removeprefix(b"data: "))


async def test_la_respuesta_tiene_las_claves_de_siempre_y_su_ts_es_la_hora_del_dato(libro: Libro) -> None:
    ahora = await _un_lento(libro, 8)
    filas = await libro.conn.fetch(ai_context.ORDERBOOK_FRESCAS_SQL, S, 30)
    assert [list(r.keys()) for r in filas] == [CLAVES] * 3
    assert {r["exchange"]: ahora - r["ts"] for r in filas} == {
        "binance": seg(0.2), "bybit": seg(8), "combined": seg(8)}
    foto = await ai_context.latest_orderbook(libro.conn, S)
    assert "oldest_source_ts" not in json.dumps(foto, default=str)
    # freshness.as_of: el dato mas nuevo que hay, el de Binance; ni la hora de la fila (0,1 s) ni la del lento (8 s)
    assert datetime.fromisoformat(foto["freshness"]["as_of"]) == ahora - seg(0.2)


@pytest.mark.parametrize("al_reves", [False, True])
@pytest.mark.parametrize(("antes", "despues"), [(8, 8), (3, 8), (8, 3)], ids=["misma_fuente", "la_nueva_mas_lenta", "la_nueva_mas_rapida"])
async def test_se_sirve_la_ultima_combinada_que_se_conocio(libro: Libro, antes: float, despues: float, al_reves: bool) -> None:
    """L31-T: de dos combinadas frescas sale la de `ts` mayor (o.ts), aunque su dato sea igual de viejo o mas. Ordenar por
    el alias `ts` -la hora del dato- o no ordenar daba la otra. Con Bybit callado las dos tienen la misma fuente mas lenta."""
    ahora = libro.t0 + seg(60)
    filas = [(ahora - seg(2), ahora - seg(antes), 100.0), (ahora - seg(0.1), ahora - seg(despues), 200.0)]
    for ts, fuente, hondo in reversed(filas) if al_reves else filas:
        await libro.conn.execute(
            "INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,bid_notional_l5,oldest_source_ts) "
            "VALUES($1,$2,'combined',2,$3,$4)", ts, S, hondo, fuente)
        await libro.venue("binance", ts, hondo)
    await libro.son(ahora)
    for _ in range(2):
        servidas = {r["exchange"]: r for r in await libro.conn.fetch(ai_context.ORDERBOOK_FRESCAS_SQL, S, 30)}
        assert (servidas["combined"]["bid_notional_l5"], servidas["combined"]["ts"]) == (200.0, ahora - seg(despues))
        assert (servidas["binance"]["bid_notional_l5"], servidas["binance"]["ts"]) == (200.0, ahora - seg(0.1))
        # y no depende de por donde lea la tabla: sin indices, el orden es el de llegada
        await libro.conn.execute("SET LOCAL enable_indexscan=off; SET LOCAL enable_bitmapscan=off; SET LOCAL enable_indexonlyscan=off")


async def test_la_combinada_lleva_la_hora_en_que_se_escribe_y_no_la_del_begin(libro: Libro) -> None:
    """L31-T: now() es la hora del BEGIN, y la transaccion del volcado escribe antes los libros de cada venue. Con ella, la
    combinada naceria con una hora en la que aun no se conocia, y no veria un libro llegado despues del BEGIN."""
    t = libro.t0
    await libro.conn.execute(  # el BEGIN se queda en t0; el reloj del banco sigue siendo clock_timestamp()
        "CREATE OR REPLACE FUNCTION l31_reloj.now() RETURNS timestamptz LANGUAGE sql STABLE "
        f"AS $$SELECT '{t.isoformat()}'::timestamptz$$")
    await libro.venue("binance", t - seg(1), 10)
    await libro.venue("bybit", t + seg(0.5), 20)
    await libro.vuelca(t + seg(1.5))
    assert await libro.conn.fetchval("SELECT now()") == t
    assert await libro.combinadas() == [(t + seg(1.5), t - seg(1), 30.0)]
    # otro volcado en la misma transaccion: el reloj ha pasado y la fila nueva va detras; con now() seria la misma clave
    await libro.venue("bybit", t + seg(2), 50)
    await libro.vuelca(t + seg(2.5))
    assert [f[0] for f in await libro.combinadas()] == [t + seg(1.5), t + seg(2.5)]


async def test_la_edad_de_un_libro_que_no_esta_es_nula_y_no_cero(libro: Libro) -> None:
    assert await libro.conn.fetchval(ai_context.ORDERBOOK_EDAD_SQL, S) is None
    assert (await ai_context.data_confidence_row(libro.conn, S))["combined_book_lag_seconds"] is None
    await libro.vieja(libro.t0 - seg(5), 1)  # solo una combinada de antes: vale su ts
    assert await libro.conn.fetchval(ai_context.ORDERBOOK_EDAD_SQL, S) == libro.t0 - seg(5)


# --------------------------------------------------------------------------------------- esquema, retencion y archivo
async def test_la_columna_entra_sin_tocar_las_filas_y_no_la_pide_nadie(base) -> None:  # noqa: F811
    """Una base con el esquema de antes y sus filas: la columna llega a todas las particiones, NULL y sin DEFAULT."""
    conn, schema = base
    await conn.execute("ALTER TABLE orderbook_snapshot DROP COLUMN oldest_source_ts")
    await _planta_hora(conn, datetime.now(UTC) - timedelta(hours=2), con_columna=False)
    huella = "SELECT md5(string_agg(ctid::text||xmin::text||x.ts::text||x.exchange, ',' ORDER BY symbol,exchange,ts)) FROM orderbook_snapshot x"
    antes = await conn.fetchval(huella)
    esquema = (ROOT / "sql/schema.sql").read_text()
    for _ in range(2):
        await conn.execute(esquema)
    assert await conn.fetchval(huella) == antes  # ni una fila reescrita
    assert await conn.fetchval("SELECT count(*) FROM orderbook_snapshot WHERE oldest_source_ts IS NOT NULL") == 0
    columnas = await conn.fetch(
        "SELECT c.relkind, a.attnotnull, a.atthasdef, format_type(a.atttypid, NULL) AS tipo FROM pg_attribute a "
        "JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname=$1 AND c.relname LIKE 'orderbook\\_snapshot%' AND c.relkind IN ('r','p') "
        "AND a.attname='oldest_source_ts'", schema)
    assert len(columnas) >= 3 and {tuple(r)[1:] for r in columnas} == {(False, False, "timestamp with time zone")}


async def _planta_hora(conn: asyncpg.Connection, desde: datetime, *, con_columna: bool = True) -> None:
    """20 min de libro: las dos filas por venue y la combinada, 30 ms despues; una de cada 7, de las de antes de L31."""
    extra, valor = (",oldest_source_ts", ",CASE WHEN x='combined' AND g % 7 <> 0 THEN t END") if con_columna else ("", "")
    await conn.execute(f"""
        INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,bid_px,ask_px,bid_notional_l5,imbalance_l5{extra})
        SELECT t + CASE WHEN x='combined' THEN interval '30 milliseconds' ELSE interval '0' END,
               $2,x,CASE WHEN x='combined' THEN 2 ELSE 1 END,99.5+g*0.01,100.5+g*0.01,1000.0/(g+3),0.1*(g % 9){valor}
        FROM generate_series(0,599) g, unnest(ARRAY['binance','bybit','combined']) x,
             LATERAL (SELECT $1::timestamptz + g * interval '2.001 seconds' AS t) y
    """, desde, S)


async def test_la_retencion_corta_por_ts_como_siempre(base) -> None:  # noqa: F811
    """La fila conocida hace 1 min se queda aunque su fuente lenta sea de antes del corte."""
    conn, _ = base
    ahora = await conn.fetchval("SELECT now()")
    corte = ahora - timedelta(hours=6)
    filas = [(corte - seg(60), corte - seg(70)), (corte + seg(60), corte - seg(1)), (ahora, ahora - seg(3))]
    await conn.executemany("INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,oldest_source_ts) "
                           "VALUES($1,$2,'combined',2,$3)", [(a, S, b) for a, b in filas])
    await apply_temporal_retention(conn, "orderbook_snapshot", 6)
    quedan = await conn.fetch("SELECT ts, oldest_source_ts FROM orderbook_snapshot ORDER BY ts")
    assert [tuple(r) for r in quedan] == filas[1:]


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global HORA
    HORA = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)


async def _hora(conn: asyncpg.Connection) -> list[str]:
    return [r[0] for r in await conn.fetch("SELECT x::text FROM orderbook_snapshot x WHERE ts >= $1 "
                                           "AND ts < $1 + interval '1 hour' ORDER BY 1", HORA)]


async def test_el_archivo_va_y_vuelve_con_la_columna_y_un_fichero_de_antes_no_entra_torcido(base, tmp_path) -> None:  # noqa: F811
    conn, schema = base
    await _planta_hora(conn, HORA)
    antes = await _hora(conn)
    corre, r = archivador(tmp_path, schema)
    p = corre("orderbook_snapshot", iso(HORA))
    assert p.returncode == 0, p.stdout + p.stderr
    (linea,) = manifiesto(r)
    assert linea[0] == "orderbook_snapshot" and int(linea[2]) == len(antes) == 1800  # la regla (b) de K115
    f = r / f"libro-l1/{HORA:%Y-%m-%d}/orderbook_snapshot-{HORA:%Y%m%dT%H}Z.tsv.gz"
    with gzip.open(f, "rt") as abierto:
        primera = abierto.readline().rstrip("\n").split("\t")
    assert len(primera) == len(CLAVES) + 1 and primera[1] == S  # la nueva va la ultima: leer por posicion sigue valiendo

    def vuelve(fichero, *man: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(RESTAURA), str(fichero), os.environ["TEST_DATABASE_URL"], *man],
                              env={**os.environ, "PGOPTIONS": f"-c search_path={schema},public"},
                              capture_output=True, text=True, timeout=120)

    await conn.execute("DELETE FROM orderbook_snapshot")
    p = vuelve(f, str(r / "MANIFIESTO.tsv"))
    assert p.returncode == 0, p.stdout + p.stderr
    assert await _hora(conn) == antes
    # un fichero de antes de L31, sin la ultima columna: en la base nueva no entra; en una como la de aquel dia, si
    viejo = tmp_path / f.name
    with gzip.open(f, "rt") as a, gzip.open(viejo, "wt") as b:
        b.writelines(li.rstrip("\n").rsplit("\t", 1)[0] + "\n" for li in a)
    await conn.execute("DELETE FROM orderbook_snapshot")
    p = vuelve(viejo)
    assert p.returncode == 1 and "no trae las 20 columnas de orderbook_snapshot" in p.stderr, p.stdout + p.stderr
    assert await _hora(conn) == []
    await conn.execute("ALTER TABLE orderbook_snapshot DROP COLUMN oldest_source_ts")
    p = vuelve(viejo)
    assert p.returncode == 0 and len(await _hora(conn)) == 1800, p.stdout + p.stderr


async def test_k115_juzga_igual_la_tabla_con_la_columna(base_k115, tmp_path) -> None:  # noqa: F811
    _k, schema, man = base_k115
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    try:
        antes = juzga(tmp_path, schema, man)
        await conn.execute(f'ALTER TABLE "{schema}".orderbook_snapshot ADD COLUMN IF NOT EXISTS oldest_source_ts timestamptz')
        await conn.execute(f'UPDATE "{schema}".orderbook_snapshot SET oldest_source_ts = ts - interval \'3 seconds\'')
    finally:
        await conn.close()
    despues = juzga(tmp_path, schema, man)
    assert antes.returncode == despues.returncode == 0, despues.stdout[:600]
    assert "orderbook_snapshot: " in despues.stdout and despues.stdout == antes.stdout
