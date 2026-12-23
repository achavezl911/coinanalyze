"""HAL-2 · SLA-N6 y SLA-N7: las dos matrices contestan lo mismo con el canal parado, y las bolsas y el combinado salen de los
mismos cubos de 5 s cuando el corte cae dentro de uno. Con las tablas de verdad (tests/sla_base.py)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sla_base import (
    CONTADO,
    CORTE,
    FUTUROS,
    MIN,
    SEG,
    S,
    cubo,
    cubos,
    mercado,
    perdida,
)

from app.scalp_logic import cvd_matrix, delta_matrix

VENTANAS = [("1m", 60), ("5m", 300), ("15m", 900)]
MILI = timedelta(milliseconds=1)


async def _las_dos(c, corte):
    filas = {f["window"]: f for f in await delta_matrix(c, S, VENTANAS, as_of=corte)}
    cvd = (await cvd_matrix(c, S, corte))["windows"]
    return filas, {w: cvd[w] for w, _ in VENTANAS}


# ---------------------------------------------------------------------------------------------- SLA-N6 · la cola
@pytest.mark.parametrize(("callado", "hay"), [
    (timedelta(seconds=5), True), (timedelta(seconds=30), True), (timedelta(seconds=30) + MILI, False), (timedelta(seconds=70), False),
    (timedelta(seconds=106), False)])
async def test_n6_con_el_canal_parado_las_dos_dicen_lo_mismo(callado, hay):
    """El canal calla y el ultimo cubo abrio hace `callado` (30 s: la regla de siempre de delta_matrix y del contado)."""
    corte = CORTE - 5 * SEG + callado
    async with mercado() as c:
        for pata in (FUTUROS, CONTADO):
            await cubos(c, CORTE - 20 * MIN, CORTE, 20, 10, pata=pata)
        filas, cvd = await _las_dos(c, corte)
        for w, _ in VENTANAS:
            assert cvd[w]["futures"] == filas[w]["fut_delta"] and cvd[w]["spot"] == filas[w]["spot_delta"], w
            assert (cvd[w]["futures"] is not None) is hay, w
            estado = cvd[w]["futures_status"]
            assert estado["available"] is hay
            if not hay:  # sin dato no es cero, ni un lado, ni una edad
                assert (estado["reason"], estado["freshness"], estado["end_gap_seconds"]) == ("missing_recent_bucket", "unavailable", None)
                assert cvd[w]["fut_imbalance"] is cvd[w]["fut_net_rate_usd_per_min"] is cvd[w]["diff_spot_futures"] is None
                assert {v["futures"] for v in cvd[w]["by_venue"].values()} == {None}


async def test_n6_vuelve_en_cuanto_llega_un_cubo_y_la_perdida_declarada_manda_en_el_motivo():
    corte = CORTE + 65 * SEG
    async with mercado() as c:
        await cubos(c, CORTE - 20 * MIN, CORTE, 20, 10)
        gid = await perdida(c, CORTE, CORTE + MIN)
        assert (await _las_dos(c, corte))[1]["5m"]["futures_status"]["reason"] == "data_gap"
        await c.execute("DELETE FROM data_gap WHERE id=$1", gid)
        for ts in (corte - 5 * SEG, corte - 10 * SEG, corte - 5 * SEG):  # tarde, en desorden y repetido
            await cubo(c, ts, 20, 10)
        filas, cvd = await _las_dos(c, corte)
        # 75 s sin cubos por medio: es el hueco interno, que ya median las dos con la misma vara
        assert cvd["15m"]["futures"] == filas["15m"]["fut_delta"] is None
        assert cvd["15m"]["futures_status"]["reason"] == "internal_gap"
