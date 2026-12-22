"""La tendencia de cada marco para las demas tareas, y cuanto se movio ya el precio cuando un pivote se confirma.

- /datos/investigacion/trading12/tdivc/tendencia/<moneda>_<marco>.parquet: una fila por vela cerrada: conocido_ts (UTC), E, D (+1, 0, -1; nulo sin dato).
- tablas/retraso_pivote.tsv: horas y recorrido (%) entre el extremo y la hora del aviso, por marco (ajuste y seleccion).
"""
from __future__ import annotations

import familias as F
import lib as L
import numpy as np
import pandas as pd
from mide import escribe


def main() -> None:
    (L.SALIDA / "tendencia").mkdir(exist_ok=True)
    filas = []
    fin = L.a_minuto(L.TRAMOS["seleccion"][1])
    for marco, m in L.MARCOS.items():
        x = []
        for s in L.ACTIVOS:
            v = L.velas(L.carga(s, series=["o", "h", "l", "c", "v"]), m)
            cierre = (np.arange(len(v["c"])) + 1) * m
            d = pd.DataFrame({"conocido_ts": L.a_fecha(cierre), "cierre": v["c"]})
            for k, f in F.TENDENCIAS.items():
                e = f(v)
                d[k] = pd.array(np.where(e == -9, 0, e), dtype="Int8")
                d.loc[e == -9, k] = pd.NA
            d.to_parquet(L.SALIDA / "tendencia" / f"{s}_{marco}.parquet", index=False)
            for y in (v["h"], -v["l"]):
                p = L.pivotes(y)
                p = p[(p + L.K + 1) * m <= fin]
                x.append(np.log(np.abs(y[p]) / v["c"][p + L.K]) * np.where(y[p] > 0, 1, -1))
        x = np.concatenate(x)
        filas.append({"marco": marco, "pivotes": len(x), "horas_hasta_el_aviso": (L.K * m) / 60, "recorrido_pct_mediana": 100 * np.median(x),
                      "recorrido_pct_p90": 100 * np.quantile(x, 0.9)})
    escribe(pd.DataFrame(filas), "retraso_pivote")
    print(pd.DataFrame(filas).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
