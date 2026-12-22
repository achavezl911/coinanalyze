"""Los avisos de T52: iguales a los del repositorio donde ya existen, y a mano donde son nuevos."""
from __future__ import annotations

import ast
import importlib.util
import sys
from math import isclose
from pathlib import Path

import cambios as K
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[4]


def funciones(ruta: str, nombres: list[str], **extra) -> dict:
    """Las funciones puras de un modulo del repositorio, sin importar el modulo (que pide la base)."""
    arbol = ast.parse((RAIZ / ruta).read_text())
    cuerpo = [n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name in nombres]
    assert len(cuerpo) == len(nombres)
    for n in cuerpo:
        n.returns, n.decorator_list = None, []
        for a in n.args.args:
            a.annotation = None
    mod = {"as_float": lambda x: None if x is None else float(x), **extra}
    exec(compile(ast.Module(cuerpo, []), ruta, "exec"), mod)
    return mod


def paseo(n: int, seed: int, vol: float = 0.0006) -> dict:
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(vol * rng.standard_t(4, n)))
    o = np.r_[100, c[:-1]]
    ruido = vol * 50 * np.abs(rng.standard_normal(n))
    v = np.exp(rng.standard_normal(n))
    d = v * np.clip(0.5 * np.sign(c - o) * rng.random(n) + 0.3 * rng.standard_normal(n), -1, 1)
    return {"o": o, "c": c, "h": np.maximum(o, c) + ruido, "l": np.minimum(o, c) - ruido, "v": v, "dperp": d, "dspot": rng.standard_normal(n), "vspot": np.full(n, 3.0)}


def test_rafaga_es_la_del_centinela():
    spec = importlib.util.spec_from_file_location("rafagas", RAIZ / "app" / "rafagas.py")
    rf = importlib.util.module_from_spec(spec)
    sys.modules["rafagas"] = rf
    spec.loader.exec_module(rf)
    b = paseo(20_000, 5)
    for k, i in enumerate(range(400, 20_000, 37)):  # empujones de 5 min: mas fuertes unos que otros, a los dos lados
        s = 1 if k % 2 else -1
        b["c"][i:] *= 1 + s * 0.002 * (1 + k % 5)
        b["v"][i - 4: i + 1] *= 1 + k % 7
        b["dperp"][i - 4: i + 1] = s * b["v"][i - 4: i + 1] * 0.1 * (k % 6)
    se = rf.Serie(0, list(b["c"]), list(b["h"]), list(b["l"]), list((b["v"] + b["dperp"]) / 2), list((b["v"] - b["dperp"]) / 2))
    suya = rf.detecta(se, rf.Umbrales(W=5, Z=4.0, M=2.0, D=0.25, G=0.5))
    mia = K.rafaga(b)
    assert len(suya) > 5 and [(e - 1, s) for e, s in zip(mia["e"], mia["lado"], strict=True)] == suya


def test_patron_es_el_de_la_mesa():
    f = funciones("app/scalp_logic.py", ["_pivot_structure"])["_pivot_structure"]
    b = paseo(60 * 400, 7)
    v = K.C.velas(b, 60, ("h", "l", "c"))
    mio = K.patron(v)
    dic = {"HH/HL": 1, "LH/LL": -1, "mixta": 0, None: 0}
    suyo = [dic[f(list(v["h"][: j + 1]), list(v["l"][: j + 1]))] for j in range(len(v["c"]))]
    assert set(suyo) == {1, 0, -1} and list(mio) == suyo


def test_lectura_pasiva_es_la_de_la_mesa():
    f = funciones("app/scalp_logic.py", ["_classify_passive"], ABSORPTION_MIN_RATIO=0.10)["_classify_passive"]
    rng = np.random.default_rng(2)
    n = 3000
    vol, d = rng.random(n) + 0.5, 0.4 * rng.standard_normal(n)
    mueve, con, p, atr = 0.5 * rng.standard_normal(n), rng.standard_normal(n), 100 + rng.standard_normal(n), np.where(rng.random(n) < 0.1, np.nan, rng.random(n))
    val, vah = np.full(n, 99.5), np.full(n, 100.5)
    mio = K.lectura_pasiva(d, vol, mueve, con, p, val, vah, atr)
    dic = {"reacumulacion_silenciosa": 1, "redistribucion_silenciosa": -1, "neutral": 0}
    for i in range(n):
        lugar = "alto_valor" if p[i] >= 100.5 else "bajo_valor" if p[i] <= 99.5 else "en_valor"
        assert dic[f(d[i], vol[i], mueve[i], con[i], lugar, None if np.isnan(atr[i]) else atr[i])[1]] == mio[i]
    assert {-1, 0, 1} == set(mio)


def test_confirma_y_giros():
    crudo = np.array([1, 1, 0, -1, 0, -1, -1, 1, -1, 1, 1])
    est = K.confirma(crudo, 2)
    assert list(est) == [0, 1, 1, 1, 1, 1, -1, -1, -1, -1, 1]  # el 0 corta la cuenta y no cambia el estado
    g = K.giros(est, np.arange(11) * 10, True)
    assert g.values.tolist() == [[60, -1, -1], [100, 1, 1]]  # el primer estado no es un cambio


def test_dispara_no_repite_hasta_rearmar():
    z = np.array([0, 5, 6, 1, 5, 1, -4.5, np.nan])
    e = np.arange(8) * 100
    assert K.dispara(z, e, 4, 2, 250, True)["e"].tolist() == [100, 600]  # a los 300 aun callaba; en 500 se rearma


def test_funding_signo_con_banda():
    p = pd.DataFrame({"i": np.arange(7) * 480, "f8": [1e-4, 5e-6, -5e-6, 1e-4, -2e-5, 5e-6, 2e-5]})
    assert K.funding_signo(p).values.tolist() == [[4 * 480 + 1, -1, 0], [6 * 480 + 1, 1, 0]]


def test_area_de_valor_a_mano():
    # 1440 minutos: 1000 a 100, 300 a 101 y 140 a 110. El 70 % (1008) pide el cubo de 100 y crecer hasta el de 101
    pr = np.r_[np.full(1000, 100.0), np.full(300, 101.0), np.full(140, 110.0)]
    b = {"h": pr, "l": pr, "c": pr, "v": np.ones(1440)}
    lo, hi = K.area_de_valor(b, np.array([1440]))
    assert isclose(lo[0], 100) and isclose(hi[0], 101.2)  # cubos de 0,2: el 101 cae en [101; 101,2)


def test_rango_nace_y_rompe():
    n = 1440 + 600
    c = np.full(n, 100.0)
    c[::2] = 100.5
    c[1440 + 130:] = 102
    b = {"c": c, "h": c + 0.1, "l": c - 0.1}
    r = K.rangos(b, np.array([0.02, 0.02]))
    assert r["nace"].tolist()[0] == 1440 and r["muere"][0] == 1440 + 180 and r["rompe"][0] == 1
    assert isclose(r["hi"][0], 100.6)
    assert K.en_rango(r, np.array([1439, 1440, 1619, 1620])).tolist()[:3] == [-1, 0, 0]
