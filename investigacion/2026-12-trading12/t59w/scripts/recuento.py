"""Cuantos rangos, rupturas y alertas salen, SIN mirar ningun desenlace: lo unico que se vio antes de cerrar el preregistro."""
from __future__ import annotations

from pathlib import Path

import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga

AQUI = Path(__file__).resolve().parents[1]


def main() -> None:
    filas = []
    for s in ACTIVOS:
        b = carga(s, series=["o", "h", "l", "c", "v"])
        for marco, m in L.MARCOS.items():
            v = L.velas(b, m)
            for d in L.DEFINICIONES:
                r, x = L.rangos(v, d)
                ev = L.eventos(r, x)
                for tramo in L.TRAMOS:
                    q = (L.tramo_de((r["j0"].to_numpy() + 1) * m, 0) == tramo) & (r["terc"] > 0)
                    e = ev[(L.tramo_de((ev["a"].to_numpy() + 1) * m, L.PLAZO * m) == tramo) & (v["terc"][ev["a"]] > 0)]
                    vr = v["vrel"][e["j"]]
                    filas.append({"definicion": d, "marco": marco, "moneda": s, "tramo": tramo, "rangos": int(q.sum()),
                                  "altura_sigmas": np.median((r["dS"] + r["dR"])[q]) if q.any() else np.nan,
                                  "vida_velas": np.median((r["fin"] - r["j0"])[q]) if q.any() else np.nan,
                                  "tiempo_en_rango": float((r["fin"] - r["j0"])[q].sum() / max(1, (L.tramo_de((np.arange(len(v["c"])) + 1) * m, 0) == tramo).sum())),
                                  "ruptura_abajo": int((x["rupt"][q, 0] >= 0).sum()), "ruptura_arriba": int((x["rupt"][q, 1] >= 0).sum()),
                                  "springs": int((e["lado"] == 1).sum()), "upthrusts": int((e["lado"] == -1).sum()),
                                  "volumen_bajo": int((vr < 0).sum()), "volumen_alto": int((vr >= 0).sum()), "dobles": int(r["dobles"][q].sum())})
    t = pd.DataFrame(filas)
    (AQUI / "tablas").mkdir(exist_ok=True)
    t.to_csv(AQUI / "tablas" / "recuento.tsv", sep="\t", index=False, float_format="%.3f")
    g = t.groupby(["definicion", "marco", "tramo"], sort=False)
    r = g[["rangos", "ruptura_abajo", "ruptura_arriba", "springs", "upthrusts", "volumen_bajo", "volumen_alto", "dobles"]].sum()
    print(r.join(g[["altura_sigmas", "vida_velas", "tiempo_en_rango"]].mean().round(2)).to_string())


if __name__ == "__main__":
    main()
