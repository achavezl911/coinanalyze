"""OJO6-13 · la calibracion da lado (y acierto) a «Sin datos suficientes», el estado que dice que no hay lado.

signal_side (scripts/calibrate_signals.py) solo aparta «No Trade». Tabla, consulta y resumen de verdad."""

from datetime import UTC, datetime, timedelta

import pytest
from slc_base import S, mercado, vela

from scripts.calibrate_signals import fetch_rows, select_samples, summarize


async def _informe(estado):
    async with mercado("ohlcv", "scalp_signal_snapshot") as c:
        t = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(hours=6)
        await c.execute("INSERT INTO scalp_signal_snapshot (ts,symbol,long_score,short_score,state,confidence,reason)"
                        " VALUES ($1,$2,60,40,$3,'baja','prueba')", t, S, estado)
        await vela(c, t, 100.0)
        await vela(c, t + timedelta(hours=1), 101.0)
        (grupo,) = summarize(select_samples(await fetch_rows(c, 1), "episode", 60)).values()
        return grupo


@pytest.mark.asyncio
async def test_control_no_trade_es_neutral():
    g = await _informe("No Trade")
    assert g["side"] == "neutral" and g["forward"]["1h"]["n"] == 1


@pytest.mark.asyncio
async def test_sin_datos_suficientes_no_tiene_lado():
    g = await _informe("Sin datos suficientes")
    assert g["side"] not in ("long", "short"), (
        f"«{g['state']}» sale como «{g['side']}» con n {g['forward']['1h']['n']} y acierto {g['forward']['1h']['hit_rate']}")
