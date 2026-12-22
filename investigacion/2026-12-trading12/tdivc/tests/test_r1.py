"""R1: se corta el dato en T, se recalcula todo y cada aviso hasta T tiene que ser identico. 20 cortes al azar por familia."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import familias as F  # noqa: E402
import lib as L  # noqa: E402
import mide_banco as B  # noqa: E402
import perfil as P  # noqa: E402

pytestmark = pytest.mark.skipif(not (L.SALIDA / "base" / "SOL_vspot3.npy").exists(), reason="falta la base de 1 min")
CORTES = 20
MARCOS_R1 = list(L.MARCOS)


def _cortes(semilla):
    """20 T al azar (al minuto) entre 2021-06 y 2026-11, cada uno con su moneda y dos marcos, que recorren todos."""
    g = np.random.default_rng(semilla)
    a, z = L.a_minuto("2021-06-01"), L.a_minuto("2026-11-10")
    for i in range(CORTES):
        yield int(g.integers(a, z)), L.ACTIVOS[i % 3], [MARCOS_R1[(2 * i) % 9], MARCOS_R1[(2 * i + 1) % 9]]


_cache = {}


def _velas(s, marco, t=None):
    if t is not None:
        return L.velas(L.carga(s, t), L.MARCOS[marco])
    if (s, marco) not in _cache:
        _cache[s, marco] = L.velas(L.carga(s), L.MARCOS[marco])
    return _cache[s, marco]


def _iguales(entero, corte, m, t):
    a = entero[(entero["j"] + 1) * m <= t].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, corte.reset_index(drop=True), check_exact=True)
    return len(a)


@pytest.mark.parametrize("fam", ["F1", "F2", "F3", "F4"])
def test_divergencias(fam):
    vistos = 0
    for t, s, marcos in _cortes(int(fam[1])):
        for marco in marcos:
            for var in F.VARIANTES[fam]:
                a = F.avisos(fam, var, _velas(s, marco), marco)
                if a is None:
                    continue
                vistos += _iguales(a, F.avisos(fam, var, _velas(s, marco, t), marco), L.MARCOS[marco], t)
    assert vistos > 1000


def test_f5_roturas_y_figuras():
    vistos = 0
    for t, s, marcos in _cortes(5):
        for marco in marcos:
            for f in (F.roturas, F.figuras):
                if f is F.figuras and L.MARCOS[marco] < 60:
                    continue
                vistos += _iguales(f(_velas(s, marco)), f(_velas(s, marco, t)), L.MARCOS[marco], t)
    assert vistos > 1000


def test_f7_tendencia():
    for t, s, marcos in _cortes(7):
        for marco in marcos:
            n = t // L.MARCOS[marco]
            for f in F.TENDENCIAS.values():
                e = f(_velas(s, marco, t))
                np.testing.assert_array_equal(f(_velas(s, marco))[:n], e)
                assert (np.abs(e) == 1).any() or marco in ("3d", "9d")


def test_m1_y_f6():
    vistos = 0
    enteros = {}
    for t, s, _ in _cortes(6):
        if s not in enteros:
            b = L.carga(s, series=["o", "h", "l", "c", "v"])
            enteros[s] = (b, L.sigma_m1(b["c"]))
        b, sig = enteros[s]
        bt = {k: x[:t] for k, x in b.items()}
        st = L.sigma_m1(bt["c"])
        np.testing.assert_array_equal(sig[: t // 1440 + 1], st)
        for per in P.VIDA:
            a, z = P.niveles(b, sig, per), P.niveles(bt, st, per)
            a = a[a["nace"] <= t].reset_index(drop=True)
            pd.testing.assert_frame_equal(a, z, check_exact=True)
            ta = P.toques(b, a["nace"].to_numpy(), a["nivel"].to_numpy(), P.VIDA[per])
            tz = P.toques(bt, z["nace"].to_numpy(), z["nivel"].to_numpy(), P.VIDA[per])
            np.testing.assert_array_equal(np.where(ta < t, ta, -1), tz)
            vistos += int((tz >= 0).sum())
    assert vistos > 1000


def test_banco_companeras_y_subidas():
    """Q1: la companera de una divergencia de BTC se sabe al cierre de la vela siguiente. Q5: la subida, a la hora en que se mira."""
    vistos = {"Q1": 0, "Q5": 0}
    a = {s: F.avisos("F2", "perp", _velas(s, "1h"), "1h") for s in L.ACTIVOS}
    btc = a["BTC"].assign(va=B.acompanadas(a["BTC"], a))
    sub = {s: B.subidas(s) for s in L.ACTIVOS}
    for t, s, _ in _cortes(8):
        c = {k: F.avisos("F2", "perp", _velas(k, "1h", t), "1h") for k in L.ACTIVOS}
        x = c["BTC"].assign(va=B.acompanadas(c["BTC"], c))
        antes, luego = btc[(btc["j"] + 2) * 60 <= t].reset_index(drop=True), x[(x["j"] + 2) * 60 <= t].reset_index(drop=True)
        pd.testing.assert_frame_equal(antes, luego, check_exact=True)
        vistos["Q1"] += len(luego)
        y = B.subidas(s, t)
        pd.testing.assert_frame_equal(sub[s][sub[s]["e"] <= t].reset_index(drop=True), y, check_exact=True)
        vistos["Q5"] += len(y)
    assert min(vistos.values()) > 1000


def test_la_prueba_sabe_suspender():
    """Control: si el aviso se fechara en el propio pivote, tres velas antes de confirmarse, el corte lo caza."""
    a = F.avisos("F4", "regular", _velas("BTC", "4h"), "4h")
    t = (int(a["p2"].iloc[500]) + 2) * 240  # T cae despues del pivote y antes de su confirmacion
    c = F.avisos("F4", "regular", _velas("BTC", "4h", t), "4h")
    _iguales(a, c, 240, t)
    with pytest.raises(AssertionError):
        _iguales(a.assign(j=a["p2"]), c.assign(j=c["p2"]), 240, t)
