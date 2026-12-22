"""Las barreras al pie de la letra (mide_b24.py) y las sensibilidades del banco, sobre casos hechos a mano."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import lib as L  # noqa: E402
import mide_b24 as B24  # noqa: E402
import razon_varianzas as V  # noqa: E402
import sensibles as S  # noqa: E402


@pytest.fixture
def mercado(tmp_path, monkeypatch):
    """Cuatro dias a 100 con sigma diaria del 1 %; el dia 2 a las 12:00Z salta a 101,5 y ahi se queda."""
    (tmp_path / "base").mkdir()
    (tmp_path / "universo").mkdir()
    p = np.full(4 * 1440, 100.0)
    p[1440 + 720:] = 101.5
    for k in ("o", "h", "l", "c"):
        np.save(tmp_path / "base" / f"BTC_{k}.npy", p)
    np.save(tmp_path / "base" / "BTC_fund.npy", np.zeros(len(p)))
    np.save(tmp_path / "base" / "BTC_sigma.npy", np.full(5, 0.01))
    for m in (B, L):
        monkeypatch.setattr(m, "SALIDA", tmp_path)
    monkeypatch.setattr(L, "a_minuto", lambda f: {"2025-07-01": 4 * 1440, "2020-01-01": 0, "2024-01-01": 4 * 1440}.get(f, 4 * 1440))
    B24.base24.cache_clear()
    yield
    B24.base24.cache_clear()


def test_barreras_de_un_dia(mercado):
    B24.universo24("BTC")
    a = pd.DataFrame({"j": [28, 28, 40], "lado": [1, -1, 1]})  # avisos de 1h: entran el dia 2 a las 05:00Z (dos lados) y a las 17:00Z
    d = B24.con_desenlace24("BTC", "1h", a)
    # el largo de las 05:00Z toca +1 % en el salto; +2 % no, y vence en +1,5 %. El corto salta el stop y sale a la apertura
    assert list(d["neto1"].round(6)) == [100 - 12.5, -150 - 12.5, -12.5]
    assert list(d["neto2"].round(6)) == [150 - 12.5, -150 - 12.5, -12.5]
    assert list(d["r"].round(6)) == [1.5, -1.5, 0]  # en sigmas de UN dia
    assert list(d["mfe"].round(6)) == [1.5, 0, 0] and list(d["mae"].round(6)) == [0, 1.5, 0]
    # su control A: las 12 entradas de esa hora (cada 15 min, miercoles a viernes); solo las 4 del dia 2 ven el salto en 24 h
    assert d["r_a"].iloc[0] == pytest.approx(1.5 * 4 / 12) and d["mfe_a"].iloc[1] == pytest.approx(0)


def test_ultimo_pivote_vivo():
    h = np.array([1, 2, 3, 10, 5, 4, 3, 4, 5, 8, 5, 4, 3, 9, 11, 7, 6.0])
    v = {"h": h, "l": np.zeros(len(h)), "c": h}
    # maximos: 10 (vela 3, existe en la 6) y 8 (vela 9, existe en la 12). La 13 rompe el 8 (el ultimo); la 14 rompe el 10 (ya no lo es)
    a = pd.DataFrame({"j": [13, 14, 9], "lado": [1, 1, 1], "nace": [12, 6, 6]})
    assert list(B24.ultimo_pivote(v, a)) == [True, False, True]


def test_cerrar_en_el_primer_suceso():
    """Largo abierto en el minuto 0 a 100 que acaba en -50 pb; el primer suceso llega en el 60, a 101: cerrar gana 100 pb, 150 mas que seguir."""
    o = np.full(3000, 101.0)
    g = {"e": np.array([0, 240]), "p": np.array([100.0, 101.0]), "sal": np.array([500, 30]), "final": np.array([-50.0, 0.0]), "o": o, "fund": np.zeros(3001),
         "tramo": np.array(["ajuste", "ajuste"], dtype=object)}
    d = S._cierres(g, "BTC", np.array([60, 300]))
    assert list(d["d"]) == [pytest.approx(150)] and list(d["e"]) == [0] and bool(d["va_ganando"].iloc[0])  # el segundo ya habia salido


def test_razon_de_varianzas():
    """Un precio que va y viene no llega a ningun sitio (razon 0); uno que siempre sube un escalon, diez veces lo del azar (razon 10)."""
    for x, espera in ((np.arange(100) % 2.0, 0.0), (np.arange(100.0), 10.0)):
        u, d = V.cuadrados(x, np.full(100, 2.0))
        assert np.nanmean(u) == pytest.approx(1 / 4) and np.nansum(d[10:]) / np.nansum(u[10:]) == pytest.approx(espera)
