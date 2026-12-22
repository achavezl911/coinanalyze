"""LR2 · en el extractor de la anatomia, un minuto sin operaciones es 0 solo si se oyo entero Y no hubo ninguna.

La cobertura de 60 s no prueba el cero: un minuto cuya cinta no cupo en la memoria, o repuesto despues (la reposicion no
rehace la cinta), tiene sus 60 s, operaciones y ni una fila en el archivo. Salia como flujo 0. Ahora sale vacio."""
from __future__ import annotations

import json

import pytest
from test_anatomia_cobertura import DIA, TODOS, H, X, _archivo, _col, _dia_entero, _extrae, _gz, _np

from app import anatomia as A

CLASES = [("perp", A.VENUES_PERP, "dp"), ("spot", A.VENUES_SPOT, "ds"), ("referencia", (A.VENUE_REF,), "vol_ref")]


def _cobertura(arch, filas) -> None:
    """filas = [(minuto, venue, segundos, operaciones)] de BTC en la hora H, en el orden en que se dan."""
    _gz(arch / X.COBERTURA[0] / DIA / f"{X.COBERTURA[1]}-20261021T{H:02d}Z.tsv.gz",
        [(f"{DIA} {H:02d}:{m:02d}:00+00", v, "BTC", seg, ops, 0, 0, 0, "t", f"{DIA} 05:00:00+00") for m, v, seg, ops in filas])


def _dia(tmp_path, filas):
    arch = _archivo(tmp_path)                                      # BTC con cinta solo en los minutos 0-39
    _cobertura(arch, filas)
    return X.Dia(arch, DIA).corre()


@pytest.mark.parametrize(("seg", "ops", "cero"), [(60, 0, True), (60, 1, False), (59, 0, False), (59, 1, False), (0, 0, False),
                                                  (60, 4000, False)])
@pytest.mark.parametrize("cual", [0, -1], ids=["el primer venue", "el ultimo"])
def test_2_el_cero_pide_60_s_y_ninguna_operacion(tmp_path, seg, ops, cero, cual):
    """El borde, por una unidad en cada sentido, en UN venue de cada clase; los demas, 60 s y 0."""
    for nombre, venues, col in CLASES:
        suyo = sorted(venues)[cual]
        d = _dia(tmp_path / f"{nombre}", [(45, v, *((seg, ops) if v == suyo else (60, 0))) for v in TODOS])
        assert _col(d, "BTC", 45, col) == (0.0 if cero else None), nombre
        assert d.sin_cert["BTC"] == (59 if cero else 60)
        otras = [c for n, vs, c in CLASES if suyo not in vs]       # la clase que no lleva ese venue conserva su cero
        assert [_col(d, "BTC", 45, c) for c in otras] == [0.0] * len(otras)


def test_2_ausente_repetida_y_desordenada(tmp_path):
    con_ops = {(50, TODOS[0])}
    base = [(m, v, 60, 7 if (m, v) in con_ops else 0) for m in (50, 51) for v in TODOS]
    for i, filas in enumerate((base, base[::-1], base + base, base[::-1] + base)):
        d = _dia(tmp_path / str(i), filas)
        assert [_col(d, "BTC", m, "np") for m in (49, 50, 51, 52)] == [None, None, 0, None], i


def test_2_lo_oido_se_queda_aunque_la_cobertura_cuente_mas(tmp_path):
    """Con filas en la cinta nada cambia: lo que hay es un minimo, como antes."""
    d = _dia(tmp_path, [(10, v, 60, 99) for v in TODOS])
    assert (_col(d, "BTC", 10, "dp"), _col(d, "BTC", 10, "np"), _col(d, "BTC", 10, "ds")) == (100.0, 1, None)


def test_2_los_dias_de_la_version_anterior_se_distinguen_y_se_rehacen(tmp_path, monkeypatch):
    """Un dia guardado con la 2 tiene el 0 falso; el .json dice su version y la siguiente corrida lo rehace."""
    arch = _dia_entero(tmp_path)
    _cobertura(arch, [(m, v, 60, 5 if m == 45 else 0) for m in (45, 46) for v in TODOS])
    salida = tmp_path / "salida"
    monkeypatch.setattr(X, "VERSION_DIA", 2)
    monkeypatch.setattr(X.Dia, "callados", lambda self, h: {("BTC", h * 60 + m): set(TODOS) for m in (45, 46) if h == H})
    _extrae(arch, salida, monkeypatch)
    meta = salida / "dias" / f"{DIA}.json"
    assert _np(salida, 45) == "0" and json.loads(meta.read_text())["version"] == 2
    monkeypatch.undo()
    assert X.VERSION_DIA == 3 and len(_extrae(arch, salida, monkeypatch)) == 1
    assert (_np(salida, 45), _np(salida, 46)) == ("", "0") and json.loads(meta.read_text())["version"] == 3
    assert _extrae(arch, salida, monkeypatch) == []
