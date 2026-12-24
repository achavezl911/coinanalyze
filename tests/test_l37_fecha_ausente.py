"""Z3-20 · En `daily_history`, una fecha SIN FILA vale lo mismo que una fila sin medida.

La consulta es la de la ruta, contra PostgreSQL: el reinicio del acumulado vive en el SQL.
"""

import os
import random
from datetime import date, timedelta

import asyncpg
import pytest

from app.ai_context import daily_history

SIMBOLO = "BTCUSDT_PERP.A"
D1 = date(2026, 10, 29)  # la semana cruza un cambio de mes y el de hora del 2026-11-01
CUM = ("cum_spot", "cum_fut", "cum_diff")
FLUJO = {1: (100.0, 20.0), 2: (7.0, -3.0), 3: (-40.0, 10.0), 4: (5.0, 1.0), 5: (11.0, -2.0), 6: (-3.0, 4.0)}


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    await c.execute("""
        CREATE TEMP TABLE daily_session_agg(symbol text, session_date date, price_open float8,
            price_close float8, price_chg_pct float8, cvd_spot_usd float8, cvd_fut_usd float8,
            cvd_diff_usd float8, cvd_fut_2v_usd float8, cvd_diff_2v_usd float8, oi_close float8,
            oi_chg_usd float8, fr_avg float8, volume_usd float8, long_liq_usd float8,
            short_liq_usd float8, session_coverage_version smallint DEFAULT 1, PRIMARY KEY(symbol, session_date))
    """)
    try:
        yield c
    finally:
        await c.close()


def _fecha(dia: int) -> date:
    return D1 + timedelta(days=dia - 1)


async def _pon(c, dias, nulos=()):
    for dia in dias:
        spot, fut = FLUJO[dia]
        await c.execute(
            "INSERT INTO daily_session_agg(symbol,session_date,cvd_spot_usd,cvd_fut_usd,cvd_diff_usd,"
            "price_close,price_chg_pct) VALUES($1,$2,$3,$4,$5,$6,$7)",
            SIMBOLO, _fecha(dia), spot, fut, spot - fut, 100.0 + dia, 1.0)
    for dia in nulos:
        await c.execute("INSERT INTO daily_session_agg(symbol,session_date) VALUES($1,$2)", SIMBOLO, _fecha(dia))


def _acumulados(r):
    """{fecha: acumulados} de las filas con medida, que son las que tienen los dos casos."""
    return {s["session_date"]: [s[k] for k in CUM] for s in r["series"] if s["cvd_spot_usd"] is not None}


@pytest.mark.parametrize("faltan", [(2,), (2, 3), (2, 4), (3, 4, 5)],
                         ids=["una", "dos-seguidas", "dos-sueltas", "tres"])
async def test_ausente_y_nula_dicen_lo_mismo(conn, faltan):
    await _pon(conn, [d for d in FLUJO if d not in faltan])
    ausente = await daily_history(conn, SIMBOLO, 30)
    await _pon(conn, (), nulos=faltan)
    nula = await daily_history(conn, SIMBOLO, 30)
    assert ausente["totals"] == nula["totals"]
    assert _acumulados(ausente) == _acumulados(nula)
    # y lo que dicen: total sin valor, la falta contada, y el acumulado reiniciado tras el hueco
    t = ausente["totals"]
    assert [t[k] for k in ("cvd_spot_usd", "cvd_fut_usd", "cvd_diff_usd")] == [None] * 3
    # el cambio de precio solo necesita sus dos cierres de los extremos, y aqui estan los dos (LR7-R)
    primero, ultimo = 100.0 + min(FLUJO), 100.0 + max(FLUJO)
    assert t["price_change_pct"] == pytest.approx((ultimo / primero - 1) * 100, abs=0.01)
    for pata in ("price", "spot", "futures"):
        assert t[f"sessions_{pata}_unmeasured"] == len(faltan)
        assert t[f"sessions_{pata}_measured"] == len(FLUJO) - len(faltan) == ausente["sessions"]
    primera = max(faltan) + 1
    spot, fut = FLUJO[primera]
    fila = next(s for s in ausente["series"] if s["session_date"] == nula["series"][primera - 1]["session_date"])
    assert [fila[k] for k in CUM] == [spot, fut, spot - fut]


async def test_sin_fechas_ausentes_el_total_y_el_acumulado_son_la_suma(conn):
    dias = list(FLUJO)
    random.Random(1).shuffle(dias)  # el orden de llegada no cuenta: la consulta ordena por fecha
    await _pon(conn, dias)
    r = await daily_history(conn, SIMBOLO, 30)
    assert r["totals"]["cvd_spot_usd"] == sum(s for s, _ in FLUJO.values()) == 80
    assert r["series"][-1]["cum_spot"] == 80
    assert r["totals"]["sessions_spot_unmeasured"] == 0
    assert r["totals"]["price_change_pct"] == round((106 / 101 - 1) * 100, 3)


async def test_la_fecha_que_llega_tarde_cierra_el_hueco(conn):
    await _pon(conn, (1, 3))
    assert (await daily_history(conn, SIMBOLO, 30))["totals"]["cvd_spot_usd"] is None
    await _pon(conn, (2,))
    r = await daily_history(conn, SIMBOLO, 30)
    assert r["totals"]["cvd_spot_usd"] == 67 and r["series"][-1]["cum_spot"] == 67


async def test_la_primera_fecha_ausente(conn):
    """La ventana son las N ultimas filas, y sus totales van de `from` a `to`."""
    await _pon(conn, (1, 3, 4, 5))
    # con historia detras: la fecha 2 cae DENTRO de las 4 filas pedidas
    dentro = await daily_history(conn, SIMBOLO, 4)
    assert dentro["totals"]["cvd_spot_usd"] is None
    assert [s["cum_spot"] for s in dentro["series"]] == [100, -40, -35, -24]
    # con 3 filas la ventana empieza en la 3: la 2 queda fuera y no resta nada a lo que si se midio
    fuera = await daily_history(conn, SIMBOLO, 3)
    assert fuera["from"] == str(_fecha(3))
    assert fuera["totals"]["cvd_spot_usd"] == -24 and fuera["totals"]["sessions_spot_unmeasured"] == 0
    assert [s["cum_spot"] for s in fuera["series"]] == [-40, -35, -24]


async def test_un_hueco_en_una_sola_pata_no_corta_las_otras(conn):
    await _pon(conn, (1, 2, 3))
    await conn.execute("UPDATE daily_session_agg SET cvd_fut_usd=NULL WHERE session_date=$1", _fecha(2))
    r = await daily_history(conn, SIMBOLO, 30)
    assert r["totals"]["cvd_spot_usd"] == 67 and r["totals"]["cvd_fut_usd"] is None
    assert [s["cum_spot"] for s in r["series"]] == [100, 107, 67]
    assert [s["cum_fut"] for s in r["series"]] == [20, None, 10]


async def test_una_sola_fila_no_tiene_huecos(conn):
    await _pon(conn, (4,))
    r = await daily_history(conn, SIMBOLO, 30)
    assert r["totals"]["cvd_spot_usd"] == 5 and r["totals"]["sessions_spot_unmeasured"] == 0
