"""OJO6-02 · el «volumen de 15 min» de las barreras suma 11 o 12 minutos y se divide entre medianas de 15.

El colector de futuros guarda un minuto 185 s despues de que empieza (LATE_TRADE_GRACE_SECONDS=125), y scalp_logic.price_barriers suma los
minutos con `ts >= now()-15 min` sin mirar cuantos hay. Escribe el colector de verdad (TradeStore.minute_snapshot, _write_trade_rows,
_write_combined_minute); lee la ruta de verdad (price_barriers -> build_setup_context -> evaluate_setup)."""

from datetime import timedelta

import pytest
from sla_base import FUTUROS, MIN, S, mercado, minutos
from slc_base import vela

from app import scalp_collector as SC
from app.scalp_logic import price_barriers
from app.setups import build_setup_context, evaluate_setup

NORMAL = (600_000.0, 400_000.0)  # compra y venta de cada bolsa, cada minuto


async def _siembra(c, monkeypatch, ultimos=None, sin=()):
    """36 h de minutos iguales en las dos bolsas. Los 18 ultimos pasan por el colector; `ultimos` (compra, venta) en los 2 ultimos."""
    ahora = await c.fetchval("SELECT now()")
    m = ahora.replace(second=0, microsecond=0)
    for k in range(200):  # velas de 4 h en zigzag: pivotes para que haya barreras
        await vela(c, (m - k * timedelta(hours=4)).replace(minute=0, hour=(m - k * timedelta(hours=4)).hour // 4 * 4) - timedelta(hours=4),
                   100 + 3 * (k % 6), intervalo="4hour")
    await minutos(c, m - 36 * 60 * MIN, m - 18 * MIN, 2 * NORMAL[0], 2 * NORMAL[1], FUTUROS)
    await vela(c, m - MIN, 100.0)
    almacen = SC.TradeStore()
    monkeypatch.setattr(SC, "TRADE_STORE", almacen)
    monkeypatch.setattr(SC, "PROCESO_INICIADO", 0.0)  # TAB-1: el colector lleva horas en marcha; si no, cada minuto dice 0 s oidos
    for k in range(18, 0, -1):
        compra, venta = ultimos if ultimos and k <= 2 else NORMAL
        ts = int((m - k * MIN).timestamp())
        if k in sin:
            continue
        for bolsa in ("binance", "bybit"):
            almacen.minute[S, bolsa, ts] = SC.TradeBucket(buy_vol_usd=compra, sell_vol_usd=venta, trade_count=50, last_px=100.0,
                                                          last_event_ms=ts * 1000 + 59_000)
    fotos = await almacen.minute_snapshot()
    await SC._write_trade_rows(c, "futures_trades_agg", fotos, realtime=False)
    await SC._write_combined_minute(c, fotos)
    return ahora, m


async def _volumen(c, monkeypatch, sin=()):
    await _siembra(c, monkeypatch, sin=sin)
    barreras = await price_barriers(c, S)
    presion = barreras["live_pressure"]
    ctx = build_setup_context({}, {}, None, barreras, None, direction="long", setup="ruptura")
    req = next(r for r in evaluate_setup("ruptura", "long", ctx)["requisitos"] if r["requisito"] == "volumen de empuje")
    return presion, req


@pytest.mark.asyncio
async def test_control_los_15_ultimos_minutos_guardados_son_el_volumen_normal(monkeypatch):
    async with mercado() as c:
        await _siembra(c, monkeypatch)
        entero = await c.fetchval("SELECT SUM(v) FROM (SELECT buy_vol_usd+sell_vol_usd AS v FROM futures_trades_agg WHERE symbol=$1 AND"
                                  " exchange='combined' ORDER BY ts DESC LIMIT 15) x", S)
        normal = (await price_barriers(c, S))["live_pressure"]["normal_volume_15m_usd"]
        assert entero == normal == 30_000_000
        ctx = {"volume_multiple": entero / normal}
        assert next(r for r in evaluate_setup("ruptura", "long", ctx)["requisitos"] if r["requisito"] == "volumen de empuje")["estado"] == "cumple"


@pytest.mark.asyncio
async def test_un_mercado_que_opera_lo_normal_dice_que_opera_menos(monkeypatch):
    async with mercado() as c:
        presion, req = await _volumen(c, monkeypatch)
        assert (presion["volume_multiple_15m"], req["estado"]) == (1.0, "cumple"), (
            f"cada minuto opera 2 M y la ruta dice {presion['volume_15m_usd'] / 1e6:.0f} M en 15 min de {presion['normal_volume_15m_usd'] / 1e6:.0f} M: "
            f"{presion['volume_multiple_15m']}x, «{req['requisito']}» {req['estado']} ({req['detalle']})")


@pytest.mark.asyncio
async def test_seis_minutos_perdidos_no_se_dicen(monkeypatch):
    """Ademas de los que aun no se escriben, seis que el colector no oyo: la cifra baja otra vez y nada lo cuenta."""
    async with mercado() as c:
        presion, req = await _volumen(c, monkeypatch, sin=range(5, 11))
        assert presion["volume_multiple_15m"] is None or presion["volume_multiple_15m"] >= 1, (
            f"faltan 6 minutos y se publica {presion['volume_multiple_15m']}x, «{req['requisito']}» {req['estado']}")


@pytest.mark.asyncio
async def test_la_absorcion_junta_el_precio_y_el_flujo_del_mismo_tramo(monkeypatch):
    """Trece minutos comprando y dos de venta fuerte que tiran el precio. TAB-1 cambia lo que se pide: la revision esperaba el reparto de los 15
    minutos de reloj, con dos que aun no existen en la tabla. Aqui, el precio es el del tramo que se suma (no se movio), y no el de despues."""
    async with mercado() as c:
        ahora, m = await _siembra(c, monkeypatch, ultimos=(100_000.0, 1_900_000.0))
        for k in range(21, 0, -1):
            await vela(c, m - k * MIN, 100.0 if k > 2 else 99.8)
        presion = (await price_barriers(c, S))["live_pressure"]
        assert presion["price_move_15m_pct"] == 0 and presion["delta_ratio_15m"] == 0.2, presion
        assert presion["window_end"] <= (m - 2 * MIN).isoformat(), presion["window_end"]
