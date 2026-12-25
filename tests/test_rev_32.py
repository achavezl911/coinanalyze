from datetime import UTC, date, datetime

import pytest
from ses1_mercado import FUENTES
from slc_base import MIN, S, mercado

from app import daily_agg as d
from app.ingest import upsert_ohlc_metric

TABLES = (*FUENTES, 'daily_session_agg', 'orderflow_minuto', 'orderflow_minuto_hecha',
          'orderflow_celda', 'orderflow_cobertura', 'orderflow_cinta', 'futures_trades_realtime')


async def scene(offset):
    day = date(2026, 3, 8)
    a, b = d.session_bounds(day)
    assert (a, b) == (datetime(2026,3,7,14,30,tzinfo=UTC), datetime(2026,3,8,13,30,tzinfo=UTC))
    def row(t, rate):
        return dict(t=int(t.timestamp()), o=rate, h=rate, l=rate, c=rate)
    rows = [row(a+i*5*MIN, 0.01) for i in range(262)]
    rows += [row(a+offset*MIN, 0.01), row(a-5*MIN, 0.05), row(b, 0.05)]
    async with mercado(*TABLES) as c:
        async with c.transaction():
            await upsert_ohlc_metric(c, "funding_rate", "fr", {S:rows}, {S:S}, int(a.timestamp()), int(b.timestamp()))
            assert await d.compute_session(c, S, 'BTC', day)
        return tuple(await c.fetchrow("SELECT session_coverage_version,session_expected_5m_samples,"
                                      "funding_5m_samples,round(fr_avg::numeric,4)::float8 FROM daily_session_agg"))


@pytest.mark.asyncio
async def test_repeat_and_outside_rows_do_not_certify_funding():
    assert await scene(0) == (2, 276, 262, None)


@pytest.mark.asyncio
async def test_one_minute_shift_does_not_certify_funding():
    assert await scene(1) == (2, 276, 262, None)
