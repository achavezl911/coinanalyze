import asyncio
from datetime import date, timedelta

from ses1_mercado import BTC, FUENTES
from slc_base import mercado

from app import daily_agg as d
from app.datos import spot_trades_agg as spot

DAY = date(2026, 12, 13)
START, END = d.session_bounds(DAY)
MIN = timedelta(minutes=1)
TABLES = (*FUENTES, 'daily_session_agg', 'orderflow_minuto', 'orderflow_minuto_hecha',
          'orderflow_celda', 'orderflow_cobertura', 'orderflow_cinta', 'futures_trades_realtime')


async def repair(extra_gap):
    async with mercado(*TABLES) as c:
        gaps = [10, 1000] if extra_gap else [10]
        times = [START + i*MIN for i in range(1440) if i not in gaps]
        def trades(t):
            sell = 6000000 if t == START else 0
            buy = 7000000 if t == START + 10*MIN else 0
            return [(t, 'BTC', 'binance', buy+800, sell, buy, sell, 0, 0, 800, 0, 1+int(bool(sell or buy))),
                    (t, 'BTC', 'bybit', 800, 0, 0, 0, 0, 0, 800, 0, 1)]
        await spot.repone(c, [r for t in times for r in trades(t)], [('BTC', t) for t in times])
        for i in gaps:
            t = START + i*MIN
            for venue, big in [('binance_spot', 7000000 if i == 10 else 0), ('bybit_spot', 0)]:
                n = 1 + int(bool(big))
                await c.execute("""INSERT INTO orderflow_minuto VALUES
                    ($1,$2,'BTC',$3,0,$4,0,$5,0,$6,0,$7,0,$8)""",
                    t, venue, big+800, (big+800)/80000, n, big, n-1, 131072 if big else None)
                await c.execute("""INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)
                    VALUES ($1,$2,'BTC',60,$3,true)""", t, venue, n)
            await c.execute("INSERT INTO orderflow_minuto_hecha(ts,symbol,filas) VALUES ($1,'BTC',2)",
                            t.replace(minute=0))
        async def read():
            return tuple(await c.fetchrow("SELECT spot_2v_minutes,inst_delta_usd FROM daily_session_agg"))
        await d.compute_session(c, BTC, 'BTC', DAY)
        assert await read() == (1440, -6000000)
        t = START + 10*MIN
        await spot.repone(c, trades(t), [('BTC', t)])
        await d.rehace_spot_de_sesion(c, BTC, DAY)
        repaired = await read()
        await d.compute_session(c, BTC, 'BTC', DAY)
        assert await read() == repaired
        await c.execute('DELETE FROM daily_session_agg')
        await d.compute_session(c, BTC, 'BTC', DAY)
        fresh = await read()
        assert fresh == (1440, 1000000)
        assert repaired == fresh


def test_last_gap_control():
    asyncio.run(repair(False))


def test_repair_with_another_orderflow_minute():
    asyncio.run(repair(True))
