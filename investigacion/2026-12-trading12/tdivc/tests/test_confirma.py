"""confirma.py: el veredicto, las negativas (antes de tiempo, dos veces, codigo tocado) y que los minutos nuevos caen en su sitio."""
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import confirma as C  # noqa: E402
import lib as L  # noqa: E402


@pytest.mark.parametrize("x, li, holm, x_b, espera", [
    (-0.04, -0.05, 0.001, np.nan, "CONFIRMA"), (-0.04, -0.05, 0.001, -0.1, "CONFIRMA"), (-0.04, -0.05, 0.001, 0.1, "INCONCLUSO"),
    (-0.03, -0.06, 0.07, np.nan, "INCONCLUSO"), (0.00, -0.01, 0.9, np.nan, "REFUTA"), (0.04, 0.02, 0.001, np.nan, "REFUTA"),
])
def test_veredicto(x, li, holm, x_b, espera):
    assert C.veredicto(x, li, holm, x_b, -0.04) == espera


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    (tmp_path / "tablas").mkdir()
    monkeypatch.setattr(C.M, "AQUI", tmp_path)
    monkeypatch.setattr(C, "HUELLA", tmp_path / "tablas" / "confirma_huella.tsv")
    C.M.escribe(C.huella(), "confirma_huella")
    return tmp_path


def _corre(monkeypatch, *a):
    monkeypatch.setattr(sys, "argv", ["confirma.py", *a])
    with pytest.raises(SystemExit) as e:
        C.main()
    return str(e.value)


def test_se_niega_antes_de_tiempo(carpeta, monkeypatch):
    monkeypatch.setitem(C.CIERRES, "1", ("2999-01-01", C.CONGELADO[:5]))
    assert "todavia no" in _corre(monkeypatch, "1", "x.csv")


def test_se_niega_la_segunda_vez(carpeta, monkeypatch):
    (carpeta / "tablas" / "confirma_1.tsv").write_text("ya")
    assert "UNA vez" in _corre(monkeypatch, "1", "x.csv")


def test_se_niega_con_el_codigo_tocado(carpeta, monkeypatch):
    h = C.huella()
    h.loc[0, "sha256"] = "0" * 64
    C.M.escribe(h, "confirma_huella")
    assert "no es el que se congelo" in _corre(monkeypatch, "1", "x.csv")


def _fichero(viejo, desde, hasta, quita=0):
    i = np.arange(L.a_minuto(desde), L.a_minuto(hasta))[quita:]
    d = {k: np.load(viejo / "base" / f"SOL_{k}.npy", mmap_mode="r")[i] for k in "ohlcv"}
    return pd.DataFrame({"simbolo": "SOL", "ts": L.a_fecha(i), **d})


@pytest.mark.skipif(not (B.SALIDA / "base" / "SOL_c.npy").exists(), reason="falta la base")
def test_los_minutos_nuevos_caen_en_su_sitio(tmp_path, monkeypatch):
    """Se borra la ultima semana de la base, se vuelve a dar como fichero nuevo y sale la misma base y la misma sigma."""
    viejo = B.SALIDA
    monkeypatch.setattr(C, "CALIENTA", "2026-12-09")
    monkeypatch.setattr(L, "ACTIVOS", ["SOL"])
    corta = tmp_path / "corta"
    (corta / "base").mkdir(parents=True)
    for k in ("o", "h", "l", "c", "v", "fund"):
        np.save(corta / "base" / f"SOL_{k}.npy", np.load(viejo / "base" / f"SOL_{k}.npy", mmap_mode="r")[: L.a_minuto("2026-12-09")])
    monkeypatch.setattr(B, "SALIDA", corta)
    monkeypatch.setattr(L, "SALIDA", corta)
    ruta = tmp_path / "nuevo.parquet"
    _fichero(viejo, "2026-12-08", "2026-12-16").to_parquet(ruta)
    C.prepara(C.lee(ruta), "2026-12-16")
    for k in "ohlcv":
        np.testing.assert_array_equal(np.load(corta / "confirma" / "base" / f"SOL_{k}.npy"), np.load(viejo / "base" / f"SOL_{k}.npy"))
    np.testing.assert_array_equal(np.load(corta / "confirma" / "base" / "SOL_sigma.npy"), np.load(viejo / "base" / "SOL_sigma.npy"))
    monkeypatch.setattr(B, "SALIDA", corta)
    _fichero(viejo, "2026-12-09", "2026-12-16", quita=60).to_parquet(ruta)
    with pytest.raises(SystemExit, match="falta el 0.60 %"):
        C.prepara(C.lee(ruta), "2026-12-16")
    shutil.rmtree(tmp_path)
