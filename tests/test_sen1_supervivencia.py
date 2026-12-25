"""SEN-1 (OJO6-10) · cuantas señales siguen vivas un minuto despues: solo cuentan aquellas cuyo minuto siguiente se escribio."""

import random
from datetime import timedelta

import pytest
from slc_base import S, mercado
from test_signal_attribution_postgres import _evidence, _insert_observation

from app import signal_replay
from app.rutas import contexto

HOY, AYER = signal_replay.SCALP_SIGNAL_LOGIC_VERSION, "scalp-summary-v2"


@pytest.mark.asyncio
@pytest.mark.parametrize("semilla", range(4))
async def test_la_supervivencia_es_la_contada_a_mano_con_minutos_que_faltan_y_dos_reglas(semilla):
    azar = random.Random(semilla)
    puestos = {}
    for m in range(60):
        if azar.random() < 0.75:
            actua = azar.random() < 0.7
            puestos[m] = (azar.choice(("long", "short")) if actua else "neutral", actua, HOY if m >= 20 else AYER)
    minutos = list(puestos)
    azar.shuffle(minutos)  # el orden en que se escriben no cuenta
    async with mercado("signal_observation") as c:
        t0 = (await c.fetchval("SELECT now()")).replace(second=5, microsecond=0) - timedelta(hours=3)
        for m in minutos:
            lado, actua, regla = puestos[m]
            await _insert_observation(c, observed_at=t0 + timedelta(minutes=m), symbol=S, state="No Trade", direction=lado,
                                      actionable=actua, evidence=_evidence(imbalance_l5=0.5), logic_version=regla)
        fila = await c.fetchrow(signal_replay.con_la_regla_vigente(contexto.SUPERVIVENCIA_SQL), S, t0, t0 + timedelta(hours=2))
    parejas = [(p, puestos[m + 1]) for m, p in puestos.items() if p[1] and p[2] == HOY and m + 1 in puestos]
    assert (fila["senales"], fila["siguen_vivas"]) == (len(parejas), sum(a[0] == b[0] and b[1] for a, b in parejas))
    assert len(parejas) > 5
