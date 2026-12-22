"""SL-A punto 4 (Z3-14): la distancia publicada no pierde al redondear de que lado del nivel cerro el precio."""

from __future__ import annotations

import pytest

from app.scalp_logic import _structure_from_swings
from app.setups import _structure_event, build_setup_context, evaluate_setup

BAJISTA = [99000, 100000, 101000, 100000, 99000, 98000, 99000, 99500, 100000, 99000, 98000, 97000, 98000, 99000]
ALCISTA = [200000 - x for x in BAJISTA]
CAMPOS = ("distance_to_bos_pct", "distance_to_invalidation_pct")


def _lee(precios, cierre):
    serie = [*precios, cierre]
    return _structure_from_swings(serie, serie, list(range(len(serie))), cierre)


def _signo(x: float) -> int:
    return (x > 0) - (x < 0)


@pytest.mark.parametrize(("precios", "estado"), [(BAJISTA, "LH_LL"), (ALCISTA, "HH_HL")])
@pytest.mark.parametrize("paso", [0.01, 0.1, 0.49, 0.5, 0.51, 1, 100])
@pytest.mark.parametrize("lado", [-1, 0, 1])
@pytest.mark.parametrize("campo", CAMPOS)
def test_el_signo_es_el_del_cierre_contra_el_nivel(precios, estado, paso, lado, campo):
    nivel = _lee(precios, precios[-1])["bos_level" if "bos" in campo else "invalidation_level"]
    d = _lee(precios, nivel + lado * paso)
    assert d["state"] == estado
    assert _signo(d[campo]) == lado, d[campo]


@pytest.mark.parametrize("cierre", [97000.7, 98123.4, 99000, 99999.4, 100000, 100000.6, 103210.9])
def test_lo_que_el_redondeo_no_borra_sale_igual_que_antes(cierre):
    d = _lee(BAJISTA, cierre)
    for campo, nivel in zip(CAMPOS, (d["bos_level"], d["invalidation_level"]), strict=True):
        assert repr(d[campo]) == repr(round((cierre / nivel - 1) * 100, 3))


def test_ausente_no_es_cero():
    assert [_structure_from_swings([], [], [], None)[c] for c in CAMPOS] == [None, None]
    assert [_structure_from_swings([1, 2], [1, 2], [0, 1], 2)[c] for c in CAMPOS] == [None, None]
    serie = [*BAJISTA, 99000]
    sin_cierre = _structure_from_swings(serie, serie, list(range(len(serie))), None)
    assert sin_cierre["invalidation_level"] == 100000 and [sin_cierre[c] for c in CAMPOS] == [None, None]


@pytest.mark.parametrize(("precios", "cierre", "evento"), [
    (BAJISTA, 99999.9, (None, None)), (BAJISTA, 100000, (None, None)), (BAJISTA, 100000.1, ("CHoCH", "alcista")),
    (ALCISTA, 100000.1, (None, None)), (ALCISTA, 100000, (None, None)), (ALCISTA, 99999.9, ("CHoCH", "bajista")),
    (BAJISTA, 97000.1, (None, None)), (BAJISTA, 97000, (None, None)), (BAJISTA, 96999.9, ("BOS", "bajista")),
    (ALCISTA, 102999.9, (None, None)), (ALCISTA, 103000, (None, None)), (ALCISTA, 103000.1, ("BOS", "alcista")),
])
def test_el_evento_de_estructura_en_el_borde_exacto(precios, cierre, evento):
    """Cerrar JUSTO en el nivel no lo rompe (L48): setups._structure_event compara el cierre con el nivel, sin redondeo."""
    assert _structure_event(_lee(precios, cierre)) == evento


def test_original_z3_14():
    def evaluar(cierre):
        d = _lee(BAJISTA, cierre)
        assert (d["state"], d["invalidation_level"]) == ("LH_LL", 100000)
        s = dict(fut_delta_3m=500, spot_delta_3m=100, oi_chg_15m_pct=0.2, price_move_15m_pct=0.4)
        ctx = build_setup_context(s, {}, structure={"horizons": {"4h": d}}, direction="long", setup="reversion")
        return evaluate_setup("reversion", "long", ctx)["state"]

    assert evaluar(100000.1) == "CONFIRMADO"
    assert evaluar(99999.9) != "CONFIRMADO"
