"""Daily API, backed by a single real PostgreSQL pool connection."""
import os
from datetime import date, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app.rutas.estructura import daily

pytestmark = pytest.mark.asyncio
S = "BTCUSDT_PERP.A"


async def read_daily(points, *, gap=False, defense=False):
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"],min_size=1,max_size=1) as pool:
        async with pool.acquire() as c:
            for table in ("daily_session_agg","data_gap","ohlcv"):
                await c.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
            await c.executemany(
                """INSERT INTO daily_session_agg
                (symbol,session_date,price_open,price_close,price_low,price_high,
                 cvd_fut_usd,cvd_spot_usd,inst_delta_usd,fr_avg,session_coverage_version,
                 session_expected_minutes,futures_ohlcv_minutes,spot_2v_minutes,
                 session_expected_5m_samples,funding_5m_samples,cvd_fut_2v_minutes,oi_5m_samples,volume_usd,tx_count)
                VALUES ($1,$2,90000,90100,89000,91000,10000,$3,CASE WHEN $3::float8 IS NULL THEN NULL ELSE 1000 END,0.01,
                        2,1440,1440,CASE WHEN $3::float8 IS NULL THEN 0 ELSE 1440 END,288,288,0,0,20000000,40000)""",
                [(S,date(2026,7,1)+timedelta(days=day),spot) for day,spot in points])
            if defense:
                await c.execute("UPDATE daily_session_agg SET cvd_fut_usd=-10000 WHERE cvd_spot_usd<0")
            if gap:
                from app.ingest import _reconcile_persisted_cadence
                from app.metrics import session_bounds
                start = session_bounds(date(2026,7,1))[0]
                await c.execute("UPDATE daily_session_agg SET futures_ohlcv_minutes=1439 WHERE session_date='2026-07-01'")
                await _reconcile_persisted_cadence(c,table="ohlcv",feed="ohlcv_1min",exchange="binance",
                    market="perpetual",symbol=S,interval="1min",start=start,end=start+timedelta(minutes=1),
                    cadence=timedelta(minutes=1))
        return await daily(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=pool))),S)


async def test_streak_missing_session():
    assert (await read_daily([(0,5000),(2,6000)]))["streak"] == 1


async def test_control_streak_adjacent():
    assert (await read_daily([(0,5000),(1,6000)]))["streak"] == 2


async def quartile(rank):
    points = list(enumerate([i*1000 for i in range(1,53) if i != rank]+[rank*1000]))
    r = await read_daily(points)
    assert r["rows"][-1]["cvd_spot_percentile"] == 75
    return r["quick_read"]["confluence"]


async def test_rounded_quartile():
    assert await quartile(39) == "media"


async def test_control_quartile():
    points = list(enumerate([i*1000 for i in (1,2,3,5,4)]))
    r = await read_daily(points)
    assert r["rows"][-1]["cvd_spot_percentile"] == 75
    assert r["quick_read"]["confluence"] == "alta"


async def test_rank_with_invalid_history():
    rows = (await read_daily([(0,13000),(1,11000),(2,12000)],gap=True))["rows"]
    assert [r["cvd_diff_usd"] for r in rows] == [None,1000,2000]
    assert rows[-1]["cvd_diff_percentile"] == 100


async def test_control_rank_with_valid_history():
    rows = (await read_daily([(0,13000),(1,11000),(2,12000)]))["rows"]
    assert [r["cvd_diff_usd"] for r in rows] == [3000,1000,2000]
    assert rows[-1]["cvd_diff_percentile"] == 50


async def test_defense_outside_four_sessions():
    r = await read_daily([(0,-5000),(5,6000)],defense=True)
    assert r["quick_read"]["state"] == "demanda"


async def test_control_defense_adjacent():
    r = await read_daily([(0,-5000),(1,6000)],defense=True)
    assert r["quick_read"]["state"] == "confirmando"


async def accumulated(points):
    last = (await read_daily(points))["rows"][-1]
    return last["cumulative_spot"],last["cumulative_diff"]


async def test_cumulative_missing_date():
    assert await accumulated([(0,16000),(2,6000)]) == (6000,-4000)


async def test_control_cumulative_explicit_null():
    assert await accumulated([(0,16000),(1,None),(2,6000)]) == (6000,-4000)
