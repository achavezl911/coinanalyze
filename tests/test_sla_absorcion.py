"""SL-A punto 3 (Z3-13): el signo de la absorcion sale de una tabla de etiquetas; lo que no esta en ella no vota."""

from __future__ import annotations

import ast
import inspect

import pytest

from app import scalp_logic
from app.scalp_logic import classify_absorption, compute_scalp_summary, hypothesis_evidence

LADO = {"Absorción de ventas": 1, "Absorción fuerte de ventas": 1, "Absorción de compras": -1,
        "Absorción fuerte de compras": -1}
SIN_LADO = {"Neutra": "neutral", "Sin señal": "neutral", "Sin datos": "no_evaluable", "No evaluable": "no_evaluable"}


def _donde(etiqueta, **tesis) -> str:
    grupos = hypothesis_evidence(scalp={"absorption": etiqueta}, **tesis)["evidence"]
    sitios = [g for g, filas in grupos.items() for f in filas if f["signal"] == "Absorción 3m"]
    assert len(sitios) == 1, sitios
    return sitios[0]


def _etiquetas_del_codigo() -> set[str]:
    """Las que devuelve classify_absorption y las que ponen a mano sus dos llamadores cuando no pueden llamarla."""
    def textos(funcion, nodo):
        return {x.value for n in ast.walk(ast.parse(inspect.getsource(funcion))) if isinstance(n, nodo)
                for x in ast.walk(n.value) if isinstance(x, ast.Constant) and isinstance(x.value, str)}

    halladas = textos(classify_absorption, ast.Return)
    for funcion in (compute_scalp_summary, scalp_logic.scalp_absorption):
        for n in ast.walk(ast.parse(inspect.getsource(funcion))):
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Tuple) and isinstance(n.value, ast.Tuple) \
                    and "label" in ast.unparse(n.targets[0]):
                halladas |= {x.value for x in n.value.elts if isinstance(x, ast.Constant) and isinstance(x.value, str)}
    return halladas


def test_la_lista_de_etiquetas_es_la_del_codigo():
    assert _etiquetas_del_codigo() == set(LADO) | set(SIN_LADO)


@pytest.mark.parametrize("etiqueta", sorted(LADO))
def test_las_que_tienen_lado(etiqueta):
    signo = LADO[etiqueta]
    assert _donde(etiqueta, direction="long") == ("a_favor" if signo == 1 else "en_contra")
    assert _donde(etiqueta, direction="short") == ("a_favor" if signo == -1 else "en_contra")
    # sin lado elegido por el operador, queda pendiente, como antes
    assert _donde(etiqueta, direction="neutral") == _donde(etiqueta, direction="neutral", setup="ruptura") == "pendiente"


@pytest.mark.parametrize("etiqueta", sorted(SIN_LADO))
@pytest.mark.parametrize("tesis", [{"direction": "long"}, {"direction": "short"}, {"direction": "neutral"},
                                   {"direction": "neutral", "setup": "ruptura"}], ids=str)
def test_las_que_no_tienen_lado_no_suman_a_ninguno(etiqueta, tesis):
    assert _donde(etiqueta, **tesis) == SIN_LADO[etiqueta]


@pytest.mark.parametrize("etiqueta", [None, "", "ventas", "Presión de ventas", "absorción de ventas", "Absorción",
                                      "Absorción de ventas ", "Absorción neutra", "compras absorbidas", 0, 1.0])
@pytest.mark.parametrize("direccion", ["long", "short"])
def test_ausente_o_desconocida_no_es_una_direccion(etiqueta, direccion):
    assert _donde(etiqueta, direction=direccion) == "no_evaluable"


@pytest.mark.parametrize(("delta", "movimiento"), [(d, m) for d in (-500, -100, 100, 500) for m in (-0.5, -0.04, 0, 0.04, 0.5)])
def test_la_tabla_dice_el_mismo_lado_que_la_puntuacion(delta, movimiento):
    """classify_absorption da puntuacion y etiqueta: score > 0 favorece al largo. La tabla no puede decir otra cosa."""
    score, etiqueta = classify_absorption(delta, movimiento, 1000)
    assert LADO.get(etiqueta, 0) == score
    sitio = _donde(etiqueta, direction="long")
    assert {"a_favor": 1, "en_contra": -1}.get(sitio, 0) == score


def _resumen(delta: float, ultimo: float) -> dict:
    return compute_scalp_summary(dict(fut_delta_3m=delta, fut_volume_3m=1000, fut_buckets_3m=36, first_px_3m=100.0,
                                      last_px_3m=ultimo))


@pytest.mark.parametrize(("delta", "ultimo", "etiqueta", "largo", "corto"), [
    (0.0, 100.0, "Neutra", "neutral", "neutral"),                    # el caso de Z3-13
    (500.0, 100.5, "Neutra", "neutral", "neutral"),                  # flujo y precio alineados
    (-500.0, 99.5, "Neutra", "neutral", "neutral"),
    (99.0, 100.0, "Sin señal", "neutral", "neutral"),                # una unidad por debajo del umbral
    (100.0, 100.0, "Absorción de compras", "en_contra", "a_favor"),  # en el umbral
    (-100.0, 100.0, "Absorción de ventas", "a_favor", "en_contra"),
])
def test_de_la_medida_a_la_evidencia(delta, ultimo, etiqueta, largo, corto):
    s = _resumen(delta, ultimo)
    assert s["absorption"] == etiqueta
    for direccion, sitio in (("long", largo), ("short", corto)):
        r = hypothesis_evidence(direction=direccion, scalp=s)
        assert [g for g, filas in r["evidence"].items() for f in filas if f["signal"] == "Absorción 3m"] == [sitio]
        assert r["counts"] == {g: len(v) for g, v in r["evidence"].items()}
