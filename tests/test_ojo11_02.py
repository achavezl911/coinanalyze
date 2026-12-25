"""OJO11-02 · /api/cvd/divergence con una pata parada hace seis horas: corta las dos en ese punto y dice que esta entera."""
# ruff: noqa: F811 - las fixtures de ojo11_base se piden por su nombre
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest
from ojo11_base import base, dsn  # noqa: F401 (las fixtures)

from app.rutas import series

PERP, MIN = "BTCUSDT_PERP.A", timedelta(minutes=1)


def peticion(conn):
    class Prestada:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *_):
            return None

    pool = SimpleNamespace(acquire=lambda: Prestada())
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=pool)))


async def siembra(conn, ahora, horas_parado):
    await conn.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    fin_fut = ahora - timedelta(hours=horas_parado)
    await conn.execute(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
        "SELECT t,$1,'1min',100,101,99,100,10,6,1,1 FROM generate_series($2::timestamptz,$3,'1 min') t",
        PERP, ahora - timedelta(hours=60), fin_fut - MIN)
    await conn.execute(
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,venue_count,covered_seconds) "
        "SELECT t,'BTC','combined','1min',50,40,0,0,0,0,50,40,9,2,60 FROM generate_series($1::timestamptz,$2,'1 min') t",
        ahora - timedelta(hours=60), ahora - MIN)


async def pide(dsn, horas_parado):
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("SET TIME ZONE 'UTC'")
        ahora = datetime.now(UTC).replace(second=0, microsecond=0)
        await siembra(conn, ahora, horas_parado)
        r = await series.cvd_divergence(peticion(conn), PERP, "5min", 576)
        velas = await series.ohlcv(peticion(conn), PERP, "5min", 576)
        return ahora, r, velas
    finally:
        await conn.close()


@pytest.mark.parametrize("horas", [pytest.param(6, id="futuros_parados_6h"), pytest.param(0, id="control_las_dos_vivas")])
async def test_la_serie_que_acaba_hace_seis_horas_lo_dice(dsn, horas):
    ahora, r, velas = await pide(dsn, horas)
    fin = datetime.fromisoformat(str(r["rows"][-1]["bucket"])) + timedelta(minutes=5)
    atraso = (ahora - fin).total_seconds() / 3600
    sobre = {k: v for k, v in r.items() if k not in ("rows", "tramos")}
    cob_velas = {k: v for k, v in velas.items() if k not in ("rows", "data_gaps")}
    print("DIVERGENCE", json.dumps(sobre, default=str))
    print("OHLCV", json.dumps(cob_velas, default=str)[:900])
    dice_entera = r["coverage"]["served_window"]["complete"] is True and r["coverage"]["status"] is None
    texto = json.dumps(sobre, default=str)
    dice_atraso = any(k in texto for k in ("as_of", "requested_window", "age_seconds", "stale"))
    assert atraso < 0.25 or not dice_entera or dice_atraso, (
        f"la ultima fila acaba hace {atraso:.1f} h, el contado de esas horas esta en la tabla, y el sobre dice complete=True, "
        f"status=None, sin hora ni ventana pedida: {list(sobre['coverage'])}")
