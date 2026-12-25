"""OJO6-12 · «Dos cierres diarios consecutivos» de la fase E de Wyckoff pueden estar a varios dias uno de otro.

_phase (app/wyckoff.py) mira las dos ultimas velas que hay, no las dos ultimas fechas. Lee el lector de verdad: wyckoff_context."""

import math
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import S, mercado, vela

from app.scalp_logic import wyckoff_context


async def _fase(faltan):
    async with mercado("ohlcv", "daily_session_agg") as c:
        hoy = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        dias = [k for k in range(2, 260) if k not in faltan]  # la mas nueva sembrada no la da por final el lector: quedan dos cierres fuera
        for k in dias:
            await vela(c, hoy - timedelta(days=k), 125.0 if k in dias[:3] else 100 + 8 * math.sin(k / 4), intervalo="daily")
        r = await wyckoff_context(c, S)
        assert r["available"], r
        return r["phase"], [b["time"] for b in r["chart_bars"][-2:]]


@pytest.mark.asyncio
async def test_control_dos_cierres_seguidos_fuera_son_fase_E():
    fase, fechas = await _fase(())
    assert fase["code"] == "E", (fase, fechas)
    assert (datetime.fromisoformat(fechas[1]) - datetime.fromisoformat(fechas[0])).days == 1


@pytest.mark.asyncio
async def test_dos_cierres_separados_por_cinco_dias_no_son_consecutivos():
    fase, fechas = await _fase((4, 5, 6, 7))
    assert fase["code"] != "E", f"cierres del {fechas[0]} y del {fechas[1]}, y dice «{fase['explanation']}» ({fase['state']})"
