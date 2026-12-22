"""L35-M · /api/daily anula el OI y el funding de una sesion con hueco declarado en SU feed, y lo dice en data_gaps.

L35 lo hacia solo con las velas (y los dos feeds de operaciones): el OI y el funding de una sesion con hueco salian
como si estuvieran enteros. Las liquidaciones de la sesion no: su total sale del historico de 5 min, y los huecos
«liquidations» de data_gap son del canal en directo.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest
from test_l35_diario_mascara import (
    MINUTO,
    SESIONES,
    ULTIMA,
    VALORES,
    anulados,
    base,
    campos_de,
    dentro,
    fila,
    hueco,
    pide,
    siembra,
)

from app.interpretation import daily_flow_read
from app.metrics import session_bounds

FEEDS = {"open_interest_5min": {"oi_open", "oi_close", "oi_chg_usd"}, "funding_rate": {"fr_avg"}}
SIN_RELOJ = {"created_at", "updated_at"}


def declarado(r: dict) -> list[tuple[str, str, str, str]]:
    return [(d["feed"], d["start"], d["end"], d["status"]) for d in r["data_gaps"]["declared"]]


@pytest.mark.parametrize("feed", FEEDS)
@pytest.mark.parametrize("estado", ["unresolved", "unrecoverable"])
async def test_el_hueco_anula_lo_suyo_en_su_sesion_y_sale_declarado(feed, estado):
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        assert limpia["data_gaps"]["status"] == "clean" and limpia["data_gaps"]["declared"] == []
        ini, fin = dentro(SESIONES[2])
        await hueco(conn, ini, fin, feed=feed, status=estado)
        r = await pide(conn)
        assert anulados(limpia, r, SESIONES[2]) == FEEDS[feed] == campos_de(feed)
        for otra in set(SESIONES) - {SESIONES[2]}:
            assert anulados(limpia, r, otra) == set(), otra
        assert declarado(r) == [(feed, ini.isoformat(), fin.isoformat(), estado)]
        assert r["data_gaps"]["status"] == "declared"
        assert set(r) == set(limpia) and set(r["data_gaps"]) == set(limpia["data_gaps"])  # ninguna clave nueva
        assert r["quick_read"] == limpia["quick_read"]  # la ultima sesion no tiene hueco


async def test_un_hueco_recuperado_ni_anula_ni_sale():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        for feed in FEEDS:
            await hueco(conn, *dentro(ULTIMA), feed=feed, status="recovered")
        assert await pide(conn) == limpia


async def test_el_padre_partido_por_cobertura_no_bloquea_y_su_hijo_si():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        ini, _ = session_bounds(SESIONES[1])
        await hueco(conn, ini, session_bounds(ULTIMA)[1], feed="open_interest_5min", status="unrecoverable")
        await conn.execute("""UPDATE data_gap SET recovery_metadata='{"method":"partitioned_by_source_coverage"}'""")
        assert await pide(conn) == limpia
        await hueco(conn, *dentro(SESIONES[3]), feed="open_interest_5min")
        r = await pide(conn)
        assert [s for s in SESIONES if anulados(limpia, r, s)] == [SESIONES[3]]


async def test_dos_feeds_con_hueco_en_la_misma_sesion_y_tres_con_las_velas():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        oi, fr, velas = (dentro(ULTIMA, m) for m in (30, 60, 90))
        await hueco(conn, *fr, feed="funding_rate", status="unrecoverable")
        await hueco(conn, *oi, feed="open_interest_5min")
        r = await pide(conn)
        assert anulados(limpia, r, ULTIMA) == campos_de(*FEEDS)
        # sin hueco de velas la lectura rapida sigue, y no cita el OI anulado: null, nunca 0
        assert r["quick_read"]["available"] is True
        assert (limpia["quick_read"]["metrics"]["oi_chg_usd"], r["quick_read"]["metrics"]["oi_chg_usd"]) == (10.0, None)
        assert {k: v for k, v in r["quick_read"].items() if k != "metrics"} == {
            k: v for k, v in limpia["quick_read"].items() if k != "metrics"}
        await hueco(conn, *velas)
        r = await pide(conn)
        assert anulados(limpia, r, ULTIMA) == campos_de("ohlcv_1min", *FEEDS)
        assert r["quick_read"]["available"] is False
        assert declarado(r) == [
            ("ohlcv_1min", *(x.isoformat() for x in velas), "unresolved"),
            ("open_interest_5min", *(x.isoformat() for x in oi), "unresolved"),
            ("funding_rate", *(x.isoformat() for x in fr), "unrecoverable")]


@pytest.mark.parametrize("feed", FEEDS)
@pytest.mark.parametrize("sesion", [date(2026, 12, 9), date(2026, 11, 1), date(2026, 3, 8)])  # 24 h, 25 h y 23 h
async def test_borde_exacto_un_microsegundo_a_cada_lado(feed, sesion):
    un = timedelta(microseconds=1)
    inicio, fin = session_bounds(sesion)
    for a, b, toca in ((inicio - MINUTO, inicio, False), (inicio - MINUTO, inicio + un, True),
                       (fin, fin + MINUTO, False), (fin - un, fin + MINUTO, True)):
        async with base() as conn:
            await siembra(conn, [sesion], VALORES[-1:])
            limpia = await pide(conn)
            await hueco(conn, a, b, feed=feed)
            r = await pide(conn)
            assert anulados(limpia, r, sesion) == (FEEDS[feed] if toca else set()), (a, b)
            assert bool(declarado(r)) is toca


async def test_un_hueco_que_cruza_el_borde_anula_las_dos_sesiones():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        borde = session_bounds(SESIONES[2])[1]
        await hueco(conn, borde - MINUTO, borde + MINUTO, feed="funding_rate")
        r = await pide(conn)
        assert [s for s in SESIONES if anulados(limpia, r, s)] == SESIONES[2:4]
        assert len(declarado(r)) == 1


async def test_tarde_repetidos_y_en_desorden_dan_la_misma_respuesta():
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        inicio = session_bounds(ULTIMA)[0]
        await hueco(conn, inicio, inicio + 91 * MINUTO, feed="open_interest_5min")
        una = await pide(conn)
        for k in random.Random(35).sample(range(1, 80), 79):
            await hueco(conn, inicio + k * MINUTO, inicio + 91 * MINUTO, feed="open_interest_5min")
        muchas = await pide(conn)
        assert muchas["rows"] == una["rows"] and muchas["quick_read"] == una["quick_read"]
        assert declarado(muchas) == declarado(una)  # una ventana, no ochenta
        # tarde: al recuperarse, vuelve la respuesta entera
        await conn.execute("UPDATE data_gap SET status='recovered', resolved_at=now(), recovered_at=now()")
        assert await pide(conn) == limpia
    async with base() as conn:  # las sesiones, escritas en otro orden
        pares = random.Random(35).sample(list(zip(SESIONES, VALORES, strict=True)), 6)
        await siembra(conn, *zip(*pares, strict=True))
        await hueco(conn, inicio, inicio + 91 * MINUTO, feed="open_interest_5min")
        otra = await pide(conn)
        limpias = [[{k: v for k, v in f.items() if k not in SIN_RELOJ} for f in x["rows"]] for x in (otra, una)]
        assert limpias[0] == limpias[1]


AJENOS = {
    "oi_de_bybit": {"feed": "open_interest_5min", "exchange": "bybit"},
    "oi_de_eth": {"feed": "open_interest_5min", "symbol": "ETHUSDT_PERP.A"},
    "funding_previsto": {"feed": "predicted_funding_rate"},
    # el canal en directo de liquidaciones, en cada mercado: el total de la sesion es del historico de 5 min
    "liquidaciones_binance": {"feed": "liquidations", "exchange": "binance"},
    "liquidaciones_bybit": {"feed": "liquidations", "exchange": "bybit"},
}


@pytest.mark.parametrize("caso", AJENOS)
async def test_el_hueco_de_otro_no_anula_ni_se_declara(caso):
    async with base() as conn:
        await siembra(conn)
        limpia = await pide(conn)
        await hueco(conn, *dentro(ULTIMA), **AJENOS[caso])
        assert await pide(conn) == limpia


async def test_ausente_un_oi_que_ya_era_null_y_un_cambio_medido_de_cero():
    async with base() as conn:
        await siembra(conn)
        await conn.execute("UPDATE daily_session_agg SET oi_open=NULL, oi_close=NULL WHERE session_date=$1", ULTIMA)
        r = await pide(conn)
        assert fila(r, ULTIMA)["oi_chg_usd"] is None and r["quick_read"]["metrics"]["oi_chg_usd"] is None
        await conn.execute("UPDATE daily_session_agg SET oi_open=500, oi_close=500 WHERE session_date=$1", ULTIMA)
        assert (await pide(conn))["quick_read"]["metrics"]["oi_chg_usd"] == 0.0


@pytest.mark.parametrize("valor,sale", [(None, None), (float("nan"), None), (0.0, 0.0), (-3.5, -3.5)])
def test_la_lectura_rapida_dice_el_cambio_de_oi_medido_o_null(valor, sale):
    r = daily_flow_read([{"session_date": "2026-12-11", "cvd_spot_usd": 1.0, "cvd_fut_usd": 1.0, "price_chg_pct": 1.0,
                          "cvd_spot_percentile": 90, "price_response": "compra_con_subida", "oi_chg_usd": valor}])
    assert r["available"] is True and r["metrics"]["oi_chg_usd"] == sale
