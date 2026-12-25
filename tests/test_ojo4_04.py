"""Hallazgo 4: en /api/daily la racha y el acumulado pasan por encima de una fecha sin fila; en el texto para la IA, no."""

from datetime import date

import pytest
from base_ojo4 import DIA, S, mercado

from app.ai_context import daily_history
from app.rutas.comun import daily_data

TABLAS = ("daily_session_agg", "data_gap", "liquidations", "liquidations_realtime")


async def _sesion(c, dia, spot):
    await c.execute("INSERT INTO daily_session_agg (session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close)"
                    " VALUES ($1,$2,$3,$3::float8,1,100,101)", dia, S, float(spot))


async def _las_dos(c, sesiones=20):
    """El mismo dia por la ruta y por el texto para la IA."""
    ruta = await daily_data(c, S, sesiones)
    ia = (await daily_history(c, S, sesiones))["series"]
    return ruta, ruta["rows"][-1], ia[-1]


@pytest.mark.asyncio
async def test_el_acumulado_y_la_racha_no_cruzan_una_fecha_sin_fila():
    async with mercado(*TABLAS) as c:
        for i in range(20):
            if i not in (16, 17):  # dos sesiones sin fila: compute_session no la escribe si no midio nada
                await _sesion(c, date(2026, 9, 1) + i * DIA, 10e6)
        ruta, r, ia = await _las_dos(c)
    assert ia["cum_spot"] == 20e6
    assert (r["cumulative_spot"], ruta["streak"]) == (20e6, 2)


@pytest.mark.asyncio
async def test_control_una_sola_definicion_y_sin_faltas():
    async with mercado(*TABLAS) as c:
        for i in range(30):
            await _sesion(c, date(2026, 9, 1) + i * DIA, 40e6 - i * 1e6)
        ruta, r, ia = await _las_dos(c)
    assert (r["cvd_spot_percentile"], r["cumulative_spot"]) == (ia["pct_spot"], ia["cum_spot"]) and ruta["streak"] == 20
