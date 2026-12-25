"""OJO6-09 · la tasa base «de la señal» promedia señales de reglas distintas y no lo dice.

BASE_RATE_SQL (app/rutas/contexto.py) filtra por la version del resultado y no por signal_observation.logic_version: los 30 dias siguientes
a subir la regla (la v3 desde PAN-2) miden sobre todo la vieja. Lee la ruta de verdad: signal_base_rate."""

import json
from datetime import timedelta

import pytest
from slc_base import S, mercado
from test_signal_attribution_postgres import (
    _evidence,
    _insert_evaluated_outcome,
    _insert_observation,
)

from app.rutas import contexto

TABLAS = ("signal_observation", "signal_outcome", "signal_execution_snapshot", "ohlcv")


async def _tarjeta(vieja: float, viva: float):
    """Diez horas con la señal de la v2 y diez con la de la v3: en cada una un largo, que rinde lo dicho, y un «No Trade» plano."""
    async with mercado(*TABLAS) as c:
        ahora = (await c.fetchval("SELECT now()")).replace(minute=20, second=30, microsecond=0) - timedelta(hours=8)
        for k in range(20):
            version, rinde = ("scalp-summary-v3", viva) if k < 10 else ("scalp-summary-v2", vieja)
            rinde += 0.01 * (k % 2)
            for minuto, lado, da in ((0, "long", rinde), (1, "neutral", 0.0)):
                t = ahora - timedelta(hours=2 * k) + timedelta(minutes=minuto)
                oid = await _insert_observation(
                    c, observed_at=t, symbol=S, state="Long Pullback" if minuto == 0 else "No Trade", direction=lado,
                    actionable=minuto == 0, evidence=_evidence(imbalance_l5=0.5), logic_version=version)
                await _insert_evaluated_outcome(c, oid, t, horizon=60, market_return=da, directional_return=da if minuto == 0 else None,
                                                mfe=None if minuto else 2.0, mae=None if minuto else 1.0)
        await c.execute("UPDATE signal_outcome SET outcome_version=2")
        contexto._BASE_RATE_CACHE.clear()
        try:
            return await contexto.signal_base_rate(c, S)
        finally:
            contexto._BASE_RATE_CACHE.clear()


@pytest.mark.asyncio
async def test_control_con_la_misma_ventaja_en_las_dos_la_cifra_es_la_suya():
    t = await _tarjeta(1.0, 1.0)
    # SEN-1: la revision pedia aqui (20, 1.0), las dos reglas juntas; la decision es usar solo la que esta en vigor.
    assert (t["n_efectiva"], round(t["ventaja_bruta_pct"], 2)) == (10, 1.0)


@pytest.mark.asyncio
async def test_la_señal_de_hoy_no_se_mide_con_la_regla_de_ayer():
    t = await _tarjeta(-1.0, 1.0)
    assert round(t["ventaja_bruta_pct"], 2) == 1.0 or "scalp-summary" in json.dumps(t), (
        f"la señal en vigor rinde +1.00 % y la tarjeta publica {t['ventaja_bruta_pct']:+.3f} % sobre {t['n_efectiva']} bloques, "
        "la mitad de la regla vieja, sin nombrar ninguna version de la señal")
