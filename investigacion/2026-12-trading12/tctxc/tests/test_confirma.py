"""El protocolo de confirmacion: no ensena nada antes de su fecha, lee una sola vez y no pisa lo publicado."""
import csv
import os

import confirma
import congela
import pytest
from lib import DATOS, RESULTADOS

hay = pytest.mark.skipif(not os.path.exists(f"{DATOS}/m1_BTC.npz"), reason="sin rejilla de 1 minuto")


def test_congelado_no_cambia(tmp_path, monkeypatch):
    """Rehacer la tabla con los resultados publicados da la misma tabla registrada."""
    os.makedirs(tmp_path / "preregistro")
    monkeypatch.setattr(congela, "AQUI", str(tmp_path))
    congela.main()
    with open(tmp_path / "preregistro" / "CONGELADO.tsv", encoding="utf-8") as a, open(f"{confirma.AQUI}/preregistro/CONGELADO.tsv", encoding="utf-8") as b:
        assert a.read() == b.read()


def test_antes_de_la_fecha_no_dice_nada(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TCTX_SALIDA", str(tmp_path))
    monkeypatch.setattr(confirma, "SALIDA", str(tmp_path))
    monkeypatch.setattr(confirma, "LIBRO", str(tmp_path / "libro.tsv"))
    monkeypatch.setattr(confirma.sys, "argv", ["confirma.py"])
    monkeypatch.setattr(confirma, "medidas", lambda *a, **k: pytest.fail("midio antes de tiempo"))
    assert confirma.main() == 0
    dice = capsys.readouterr().out
    assert dice.count("todavia no toca") == len({c["fecha_lectura"] for c in confirma.congelado()})
    assert not os.path.exists(tmp_path / "libro.tsv")


def test_no_pisa_lo_publicado(monkeypatch):
    monkeypatch.setenv("TCTX_SALIDA", RESULTADOS)
    monkeypatch.setattr(confirma, "SALIDA", RESULTADOS)
    with pytest.raises(AssertionError):
        confirma.main()


@hay
def test_lectura_unica(tmp_path, monkeypatch):
    """La lectura entera, con el tramo ya usado haciendo de futuro: escribe su veredicto y la segunda vez no vuelve a leer."""
    cong = [c | {"fecha_lectura": "2026-12-16"} for c in confirma.congelado() if c["celda"] in ("FOMC|BTC|0..60", "C4a")]
    for k, v in (("DESDE", "2025-07-01"), ("LIBRO", str(tmp_path / "libro.tsv")), ("congelado", lambda: cong), ("SALIDA", str(tmp_path))):
        monkeypatch.setattr(confirma, k, v)
    confirma.lee(cong, "2026-12-16")
    with open(tmp_path / "libro.tsv", encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    assert [(r["celda"], r["veredicto"]) for r in filas] == [("FOMC|BTC|0..60", "CONFIRMA"), ("C4a", "CONFIRMA")]
    monkeypatch.setenv("TCTX_SALIDA", str(tmp_path))
    monkeypatch.setattr(confirma.sys, "argv", ["confirma.py"])
    monkeypatch.setattr(confirma.subprocess, "run", lambda *a, **k: pytest.fail("leyo dos veces"))
    assert confirma.main() == 0
