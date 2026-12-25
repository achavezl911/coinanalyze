"""Order-flow thresholds and independent boundary checks."""
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from slc_base import CIERRE as T
from slc_base import HORA, MIN, SEG, S, mercado, vela

from app import orderflow as of
from app import orderflow_lectura as read

pytestmark = pytest.mark.asyncio


async def threshold(lead, monkeypatch):
    monday = datetime(2026,12,21,tzinfo=UTC)
    monkeypatch.setattr(read, "_ahora", lambda: monday + 20*MIN)
    async with mercado("orderflow_cinta","orderflow_umbral","orderflow_orden","orderflow_orden_hecha") as c:
        await c.execute("""INSERT INTO orderflow_umbral SELECT * FROM public.orderflow_umbral
                         WHERE origen='arranque'""")
        await c.execute("""UPDATE orderflow_umbral SET hasta=$1
                         WHERE symbol='BTC' AND tipo='spot' AND nivel='grande'""",monday)
        await c.execute("""INSERT INTO orderflow_umbral
            (symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada,creada)
            VALUES ('BTC','spot','grande',262144,36,$1,'semanal',7,true,$2)""",monday,monday+15*MIN)
        trade = monday+2*MIN
        assert await c.fetchval("SELECT usd FROM umbral_vigente('BTC','spot','grande',$1)",trade)==131072
        await c.execute(of.CINTA_SQL, [f"{int(ts.timestamp()*1000)}\x1fbinance_spot\x1fBTC\x1f90000\x1f2\x1f180000\x1ftrue\x1f{i}"
                                       for i,ts in enumerate((monday-HORA,trade))])
        result = await read.grandes_capa(c,symbol="BTC",desde=(monday-lead*MIN).isoformat(),
                  hasta=(monday+5*MIN).isoformat(),marco="5m",paso="10",venues="binance_spot")
        bar = result["velas"][-1]
        assert bar["estado"] == read.HECHO
        return sum(x["compra"]["n"] for x in bar["niveles"])


async def test_monday_layer(monkeypatch):
    assert await threshold(0, monkeypatch) == 1


async def test_control_layer_includes_sunday(monkeypatch):
    assert await threshold(5, monkeypatch) == 1


async def test_ratio_boundary_symbol_and_zero():
    from app import ratio_posiciones as rp
    async with mercado("ratio_posiciones_grandes") as c:
        x = dict(symbol="BTCUSDT",timestamp=int(T.timestamp()*1000),
                 longAccount="0",shortAccount="1",longShortRatio="0")
        assert rp.filas_de([x],S,T) == ([],1)
        rows,n = rp.filas_de([x,dict(x,symbol="ETHUSDT"),dict(x,longAccount=None)],S,T+SEG)
        assert n == 2
        await c.executemany(rp.INSERT_SQL,rows)
        assert list(await c.fetchrow("SELECT symbol,pct_largo,pct_corto,ratio FROM ratio_posiciones_grandes")) == [S,0,100,0]


async def test_option_units():
    from app import opciones_oi as op
    async with mercado("opciones_oi") as c:
        for group,symbol,px in [("BTC","BTC",0.01),("USDC","BTC_USDC",900)]:
            data = dict(instrument_name=symbol+"-25DEC26-90000-C",mark_price=px,underlying_price=90000,
                        open_interest=2,volume_usd=0)
            rows,n = op.filas_de([data],group,op.hora_de_foto(T))
            assert n == 0
            await c.executemany(op.INSERT_SQL,rows)
        assert await c.fetchval("""SELECT count(*) FROM opciones_oi WHERE marca_usd=900
                                AND oi_usd=180000 AND volumen_usd=0""") == 2


async def test_coin_edges():
    from app import oi_monedas as oi
    from app.datos import open_interest
    async with mercado("ohlcv","open_interest") as c:
        for minutes,price,usd in [(70,89000,890000),(65,90000,900000),(5,99000,990000),(0,99000,1980000)]:
            t = T-minutes*MIN
            await vela(c,t,price,intervalo="5min")
            await open_interest.upsert(c,[(t,S,"5min",usd,usd,usd,usd)])
        async def change(cut):
            return await oi.cambio_de_ventana(c,S,3600,cut,5*MIN,15*MIN)
        assert await change(T-SEG) is None
        assert await change(T) == 0
        assert await change(T+5*MIN) is None
        await c.execute("DELETE FROM open_interest WHERE ts=$1",T-65*MIN)
        assert await change(T) is None


@pytest.mark.parametrize("backfill",[True,False])
async def test_rollup_holes(backfill):
    from app.ingest import rollup_ohlcv_5m
    async with mercado("ohlcv") as c:
        for j in range(20):
            if j not in (0,7,14):
                await vela(c,T+j*MIN,90000+j)
        start = int(T.timestamp())
        await rollup_ohlcv_5m(c,(S,),start,start+1199,only_missing=backfill)
        rows = await c.fetch("SELECT ts,open,close,volume FROM ohlcv WHERE interval='5min'")
        assert [tuple(r) for r in rows] == [(T+15*MIN,90015,90019,50)]


async def test_tape_ties():
    async with mercado("orderflow_cinta") as c:
        ms = int((await c.fetchval("SELECT now()")).timestamp()-30)*1000
        await c.execute(of.CINTA_SQL, [f"{ms}\x1f{venue}\x1fBTC\x1f90000\x1f{q}\x1f{90000*q}\x1ftrue\x1f{i}"
                    for venue,q,i in [("binance_spot",1,0),("binance_spot",2,2),("binance_spot",2,1),("bybit_spot",2,3)]])
        for limit in (2,3):
            r = await read.cinta(c,symbol="BTC",venues="bybit_spot,binance_spot",min_usd="180000",minutos=1,limit=limit)
            assert r["truncada"] == (limit==2)
            assert [x["id"] for x in r["operaciones"]] == ["1","2","3"][:limit]


async def test_tpo_periods():
    async with mercado("orderflow_celda","orderflow_cobertura") as c:
        start = T.replace(hour=0)
        for i,px in [(29,90000),(60,90020),(61,90030)]:
            await c.execute("""INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,
                            venta_usd,compras,ventas) VALUES ($1,'binance_spot','BTC',$2,1,0,$2,0,1,0)""",start+i*MIN,px)
            await c.execute("""INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)
                            VALUES ($1,'binance_spot','BTC',60,1,true)""",start+i*MIN)
        r = await read.tpo(c,symbol="BTC",desde=start.isoformat(),hasta=(start+61*MIN).isoformat(),
                           sesion="dia",paso="10",venues="binance_spot")
        s = r["sesiones"][0]
        assert [x["letras"] for x in s["niveles"]] == ["A","C"]
        assert s["periodos"][1]["lo"] is None and not s["cobertura"]["completa"]


async def test_burst_closed_only():
    from app import rafagas
    from app.datos import liquidations
    async with mercado("liquidations") as c:
        await liquidations.upsert(c,[(T+i*5*MIN,S,"5min",1000,usd) for i,usd in enumerate([100,200,50])])
        rows = await c.fetch("SELECT * FROM liquidations")
        series = {int(r["ts"].timestamp()):(r["long_liq"],r["short_liq"]) for r in rows}
        cut = int((T+10*MIN).timestamp())
        assert not rafagas.bloques_crecen(series,cut-1,1)
        assert rafagas.bloques_crecen(series,cut,1)
        assert not rafagas.bloques_crecen(series,cut,-1)
        assert not rafagas.bloques_crecen(series,cut+300,1)


async def test_oi_utc_rollup():
    from app.daily_agg import rollup_open_interest_daily
    from app.datos import open_interest
    async with mercado("open_interest","oi_bybit","open_interest_daily") as c:
        t = await c.fetchval("SELECT date_trunc('day',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'")
        await open_interest.upsert(c,[(t+i*MIN,S,"5min",v,v,v,v) for i,v in [(-10,100),(-5,110),(0,130)]])
        await rollup_open_interest_daily(c)
        await c.execute("DELETE FROM open_interest WHERE ts=$1",t-10*MIN)
        await rollup_open_interest_daily(c)
        rows = await c.fetch("SELECT day,oi_open,oi_close,samples FROM open_interest_daily")
        assert [tuple(r) for r in rows] == [((t-MIN).date(),100,110,2)]


async def test_macro_daily_hole():
    from app.external_macro import _btc_return_5d
    async with mercado("daily_session_agg") as c:
        await c.executemany("""INSERT INTO daily_session_agg(symbol,session_date,price_open,price_close)
                                 VALUES ($1,$2,90000,$3)""",[(S,(T+i*24*HORA).date(),90000+i*100) for i in range(7)])
        rows = await c.fetch("SELECT * FROM daily_session_agg ORDER BY session_date")
        assert _btc_return_5d(rows) == pytest.approx(500/90100*100)
        assert _btc_return_5d(rows[:3]+rows[4:]) is None


async def test_zone_minimum_sample():
    from app import zones
    async with mercado("ohlcv") as c:
        for i in range(30):
            await vela(c,T+i*MIN,90000,volumen=10,compra=5)
        rows = await c.fetch("SELECT high,low,close,delta FROM ohlcv ORDER BY ts")
        values = [r["delta"] for r in rows]
        assert zones._percentile(0,values[:-1]) is None
        assert zones._percentile(0,values) == 100
        assert zones._rejection(rows[:4]) is None
        assert zones._rejection(rows[:5]) == 0
