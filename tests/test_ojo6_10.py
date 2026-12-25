"""OJO6-10 · «al minuto siguiente la señal ya no existe» cuenta como muerta la señal cuyo minuto siguiente nadie escribio.

SUPERVIVENCIA_SQL (app/rutas/contexto.py) hace LEFT JOIN con el minuto siguiente: si no hay fila (reinicio del colector, minuto sin nada medido)
la divide igual y no la cuenta viva."""

from datetime import timedelta

import pytest
from slc_base import S, mercado
from test_signal_attribution_postgres import _evidence, _insert_observation

from app.rutas import contexto


async def _supervivencia(faltan):
    async with mercado("signal_observation") as c:
        ahora = (await c.fetchval("SELECT now()")).replace(second=5, microsecond=0) - timedelta(hours=2)
        for k in range(31):
            if k in faltan:
                continue
            viva = k < 30  # la ultima es un «No Trade» escrito: ahi la señal si se acabo
            await _insert_observation(c, observed_at=ahora + timedelta(minutes=k), symbol=S, state="Long Pullback" if viva else "No Trade",
                                      direction="long" if viva else "neutral", actionable=viva, evidence=_evidence(imbalance_l5=0.5))
        fila = await c.fetchrow(contexto.SUPERVIVENCIA_SQL, S, ahora - timedelta(days=1), ahora + timedelta(days=1))
        return fila["siguen_vivas"], fila["senales"]


@pytest.mark.asyncio
async def test_control_sin_huecos_solo_muere_la_que_se_vio_morir():
    assert await _supervivencia(()) == (29, 30)


@pytest.mark.asyncio
async def test_un_minuto_sin_fila_no_es_una_señal_muerta():
    vivas, senales = await _supervivencia((5, 10, 15, 20, 25))
    assert senales - vivas == 1, (
        f"solo una se vio acabar y la tarjeta cuenta {senales - vivas} de {senales}: dice que la señal sigue viva el {100 * vivas / senales:.0f} % "
        "en vez del 95 %")
