"""Las mismas respuestas en unidades que se leen en el movil: porcentajes de veces, porcentajes de precio y horas. No prueba nada nuevo. Escribe tablas/llano.tsv."""
from __future__ import annotations

import banco as Q
import contrastes as C
import numpy as np
import pandas as pd


def main() -> None:
    al, ct = C.lee("alertas"), C.lee("alertas_c")
    al = al[al["orden"] == 1].reset_index(drop=True)
    al["otras"] = Q.otras_largas(al)
    filas = []

    def pon(q, tr, que, x, n):
        filas.append({"pregunta": q, "tramo": tr, "que": que, "valor": x, "n": n})

    for tr in ("ajuste", "seleccion", "los dos"):
        a, c = (x[(x["tramo"] == tr) | (tr == "los dos")] for x in (al, ct))
        ao, co = (x[(x["tramo_o"] == tr) | ((tr == "los dos") & (x["tramo_o"] != ""))] for x in (al, ct))
        for lado, q in ((1, "Q1"), (-1, "Q2")):
            for et, x in (("rango", a), ("azar", c)):
                y = x[x["lado"] == lado]
                pon(q, tr, f"% de veces a favor 12 velas despues, {et}", 100 * (y["r12"] > 0).mean(), len(y))
                pon(q, tr, f"% que toca objetivo antes que stop, {et}", 100 * y["tp"].mean(), len(y))
        for et, si in (("bajo", a["vrel"] < 0), ("alto", a["vrel"] >= 0)):
            y = a[si]
            pon("Q3", tr, f"% a favor 12 velas despues, volumen {et}", 100 * (y["r12"] > 0).mean(), len(y))
            pon("Q3", tr, f"neto pb con barreras, volumen {et}", y["neto"].mean(), len(y))
        for et, x in (("rango", a), ("azar", c)):
            y = x[(x["lado"] == 1) & (x["doi"] < 0) & (x["marco"] == "1h") & np.isfinite(x["r12"])]
            pon("Q8", tr, f"movimiento medio en 12 h, sin mirar hacia donde, en %, springs con OI a la baja en 1h, {et}", 100 * (y["r12"].abs() * y["s"]).mean(), len(y))
            for k, h in (("1h", 1), ("4h", 4)):
                y = (ao if et == "rango" else co)
                y = y[(y["lado"] == 1) & (y["marco"] == k)]
                y = y[np.isfinite(y["o_gana"])]
                pon("Q9", tr, f"{k}: % que llega al otro borde en 60 velas, {et}", 100 * y["o_t_favor"].notna().mean(), len(y))
                pon("Q9", tr, f"{k}: % que llega al otro borde antes que al minimo de la mecha, {et}", 100 * y["o_gana"].mean(), len(y))
                pon("Q9", tr, f"{k}: horas medianas en llegar, {et}", h * y["o_t_favor"].median(), int(y["o_t_favor"].notna().sum()))
        y = ao[(ao["lado"] == 1) & ao["marco"].isin(Q.CORTOS) & np.isfinite(ao["o_gana"])]
        for et, si in (("venia cayendo", y["previo"] < 0), ("venia subiendo", y["previo"] >= 0)):
            z = y[si]
            pon("Q10", tr, f"% que pierde el minimo de la mecha antes que llegar al techo, {et}", 100 * ((z["o_resuelto"] == 1) & (z["o_gana"] == 0)).mean(), len(z))
        y = a[(a["lado"] == 1)]
        for et, si in (("mas largos de lo normal en las otras dos", y["otras"] == 1), ("menos", y["otras"] == 0)):
            pon("Q12", tr, f"% a favor 12 velas despues, {et}", 100 * (y.loc[si, "r12"] > 0).mean(), int(si.sum()))
        for et, si in (("contado no rompe", a["contado"] == 0), ("contado rompe", a["contado"] == 1)):
            pon("Q7", tr, f"% a favor 12 velas despues, {et}", 100 * (a.loc[si, "r12"] > 0).mean(), int(si.sum()))
    t = pd.DataFrame(filas).sort_values(["pregunta", "que", "tramo"], key=lambda s: s.str.extract(r"(\d+)$")[0].astype(int) if s.name == "pregunta" else s, kind="stable")
    C.escribe(t, "llano")
    print(t.pivot_table(index=["pregunta", "que"], columns="tramo", values=["valor", "n"], sort=False).round(1).to_string())


if __name__ == "__main__":
    main()
