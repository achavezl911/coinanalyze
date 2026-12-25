from datetime import UTC, datetime, timedelta

import pytest
from slc_base import HORA, MIN, S, mercado

from app.daily_agg import asienta
from app.datos.ohlcv import rehechas, tabla_finales
from app.ingest import upsert_ohlcv

A = datetime(2026, 9, 1, tzinfo=UTC)


def candle(ts, volume, close=60000):
    return dict(t=int(ts.timestamp()), o=60000, h=close, l=60000, c=close,
                v=volume, bv=volume/2, tx=int(volume*100), btx=int(volume*50))


async def scene(interval, excess):
    duration = {"daily": 24*HORA, "4hour": 4*HORA}[interval]
    n = duration // MIN
    partial_volume = n - 60 + excess
    async with mercado("ohlcv", "data_gap") as c:
        async def write(rows, cutoff, iv=interval, observed=None):
            await upsert_ohlcv(c, {S: rows}, {S:S}, int(A.timestamp()), int(cutoff.timestamp()), iv, observed)

        await write([candle(A, partial_volume)], A+duration-HORA+timedelta(seconds=45))
        minutes = [candle(A+i*MIN, 1 if i < n-60 else 0.1, 61000 if i == n-1 else 60000)
                   for i in range(n)]
        await write(minutes, A+duration, "1min")
        for day in (1, 2):
            cutoff = A+day*duration+timedelta(seconds=45)
            async with c.transaction():
                own = {S: await rehechas(c, S, interval, cutoff)}
                if day == 1:
                    assert own[S][1][0][6] == 61000
                received = {}
                await write([candle(A+day*duration, 1)], cutoff, observed=received)
                count = await asienta(c, interval, cutoff, own, received)
                if day == 1:
                    assert count == 1
        stored = await c.fetchval("SELECT close FROM ohlcv WHERE interval=$2 AND ts=$1", A, interval)
        served = await c.fetchval(f"SELECT close FROM {tabla_finales('$1',interval,'$2')} WHERE ts=$3", S, cutoff, A)
        return stored, served


@pytest.mark.asyncio
async def test_control_native_volume_below_complete_minutes():
    assert await scene("daily", 0) == await scene("4hour", 0) == (61000, 61000)


@pytest.mark.asyncio
async def test_larger_partial_daily_survives_reported_rebuild():
    daily = await scene("daily", 7)
    four_hours = await scene("4hour", 7)
    assert daily == four_hours
    assert daily == (61000, 61000)
