"""WYC-1 · la ficha de Wyckoff dice lo que vale su lectura, al lado de la lectura.

Un solo campo (`bias.aviso`), siempre el mismo texto mientras la ficha sea esta version; ninguna cifra, clave ni umbral
cambia. Lo que pintan las dos pantallas esta en tests/js/wyc1_aviso_wyckoff.test.js; que el aviso llega en /api/wyckoff
y en el sobre de la IA, en tests/formas_rutas.json.
"""

from __future__ import annotations

import pytest
from test_wyckoff import _range_bars, _sessions

from app.wyckoff import BIAS_THRESHOLD, wyckoff_auto_read

FRASE = "Lectura provisional: por cómo cuenta los flujos, esta ficha casi nunca dice acumulación."


def _lee(compra: float, cvd: float, sesiones=lambda s: s) -> dict:
    barras = _range_bars(buy_share=compra)
    r = wyckoff_auto_read(barras, sesiones(_sessions(barras, cvd)))
    assert r["available"]
    return r


@pytest.mark.parametrize("compra, cvd, lectura", [
    (0.68, 2e6, "compatible_con_acumulacion"),
    (0.32, -2e6, "compatible_con_distribucion"),
    (0.50, 0, "equilibrio_sin_ventaja"),
])
def test_las_tres_lecturas_llevan_la_misma_frase_a_su_lado(compra, cvd, lectura):
    bias = _lee(compra, cvd)["bias"]
    assert (bias["reading"], bias.get("aviso")) == (lectura, FRASE)
    claves = list(bias)
    assert claves.index("aviso") == claves.index("reading") + 1


@pytest.mark.parametrize("sesiones", [
    lambda s: [], lambda s: s[:-5], lambda s: s + s, lambda s: s[::-1],
], ids=["ausentes", "tarde", "repetidas", "desordenadas"])
def test_la_frase_no_depende_de_las_sesiones(sesiones):
    assert _lee(0.5, 1e6, sesiones)["bias"].get("aviso") == FRASE


def test_no_cuenta_lecturas_que_no_se_guardan():
    """«En los ultimos 30 dias dijo equilibrio siempre» solo se podria servir contada, y ninguna tabla guarda la lectura."""
    aviso = _lee(0.5, 0)["bias"].get("aviso")
    assert aviso and not any(c.isdigit() for c in aviso)
    assert "siempre" not in aviso


def test_sin_rango_no_hay_lectura_ni_aviso():
    r = wyckoff_auto_read(_range_bars(count=79))
    assert r["available"] is False
    assert "bias" not in r and FRASE not in str(r)


def test_el_aviso_es_el_unico_campo_nuevo_y_la_frase_es_de_esta_version():
    """Si caen los pesos o el umbral de aqui, la ficha es otra: hay que volver a decidir si la frase sigue siendo verdad."""
    r = _lee(0.5, 0)
    assert set(r["bias"]) - {"aviso"} == {"score", "bias", "reading", "evidence_coverage_pct", "agreement", "components",
                                          "supporting_metrics"}
    pesos = {"cvd_spot": 30, "delta_futuros": 25, "volumen_precio": 15, "progreso_precio": 15, "spring_upthrust": 15}
    assert r["method"]["bias_weights"] == pesos == {c["key"]: c["weight"] for c in r["bias"]["components"]}
    assert BIAS_THRESHOLD == 25.0
