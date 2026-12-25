"""AUS1-N2 · una fila del historial de Bybit sin hora cuenta: puede ser del tramo que se compara. Filas inventadas."""

from __future__ import annotations

import json

import pytest

from app.bot import historial as hi


def _fichero(desde: int, **listas) -> dict:
    return {"desde": desde, "cierres": [], "ejecuciones": [], "ventanas_fallidas": [], "permiso_ejecuciones": "ok"} | listas


@pytest.mark.parametrize("lista,buena", [("cierres", {"updatedTime": "2000"}), ("ejecuciones", {"execTime": "2000"})])
def test_un_historial_con_una_fila_sin_hora_no_se_pisa_con_otro_que_ya_no_la_trae(tmp_path, lista, buena):
    ruta = tmp_path / "h" / "historial.json"
    hi.guarda(str(ruta), _fichero(1000, **{lista: [buena, {"orderId": "sin-hora"}]}))
    donde = hi.guarda(str(ruta), _fichero(1000, **{lista: [buena]}))
    assert donde.endswith("historial.parcial.json") and len(json.loads(ruta.read_text())[lista]) == 2


@pytest.mark.parametrize("hora,pisa", [("999", True), ("1000", False), ("1001", False)])
def test_la_hora_que_si_esta_decide_como_siempre_y_el_borde_es_del_tramo(tmp_path, hora, pisa):
    ruta = tmp_path / "h" / "historial.json"
    hi.guarda(str(ruta), _fichero(1000, cierres=[{"updatedTime": "2000"}, {"updatedTime": hora}]))
    hi.guarda(str(ruta), _fichero(1000, cierres=[{"updatedTime": "2000"}]))
    assert (len(json.loads(ruta.read_text())["cierres"]) == 1) is pisa
