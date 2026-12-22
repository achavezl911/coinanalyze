"""La vara sabe aprobar y suspender: un aviso tramposo sale CANDIDATA, uno al azar sale RUIDO, y S1 da cero sobre puro azar."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lib as L  # noqa: E402
import mide as M  # noqa: E402
import mide_f7 as F7  # noqa: E402

hay = pytest.mark.skipif(not L.ruta_universo("SOL", "1h").exists(), reason="falta el universo")


def _avisos(g, trampa):
    """2 % de las velas de 1h con lado al azar; con trampa, uno de cada tres mira el futuro y elige el lado que gana."""
    trozos = []
    for s in L.ACTIVOS:
        u = L.universo(s, "1h")
        j = np.flatnonzero(g.random(len(u["e"])) < 0.02)
        lado = g.choice([-1, 1], len(j))
        if trampa:
            q = (g.random(len(j)) < 0.35) & np.isfinite(u["ret"][j])
            lado[q] = np.sign(u["ret"][j][q]) + (u["ret"][j][q] == 0)
        d = M.con_desenlace(s, "1h", pd.DataFrame({"j": j, "lado": lado, "dp": 0.01}))
        d["div"] = g.random(len(d)) < 0.5 if not trampa else True
        d["ctrl"] = ~d["div"]
        if trampa:  # su control B: otras velas al azar
            j = np.flatnonzero(g.random(len(u["e"])) < 0.02)
            c = M.con_desenlace(s, "1h", pd.DataFrame({"j": j, "lado": g.choice([-1, 1], len(j)), "dp": 0.01}))
            d = pd.concat([d, c.assign(div=False, ctrl=True)])
        trozos.append(d)
    d = pd.concat(trozos, ignore_index=True)
    d["estrato"] = M.estratos(d)
    return pd.DataFrame([{"familia": "X", "variante": "x", "marco": "1h", "tramo": t, **M.resume(d, "1h", t)} for t in M.ABIERTOS])


@hay
def test_el_aviso_tramposo_sale_candidata():
    t = M.clases(_avisos(np.random.default_rng(3), True))
    assert set(t["clase"]) == {"CANDIDATA"} and (t["neto1_li"] > 0).all()


@hay
def test_los_avisos_al_azar_no_pasan():
    """20 familias al azar: ninguna deberia pasar los dos tramos a la vez."""
    g = np.random.default_rng(4)
    clases = [M.clases(_avisos(g, False))["clase"].iloc[0] for _ in range(20)]
    assert set(clases) == {"RUIDO"}


def test_persistencia_cero_sobre_un_paseo_al_azar():
    """Con velas hechas de un paseo sin memoria, la etiqueta persiste lo mismo que en sus series reflejadas."""
    g = np.random.default_rng(5)
    n = 60_000
    x = np.cumsum(g.normal(0, 1e-3, n * 15)).reshape(n, 15)
    a = np.r_[0, x[:-1, -1]]
    v = {"o": np.exp(a), "h": np.exp(np.maximum(x.max(1), a)), "l": np.exp(np.minimum(x.min(1), a)), "c": np.exp(x[:, -1]), "ok": np.ones(n, bool)}
    sel = {"t": (np.arange(n - L.HORIZONTE), np.zeros(n - L.HORIZONTE, dtype=int), 1)}
    for f in F7.F.TENDENCIAS.values():
        real = F7._persiste(f(v), sel)["t"][:, 0]
        azar = np.mean([F7._persiste(f(F7.reflejada(v, g)), sel)["t"][:, 0] for _ in range(20)], axis=0)
        assert abs(real[0] / real[2] - azar[0] / azar[2]) < 0.012


def test_la_reflejada_conserva_la_vela():
    v = {"o": np.array([10, 11, 12.0]), "h": np.array([11, 13, 12.5]), "l": np.array([9, 10.5, 11.0]), "c": np.array([11, 12, 11.5]), "ok": np.ones(3, bool)}
    for s in range(8):
        r = F7.reflejada(v, np.random.default_rng(s))
        np.testing.assert_allclose(np.log(r["h"] / r["l"]), np.log(v["h"] / v["l"]))
        np.testing.assert_allclose(np.abs(np.diff(np.log(r["c"]))), np.abs(np.diff(np.log(v["c"]))))
        assert (r["h"] >= np.maximum(r["o"], r["c"]) - 1e-12).all() and (r["l"] <= np.minimum(r["o"], r["c"]) + 1e-12).all()


def test_la_reflejada_atraviesa_un_hueco():
    """Tres velas sin dato en medio (SOL, 2022): siguen sin dato, y lo de despues vuelve a tener serie con sus mismas velas."""
    g = np.random.default_rng(6)
    c = np.exp(np.cumsum(g.normal(0, 1e-3, 400)))
    o = np.r_[1.0, c[:-1]]
    v = {"o": o, "h": np.maximum(o, c) * 1.0005, "l": np.minimum(o, c) * 0.9995, "c": c}
    for k in "ohlc":
        v[k][100:103] = np.nan
    v["ok"] = np.isfinite(c)
    r = F7.reflejada(v, np.random.default_rng(7))
    for k in "ohlc":
        assert np.isnan(r[k][100:103]).all() and np.isfinite(np.delete(r[k], [100, 101, 102])).all()
    np.testing.assert_allclose(np.log(r["h"][103:] / r["l"][103:]), np.log(v["h"][103:] / v["l"][103:]))
    np.testing.assert_allclose(abs(np.log(r["c"][103] / r["c"][99])), abs(np.log(v["c"][103] / v["c"][99])))
    for f in F7.F.TENDENCIAS.values():
        assert (f(r)[200:] != -9).any()
