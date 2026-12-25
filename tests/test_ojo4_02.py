"""Hallazgo 2: dos velas seguidas con el mismo maximo cuentan como dos giros: el «anterior» es el mismo y HH_HL pasa a mixed."""

from datetime import UTC, datetime

import pytest
from base_ojo4 import HORA, MIN, S, mercado

from app.scalp_logic import _pivot_structure, market_structure, structure_detail

TABLAS = ("ohlcv", "daily_session_agg", "data_gap", "open_interest", "liquidations", "liquidations_realtime",
          "futures_trades_agg", "futures_trades_realtime", "market_feed_health")
CORTE = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)
FORMA = (0.0, 0.3, 0.6, 0.9, 0.6, 0.3)  # un giro cada seis velas; cada ciclo, 0,2 mas arriba (precios de SOL, paso 0,01)


def _velas(meseta: bool) -> list[tuple[float, float]]:
    """(maximo, minimo) de 36 horas: maximos y minimos crecientes. Con `meseta`, la vela anterior al ultimo maximo toca ese mismo precio."""
    v = [(round(150 + 0.2 * (i // 6) + FORMA[i % 6], 2), round(149.5 + 0.2 * (i // 6) + FORMA[i % 6], 2)) for i in range(36)]
    if meseta:
        v[32] = (v[33][0], v[32][1])
    return v


async def _estructura(meseta: bool) -> dict:
    async with mercado(*TABLAS) as c:
        ini = CORTE - 36 * HORA
        await c.executemany(
            "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,'1min',$4,$3,$4,$4,1,1,1,1)",
            [(ini + i * HORA + m * MIN, S, h, lo) for i, (h, lo) in enumerate(_velas(meseta)) for m in range(60)])
        d = (await structure_detail(c, S, CORTE))["horizons"]["1h"]
        d["capas"] = {x["layer"]: x.get("price_structure") for x in (await market_structure(c, S, CORTE))["layers"]}
        return d


@pytest.mark.asyncio
async def test_un_giro_en_dos_velas_iguales_no_es_su_propio_anterior():
    d = await _estructura(True)
    ultimo, anterior = d["last_swing_high"], d["previous_swing_high"]
    assert (d["state"], anterior["price"]) == ("HH_HL", 151.7), (
        f"state={d['state']} last={ultimo['price']}@{ultimo['timestamp'][11:16]} previous={anterior['price']}@{anterior['timestamp'][11:16]}"
        f" invalidation={d['invalidation_level']}")


@pytest.mark.asyncio
async def test_control_sin_la_meseta():
    d = await _estructura(False)
    assert (d["state"], d["last_swing_high"]["price"], d["previous_swing_high"]["price"]) == ("HH_HL", 151.9, 151.7)
    assert d["invalidation_level"] == d["last_swing_low"]["price"]


def test_la_gemela_de_market_structure():
    v = _velas(True) + [(151.4, 150.9)]
    assert _pivot_structure([h for h, _ in v], [lo for _, lo in v], k=2) == "HH/HL"


def test_control_la_gemela_sin_meseta():
    v = _velas(False) + [(151.4, 150.9)]
    assert _pivot_structure([h for h, _ in v], [lo for _, lo in v], k=2) == "HH/HL"
