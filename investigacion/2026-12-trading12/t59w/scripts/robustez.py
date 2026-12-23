"""¿Cuanto depende la mejora de la suerte del sorteo del control? Cinco sorteos mas de los rangos al azar, con otras semillas. No decide."""
from __future__ import annotations

from multiprocessing import get_context

import construye as K
import contrastes as C
import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga

SORTEOS = 5


def trabajo(x: tuple[str, str]) -> pd.DataFrame:
    """Solo los controles: para cada sorteo, las alertas de los rangos trasplantados con su r12."""
    s, marco = x
    m = L.MARCOS[marco]
    b = carga(s, series=["o", "h", "l", "c", "v"])
    v = L.velas(b, m)
    p = np.r_[b["o"], np.nan][np.minimum((np.arange(len(v["c"])) + 1) * m, len(b["o"]))]
    with np.errstate(all="ignore"):
        r12 = np.log(np.r_[v["c"][L.PLAZO:], np.full(L.PLAZO, np.nan)] / p) / v["s"]
    trozos = []
    for d in L.DEFINICIONES:
        r, _ = L.rangos(v, d)
        for k in range(1, SORTEOS + 1):
            t = L.trasplanta(v, r, m, K.COPIAS, K.semilla(s, marco, d) + 1000 * k)
            e = L.eventos(t, L.vida(v, t["j0"], t["S"], t["R"]))
            a, lado = e["a"].to_numpy(), e["lado"].to_numpy()
            en = (a + 1) * m
            trozos.append(pd.DataFrame({"definicion": d, "sorteo": k, "lado": lado, "m": m, "e": en, "terc": v["terc"][a], "r12": lado * r12[a], "tramo": L.tramo_de(en, L.PLAZO * m), "mes": L.bloque_de(en, 1)}))
    t = pd.concat(trozos)
    return t[(t["terc"] > 0) & t["tramo"].isin(["ajuste", "seleccion"])].assign(moneda=s, marco=marco)


def main() -> None:
    al = C.lee("alertas")
    al = al[al["orden"] == 1]
    with get_context("fork").Pool(5) as p:
        ct = pd.concat(p.map(trabajo, [(s, k) for k in L.MARCOS for s in ACTIVOS], chunksize=1), ignore_index=True)
    filas = []
    for nom, f in (("Q1 springs agrupados", lambda x: x[x["lado"] == 1]), ("Q2 upthrusts agrupados", lambda x: x[x["lado"] == -1]),
                   ("D1 1h upthrust", lambda x: x[(x["lado"] == -1) & (x["definicion"] == "D1") & (x["marco"] == "1h")]),
                   ("D2 4h spring", lambda x: x[(x["lado"] == 1) & (x["definicion"] == "D2") & (x["marco"] == "4h")])):
        for tr in ("ajuste", "seleccion"):
            a = f(al[al["tramo"] == tr])
            r = [C.contra_azar(a, f(ct[(ct["tramo"] == tr) & (ct["sorteo"] == k)]), "r12", "mes") for k in range(1, SORTEOS + 1)]
            filas.append({"que": nom, "tramo": tr, "n": len(a), "mejora_min": min(q["x"] for q in r), "mejora_media": np.mean([q["x"] for q in r]), "mejora_max": max(q["x"] for q in r),
                          "p_min": min(q["p"] for q in r), "p_max": max(q["p"] for q in r)})
    t = pd.DataFrame(filas)
    C.escribe(t, "robustez")
    print(t.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
