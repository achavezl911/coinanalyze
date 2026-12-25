"""Hallazgo 8: el «esfuerzo de 15 min» de las barreras suma 11 o 12 minutos, siempre: el colector escribe cada minuto 185 s despues
de empezar y la ventana acaba en now(). Con el volumen de siempre dice «0,80x normal · bajo»."""

from datetime import UTC, timedelta

import pytest
from base_ojo4 import DIA, HORA, MIN, S, ahora, mercado, minuto, minutos

from app.scalp_collector import LATE_TRADE_GRACE_SECONDS
from app.scalp_logic import price_barriers

TABLAS = ("ohlcv", "daily_session_agg", "spot_trades_agg", "futures_trades_agg", "orderbook_snapshot", "data_gap")


async def _velas(c, intervalo, paso, n):
    fin = ahora().replace(minute=0, second=0, microsecond=0)
    fin = fin.replace(hour=0 if paso == DIA else fin.hour // 4 * 4)
    await c.executemany(
        "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,$3,$4,$5,$6,$4,10,5,1,1)",
        [(fin - (i + 1) * paso, S, intervalo, 100.0 + i % 7, 101.0 + i % 7, 99.0 + i % 7) for i in range(n)])


async def _esfuerzo(hasta) -> dict:
    """36 h de futuros con el mismo volumen en cada minuto, hasta `hasta` (fuera)."""
    async with mercado(*TABLAS) as c:
        await _velas(c, "daily", DIA, 140)
        await _velas(c, "4hour", 4 * HORA, 140)
        await c.executemany(
            "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,'1min',103,103,103,103,1,1,1,1)",
            [(minuto() - (i + 1) * MIN, S) for i in range(20)])
        await minutos(c, minuto() - 36 * HORA, hasta, 60_000.0, 40_000.0)
        return (await price_barriers(c, S))["live_pressure"]


@pytest.mark.asyncio
async def test_con_el_volumen_de_siempre_el_esfuerzo_es_el_normal():
    # lo que TradeStore.minute_snapshot deja escribir a esta hora: los minutos con inicio + 60 s + la gracia ya pasados
    limite = ahora() - timedelta(seconds=60 + LATE_TRADE_GRACE_SECONDS)
    escritos = limite.astimezone(UTC).replace(second=0, microsecond=0) + MIN
    v = await _esfuerzo(escritos)
    assert v["volume_multiple_15m"] == pytest.approx(1.0, abs=0.07), {k: v[k] for k in ("volume_15m_usd", "volume_multiple_15m")}


@pytest.mark.asyncio
async def test_control_si_los_quince_minutos_estuvieran_escritos():
    v = await _esfuerzo(minuto() + MIN)
    assert v["volume_multiple_15m"] == pytest.approx(1.0, abs=0.07) and v["volume_15m_usd"] == pytest.approx(1.5e6, rel=0.07)
