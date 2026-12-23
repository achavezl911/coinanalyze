"""¿Cada cuanto dice la vara «hay algo» donde no hay nada? 40 tandas de 30 series sin efecto: parte de tandas con p < 0,05 y mejora media.

Escribe tablas/calibra.tsv. Series inventadas: no toca ningun dato de mercado.
"""
from __future__ import annotations

from multiprocessing import get_context

import construye as K
import contrastes as C
import lib as L
import numpy as np
import pandas as pd
import sintetico as T

TANDAS, SERIES, VELAS = 40, 30, 2000


def una(i: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    b = T.serie(VELAS, 10_000 + i, 0.0)
    v = L.velas(b, T.M)
    v["terc"] = np.where(np.isfinite(v["s"]), 1, 0)
    t = K.tablas(b, v, T.M, lambda d: 50_000 + 10 * i + L.DEFINICIONES.index(d), copias=20)
    col = ["a", "lado", "definicion", "m", "terc", "r12", "tp", "o_exceso", "e"]
    al = t["alertas"]
    return al.loc[al["orden"] == 1, col].assign(moneda="BTC", bloque=i), t["alertas_c"][col].assign(moneda="BTC", bloque=i)


def main() -> None:
    L.TRAMOS = {"ajuste": ("2020-01-01", "2040-01-01")}
    with get_context("fork").Pool(5) as p:
        x = p.map(una, range(TANDAS * SERIES), chunksize=5)
    filas = []
    for y in ("r12", "tp", "o_exceso"):
        for lado, nom in C.LADOS.items():
            ps, xs = [], []
            for t in range(TANDAS):
                al, ct = (pd.concat([q[k] for q in x[t * SERIES: (t + 1) * SERIES]]) for k in (0, 1))
                r = C.contra_azar(al[al["lado"] == lado], ct[ct["lado"] == lado], y)
                ps.append(r["p"])
                xs.append(r["x"])
            xs = np.array(xs)
            filas.append({"desenlace": y, "aviso": nom, "tandas": TANDAS, "falsos_5pct": np.mean(np.array(ps) < 0.05), "falsos_1pct": np.mean(np.array(ps) < 0.01),
                          "mejora_media": xs.mean(), "error": xs.std(ddof=1) / np.sqrt(TANDAS)})
    t = pd.DataFrame(filas)
    C.escribe(t, "calibra")
    print(t.to_string())


if __name__ == "__main__":
    main()
