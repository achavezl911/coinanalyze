"""OJO5-15. Si la corrida del diario se corta entre sellar una propuesta del buzon y mover su fichero a leidos/, la siguiente
vuelve a leer el fichero y apunta en el libro -que no se puede corregir- un RECHAZO de la propuesta que si esta sellada
(fuentes.sella_buzon). El marcador cuenta una rechazada que no hubo."""

import json
import os

import pytest

from app.diario import __main__ as dm
from app.diario import fuentes as fu
from app.diario import libro as lb
from app.diario import marcador as mc
from app.diario import velas as vl

T = 1_798_000_200 // 300 * 300


def _corridas(tmp_path, monkeypatch, corte: bool) -> dict:
    b = tmp_path / "buzon"
    b.mkdir()
    (b / "uno.json").write_text(json.dumps({"formato": "diario-entradas/1", "corrida": "x", "propuestas": [
        {"id": "a1", "activo": "SOL", "lado": "largo", "orden": "limite", "entrada": 98, "stop": 95, "objetivo": 104,
         "caduca": T + 86400, "riesgo_usd": 5, "porque": "p"}]}))
    monkeypatch.setattr(vl, "pide", lambda act, iv, lim=2000: {} if iv == "4hour" else {
        t: (100.0, 100.1, 99.9, 100.0) for t in range(T - 1800, T + 901, 300)})
    mueve = os.replace

    def replace(a, z):
        if str(a).endswith("uno.json"):
            raise KeyboardInterrupt  # el proceso muere aqui: apagon, SIGKILL, tiempo de la unidad
        return mueve(a, z)
    if corte:
        with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
            m.setattr(fu.os, "replace", replace)
            dm.corre("cuarto", str(tmp_path), T + 20, True, False)
    for ahora in (T + 320, T + 920):
        dm.corre("cuarto", str(tmp_path), ahora, True, False)
    return mc.calcula(lb.Libro(str(tmp_path / "entradas.jsonl")).lee())["fable"]


def test_control_sin_corte(tmp_path, monkeypatch):
    x = _corridas(tmp_path, monkeypatch, False)
    assert (x["propuestas"], x["rechazos"]) == (1, 0)


def test_un_corte_tras_sellar_no_apunta_un_rechazo(tmp_path, monkeypatch):
    x = _corridas(tmp_path, monkeypatch, True)
    assert (x["propuestas"], x["rechazos"]) == (1, 0), f"una propuesta sellada; el marcador: {x['propuestas']} propuestas, {x['rechazos']} rechazadas"
