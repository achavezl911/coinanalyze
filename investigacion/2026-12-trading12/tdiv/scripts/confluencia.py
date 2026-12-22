"""EXPLORATORIO (no decide nada): la misma pareja de pivotes, contada por cuantos indicadores la desmienten, y el marco de arriba.

- `votos`: de volumen, CVD perpetuo, CVD contado, OI y RSI, cuantos divergen a la vez en la misma pareja (0 a 5; solo parejas con los cinco datos).
- `arriba`: aviso con otro del mismo lado y familia en el marco siguiente, nacido en sus 3 ultimas velas cerradas, contra el que va solo.
"""
from __future__ import annotations

from multiprocessing import Pool

import familias as F
import lib as L
import mide as M
import numpy as np
import pandas as pd

CINCO = [("F1", "vol3"), ("F2", "perp"), ("F2", "spot"), ("F3", "oi"), ("F4", "regular")]
ARRIBA = {"15m": "1h", "1h": "4h", "4h": "1d"}


def _marco(marco: str) -> tuple[list[dict], list[dict]]:
    juntos, solos = [], []
    for s in L.ACTIVOS:
        b = L.carga(s)
        v, w = L.velas(b, L.MARCOS[marco]), L.velas(b, L.MARCOS[ARRIBA[marco]])
        d = None
        for k, (fam, var) in enumerate(CINCO):
            a = F.avisos(fam, var, v, marco)
            x = a[["j", "lado", "p1", "p2", "dp", "div"]].rename(columns={"div": f"v{k}"})
            d = x if d is None else d.merge(x.drop(columns="dp"), on=["j", "lado", "p1", "p2"])
            g = F.avisos(fam, var, w, ARRIBA[marco])
            g = g[g["div"]]
            hay = {(j + q) * 2 + (y > 0) for j, y in zip(g["j"], g["lado"], strict=True) for q in (0, 1, 2)}
            a = a[a["div"]]
            m, m2 = L.MARCOS[marco], L.MARCOS[ARRIBA[marco]]
            a["arriba"] = [((j + 1) * m // m2 - 1) * 2 + (y > 0) in hay for j, y in zip(a["j"], a["lado"], strict=True)]
            solos.append(M.con_desenlace(s, marco, a).assign(familia=fam, variante=var))
        d["votos"] = d[[f"v{k}" for k in range(5)]].sum(axis=1)
        juntos.append(M.con_desenlace(s, marco, d))
    d, a = pd.concat(juntos, ignore_index=True), pd.concat(solos, ignore_index=True)
    f1, f2 = [], []
    for t in M.ABIERTOS:
        todos = L.bloques_tramo(t, L.MARCOS[marco], min(M.primer_sigma(s) for s in L.ACTIVOS))
        q = d[d["tramo"] == t]
        for n, x in q.groupby(q["votos"].clip(upper=4)):
            r, y = L.media(x["r"] - x["r_a"], x["bloque"], todos), L.media(x["neto1"], x["bloque"], todos)
            f1.append({"marco": marco, "tramo": t, "votos": "4 o 5" if n == 4 else str(n), "n": len(x), "n_ef": L.n_efectivo(x["e"], 10 * L.MARCOS[marco]),
                       "por_semana": len(x) / M.semanas(t), "dir_A": r["x"], "li": r["li"], "ls": r["ls"], "tp1": x["tp1"].mean(), "tp1_base": x["tp1_a"].mean(),
                       "neto1": y["x"], "neto1_li": y["li"], "neto1_ls": y["ls"]})
        for (fam, var), x in a[a["tramo"] == t].groupby(["familia", "variante"]):
            c, o = x[x["arriba"]], x[~x["arriba"]]
            r = L.contra_estratos(c["r"] - c["r_a"], c["bloque"], c["s"], o["r"] - o["r_a"], o["bloque"], o["s"], todos)
            y = L.media(c["neto1"], c["bloque"], todos)
            f2.append({"familia": fam, "variante": var, "marco": f"{marco}+{ARRIBA[marco]}", "tramo": t, "n": len(c), "n_ef": L.n_efectivo(c["e"], 10 * L.MARCOS[marco]),
                       "por_semana": len(c) / M.semanas(t), "dif_r": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"], "neto1": y["x"], "neto1_li": y["li"], "neto1_ls": y["ls"]})
    return f1, f2


def main() -> None:
    with Pool(3) as p:
        r = p.map(_marco, list(ARRIBA), chunksize=1)
    M.escribe(pd.DataFrame([x for a, _ in r for x in a]), "exploratorio_votos")
    M.escribe(pd.DataFrame([x for _, b in r for x in b]), "exploratorio_marco_arriba")


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
