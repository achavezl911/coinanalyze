"""R1: nada mira adelante. Con los datos cortados en T, o con el futuro cambiado por ruido, todo aviso dado hasta T es identico."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import fases as F  # noqa: E402
import lib as L  # noqa: E402

pytestmark = pytest.mark.skipif(not (B.SALIDA / "base").exists(), reason="sin la base de 1 min")
SERIES = ["o", "h", "l", "c", "v"]
FIN = L.a_minuto("2025-07-01")
COLS = ["lado", "j", "a", "ext", "S", "R", "vrel", "terc", "s"]


def avisos(b: dict, m: int, familia: str) -> pd.DataFrame:
    """Avisos de la familia con todo lo que se dice en ellos; la columna `a` es la vela a cuyo cierre existen."""
    v = L.velas(b, m)
    if familia == "fases":
        f = F.rasgos_fijos(v)
        filas = [(lado, fase, int(a)) for lado, w in ((1, v), (-1, F.espejo(v))) for e in [F.maquina(w, f)] for fase in [*F.FASES, "LPS"] for a in e.loc[e[fase] >= 0, fase]]
        return pd.DataFrame(filas, columns=["lado", "fase", "a"]).sort_values(["a", "lado", "fase"], ignore_index=True)
    r, x = L.rangos(v, familia)
    e = pd.concat([L.eventos(r, x, k).assign(orden=k) for k in (1, 2, 3)])
    j, a = e["j"].to_numpy(), e["a"].to_numpy()
    e = e.assign(vrel=v["vrel"][j], terc=v["terc"][a], s=v["s"][a], j0=r["j0"].to_numpy()[e["rango"]])
    return e.drop(columns="rango").sort_values(["a", "lado", "orden"], ignore_index=True)


def ruido(b: dict, t: int, rng) -> dict:
    """El mismo pasado y un futuro inventado, de volatilidad parecida."""
    n = 60 * 24 * 60
    c = b["c"][t - 1] * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
    o = np.r_[b["c"][t - 1], c[:-1]]
    f = {"o": o, "c": c, "h": np.maximum(o, c) * 1.001, "l": np.minimum(o, c) * 0.999, "v": rng.lognormal(3, 1, n)}
    return {k: np.r_[b[k][:t], f[k]] for k in SERIES}


@pytest.fixture(scope="module")
def datos():
    return {s: B.carga(s, FIN, SERIES) for s in B.ACTIVOS}


def compara(b: dict, m: int, familia: str, todo: pd.DataFrame, t: int, rng) -> int:
    esperado = todo[(todo["a"] + 1) * m <= t].reset_index(drop=True)
    for x in ({k: b[k][:t] for k in SERIES}, ruido(b, t, rng)):
        ahora = avisos(x, m, familia)
        ahora = ahora[(ahora["a"] + 1) * m <= t].reset_index(drop=True)
        pd.testing.assert_frame_equal(esperado, ahora, check_dtype=False, rtol=1e-9)
    return len(esperado)


@pytest.mark.parametrize("familia", ["D1", "D2", "fases"])
def test_corte_en_veinte_instantes(datos, familia):
    """20 T al azar por familia, repartidos en monedas y marcos: 10 a cualquier minuto y 10 justo al cierre de un aviso."""
    rng = np.random.default_rng(L.SEMILLA)
    memo, vistos = {}, 0
    for i in range(20):
        s, marco = B.ACTIVOS[i % 3], list(L.MARCOS)[i // 3 % 3]
        m, b = L.MARCOS[marco], datos[s]
        if (s, marco) not in memo:
            memo[s, marco] = avisos(b, m, familia)
        todo = memo[s, marco]
        t = int(rng.integers(L.a_minuto("2021-06-01"), FIN)) if i % 2 or todo.empty else (int(rng.choice(todo["a"])) + 1) * m
        vistos += compara(b, m, familia, todo, t, rng)
    assert vistos > 500


def test_la_prueba_caza_a_quien_mira_una_vela_adelante(datos, monkeypatch):
    """El mismo examen a un mutante que da por confirmado el pivote una vela antes de tiempo, y a otro que usa la sigma de la vela siguiente."""
    b, rng = datos["BTC"], np.random.default_rng(1)

    def cae(familia):
        todo = avisos(b, 240, familia)
        for a in rng.choice(todo["a"].unique(), 15, replace=False):
            try:
                compara(b, 240, familia, todo, (int(a) + 1) * 240, rng)
            except (AssertionError, IndexError):
                return True
        return False

    assert not cae("D1") and not cae("D2")
    bueno = L.sigma
    monkeypatch.setattr(L, "sigma", lambda c, w=100: np.r_[bueno(c, w)[1:], bueno(c, w)[-1:]])
    assert cae("D1") and cae("D2")


def test_la_ficha_de_la_aplicacion_no_cambia_con_el_futuro():
    """La fase que app/wyckoff.py da el dia d solo usa velas hasta d: se le pasan recortadas, y se comprueba con dos dias."""
    import ficha

    a, b = ficha.lecturas("BTC", [900, 1200]), ficha.lecturas("BTC", [1200])
    pd.testing.assert_series_equal(a.iloc[1], b.iloc[0], check_names=False)
