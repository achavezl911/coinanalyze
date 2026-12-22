"""El tramo YA USADO (2025-07-01..2026-12-15), una sola vez y solo para lo congelado en CONGELADO.md.

Se niega a correr si su tabla ya existe. No decide nada: el tramo esta gastado por otros estudios; la confirmacion es futura (confirma.py).
"""
from __future__ import annotations

import sys
from multiprocessing import Pool

import lib as L
import mide as M
import mide_f7 as F7
import mide_f56 as F56
import numpy as np
import pandas as pd

CONGELADO = [("E", "3m"), ("E", "9m"), ("E", "15m"), ("D", "3m"), ("D", "9m")]


def main() -> None:
    if (M.AQUI / "tablas" / "usado.tsv").exists():
        sys.exit("el tramo ya usado se mira UNA vez y ya se miro")
    F7.ABIERTOS = ("usado",)
    marcos = sorted({k for _, k in CONGELADO})
    with Pool(5) as p:
        r = p.map(F7.trabajo, [(s, k) for k in marcos for s in L.ACTIVOS], chunksize=1)
    filas = [{"familia": "F7", "variante": d, "marco": k, "tramo": "usado", **F7.s1([x for x in r if x["marco"] == k], d, "usado")} for d, k in CONGELADO]
    M.ABIERTOS = ("usado",)
    c6 = next(x for x in F56._f5("3m")[0] if x["variante"] == "choch")
    filas.append({**c6, "p_s1": np.nan})
    t = pd.DataFrame(filas)
    t["p"] = t["p_s1"].fillna(t["p_mag"])
    t["holm"] = L.holm(t["p"].to_numpy())
    t["mismo_signo"] = np.sign(t["S1"].fillna(t["mag_A"])) < 0
    M.escribe(t, "usado")
    print(t.to_string())


if __name__ == "__main__":
    main()
