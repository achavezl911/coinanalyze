"""Read-after-write checks, local PostgreSQL only."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from slc_base import CIERRE as T
from slc_base import MIN, SEG, S, mercado

from app import derivados as d
from app import derivados_lectura as dl

pytestmark = pytest.mark.asyncio


async def bybit_state(change):
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=1) as pool:
        async with pool.acquire() as c:
            await c.execute("CREATE TEMP TABLE derivados_vivo (LIKE public.derivados_vivo INCLUDING ALL)")
            now = (await c.fetchval("SELECT now()")).timestamp()
            col = d.Colector(None, now - 20)
            key = ("bybit_linear", "BTC")
            for age in (20, 15, 10, 5, 0):
                t = now - age
                ticker = dict(symbol="BTCUSDT", openInterest="101" if change and not age else "100",
                              markPrice="90000", indexPrice="90001", fundingRate="0.0001",
                              nextFundingTime=int(now+900)*1000)
                m = d.bybit(dict(retCode=0, time=int(t*1000), result=dict(list=[ticker])), "BTC", t)
                col._recibe(col.series[key], m)
                col.corte(t)
            assert col.estados(now)[key] == ("ok", 0)
            await c.executemany(d.FILA_SQL, col.filas)
        req = SimpleNamespace(query_params={"symbol":"BTC"}, app=SimpleNamespace(state=SimpleNamespace(pool=pool)))
        out = await dl.derivados_vivo(req, "BTC")
        return next(v["estado"] for v in out["venues"] if v["venue"] == key[0])


async def test_live_unchanged():
    assert await bybit_state(False) == "ok"


async def test_control_live_changed():
    assert await bybit_state(True) == "ok"


async def price_lag(lag):
    from app import metrics
    from app.rutas.comun import latest_snapshot
    async with mercado("ohlcv", "data_gap", "metrics_snapshot") as c:
        # The 5m publisher runs before this minute's price transaction commits.
        await c.execute("""INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
            SELECT $1::timestamptz - i * interval '1 minute',$2,'1min',90000,90001,89999,90000,10,6,10,6
            FROM generate_series($3::int,1441) i""", T,S,lag+1)
        await metrics.compute_and_store_all(c,(S,),now_utc=T+15*SEG,price_cutoff=T,metrics_cutoff=T)
        row = await latest_snapshot(c,S)
        assert row["price_cutoff_at"] == T-(lag+1)*MIN
        return row["delta_3min"]


async def test_snapshot_late_price():
    # Either withhold the sum or compute three minutes ending at the last close.
    assert await price_lag(1) in (None, 540000)


async def test_control_snapshot_current():
    assert await price_lag(0) == 540000


async def deep_book(offset_ms):
    from datetime import UTC, datetime
    from decimal import Decimal as D

    from test_libro_honda import OKX, OKX_BTC

    from app import libro_honda as lh
    from app import libro_lectura as ll
    async with mercado("libro_honda") as c:
        t = datetime(2026,12,25,0,0,tzinfo=UTC)+offset_ms*SEG/1000
        f = lh.parsea(OKX_BTC, OKX)
        f.ts_ms = round(t.timestamp()*1000)+100
        row = lh.fila(OKX_BTC,f,t.timestamp(),(D("77525"),D("77540")),D("77530"),"books-full")
        await c.execute(lh.HONDA_SQL,*row)
        live = (await ll.honda(c,symbol="BTC",venues=None,desde=None,hasta=None,ahora=t))["fotos"][0]
        assert live["rancia"] and live["compras"] is None
        replay = (await ll.honda(c,symbol="BTC",venues=None,desde=t.isoformat(),
                                 hasta=(t+SEG/100).isoformat()))["fotos"][0]
        return replay["rancia"],replay["compras"] is None


async def test_deep_replay_grid():
    assert await deep_book(0) == (True, True)


async def test_control_deep_replay_off_grid():
    assert await deep_book(1) == (True, True)
