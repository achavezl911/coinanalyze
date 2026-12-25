"""SEN-1 (OJO6-05) · la absorcion que tacha «absorcion en el nivel» de un rechazo es la de su lado, con el mapa del nucleo de la señal."""

import itertools

import pytest

from app import setups as S
from app.scalp_logic import _ABSORPTION_DIRECTION, classify_absorption

NOMBRE = "absorcion en el nivel"


def juzga(etiqueta: str | None, lado: str) -> dict:
    ev = S.evaluate_setup("rechazo", lado, {"price": 105.0, "barrier_level": 100.0 if lado != "short" else 110.0, "absorption": etiqueta})
    return next(r for r in ev["requisitos"] if r["requisito"] == NOMBRE)


@pytest.mark.parametrize(("etiqueta", "suyo"), _ABSORPTION_DIRECTION.items())
def test_cada_etiqueta_cumple_solo_en_su_lado(etiqueta, suyo):
    favor, contra = ("long", "short") if suyo > 0 else ("short", "long")
    assert (juzga(etiqueta, favor)["estado"], juzga(etiqueta, favor)["detalle"]) == ("cumple", etiqueta)
    r = juzga(etiqueta, contra)
    assert (r["estado"], r["detalle"]) == ("no_cumple", f"{etiqueta}: sostiene el lado contrario")
    assert juzga(etiqueta, "neutral")["estado"] == "no_cumple"  # sin direccion no hay lado que comparar


def test_lo_que_no_tiene_lado_sigue_como_estaba():
    for lado in ("long", "short"):
        for nada in (None, "", "No evaluable", "Sin datos"):
            assert juzga(nada, lado)["estado"] == "no_evaluable"
        for medida in ("Neutra", "Sin señal"):
            assert (juzga(medida, lado)["estado"], juzga(medida, lado)["detalle"]) == ("no_cumple", medida)


def test_toda_etiqueta_que_da_el_nucleo_se_lee_con_el_lado_de_su_voto():
    """Un tick a cada lado de cero en delta y en precio: el lado que cumple es el del voto que la misma lectura pone en la señal."""
    for delta, mueve in itertools.product((-5e5, -1.0, 0.0, 1.0, 5e5), (-0.5, -0.02, 0.0, 0.02, 0.5, None)):
        voto, etiqueta = classify_absorption(delta, mueve, 1e6, 0.1)
        assert [juzga(etiqueta, x)["estado"] == "cumple" for x in ("long", "short")] == [voto > 0, voto < 0], (delta, mueve, etiqueta)
