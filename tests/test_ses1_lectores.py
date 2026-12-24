"""SES-1 · quien lee daily_session_agg como una serie no junta las filas del dia UTC con las de la sesion de Nueva York.

La prueba es la misma para todos: con 60 sesiones viejas delante, y valores que se notarian, la respuesta es la de la tabla sin ellas.
"""
from __future__ import annotations

import asyncio
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sla_base import perdida
from slc_base import S, mercado

from app import ai_context, scalp_logic
from app.metrics import SESION_COMPARABLE_SQL, ULTIMA_SESION_DIA_UTC

DIA = timedelta(days=1)
NUEVAS = 25
CORTE = datetime(2026, 7, 23, 16, 0, tzinfo=UTC)                  # la ultima de las nuevas, la del 07-23, ya cerrada
TABLAS = ("daily_session_agg", "ohlcv", "open_interest", "spot_trades_agg", "futures_trades_agg", "metrics_snapshot", "data_gap",
          "oi_bybit", "funding_rate", "liquidations", "pipeline_heartbeat")


async def sesion(c, dia: date, i: int, *, vieja: bool, version: int | None = None) -> None:
    precio = (60_000 if not vieja else 20_000) * (1 + 0.02 * math.sin(i))
    signo = -1 if vieja else 1
    await c.execute(
        "INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close,price_high,"
        "price_low,volume_usd,oi_open,oi_close,fr_avg) VALUES($1,$2,$3,$4,1,$5,$6,$7,$8,1e9,$9,$10,$11)",
        dia, S, signo * (1e7 + 1e6 * math.sin(i)), signo * (5e7 + 1e6 * math.cos(i)), precio, precio * (1 + 0.01 * math.cos(i)),
        precio * 1.02, precio * 0.98, 1e9 + 1e7 * i, (1.01e9 if not vieja else 3e9) + 1e7 * i, signo * (0.01 + i * 1e-4))


async def siembra(c, viejas: int) -> None:
    """Viejas hasta el 06-28 y nuevas desde el 06-29, con velas de 4 h y diarias de todo el tramo."""
    for i in range(viejas):
        await sesion(c, ULTIMA_SESION_DIA_UTC - i * DIA, i, vieja=True)
    for i in range(NUEVAS):
        await sesion(c, ULTIMA_SESION_DIA_UTC + (i + 1) * DIA, i, vieja=False)
    ini = datetime(2026, 4, 1, tzinfo=UTC)
    for intervalo, horas in (("4hour", 4), ("daily", 24)):
        await c.executemany(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,1,1)",
            [(ini + n * timedelta(hours=horas), S, intervalo, p, p * 1.01, p * 0.99, p * (1 + 0.002 * math.sin(n * 2.0)), 1000.0 + n % 7,
              500.0 + n % 11) for n in range(int((CORTE - ini) / timedelta(hours=horas))) for p in [60_000 * (1 + 0.01 * math.sin(n * 0.3))]])


async def de_ahora(c) -> None:
    """Las ultimas 26 horas de velas de 1 min y de interes abierto: price_barriers y oi_context parten de ellas."""
    ahora = datetime.now(UTC).replace(second=0, microsecond=0)
    ini = ahora.replace(minute=ahora.minute // 5 * 5) - timedelta(hours=26)
    await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) SELECT t,$1,'1min',60000,60010,59990,"
                    "60000,10,5,1,1 FROM generate_series($2::timestamptz,$3::timestamptz,interval '1 min') t", S, ini, ahora - timedelta(minutes=1))
    await c.execute("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) SELECT t,$1,'5min',1.1e9,1.1e9,1.1e9,1.1e9 "
                    "FROM generate_series($2::timestamptz,$3::timestamptz,interval '5 min') t", S, ini, ahora - timedelta(minutes=5))


LECTORES = {
    "ai_context.daily_data": lambda c: ai_context.daily_data(c, S, 60),
    "ai_context.daily_history": lambda c: ai_context.daily_history(c, S, 60),
    "macro_context": lambda c: scalp_logic.macro_context(c, S, as_of=CORTE),
    "zone_analysis": lambda c: scalp_logic.zone_analysis(c, S, 59_000, 61_000, desde=datetime(2026, 4, 20, tzinfo=UTC), hasta=CORTE),
    "wyckoff_context": lambda c: scalp_logic.wyckoff_context(c, S),
    "market_structure": lambda c: scalp_logic.market_structure(c, S, as_of=CORTE),
    "price_barriers": lambda c: scalp_logic.price_barriers(c, S),
    "divergence_scan": lambda c: scalp_logic.divergence_scan(c, S, include_intraday=False),
    "structure_detail": lambda c: scalp_logic.structure_detail(c, S, as_of=CORTE),
    "oi_context": lambda c: scalp_logic.oi_context(c, S),
    "volatility_context": lambda c: scalp_logic.volatility_context(c, S),
    "trend_matrix": lambda c: scalp_logic.trend_matrix(c, S, as_of=CORTE),
}
RELOJ = {"as_of", "generated_at", "server_time", "age_seconds", "lag_seconds", "checked_at", "updated_at", "coverage"}


def sin_reloj(x):
    if isinstance(x, dict):
        return {k: sin_reloj(v) for k, v in x.items() if k not in RELOJ}
    return [sin_reloj(v) for v in x] if isinstance(x, list | tuple) else x


@pytest.mark.parametrize("quien", LECTORES)
def test_con_media_serie_vieja_la_lectura_es_la_de_la_nueva(quien):
    async def caso():
        async with mercado(*TABLAS) as c:
            await siembra(c, 60)
            if quien in ("price_barriers", "oi_context"):
                await de_ahora(c)
            if quien == "ai_context.daily_history":                       # con un hueco declarado, su texto dice de cuantas sesiones sale
                await perdida(c, CORTE - 5 * DIA, CORTE - 5 * DIA + DIA / 24, feed="spot_trades", mercado="spot", simbolo="BTC")
            con = sin_reloj(await LECTORES[quien](c))
            await c.execute("DELETE FROM daily_session_agg WHERE session_date <= $1", ULTIMA_SESION_DIA_UTC)
            sin = sin_reloj(await LECTORES[quien](c))
            assert con == sin
            assert sin and str(sin) != str(sin_reloj(await _sin_ninguna(c, quien)))          # y si que lee las nuevas
    asyncio.run(caso())


async def _sin_ninguna(c, quien: str):
    await c.execute("DELETE FROM daily_session_agg")
    return await LECTORES[quien](c)


@pytest.mark.parametrize(("dia", "version", "entra"), [
    (ULTIMA_SESION_DIA_UTC, None, False), (ULTIMA_SESION_DIA_UTC + DIA, None, True), (ULTIMA_SESION_DIA_UTC, 1, True), (ULTIMA_SESION_DIA_UTC, 2, True)])
def test_borde_la_ultima_del_dia_utc_no_entra_hasta_que_se_rehace(dia, version, entra):
    async def caso():
        async with mercado("daily_session_agg") as c:
            await sesion(c, dia, 1, vieja=False)
            if version:
                await c.execute("UPDATE daily_session_agg SET session_coverage_version=$1, session_expected_minutes=1440, "
                                "futures_ohlcv_minutes=1440, spot_2v_minutes=0, cvd_fut_2v_minutes=0, session_expected_5m_samples=288, "
                                "oi_5m_samples=288, funding_5m_samples=0", version)
            assert len(await ai_context.daily_data(c, S, 60)) == int(entra)
            assert (await scalp_logic.macro_context(c, S, as_of=CORTE))["sessions"] == int(entra)
    asyncio.run(caso())


def test_rehechas_las_viejas_vuelven_a_contar_y_lo_que_no_tienen_sigue_sin_dato():
    """La fila rehecha trae precio, futuros e interes abierto; contado y funding, NULL: ni un 0 ni una direccion."""
    async def caso():
        async with mercado(*TABLAS) as c:
            await siembra(c, 60)
            await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=NULL, inst_delta_usd=NULL, fr_avg=NULL, session_coverage_version=1, "
                            "session_expected_minutes=1440, futures_ohlcv_minutes=1440, spot_2v_minutes=0, cvd_fut_2v_minutes=0, "
                            "session_expected_5m_samples=288, oi_5m_samples=288, funding_5m_samples=0 WHERE session_date <= $1",
                            ULTIMA_SESION_DIA_UTC)
            m = await scalp_logic.macro_context(c, S, as_of=CORTE)
            assert m["sessions"] == 60 + NUEVAS
            historia = (await ai_context.daily_history(c, S, 60))["series"]
            vieja = next(x for x in historia if str(x["session_date"]) == str(ULTIMA_SESION_DIA_UTC))
            assert (vieja["cvd_spot_usd"], vieja["cum_spot"], vieja["pct_spot"], vieja["fr_avg"]) == (None,) * 4
            assert vieja["flow_direction"] == "sin_dato" and vieja["cvd_fut_usd"] is not None
            zona = await scalp_logic.zone_analysis(c, S, 59_000, 61_000, desde=datetime(2026, 4, 20, tzinfo=UTC), hasta=CORTE)
            assert zona["visits"]
    asyncio.run(caso())


def test_la_regla_esta_escrita_una_vez():
    """La consulta del historico es una constante (el generador de ARQUITECTURA la lee asi) y copia el texto: si uno cambia, cae."""
    assert SESION_COMPARABLE_SQL in ai_context.DAILY_HISTORY_QUERY
    fuente = Path(scalp_logic.__file__).read_text(encoding="utf-8")
    assert fuente.count("FROM daily_session_agg") == fuente.count("AND {SESION_COMPARABLE_SQL}") == 11
