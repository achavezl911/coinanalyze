"""Lo comun de las pruebas test_slc_*: las tablas de verdad, vacias y solo de esta conexion, y los limites de Nueva York."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

S = "BTCUSDT_PERP.A"
SEG, MIN, HORA, DIA = (timedelta(seconds=x) for x in (1, 60, 3600, 86400))
# el limite de sesion (09:30 de Nueva York) en horario de invierno y de verano, y un cierre cualquiera
INVIERNO, VERANO = datetime(2026, 1, 14, 14, 30, tzinfo=UTC), datetime(2026, 7, 15, 13, 30, tzinfo=UTC)
CIERRE = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)
CORTES = [pytest.param(CIERRE, id="cierre"), pytest.param(INVIERNO, id="ny_invierno"), pytest.param(VERANO, id="ny_verano")]


@asynccontextmanager
async def mercado(*tablas: str):
    """Una conexion con esas tablas vacias: cada una tapa a la publica del mismo nombre, con sus mismas columnas, claves
    y CHECK."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        for t in tablas:
            await conn.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        yield conn
    finally:
        await conn.close()


async def vela(c, ts: datetime, precio: float, volumen: float = 10, intervalo: str = "1min", simbolo: str = S,
               compra: float | None = None) -> None:
    await c.execute(
        "INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
        " VALUES ($1,$2,$3,$4::float8,$4::float8+1,$4::float8-1,$4::float8,$5,$6,1,1)"
        " ON CONFLICT (symbol, interval, ts) DO UPDATE SET close = EXCLUDED.close, volume = EXCLUDED.volume",
        ts, simbolo, intervalo, precio, volumen, volumen / 2 if compra is None else compra)


async def de_la_definicion_de_hoy(c) -> None:
    """Hasta el 2026-06-28 una sesion sin version es de la definicion vieja y las lecturas no la cuentan (SES-1). Las que siembra una
    prueba con esas fechas son de la de hoy: se les pone la version 1, como a las que rehace scripts/sesiones_repone.py."""
    await c.execute("""UPDATE daily_session_agg SET session_coverage_version = 1,
        session_expected_minutes = coalesce(session_expected_minutes, 1440), futures_ohlcv_minutes = coalesce(futures_ohlcv_minutes, 1440),
        spot_2v_minutes = coalesce(spot_2v_minutes, 1440), cvd_fut_2v_minutes = coalesce(cvd_fut_2v_minutes, 0),
        session_expected_5m_samples = coalesce(session_expected_minutes, 1440) / 5, oi_5m_samples = coalesce(oi_5m_samples, 0),
        funding_5m_samples = coalesce(funding_5m_samples, 0)
        WHERE session_coverage_version IS NULL AND session_date <= DATE '2026-06-28'""")
