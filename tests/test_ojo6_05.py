"""OJO6-05 · «absorcion en el nivel» cumple para un corto con la absorcion que favorece al largo (y al reves)."""

import pytest
from velas_ojo6 import RESISTENCIA, _req, _setup

from app.scalp_logic import classify_absorption


@pytest.mark.asyncio
async def test_05_la_absorcion_que_cuenta_es_la_del_lado_del_rechazo():
    voto, etiqueta = classify_absorption(5e5, 0.0, 1e6, 0.1)
    assert (voto, etiqueta) == (-1.0, "Absorción de compras")  # la que sostiene un rechazo en resistencia
    a_favor, _, _ = await _setup([104.0, 109.5, 107.0, 106.0], "rechazo", "short", {"absorption": etiqueta}, nearest_resistance=RESISTENCIA)
    assert _req(a_favor, "absorcion en el nivel")["estado"] == "cumple"  # control

    voto, etiqueta = classify_absorption(-5e5, 0.0, 1e6, 0.1)
    assert (voto, etiqueta) == (1.0, "Absorción de ventas")  # la señal la cuenta 20 puntos a favor del LARGO
    en_contra, _, _ = await _setup([104.0, 109.5, 107.0, 106.0], "rechazo", "short", {"absorption": etiqueta}, nearest_resistance=RESISTENCIA)
    dicho = _req(en_contra, "absorcion en el nivel")
    assert dicho["estado"] != "cumple", f"el corto da por cumplida «{dicho['detalle']}», que la señal cuenta a favor del largo"
