"""La misma regla de una linea (E6) en las demas lecturas de velas de app/scalp_logic.py: un cubo cuenta si en el corte ya
habia CERRADO (ts + su duracion <= corte). market_structure (1 min, 15 min, OI y liquidaciones de 5 min), market_impact,
passive_flow, trend_matrix y cross_asset."""

from __future__ import annotations

import asyncio

import pytest
from slc_base import CORTES, MIN, SEG, S, mercado, vela

from app import scalp_logic
from app.config import WS_SYMBOL_MAP

TABLAS = ("ohlcv", "daily_session_agg", "futures_trades_realtime", "spot_trades_realtime", "futures_trades_agg",
          "spot_trades_agg", "liquidations_realtime", "liquidations", "open_interest", "metric_baseline", "data_gap",
          "orderbook_snapshot", "market_feed_health")
LECTORAS = ("market_structure", "market_impact", "passive_flow", "trend_matrix", "cross_asset")


async def _historia(c, t) -> None:
    """26 h de velas de 1 min de cada activo (una onda distinta), y OI y liquidaciones de 5 min, cerradas en t."""
    for n, s in enumerate(WS_SYMBOL_MAP):
        await c.execute(
            "INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT g, $1, '1min',"
            " p, p + 1, p - 1, p, 10, 6, 1, 1 FROM generate_series($2::timestamptz - interval '26 hours', $2::timestamptz -"
            " interval '1 minute', interval '1 minute') g, LATERAL (SELECT 1000 + 20 * sin(extract(epoch FROM $2 - g) /"
            " (600.0 + 200 * $3::int)) AS p) x", s, t, n)
    await c.execute("INSERT INTO open_interest (ts, symbol, interval, oi_open, oi_high, oi_low, oi_close) SELECT g, $1, '5min',"
                    " o, o, o, o FROM generate_series($2::timestamptz - interval '6 hours', $2::timestamptz - interval '5 minutes',"
                    " interval '5 minutes') g, LATERAL (SELECT 1e9 + extract(epoch FROM g - $2) AS o) x", S, t)
    await c.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT g, $1, '5min',"
                    " 1000, 1000, 1000, 1000, 10, 6, 1, 1 FROM generate_series($2::timestamptz - interval '6 hours', $2::timestamptz"
                    " - interval '5 minutes', interval '5 minutes') g ON CONFLICT DO NOTHING", S, t)  # PAN-2: el precio de cada barra de OI
    await c.execute("INSERT INTO liquidations (ts, symbol, interval, long_liq, short_liq) SELECT g, $1, '5min', 100, 900 FROM"
                    " generate_series($2::timestamptz - interval '6 hours', $2::timestamptz - interval '5 minutes', interval"
                    " '5 minutes') g", S, t)


async def _lee(c, t):
    r = {n: await getattr(scalp_logic, n)(c, S, as_of=t) for n in LECTORAS}
    for x in r.values():
        x.pop("as_of", None)
    return r


@pytest.mark.parametrize("t", CORTES)
def test_el_cubo_abierto_en_el_corte_no_cuenta(t):
    async def caso():
        async with mercado(*TABLAS) as c:
            await _historia(c, t)
            antes = await _lee(c, t)
            # lo que se abre en t: velas de 1 min y cubos de 5 min con otras cifras
            for s in WS_SYMBOL_MAP:
                await vela(c, t, 5000 if s == S else 10, 1e6, simbolo=s, compra=0)
                await vela(c, t + 4 * MIN, 5000 if s == S else 10, 1e6, simbolo=s, compra=0)  # la que cierra la de 5 min
            await c.execute("INSERT INTO open_interest (ts, symbol, interval, oi_open, oi_high, oi_low, oi_close)"
                            " VALUES ($1,$2,'5min',1,1,1,1)", t, S)
            await c.execute("INSERT INTO liquidations (ts, symbol, interval, long_liq, short_liq) VALUES ($1,$2,'5min',1e12,0)", t, S)
            return antes, await _lee(c, t), await _lee(c, t + MIN), await _lee(c, t + 5 * MIN - SEG), await _lee(c, t + 5 * MIN)

    antes, en_t, un_min, cinco_menos, cinco = asyncio.run(caso())
    for n in LECTORAS:
        assert en_t[n] == antes[n], n  # en el corte sigue abierto
        if n != "cross_asset":
            assert un_min[n] != antes[n], n  # al cerrar la vela de 1 min, cuenta
    # cross_asset lee cierres de 5 min (Z3-10): ni al minuto ni 1 s antes; cuenta al cerrar la de 5 min, y con cifras
    ca = [r["cross_asset"] for r in (antes, un_min, cinco_menos, cinco)]
    assert ca[0] == ca[1] == ca[2] != ca[3]
    assert all(None not in x.values() for x in ca[3]["correlation"].values())
    medio = [{x["layer"]: x for x in r["market_structure"]["layers"]}["mid"]["components"] for r in (antes, cinco_menos, cinco)]
    oi, liq = next(k for k in medio[0] if k.startswith("oi")), next(k for k in medio[0] if k.startswith("liq"))
    assert medio[0][oi] == medio[1][oi] != medio[2][oi]  # el de 5 min, ni 1 s antes de cerrar
    assert medio[0][liq] == medio[1][liq] != medio[2][liq]


def test_un_segundo_antes_del_cierre_la_vela_que_cierra_no_cuenta():
    t = CORTES[0].values[0]

    async def caso():
        async with mercado(*TABLAS) as c:
            await _historia(c, t)
            con = await _lee(c, t - SEG)
            await c.execute("DELETE FROM ohlcv WHERE ts = $1", t - MIN)
            return con, await _lee(c, t - SEG)

    con, sin = asyncio.run(caso())
    assert con == sin
