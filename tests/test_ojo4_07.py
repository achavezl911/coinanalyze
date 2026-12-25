"""Hallazgo 7: el «1h» de trend_matrix se mide contra el ultimo cierre que haya antes, por viejo que sea."""

from datetime import UTC, datetime

import pytest
from base_ojo4 import HORA, MIN, S, mercado, vela

from app.scalp_logic import trend_matrix

TABLAS = ("ohlcv", "daily_session_agg", "data_gap", "open_interest", "spot_trades_agg", "spot_trades_realtime", "futures_trades_agg",
          "futures_trades_realtime", "market_feed_health")
CORTE = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)


async def _momento(hueco: bool):
    """A 100 hasta hace 7 h y a 110 desde hace 90 min (o desde hace 30, con el hueco). En la ultima hora no se movio."""
    async with mercado(*TABLAS) as c:
        for i in range(60):
            await vela(c, CORTE - 8 * HORA + i * MIN, 100)
        for i in range(30 if hueco else 90):
            await vela(c, CORTE - (i + 1) * MIN, 110)
        return (await trend_matrix(c, S, CORTE))["timeframes"]["1h"]


@pytest.mark.asyncio
async def test_el_cambio_de_1h_no_sale_de_un_cierre_de_hace_siete_horas():
    t = await _momento(True)
    assert t["momentum_pct"] is None, {k: t.get(k) for k in ("momentum_pct", "bias", "structure", "votes")}


@pytest.mark.asyncio
async def test_control_con_las_velas_no_se_movio():
    t = await _momento(False)
    assert t["momentum_pct"] == 0, t
