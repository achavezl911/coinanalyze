"""Descriptivo: de donde sale que la etiqueta de tendencia dure menos que por azar. Escribe tablas/razon_varianzas.tsv.

Razon de varianzas a 10 velas: varianza del retorno de 10 velas entre 10 veces la de una. 1 = sin memoria; menos de 1 = el precio deshace parte de lo
andado; mas de 1 = sigue. Cada retorno se divide antes entre su sigma de M1, para que no manden los dias revueltos. IC 95 % por bloques de mes.
"""
from __future__ import annotations

import lib as L
import numpy as np
import pandas as pd
from mide import ABIERTOS, escribe


def cuadrados(x: np.ndarray, sh: np.ndarray, k: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """Para cada vela: cuadrado del retorno de una vela y cuadrado del de k velas entre k, los dos en unidades de sh."""
    uno, varias = np.full(len(x), np.nan), np.full(len(x), np.nan)
    uno[1:], varias[k:] = x[1:] - x[:-1], x[k:] - x[:-k]
    return (uno / sh) ** 2, (varias / sh) ** 2 / k


def main() -> None:
    filas = []
    for marco in ("3m", "9m", "15m", "1h", "4h", "8h", "1d"):
        m = L.MARCOS[marco]
        junto = {t: [] for t in ABIERTOS}
        for s in L.ACTIVOS:
            v = L.velas(L.carga(s, series=["o", "h", "l", "c", "v"]), m)
            sig = np.load(L.SALIDA / "base" / f"{s}_sigma.npy")
            x, e = np.log(v["c"]), (np.arange(len(v["c"])) + 1) * m
            u, y = cuadrados(x, L.sigma_en(sig, np.maximum(e - 10 * m, 0), m))
            for t in ABIERTOS:
                a, z = (L.a_minuto(q) for q in L.TRAMOS[t])
                q = np.flatnonzero((e - 10 * m >= a) & (e <= z) & np.isfinite(u) & np.isfinite(y))
                junto[t].append(pd.DataFrame({"b": L.bloque_de(e[q] - 1, m), "u": u[q], "d": y[q]}))
        for t in ABIERTOS:
            d = pd.concat(junto[t], ignore_index=True)
            todos, i = np.unique(d["b"], return_inverse=True)
            w = L.pesos(len(todos))
            su, sd = (np.bincount(i, d[c]) for c in "ud")
            bs = (w @ sd) / (w @ su)
            lo, hi = np.quantile(bs, [0.025, 0.975])
            filas.append({"marco": marco, "tramo": t, "n": len(d), "razon": sd.sum() / su.sum(), "li": lo, "ls": hi})
    r = pd.DataFrame(filas)
    escribe(r, "razon_varianzas")
    print(r.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
