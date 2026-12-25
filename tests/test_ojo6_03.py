"""OJO6-03 · «reaccion del precio» del rechazo imprime «X% desde el toque» y X es el movimiento de los ultimos 3 minutos.

Las velas salen de `ohlcv` por el lector de verdad (setup_confirmation_bundle); el resto, de build_setup_context y evaluate_setup."""

import pytest
from velas_ojo6 import SOPORTE, _req, _setup


# -------------------------------------------------------------------------------------------------- 03
async def _rechazo(ultimo_3m):
    # Toca el soporte hace dos horas (cierre 100.5) y desde entonces sube a 105: un rechazo largo de libro.
    cierres = [104.0, 102.0, 100.5, 101.5, 102.5, 103.0, 103.5, 104.0, 104.5, 105.0]
    ev, ctx, velas = await _setup(cierres, "rechazo", "long", {"price_move_3m_pct": ultimo_3m, "fut_delta_3m": 5e5},
                                  nearest_support=SOPORTE)
    toque = next(b for b in velas if b["ts"] == ctx["episodio"]["vela_apertura_ts"])
    return ev, (velas[-1]["close"] / toque["close"] - 1) * 100


@pytest.mark.asyncio
async def test_03_control_sin_medida_de_3_min_no_se_dice_ninguna_reaccion():
    ev, _ = await _rechazo(None)
    assert _req(ev, "reaccion del precio")["estado"] == "no_evaluable"


@pytest.mark.asyncio
async def test_03_la_reaccion_desde_el_toque_es_la_de_los_ultimos_tres_minutos():
    ev, real = await _rechazo(-0.02)
    dicho = _req(ev, "reaccion del precio")
    assert real > 4
    assert dicho["estado"] == "cumple", (
        f"el precio subio {real:+.2f}% desde la vela del toque y la pantalla dice «{dicho['detalle']}», {dicho['estado']}; setup {ev['state']}")
