"""Para DISENO.md: cuantas velas hacen falta para saber el rango vivo de ahora sin recorrer toda la historia, y cuanto tarda.

«Uno vivo a la vez» depende del pasado: si se empieza a contar mas tarde, el rango vivo puede ser otro. Se compara, en 300 instantes al azar por moneda,
marco y definicion (hasta 2025-06), el rango vivo segun las ultimas N velas con el de la historia entera. Escribe tablas/coste_vivo.tsv.
"""
from __future__ import annotations

import time

import contrastes as C
import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga

CLAVES = ("o", "h", "l", "c", "v", "ok")
INSTANTES = 300


def vivo(v: dict, definicion: str) -> tuple | None:
    """(S, R) del rango que sigue vivo al acabar los datos, o None."""
    d, _ = L.rangos(v, definicion)
    if d.empty or d["motivo"].iloc[-1] != 0:
        return None
    return round(float(d["S"].iloc[-1]), 9), round(float(d["R"].iloc[-1]), 9)


def main() -> None:
    rng = np.random.default_rng(L.SEMILLA)
    filas = []
    for s in ACTIVOS:
        b = carga(s)
        for marco in ("1h", "4h", "1d"):
            m = L.MARCOS[marco]
            v = L.velas(b, m)
            tope = L.a_minuto("2025-07-01") // m
            prim = int(np.flatnonzero(np.isfinite(v["s"]))[0]) + 150
            instantes = np.sort(rng.integers(prim, tope, INSTANTES))
            for de in L.DEFINICIONES:
                d, x = L.rangos({k: a[:tope] for k, a in v.items() if len(a) == len(v["c"])}, de)
                j0, fin, mot = d["j0"].to_numpy(), d["fin"].to_numpy(), d["motivo"].to_numpy()
                verdad = []
                for t in instantes:
                    q = np.flatnonzero((j0 <= t) & ((fin > t) | (mot == 0)))
                    verdad.append((round(float(d["S"].iloc[q[-1]]), 9), round(float(d["R"].iloc[q[-1]]), 9)) if len(q) else None)
                for n in (200, 300, 500, 1000):
                    iguales, t0 = 0, time.perf_counter()
                    for t, ver in zip(instantes, verdad, strict=True):
                        w = {k: v[k][max(0, t - n + 1): t + 1] for k in CLAVES if k in v}
                        w["s"], w["terc"] = L.sigma(w["c"]), np.ones(len(w["c"]), np.int8)
                        iguales += vivo(w, de) == ver
                    filas.append({"moneda": s, "marco": marco, "definicion": de, "velas": n, "instantes": INSTANTES, "con_rango": sum(z is not None for z in verdad), "igual_pct": 100 * iguales / INSTANTES,
                                  "ms_por_calculo": 1000 * (time.perf_counter() - t0) / INSTANTES})
    t = pd.DataFrame(filas)
    C.escribe(t, "coste_vivo")
    print(t.groupby(["marco", "definicion", "velas"], sort=False)[["con_rango", "igual_pct", "ms_por_calculo"]].mean().round(2).to_string())


if __name__ == "__main__":
    main()
