import asyncio
from datetime import date, timedelta

from ses1_mercado import BTC, FUENTES
from slc_base import mercado

from app import daily_agg as d
from app.datos import ohlcv

TABLES = (*FUENTES, 'daily_session_agg', 'orderflow_minuto', 'orderflow_minuto_hecha',
          'orderflow_celda', 'orderflow_cobertura', 'orderflow_cinta', 'futures_trades_realtime')


async def late_close(monkeypatch, prune):
    day = date(2026, 11, 1)
    start, end = d.session_bounds(day)
    minute = timedelta(minutes=1)
    assert end - start == 1500 * minute
    clock = start + timedelta(days=14, minutes=30, seconds=45)
    latest = d.latest_closed_session_date(clock + timedelta(hours=1))
    assert latest == day + timedelta(days=13)
    monkeypatch.setattr(d, 'latest_closed_session_date', lambda: latest)
    async with mercado(*TABLES) as c:
        await c.executemany(ohlcv.UPSERT_SQL, [
            (start + minute*i, BTC, '1min', 80000, 80010, 79990, 80000, 2, 1, 10, 5)
            for i in range(1499)])
        assert await d.compute_session(c, BTC, 'BTC', day)
        if prune:
            deletion = ohlcv.RETENCION_SQL.replace('now()', '$3::timestamptz')
            assert await c.execute(deletion, 14, 1500, clock) == 'DELETE 31'
        await c.execute(ohlcv.UPSERT_SQL, end-minute, BTC, '1min',
                        80000, 80120, 80000, 80100, 10, 9, 20, 18)
        assert await d._cierre_por_corregir(c, BTC, day)
        assert await d.backfill(c, (BTC,), 14) == 1
        assert not await d._cierre_por_corregir(c, BTC, day)
        row = await c.fetchrow("""SELECT futures_ohlcv_minutes,price_high,price_close
                                  FROM daily_session_agg WHERE session_date=$1""", day)
        assert row[0] == (1499 if prune else 1500)
        assert tuple(row[1:]) == (80120, 80100)


def test_late_close_before_retention_control(monkeypatch):
    asyncio.run(late_close(monkeypatch, False))


def test_late_close_above_stored_high(monkeypatch):
    asyncio.run(late_close(monkeypatch, True))
