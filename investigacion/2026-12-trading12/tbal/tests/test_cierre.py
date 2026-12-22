"""El protocolo futuro esta cerrado, el registro cuadra con las tablas y los planes no cambiaron."""

import csv
import sys

import confirma
import hipotesis
import lib
import pytest


def test_confirma_se_niega_antes_de_tiempo(monkeypatch, capsys):
    escrito = []
    monkeypatch.setattr(confirma, "escribe_tsv", lambda *a, **k: escrito.append(a))
    monkeypatch.setattr(confirma, "intacto", lambda: None)
    monkeypatch.setattr(sys, "argv", ["confirma.py", "futuro"])
    confirma.main()
    assert capsys.readouterr().out.count("todavia no") == 3 and not escrito


def test_confirma_no_corre_con_otro_codigo(monkeypatch):
    monkeypatch.setattr(confirma, "sha256", lambda p: "otro")
    with pytest.raises(SystemExit, match="codigo distinto"):
        confirma.intacto()


def test_planes_intactos_y_antes_de_medir():
    with open(lib.AQUI / "PREREGISTROS.tsv", encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    assert [x["fichero"] for x in filas] == [f"preregistro/{p}.md" for p in ("D", "A", "C", "B", "CONGELADO")]
    for x in filas:
        lib.exige_preregistro(x["fichero"].split("/")[1])


def test_registro_completo():
    f = hipotesis.filas()
    with open(lib.AQUI / "HIPOTESIS.tsv", encoding="utf-8") as g:
        assert len(list(csv.DictReader(g, delimiter="\t"))) == len(f)
    assert all(x["clase"] for x in f)
    assert not [x for x in f if x["clase"] == "CANDIDATA"]
