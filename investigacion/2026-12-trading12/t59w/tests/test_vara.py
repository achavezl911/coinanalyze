"""La vara mide lo que dice: encuentra un efecto plantado de tamano conocido y no encuentra nada donde no lo hay."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import construye as K  # noqa: E402
import contrastes as C  # noqa: E402
import lib as L  # noqa: E402
import sintetico as T  # noqa: E402

SERIES, VELAS, DELTA = 60, 2000, 1.5


@pytest.fixture(scope="module")
def sin_calendario():
    """Las series inventadas no tienen fecha: un solo tramo y el tercil sin esperar 90 dias."""
    viejo = L.TRAMOS
    L.TRAMOS = {"ajuste": ("2020-01-01", "2040-01-01")}
    yield
    L.TRAMOS = viejo


def mide(series: list[dict], m: int) -> dict[int, dict]:
    """r12 del primer spring y del primer upthrust menos el rango al azar, con cada serie como un bloque."""
    al, ct = [], []
    for i, b in enumerate(series):
        v = L.velas(b, m)
        v["terc"] = np.where(np.isfinite(v["s"]), 1, 0)
        t = K.tablas(b, v, m, lambda d, i=i: 1000 * i + L.DEFINICIONES.index(d), copias=30)
        for x, y in ((al, "alertas"), (ct, "alertas_c")):
            x.append(t[y].assign(moneda="BTC", bloque=i))
    al, ct = pd.concat(al), pd.concat(ct)
    al = al[al["orden"] == 1]
    return {lado: C.contra_azar(al[al["lado"] == lado], ct[ct["lado"] == lado], "r12") for lado in (1, -1)}


def test_encuentra_el_efecto_plantado(sin_calendario):
    r = mide([T.serie(VELAS, 100 + i, DELTA) for i in range(SERIES)], T.M)
    print(r)
    assert r[1]["p"] < 0.01 and r[1]["li"] < DELTA < r[1]["ls"] + 0.35  # el control se contamina algo: sus springs pisan los plantados
    assert abs(r[1]["x"] - DELTA) < 0.5
    assert r[-1]["p"] > 0.01  # en los upthrusts no se planto nada


def test_no_encuentra_nada_donde_no_lo_hay(sin_calendario):
    r = mide([T.serie(VELAS, 500 + i, 0.0) for i in range(SERIES)], T.M)
    print(r)
    for lado in (1, -1):
        assert r[lado]["n"] > 200 and r[lado]["p"] > 0.01 and abs(r[lado]["x"]) < 0.45


@pytest.mark.skipif(not (B.SALIDA / "base").exists(), reason="sin la base de 1 min")
def test_precio_real_barajado_por_bloques(sin_calendario):
    """Velas de 1h de BTC y ETH (2021-2022) barajadas por bloques de 12: los rangos que salen no significan nada."""
    a, z = L.a_minuto("2021-01-01"), L.a_minuto("2023-01-01")
    series = []
    for s in ("BTC", "ETH"):
        b = {k: x[a:z] for k, x in B.carga(s, series=["o", "h", "l", "c", "v", "d"]).items()}
        series += [T.baraja(b, 60, 12, 7 + i) for i in range(6)]
    r = mide(series, 60)
    print(r)
    for lado in (1, -1):
        assert r[lado]["n"] > 200 and r[lado]["p"] > 0.01 and abs(r[lado]["x"]) < 0.45


def test_baraja_conserva_las_velas_por_dentro():
    rng = np.random.default_rng(3)
    b = T.a_base(T.camino(240, rng), rng)
    x = T.baraja(b, T.M, 12, 1)
    ant = lambda q: np.r_[q["o"][0], q["c"][:-1]]  # noqa: E731
    assert np.allclose(np.sort(np.log(x["c"] / ant(x))), np.sort(np.log(b["c"] / ant(b))))
    assert (x["h"] >= np.maximum(x["o"], x["c"]) - 1e-9).all() and (x["l"] <= np.minimum(x["o"], x["c"]) + 1e-9).all()
