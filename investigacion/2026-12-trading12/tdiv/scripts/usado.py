"""El tramo YA USADO (2025-07-01..2026-12-15), una sola vez y solo para lo congelado en CONGELADO.md.

Se niega a correr si su tabla ya existe. No decide nada: el tramo esta gastado por otros estudios; la confirmacion es futura (confirma.py).

`--corrige`: las mismas C1-C5 tras arreglar `reflejada()` (el hueco de SOL de 2022 dejaba sin series de azar a SOL desde entonces).
Escribe usado_corregido.tsv y deja usado.tsv, la primera mirada, como estaba. Lo congelado no cambia.
`--c7`: E en 1h, que tras el arreglo supera Holm en los dos tramos. Se congelo como C7 antes de mirar aqui; se anade a esa tabla.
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


def c7() -> None:
    t = pd.read_csv(M.AQUI / "tablas" / "usado_corregido.tsv", sep="\t")
    if (t["marco"] == "1h").any():
        sys.exit("C7 se mira UNA vez y ya se miro")
    F7.ABIERTOS = ("usado",)
    with Pool(3) as p:
        r = p.map(F7.trabajo, [(s, "1h") for s in L.ACTIVOS], chunksize=1)
    f = {"familia": "F7", "variante": "E", "marco": "1h", "tramo": "usado", **F7.s1(r, "E", "usado")}
    t = pd.concat([t, pd.DataFrame([{**f, "p": f["p_s1"], "mismo_signo": f["S1"] < 0}])], ignore_index=True)
    t["holm"] = L.holm(t["p"].to_numpy())
    M.escribe(t, "usado_corregido")
    print(t[["variante", "marco", "n", "S1", "S1_li", "S1_ls", "p", "holm"]].to_string())


def main() -> None:
    if "--c7" in sys.argv:
        return c7()
    corrige = "--corrige" in sys.argv
    if (M.AQUI / "tablas" / ("usado_corregido.tsv" if corrige else "usado.tsv")).exists():
        sys.exit("el tramo ya usado se mira UNA vez y ya se miro")
    F7.ABIERTOS = ("usado",)
    marcos = sorted({k for _, k in CONGELADO})
    with Pool(5) as p:
        r = p.map(F7.trabajo, [(s, k) for k in marcos for s in L.ACTIVOS], chunksize=1)
    filas = [{"familia": "F7", "variante": d, "marco": k, "tramo": "usado", **F7.s1([x for x in r if x["marco"] == k], d, "usado")} for d, k in CONGELADO]
    M.ABIERTOS = ("usado",)
    if corrige:  # C6 no pasa por las series reflejadas: se copia de la primera mirada
        c6 = pd.read_csv(M.AQUI / "tablas" / "usado.tsv", sep="\t").query("variante == 'choch'").iloc[0].dropna().to_dict()
    else:
        c6 = next(x for x in F56._f5("3m")[0] if x["variante"] == "choch")
    filas.append({**c6, "p_s1": np.nan})
    t = pd.DataFrame(filas)
    t["p"] = t["p_s1"].fillna(t["p_mag"])
    t["holm"] = L.holm(t["p"].to_numpy())
    t["mismo_signo"] = np.sign(t["S1"].fillna(t["mag_A"])) < 0
    M.escribe(t, "usado_corregido" if corrige else "usado")
    print(t.to_string())


if __name__ == "__main__":
    main()
