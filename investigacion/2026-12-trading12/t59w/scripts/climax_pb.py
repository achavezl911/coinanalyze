"""EXPLORATORIO: si tras un climax de 1h el precio sigue, ¿deja algo seguirlo 12 velas SIN barreras? En pb, solo ajuste y seleccion. Escribe tablas/climax_pb.tsv.

Va aparte de climax.py porque aquel fichero esta congelado en confirma_huella.tsv.
"""
from __future__ import annotations

import climax as X
import contrastes as C
import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS


def main() -> None:
    fin = L.a_minuto(L.TRAMOS["seleccion"][1])
    t = pd.concat([X.casos(s, "1h", fin) for s in ACTIVOS])
    t = t[t["tipo"] == "climax"]
    t["pb"] = -t["r12"] * t["s"] * 1e4  # seguir el movimiento: lo contrario de girar
    al = C.lee("alertas", ("1h",))
    al = al[(al["orden"] == 1) & (al["definicion"] == "D1") & (al["lado"] == -1)].assign(pb=lambda d: d["r12"] * d["s"] * 1e4)
    filas = []
    for que, d, partes in (("seguir tras un climax", t, [("los dos", None), ("venta", 1), ("compra", -1)]), ("corto tras upthrust D1", al, [("todos", None)])):
        for tr in ("ajuste", "seleccion"):
            for nom, lado in partes:
                for s in ("las tres", *ACTIVOS):
                    q = d[(d["tramo"] == tr) & ((d["lado"] == lado) | (lado is None)) & ((d["moneda"] == s) | (s == "las tres"))]
                    x = L.media(q["pb"], q["mes"], np.unique(q["mes"]))
                    filas.append({"que": que, "lado": nom, "tramo": tr, "moneda": s, "n": x["n"], "bruto_pb": x["x"], "li": x["li"], "ls": x["ls"], "p": x["p"], "mediana_pb": q["pb"].median(),
                                  "neto_pb_sin_funding": x["x"] - L.COSTE, "sin_el_5pct_mejor": q["pb"].sort_values().iloc[: int(0.95 * len(q))].mean(), "acierta": (q["pb"] > 0).mean()})
    r = pd.DataFrame(filas)
    C.escribe(r, "climax_pb")
    print(r.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
