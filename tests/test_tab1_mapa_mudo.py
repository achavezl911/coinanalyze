"""TAB-1 (auditoria): el mapa de liquidaciones, la tabla y la rafaga dicen lo mismo de un canal que no se escucho, tambien del mudo: su salud
sigue «ok» y lo unico que lo dice es el hueco declarado."""

import pytest
from base_ojo4 import HORA, MIN, SEG, S, liquida, mercado, minuto, perdida, salud, vela

from app.scalp_logic import liquidation_burst, liquidation_map, scalp_liquidations


async def _lee(hueco=None, venue="binance", eventos=()):
    """(mapa, fila de 4 h, rafaga) con las dos bolsas sanas y, si se pide, un hueco del canal mudo (empezo hace, acabo hace)."""
    async with mercado("ohlcv", "liquidations_realtime", "market_feed_health", "data_gap") as c, c.transaction():
        for v in ("binance", "bybit"):
            await salud(c, v)
        for k in range(1, 5):
            await vela(c, minuto() - k * MIN, 100.0)
        if hueco:
            ahora = await c.fetchval("SELECT now()")
            i = await perdida(c, ahora - hueco[0], ahora - hueco[1], venue=venue, feed="liquidations")
            await c.execute("UPDATE data_gap SET detection_source='liq_canal_mudo' WHERE id=$1", i)
        await liquida(c, *eventos)
        return await liquidation_map(c, S), (await scalp_liquidations(c, S))["matrix"][-1], await liquidation_burst(c, S)


@pytest.mark.asyncio
@pytest.mark.parametrize("venue", ["binance", "bybit"])
async def test_un_canal_mudo_no_es_un_mapa_vacio(venue):
    mapa, fila, rafaga = await _lee((5 * HORA, SEG), venue)
    assert (mapa["feed_alive"], mapa["feed_status"], mapa["window_notional"]) == (False, "PARTIAL", None)
    assert set(mapa["cumulative_within_band"].values()) == {None}
    assert mapa["feed_reason"].startswith("sin dato: el canal de liquidaciones no se escucho") and venue in mapa["feed_reason"]
    assert (fila["events"], rafaga["available"]) == (None, False)


@pytest.mark.asyncio
async def test_lo_oido_junto_a_un_hueco_es_un_minimo():
    mapa, *_ = await _lee((2 * HORA, HORA), eventos=[(59 * MIN, "binance", "long", 1000.0, 100.0)])
    assert (mapa["feed_alive"], mapa["window_notional"]) == (False, 1000.0)
    assert mapa["cumulative_within_band"]["short_liq_within_1.0pct"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("hueco", [None, (5 * HORA, 3 * HORA + 2 * MIN)])  # sin hueco, y uno que acabo antes de empezar las tres horas
async def test_la_calma_oida_entera_es_cero(hueco):
    mapa, *_ = await _lee(hueco, eventos=[(3 * HORA + MIN, "binance", "long", 1000.0, 100.0)])
    assert (mapa["feed_alive"], mapa["feed_status"], mapa["feed_reason"], mapa["window_notional"]) == (True, "OK", None, 0)
