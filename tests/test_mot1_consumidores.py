"""MOT-1: quien come del ATR y del perfil. Un ATR de cero es una medida (el precio no se movio), no una falta; y un dia entero a un
solo precio tiene al precio dentro de su area de valor. Las dos patas de flujo se dan hechas: aqui se mira lo que sale de las velas."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import mercado

from app import scalp_logic as sl
from app.medidas_precio import vol_realizada

S = "BTCUSDT_PERP.A"
MIN = timedelta(minutes=1)
FLUJO = {"complete": True, "delta": 800.0, "volume": 1000.0}
CONTADO = {"combined": {"complete": True, "delta": -300.0, "volume": 900.0}}


async def _velas(c, dias: int, fin: datetime | None = None, precio: float = 100.0) -> datetime:
    fin = fin or datetime.now(UTC).replace(second=0, microsecond=0)
    await c.execute(
        "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
        "SELECT g,$1,'1min',$4::float8,$4::float8,$4::float8,$4::float8,10,5,1,1 FROM generate_series($2::timestamptz,$3::timestamptz,'1 min') g",
        S, fin - timedelta(days=dias), fin - MIN, precio)
    return fin


def test_con_el_precio_clavado_la_absorcion_se_mide_con_un_atr_de_cero(monkeypatch):
    """Ocho de cada diez dolares compran y el precio no se mueve ni un centimo: eso es absorber. La vara es medio ATR, y medio ATR de
    cero es cero, que el movimiento (cero) cumple. Tomar ese cero por «sin ATR» callaba la lectura mas clara que hay."""
    async def futuros(*_a, **_k):
        return dict(FLUJO)

    async def contado(_c, _ws, horizontes, *_a, **_k):
        return {lab: CONTADO for lab, _ in horizontes}

    monkeypatch.setattr(sl, "_realtime_flow", futuros)
    monkeypatch.setattr(sl, "spot_flow_windows", contado)

    async def corre():
        async with mercado("ohlcv", "open_interest") as c:
            # a mediodia: con menos de cinco velas del dia no hay perfil, y sin el no se sabe donde esta el precio
            corte = await _velas(c, 14, datetime(2026, 12, 23, 12, tzinfo=UTC))
            return await sl.passive_flow(c, S, corte)

    r = asyncio.run(corre())
    ventanas = r["horizons"]
    assert {v["absorption"] for v in ventanas.values()} == {"compras"}, ventanas
    assert all(v["reading"] is not None for v in ventanas.values()), ventanas
    assert r["location"] == "en_valor", r


def test_con_atr_de_cero_un_precio_que_cede_no_aguanta():
    """Un ATR de cero tambien es vara: si el precio cedio algo, no aguanto. Sin ATR, en cambio, no se sabe."""
    assert sl._classify_passive(800.0, 1000.0, 0.1, -300.0, "en_valor", 0.0)[:2] == (None, "neutral")
    assert sl._classify_passive(800.0, 1000.0, 0.1, -300.0, "en_valor", None)[:2] == (None, None)


def test_el_mapa_de_liquidaciones_publica_un_atr_de_cero():
    async def corre():
        async with mercado("ohlcv", "liquidations_realtime", "market_feed_health") as c:
            await _velas(c, 1)
            return await sl.liquidation_map(c, S)

    assert asyncio.run(corre())["atr_1h"] == 0.0


@pytest.mark.parametrize("abierta", [False, True])
def test_el_ultimo_retorno_acaba_en_la_ultima_vela_cerrada(abierta):
    """`fin` es el primer minuto sin cerrar. Aunque su cierre venga en la lista, no pone retorno."""
    cierres = {m: 100.0 + m % 3 for m in range(1000 - 61, 1000)}
    sin = vol_realizada(cierres, 1000, 60)
    assert vol_realizada({**cierres, 1000: 500.0} if abierta else cierres, 1000, 60) == sin and sin[1] == 60
