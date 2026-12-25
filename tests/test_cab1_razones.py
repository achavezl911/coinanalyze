"""CAB-1 · OJO9 N5: el texto para la IA nombraba dos motivos de un null de flujo y el codigo escribe once. Los motivos se sacan aqui del
arbol del codigo que los escribe: uno nuevo sin su explicacion, o uno explicado que ya nadie escribe, es un rojo."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app import flujo_ventana
from app.analysis_prompt import ANALYSIS_PROMPT

APP = Path(__file__).resolve().parents[1] / "app"
VARIABLES = {"sreason", "freason", "sin"}  # cvd_matrix y _realtime_flow
FUNCIONES = {"_flow_coverage_reason", "pick_fut"}


def _es_razon(nombre: object) -> bool:
    return isinstance(nombre, str) and nombre.endswith("coverage_reason")


def _valores(nodo: ast.AST) -> set[str]:
    """Las cadenas que puede valer una expresion: ni las claves que mira ni las que compara."""
    if isinstance(nodo, ast.Constant):
        return {nodo.value} if isinstance(nodo.value, str) else set()
    if isinstance(nodo, ast.IfExp):
        return _valores(nodo.body) | _valores(nodo.orelse)
    if isinstance(nodo, ast.BoolOp):
        return set().union(*map(_valores, nodo.values))
    if isinstance(nodo, ast.Tuple):  # pick_fut: (hueco, fuente, motivo)
        return _valores(nodo.elts[-1])
    return set()


def escritos(fuente: str) -> set[str]:
    r: set[str] = set()
    for n in ast.walk(ast.parse(fuente)):
        if isinstance(n, ast.FunctionDef) and n.name in FUNCIONES:
            r = r.union(*(_valores(x.value) for x in ast.walk(n) if isinstance(x, ast.Return) and x.value))
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                if (isinstance(t, ast.Name) and t.id in VARIABLES) or (
                    isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and _es_razon(t.slice.value)
                ):
                    r |= _valores(n.value)
        elif isinstance(n, ast.keyword) and _es_razon(n.arg):
            r |= _valores(n.value)
        elif isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values, strict=True):
                if (isinstance(k, ast.Constant) and _es_razon(k.value)) or (isinstance(k, ast.JoinedStr) and _es_razon(getattr(k.values[-1], "value", None))):
                    r |= _valores(v)
    return r


def del_codigo() -> set[str]:
    r = set(flujo_ventana.RAZONES)
    for nombre in ("scalp_logic", "ventana_corta", "flujo_ventana"):
        r |= escritos((APP / f"{nombre}.py").read_text())
    return r


def test_el_texto_de_la_ia_nombra_todos_los_motivos_que_escribe_el_codigo() -> None:
    motivos = del_codigo()
    assert len(motivos) >= 11 and {"data_gap", "silence_unconfirmed", "partial_coverage"} <= motivos
    assert sorted(m for m in motivos if m not in ANALYSIS_PROMPT) == []


def test_la_lista_es_la_del_codigo_ni_uno_mas_ni_uno_menos() -> None:
    from app.razones_flujo import LISTA, RAZONES_DE_NULO

    assert set(RAZONES_DE_NULO) == del_codigo()
    assert LISTA in ANALYSIS_PROMPT and all(RAZONES_DE_NULO.values())


@pytest.mark.parametrize("linea", [
    'sreason = "nuevo" if x else y', 'freason = a or "nuevo"', 'item["coverage_reason"] = "nuevo"', 'f.update(coverage_reason="nuevo")',
    'd = {"spot_coverage_reason": "nuevo"}', 'd = {f"{p}_coverage_reason": "nuevo"}', 'def pick_fut():\n    return None, None, "nuevo"',
])
def test_control_un_motivo_nuevo_se_ve(linea: str) -> None:
    assert escritos(linea) == {"nuevo"}


def test_control_lo_que_solo_se_compara_no_es_un_motivo() -> None:
    assert escritos('sreason = a if a in ("internal_gap",) or b == "x" else None') == set()
