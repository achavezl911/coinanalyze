"""REV-3 (N1 y N2) · los percentiles de /api/daily ordenan solo lo que se sirve, y el cuartil se decide sin redondear. Lo vio la revision externa (sus pruebas: test_rev_10.py, test_rev_11.py y test_rev_12.py). Con
PostgreSQL."""

from __future__ import annotations

import os
import random
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import asyncpg
import pytest
from slc_base import MIN, S

from app.interpretation import daily_flow_read
from app.metrics import session_bounds
from app.rutas import estructura

DIA = timedelta(days=1)
D0 = date(2026, 7, 1)




@pytest.fixture
async def pool():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    async with asyncpg.create_pool(dsn, min_size=1, max_size=1) as p:
        async with p.acquire() as c:
            for tabla in ("daily_session_agg", "data_gap", "ohlcv"):
                await c.execute(f"CREATE TEMP TABLE {tabla} (LIKE public.{tabla} INCLUDING ALL)")
        yield p


async def siembra(pool, sesiones: list[tuple[int, float | None, float]]) -> None:
    """(dia desde D0, CVD spot, CVD de futuros), con el precio que sube y su cobertura entera."""
    async with pool.acquire() as c:
        await c.executemany(
            """INSERT INTO daily_session_agg
               (symbol,session_date,price_open,price_close,price_low,price_high,cvd_fut_usd,cvd_spot_usd,inst_delta_usd,fr_avg,
                session_coverage_version,session_expected_minutes,futures_ohlcv_minutes,spot_2v_minutes,session_expected_5m_samples,
                funding_5m_samples,cvd_fut_2v_minutes,oi_5m_samples,volume_usd,tx_count)
               VALUES ($1,$2,90000,90100,89000,91000,$4,$3::float8,CASE WHEN $3::float8 IS NULL THEN NULL ELSE 1000 END,0.01,2,1440,1440,
                CASE WHEN $3::float8 IS NULL THEN 0 ELSE 1440 END,288,288,0,0,20000000,40000)""",
            [(S, D0 + n * DIA, spot, fut) for n, spot, fut in sesiones])


async def hueco(pool, dia: int, feed: str) -> None:
    exchange, market, simbolo = {"spot_trades": ("combined", "spot", "BTC"), "ohlcv_1min": ("binance", "perpetual", S)}[feed]
    a = session_bounds(D0 + dia * DIA)[0]
    async with pool.acquire() as c:
        await c.execute(
            "INSERT INTO data_gap(feed,feed_class,granularity,exchange,market,symbol,start_ts,end_ts,status,evidence_type,detection_source,detection_reason)"
            " VALUES ($1,'event_stream','1min',$2,$3,$4,$5,$6,'unresolved','collector_outage','prueba','prueba')",
            feed, exchange, market, simbolo, a, a + MIN)


async def diario(pool, dias: int = 60, hasta: date | None = None) -> dict:
    return await estructura.daily(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=pool))), S, dias, hasta)


async def rangos(pool, **k) -> list[tuple[float | None, float | None]]:
    return [(r["cvd_spot_percentile"], r["cvd_diff_percentile"]) for r in (await diario(pool, **k))["rows"]]


async def test_la_sesion_callada_no_ordena_aunque_quede_fuera_de_los_dias_pedidos(pool) -> None:
    """La del hueco es la mas alta de las cinco y no esta entre las dos servidas."""
    await siembra(pool, [(0, 90000, 10000), (1, 1000, 10000), (2, 2000, 10000), (3, 3000, 10000), (4, 4000, 10000)])
    assert await rangos(pool, dias=2) == [(50, 50), (75, 75)]
    await hueco(pool, 0, "spot_trades")
    assert await rangos(pool, dias=2) == [(67, 67), (100, 100)]


async def test_un_hueco_de_velas_no_saca_a_la_sesion_del_orden_del_contado(pool) -> None:
    """Cada percentil va con sus fuentes: el del contado sigue con las tres, el del diferencial con dos."""
    await siembra(pool, [(0, 13000, 10000), (1, 11000, 10000), (2, 12000, 10000)])
    await hueco(pool, 0, "ohlcv_1min")
    assert await rangos(pool) == [(100, None), (0, 0), (50, 100)]


async def test_un_hueco_posterior_al_corte_no_mueve_nada_y_el_de_dentro_si(pool) -> None:
    await siembra(pool, [(n, 1000 * (n + 1), 10000) for n in range(5)])
    antes = await rangos(pool, hasta=D0 + 3 * DIA)
    await hueco(pool, 4, "spot_trades")
    assert await rangos(pool, hasta=D0 + 3 * DIA) == antes == [(0, 0), (33, 33), (67, 67), (100, 100)]
    await hueco(pool, 3, "spot_trades")
    assert await rangos(pool, hasta=D0 + 3 * DIA) == [(0, 0), (50, 50), (100, 100), (None, None)]


@pytest.mark.parametrize(("puesto", "alta"), [(39, False), (40, True)])
async def test_el_cuartil_de_arriba_lo_decide_el_rango_y_no_su_redondeo(pool, puesto, alta) -> None:
    """De 52: 38/51 = 74,51 se sirve como 75 y no esta; 39/51 = 76,47 si. La clave de dentro no sale en la respuesta."""
    otros = [n for n in range(1, 53) if n != puesto]
    await siembra(pool, [(k, 1000 * n, 10000) for k, n in enumerate([*otros, puesto])])
    r = await diario(pool)
    assert r["quick_read"]["confluence"] == ("alta" if alta else "media")
    assert r["quick_read"]["metrics"]["cvd_spot_percentile"] == r["rows"][-1]["cvd_spot_percentile"] == (76 if alta else 75)
    assert all("cvd_spot_rank" not in f for f in r["rows"])


@pytest.mark.parametrize(("puesto", "defensa"), [(13, True), (14, False)])
async def test_el_cuartil_de_abajo_tambien(pool, puesto, defensa) -> None:
    """13/52 = 25 justo es del cuartil; 14/55 = 25,45 se sirve como 25 y no lo es. Vende el contado y el precio no cae."""
    n = 53 if defensa else 56
    otros = [k for k in range(n) if k != puesto]
    await siembra(pool, [(i, 1000.0 * (k - n), -10000) for i, k in enumerate([*otros, puesto])])
    r = await diario(pool)
    assert r["rows"][-1]["cvd_spot_percentile"] == 25 and r["quick_read"]["state"] == "defensa"
    assert (r["quick_read"]["headline"] == "Por más que venden, el precio no cae") is defensa


async def test_con_todo_entero_y_seguido_el_diario_es_el_de_siempre(pool) -> None:
    """La cuenta de antes, escrita aqui: el orden de todas, redondeado, y las tres filas de antes de la ultima."""
    azar = random.Random(3)
    sesiones = [(n, azar.choice([-1, 1]) * azar.randrange(1, 9000), azar.choice([-1, 1]) * 9500.0) for n in range(40)]
    await siembra(pool, sesiones)
    r = await diario(pool, dias=12)

    def rango(xs: list[float], x: float) -> float:
        return float(Decimal(sum(y < x for y in xs) / (len(xs) - 1) * 100).quantize(Decimal(1), rounding="ROUND_HALF_UP"))

    spot, dif = [s for _, s, _ in sesiones], [s - f for _, s, f in sesiones]
    assert [(f["cvd_spot_percentile"], f["cvd_diff_percentile"]) for f in r["rows"]] == [
        (rango(spot, s), rango(dif, s - f)) for _, s, f in sesiones[-12:]]
    assert r["quick_read"] == daily_flow_read(r["rows"])
