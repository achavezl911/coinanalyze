"""SEN-1 (OJO6-01) · el extractor de los siete votos (atribucion y regimen) dice los que emitio la señal, y NULL donde no hubo voto.

Se compara contra compute_scalp_summary con miles de contextos: que falten las mismas piezas y que los votos del SQL den el mismo score."""

import itertools
import json

import pytest
from sla_base import mercado
from test_l2_scalp_sin_dato import _ctx_puro

from app import scalp_logic as SL
from app.signal_attribution import COMPONENT_WEIGHTS, _component_values_sql
from app.signal_ledger import serialize_signal_evidence
from app.signal_replay import canonical_json_object

OI = dict(oi_start=1000.0, oi_now=1010.0, oi_px_start=100.0, oi_px_now=100.0, oi_window_status="complete", first_px_15m=100.0,
          last_px_15m=100.5, bars_15m=15)
D1, V1, D3, V3 = (None, 0.0, -300.0, 600.0), (None, 0.0, 1000.0), (None, 0.0, -900.0, 2500.0), (None, 0.0, 3000.0)
RESTO = ({}, OI, {"imbalance_l5": None}, {**OI, "session_vwap": None, "spot_volume_3m": None}, {"imbalance_l5": 0.1, "last_px_3m": 100.0})


async def _votos(ctxs: list[dict]) -> list[tuple[dict, dict]]:
    """[(lo que publico la señal, {componente: voto segun el SQL})] sin pasar por ninguna tabla."""
    async with mercado() as c:
        salidas = [SL.compute_scalp_summary(dict(ctx)) for ctx in ctxs]
        filas = await c.fetch(
            f"SELECT b.i,v.component,v.value FROM (SELECT * FROM unnest($1::int[],$2::text[]::jsonb[],$3::text[]::jsonb[]) AS u(i,evidence,context)) b "
            f"CROSS JOIN LATERAL ({_component_values_sql()}) AS v(component,weight,value)",
            list(range(len(ctxs))), [serialize_signal_evidence(s) for s in salidas], [canonical_json_object(ctx) for ctx in ctxs])
    votos: list[dict] = [{} for _ in ctxs]
    for f in filas:
        votos[f["i"]][f["component"]] = f["value"]
    return list(zip(salidas, votos, strict=True))


def _score(votos: dict) -> float | None:
    medidos = {k: v for k, v in votos.items() if v is not None}
    peso = sum(COMPONENT_WEIGHTS[k] for k in medidos)
    return sum((max(-1.0, min(1.0, v)) + 1) / 2 * COMPONENT_WEIGHTS[k] for k, v in medidos.items()) * 100 / peso if peso else None


@pytest.mark.asyncio
async def test_el_extractor_calla_donde_calla_la_señal_y_sus_votos_dan_su_score():
    ctxs = [_ctx_puro(fut_delta_1m=a, fut_volume_1m=b, fut_delta_3m=c, fut_volume_3m=d, **r)
            for a, b, c, d, r in itertools.product(D1, V1, D3, V3, RESTO)]
    assert len(ctxs) == 720
    con_voto = 0
    for ctx, (salida, votos) in zip(ctxs, await _votos(ctxs), strict=True):
        if salida["absorption"] == "Sin datos":  # delta sin volumen: no puede salir de la cinta; el nucleo vota 0 y el informe, NULL
            assert ctx["fut_delta_3m"] and not ctx["fut_volume_3m"] and votos["absorption"] is None
            votos["absorption"] = 0.0
        assert {k for k, v in votos.items() if v is None} == set(salida["missing_components"]), ctx
        esperado = _score(votos)
        assert (salida["long_score"] is None) is (esperado is None)
        assert esperado is None or salida["long_score"] == pytest.approx(esperado, abs=0.0501), ctx
        con_voto += votos["fut_delta"] is not None
    assert con_voto == 3 * 1 * 3 * 1 * 5  # solo con las cuatro cifras, y con las cuatro siempre (el delta 0 es un voto de 0)


@pytest.mark.asyncio
async def test_el_borde_es_el_volumen_cero_y_lo_que_falta_nunca_es_un_cero():
    casos = [({}, 0.65 * 0.6 + 0.35 * 0.3), ({"fut_delta_3m": 0.0}, 0.65 * 0.6), ({"fut_delta_1m": 0.0}, 0.35 * 0.3),
             ({"fut_delta_1m": 0.0, "fut_delta_3m": 0.0}, 0.0), ({"fut_volume_3m": 1e-9, "fut_delta_3m": 1e-9}, 0.65 * 0.6 + 0.35),
             ({"fut_volume_3m": 0.0}, None), ({"fut_volume_3m": None}, None), ({"fut_delta_3m": None}, None),
             ({"fut_volume_1m": 0.0}, None), ({"fut_delta_1m": None}, None)]
    for (cambio, espera), (salida, votos) in zip(casos, await _votos([_ctx_puro(**c) for c, _ in casos]), strict=True):
        assert votos["fut_delta"] == (None if espera is None else pytest.approx(espera)), json.dumps(cambio)
        assert ("fut_delta" in salida["missing_components"]) is (espera is None)
