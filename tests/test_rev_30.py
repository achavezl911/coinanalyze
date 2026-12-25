from datetime import UTC, datetime

import pytest
from slc_base import DIA, MIN, S, mercado

from app.daily_agg import rollup_open_interest_daily
from app.ingest import upsert_ohlc_metric

A = datetime(2026, 9, 1, tzinfo=UTC)


async def scene(offset):
    async with mercado("open_interest", "oi_bybit", "open_interest_daily", "data_gap") as c:
        def sample(i, value):
            return dict(t=int((A + i * MIN).timestamp()), o=value, h=value, l=value, c=value)
        rows = [sample(i, 100000) for i in range(0, 1440, 5) if i != 720]
        rows += [sample(1435 + offset, 120000), sample(1440, 130000)]
        async with c.transaction():
            await upsert_ohlc_metric(c, "open_interest", "oi", {S: rows}, {S:S},
                                     int(A.timestamp()), int((A+DIA).timestamp()))
            await rollup_open_interest_daily(c)
        return tuple(await c.fetchrow("SELECT samples,expected_samples,oi_close FROM open_interest_daily WHERE day=$1", A.date()))


@pytest.mark.asyncio
async def test_exact_repeat_and_next_day():
    assert await scene(0) == (287, 288, 120000)


@pytest.mark.asyncio
async def test_second_stamp_in_last_bucket_does_not_fill_noon():
    assert await scene(1) == (287, 288, 100000)
