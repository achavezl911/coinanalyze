"""Hallazgo 1: la matriz de liquidaciones no mira si el canal se escuchaba. Caido se lee igual que en calma."""

import pytest
from base_ojo4 import HORA, MIN, S, liquida, mercado, minuto, perdida, salud

from app.ai_context import compact_dict, liquidation_levels
from app.scalp_logic import data_quality, liquidation_burst, scalp_liquidations

TABLAS = ("liquidations_realtime", "market_feed_health", "data_gap", "ohlcv", "futures_trades_realtime", "pipeline_heartbeat")


async def _caidos(c) -> None:
    for v in ("binance", "bybit"):
        await salud(c, v, "error", 5 * HORA)
        await perdida(c, minuto() - 5 * HORA, minuto(), venue=v, feed="liquidations")


@pytest.mark.asyncio
async def test_canal_caido_cinco_horas_no_se_lee_como_calma():
    async with mercado(*TABLAS) as c:
        for v in ("binance", "bybit"):
            await salud(c, v)
        calma = compact_dict(await scalp_liquidations(c, S))
    async with mercado(*TABLAS) as c:
        await _caidos(c)
        caido = compact_dict(await scalp_liquidations(c, S))
    assert caido["matrix"] != calma["matrix"], f"caido 5 h == calma: {caido['matrix'][5]}"


@pytest.mark.asyncio
async def test_un_venue_caido_no_se_declara_cubierto():
    async with mercado(*TABLAS) as c:
        await salud(c, "binance")
        await salud(c, "bybit", "error", 5 * HORA)
        await perdida(c, minuto() - 5 * HORA, minuto(), venue="bybit", feed="liquidations")
        await liquida(c, (2 * MIN, "binance", "long", 100_000.0, 100.0))
        fila = (await scalp_liquidations(c, S))["matrix"][4]
        rafaga = await liquidation_burst(c, S)
    assert rafaga["available"] is False  # la hermana, con las mismas filas, si lo dice
    assert "bybit" not in fila["venues"], fila


@pytest.mark.asyncio
async def test_calma_medida_es_cero_y_no_sin_dato():
    """El panel pinta null como «Sin dato» (renderLiquidations: «null !== 0»)."""
    async with mercado(*TABLAS) as c:
        for v in ("binance", "bybit"):
            await salud(c, v)
        fila = (await scalp_liquidations(c, S))["matrix"][0]
        assert (await liquidation_burst(c, S))["total"] == 0  # la hermana: 0 medido
    assert fila["long_liq"] == 0, fila


@pytest.mark.asyncio
async def test_control_la_rafaga_distingue_caido_de_calma():
    async with mercado(*TABLAS) as c:
        await _caidos(c)
        r = await liquidation_burst(c, S)
        assert (r["available"], r["events"]) == (False, None)


@pytest.mark.asyncio
async def test_control_los_dos_venues_sanos_cuadran():
    async with mercado(*TABLAS) as c:
        for v in ("binance", "bybit"):
            await salud(c, v)
        await liquida(c, (2 * MIN, "binance", "long", 100_000.0, 100.0), (3 * MIN, "bybit", "short", 50_000.0, 100.0))
        fila = (await scalp_liquidations(c, S))["matrix"][4]
        assert (fila["long_liq"], fila["short_liq"], fila["events"]) == (100_000, 50_000, 2)


@pytest.mark.asyncio
async def test_la_regla_3_del_prompt_no_da_calma_con_el_canal_caido():
    """La regla 3 decide con el latido de `ws`; las liquidaciones las escucha `scalp`, y su salud va aparte."""
    async with mercado(*TABLAS) as c:
        await _caidos(c)
        await c.execute("INSERT INTO pipeline_heartbeat (service,status,updated_at) VALUES ('ws','ok',now()),('scalp','ok',now())")
        dq = await data_quality(c, S)
        niveles = await liquidation_levels(c, S, minutes=720, bucket_bps=5, limit=10)
    assert niveles == [] and dq["collectors"]["ws"]["status"] == "ok"
    assert "si ws esta vivo" not in dq["event_recency"]["note"], dq["event_recency"]
