"""El protocolo de confirmacion: se niega cuando debe, lee ficheros publicos como la base, y da los veredictos que dice CONGELADO.md."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import confirma as F  # noqa: E402
import contrastes as C  # noqa: E402
import lib as L  # noqa: E402


def test_se_niega_antes_de_tiempo(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["confirma.py", str(tmp_path)])
    with pytest.raises(SystemExit, match="todavia no"):
        F.main()


def test_se_niega_la_segunda_vez_y_con_otro_codigo(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["confirma.py", str(tmp_path)])
    monkeypatch.setattr(F, "FIN", "2026-12-22")
    monkeypatch.setattr(F, "SALE", tmp_path / "confirma.tsv")
    monkeypatch.setattr(F, "huella", lambda: pd.DataFrame([{"fichero": "lib.py", "sha256": "otro"}]))
    with pytest.raises(SystemExit, match="no es el que se congelo"):
        F.main()
    (tmp_path / "confirma.tsv").write_text("x")
    with pytest.raises(SystemExit, match="ya se hizo"):
        F.main()


def test_la_huella_es_la_del_codigo_que_hay():
    assert F.huella().equals(pd.read_csv(F.HUELLA, sep="\t"))


def test_el_tramo_usado_no_se_abre_dos_veces():
    import usado

    assert (C.AQUI / "tablas" / "usado.tsv").exists()
    with pytest.raises(SystemExit, match="UNA vez"):
        usado.main()


@pytest.mark.parametrize(("que", "x", "li", "ls", "holm", "sale"), [
    ("C1", 0.5, 0.2, 0.8, 0.01, "CONFIRMA"), ("C1", 0.5, 0.2, 0.8, 0.2, "INCONCLUSO"), ("C1", -0.5, -0.8, -0.2, 0.01, "REFUTA"), ("C1", 0.0, -0.18, 0.18, 1, "REFUTA"),
    ("C4", 0.1, -0.2, 0.32, 1, "REFUTA"), ("C4", 0.1, -0.2, 0.34, 1, "INCONCLUSO"),
    ("C5", -0.5, -0.8, -0.2, 0.01, "CONFIRMA"), ("C5", 0.5, 0.2, 0.8, 0.01, "REFUTA"), ("C5", 0.0, -0.3, 0.3, 1, "INCONCLUSO")])
def test_veredictos(que, x, li, ls, holm, sale):
    assert F.veredicto(que, x, li, ls, holm) == sale


@pytest.mark.skipif(not (B.SALIDA / "base").exists(), reason="sin la base de 1 min")
def test_junta_los_ficheros_nuevos(monkeypatch, tmp_path):
    """Dos semanas inventadas, una en milisegundos con cabecera y otra en microsegundos: se pegan detras de la base; con un hueco grande, se niega."""
    viejo_n, viejo_salida, fin = B.N, B.SALIDA, "2027-01-05"
    monkeypatch.setattr(B, "ACTIVOS", ["BTC"])
    monkeypatch.setattr(B, "SERIES", [*B.PERP, "fund"])
    (tmp_path / "salida").mkdir()
    (tmp_path / "salida" / "base").symlink_to(viejo_salida / "base")
    monkeypatch.setattr(B, "SALIDA", tmp_path / "salida")
    monkeypatch.setattr(B, "N", viejo_n)
    dias = pd.date_range("2026-12-22", "2027-01-04", tz="UTC")

    def escribe(d, factor, cabecera):
        t = np.arange(1440) * 60_000 + d.value // 1_000_000
        x = pd.DataFrame({"t": t * factor, "o": 10.0, "h": 12.0, "l": 9.0, "c": 11.0, "v": 5.0, "f": 0, "q": 0, "n": 1, "tb": 4.0, "tq": 0, "i": 0})
        with zipfile.ZipFile(tmp_path / f"BTCUSDT-1m-{d:%Y-%m-%d}.zip", "w") as z:
            z.writestr("a.csv", x.to_csv(index=False, header=cabecera))

    for k, d in enumerate(dias):
        escribe(d, 1000 if k % 2 else 1, not k % 2)
    F.prepara(tmp_path, fin)
    b = B.carga("BTC", series=["c", "d", "fund"])
    assert len(b["c"]) == L.a_minuto(fin) and (b["c"][viejo_n:] == 11).all() and (b["d"][viejo_n:] == 3).all()
    assert np.isnan(b["fund"][-1])  # sin fichero de funding, no se inventa un cero
    assert np.array_equal(b["c"][:viejo_n], np.load(viejo_salida / "base" / "BTC_c.npy"))
    (tmp_path / "BTCUSDT-1m-2026-12-30.zip").unlink()
    monkeypatch.setattr(B, "SALIDA", tmp_path / "salida")
    monkeypatch.setattr(B, "N", viejo_n)
    with pytest.raises(SystemExit, match="falta el"):
        F.prepara(tmp_path, fin)
