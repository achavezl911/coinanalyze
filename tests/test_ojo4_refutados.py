"""Lo que se sospecho, se probo y esta bien. Todas pasan."""

from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from base_ojo4 import CONTADO, FUTUROS, HORA, MIN, SEG, S, ahora, liquida, mercado, minuto, salud
from sla_base import cubo, ms

from app.rutas import scalp as rutas_scalp
from app.scalp_logic import liquidation_map, scalp_liquidations


# la pata con marca de tiempo futura no llega a ERROR: la lectura la deja fuera y sale UNAVAILABLE, que si se avisa
async def _avisos(adelanto: timedelta):
    async with mercado("ohlcv", "open_interest", "futures_trades_realtime", "spot_trades_realtime", "futures_trades_agg", "spot_trades_agg",
                       "orderbook_snapshot", "liquidations_realtime", "market_feed_health", "metric_baseline", "data_gap") as c:
        ts = ahora().replace(microsecond=0)
        ts = ts.replace(second=ts.second // 5 * 5) - 5 * SEG
        for pata in (FUTUROS, CONTADO):
            await cubo(c, ts, 1000, 1000, evento=ms(ahora() + adelanto), pata=pata)

        @asynccontextmanager
        async def acquire():
            yield c

        peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=acquire))))
        return [a["message"] for a in (await rutas_scalp.scalp_alerts(peticion, "BTC"))["alerts"]]


@pytest.mark.asyncio
async def test_el_basis_con_marca_futura_se_avisa():
    dichos = await _avisos(timedelta(seconds=60))
    assert any("Basis" in m for m in dichos), dichos


@pytest.mark.asyncio
async def test_la_pata_vieja_se_avisa():
    assert "Basis no utilizable (STALE)" in await _avisos(timedelta(seconds=-60))


@pytest.mark.asyncio
async def test_el_mapa_de_liquidaciones_si_dice_que_el_canal_estaba_caido():
    async with mercado("ohlcv", "liquidations_realtime", "market_feed_health", "data_gap") as c:
        await c.execute("INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,'1min',1,1,1,1,1,1,1,1)",
                        minuto() - MIN, S)
        await salud(c, "binance")
        await salud(c, "bybit", "error", 5 * HORA)
        m = await liquidation_map(c, S)
    assert m["feed_alive"] is False and m["window_notional"] is None


@pytest.mark.asyncio
async def test_las_ventanas_largas_de_liquidaciones_caben_en_la_retencion():
    async with mercado("liquidations_realtime", "market_feed_health", "data_gap") as c:
        for v in ("binance", "bybit"):  # TAB-1: sin salud de las bolsas no se sabe si se escucho, y va null
            await salud(c, v)
        await liquida(c, (3 * HORA + 59 * MIN, "bybit", "long", 1000.0, 100.0))
        assert (await scalp_liquidations(c, S))["matrix"][5]["long_liq"] == 1000
