"""HAL-2 · SLA-N5: los umbrales de cobertura (50, 60 y 90) se comparan con la cifra exacta; redondear es solo para servirla."""

from __future__ import annotations

import copy
import itertools

import pytest

from app import scalp_logic as sl


def _perfil(monkeypatch, pesos: tuple[float, float]):
    """Un perfil de dos capas: la primera medida y la segunda sin dato. Cobertura = peso de la primera."""
    perfiles = copy.deepcopy(sl.TRADING_PROFILES)
    perfiles["intradia"]["layers"] = {"contexto": {"timeframes": ("4h",), "weight": pesos[0]},
                                      "gatillo": {"timeframes": ("1m",), "weight": pesos[1]}}
    monkeypatch.setattr(sl, "TRADING_PROFILES", perfiles)
    return sl.profile_view({"timeframes": {"4h": {"bias": "alcista"}}}, [], "intradia")


@pytest.mark.parametrize(("medido", "servida", "confianza"), [
    (59.96, 60.0, "baja"), (60.0, 60.0, "media"), (60.04, 60.0, "media"), (89.96, 90.0, "media"), (90.0, 90.0, "alta"), (90.04, 90.0, "alta")])
def test_el_borde_se_juzga_sin_redondear_y_se_sirve_redondeado(monkeypatch, medido, servida, confianza):
    r = _perfil(monkeypatch, (medido, 100 - medido))
    assert (r["coverage_pct"], r["confidence"]) == (servida, confianza)


def test_con_los_pesos_de_hoy_ninguna_combinacion_cambia_de_lado():
    """Las 47 y 18 coberturas que pueden dar los dos perfiles, una a una por la funcion de verdad: la confianza que sale es la que
    daba la cifra redondeada. Y ninguna exacta cae un pelo por debajo de su umbral por la coma flotante."""
    vistas = set()
    for perfil, spec in sl.TRADING_PROFILES.items():
        capas = [c["timeframes"] for c in spec["layers"].values()]
        for n in itertools.product(*(range(len(c) + 1) for c in capas)):
            marcos = {t: {"bias": "alcista"} for c, k in zip(capas, n, strict=True) for t in c[:k]}
            r = sl.profile_view({"timeframes": marcos}, [], perfil)
            c = r["coverage_pct"]
            assert r["confidence"] == ("alta" if c >= 90 else "media" if c >= 60 else "baja"), (perfil, n, c)
            vistas.add((perfil, c))
    assert {60.0, 90.0} <= {c for _, c in vistas} and len(vistas) == 65
