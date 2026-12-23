"""Las zonas de liquidacion no se repiten (fuera del encargo), pero leen el OI: aqui se cuenta en cuantas horas la zona GC sale en otro sitio.

`zonas_cambian.py calcula` con REP_BRAZO=antes y =nuevo guarda <datos>/gc-<brazo>-<moneda>.parquet; sin argumentos, tablas/ZONAS.tsv.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import rep  # antes que los modulos del estudio

# isort: split
import comun as C
import zonas as Z


def main() -> None:
    if sys.argv[1:] == ["calcula"]:
        for s in C.ACTIVOS:
            Z.zonas_gc(s).to_parquet(rep.DATOS / f"gc-{rep.BRAZO}-{s}.parquet")
            print(s, "hecho", flush=True)
        return
    filas = []
    for s in C.ACTIVOS:
        a, b = (pd.read_parquet(rep.DATOS / f"gc-{k}-{s}.parquet").set_index("e") for k in ("antes", "nuevo"))
        m = a.join(b, how="outer", lsuffix="_a", rsuffix="_b")
        otra = np.zeros(len(m), bool)
        for k in ("abajo", "arriba"):
            otra |= ~np.isclose(m[k + "_a"], m[k + "_b"], rtol=0, atol=1e-9, equal_nan=True)
        e = m.index.to_numpy()
        for t, (d, f) in C.TRAMOS.items():
            q = (e >= C.a_minuto(d)) & (e < min(C.a_minuto(f), C.a_minuto(rep.CIEGO)))
            dias = pd.unique(C.a_fecha(e[q & otra]).strftime("%Y-%m-%d"))
            filas.append({"moneda": s, "tramo": t, "horas": int(q.sum()), "horas_con_otra_zona": int((q & otra).sum()), "%": 100 * float(otra[q].mean()), "dias": len(dias), "primeros_dias": " ".join(dias[:6])})
    d = pd.DataFrame(filas)
    d.to_csv(rep.REP / "tablas/ZONAS.tsv", sep="\t", index=False, float_format="%.3g")
    print(d.to_string())


if __name__ == "__main__":
    main()
