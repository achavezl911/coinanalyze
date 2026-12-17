"""M2 · anota en HIPOTESIS.tsv las decisiones preregistradas que dependen de varias filas (no mide nada):
- S-CAL / S-CAL-VAR por horizonte: ELIMINA / NO ELIMINA / REDUCE / INCONCLUSO (regla del preregistro, seccion 2);
- M2-QL y M2-CAL: que variante quedo elegida y cuales descartadas;
- las tres filas de ventanas ambiguas a 1 min resueltas con operaciones reales (descriptivo).
Idempotente: se puede correr mas de una vez."""
import json

import pandas as pd

M2 = "/home/impl/wt-fable-investigacion/investigacion/2026-12/m2"
el = json.load(open(f"{M2}/tablas/eleccion.json"))
H = pd.read_csv(f"{M2}/HIPOTESIS.tsv", sep="\t", dtype=str, keep_default_na=False)
num = lambda s: pd.to_numeric(s, errors="coerce")  # noqa: E731
for fam in ("M2-S-CAL", "M2-S-CAL-VAR"):
    for h in ("1d", "3d", "9d"):
        g = H[(H.familia == fam) & (H.muestra == f"media {h} SELLADO")]
        m, p = g[~g.variante.str.startswith("A - ")].iloc[0], g[g.variante.str.startswith("A - ")].iloc[0]
        if num(m.ic95_inf) > -5 and num(m.ic95_sup) < 5:
            d = "ELIMINA"
        elif num(m.p_holm) < 0.05:
            d = "NO ELIMINA"
        elif num(p.p_holm) < 0.05 and num(p.valor) > 0:
            d = "REDUCE"
        else:
            d = "INCONCLUSO"
        H.loc[m.name, "decision"] = f"{d} (regla del preregistro: IC dentro de +-5 = ELIMINA)"
        print(fam, h, d)
for fam, elegida in (("M2-QL", el["sigma_var"]), ("M2-CAL", el["sigma_bar"])):
    f = H.familia == fam
    H.loc[f, "nota"] = [n.split(" || ")[0] + " || " + ("variante ELEGIDA con AS" if v == elegida else ("referencia (asistente)" if v == "A" else "variante DESCARTADA (no elegida)"))
                        for n, v in zip(H.loc[f, "nota"], H.loc[f, "variante"])]
H = H[H.familia != "M2-AMBIGUAS"]
extra = [("ETHUSDT 8h ajuste L21 (1 ventana)", "A", "TP (el +2 sigma se toca 30,0 s antes que el -1 sigma)"),
         ("ETHUSDT 8h ajuste L11 (1 ventana)", "E", "SL (el -1 sigma se toca 16,9 s antes que el +1 sigma)"),
         ("ETHUSDT 8h ajuste C11 (la misma ventana)", "E", "TP (misma vela: el corto gana)")]
k = len(H)
for mu, v, d in extra:
    k += 1
    H.loc[k] = {"id": f"M2-{k:04d}", "modulo": "m2", "familia": "M2-AMBIGUAS", "hipotesis": "ventana con las dos barreras en la misma vela de 1 min, resuelta con aggTrades",
                "variante": v, "muestra": mu, "n_efectivo": "1", "estadistico": "orden real de toque", "valor": "", "ic95_inf": "", "ic95_sup": "",
                "p_bruta": "", "p_holm": "", "decision": d, "preregistrada": "SI (descriptivo)", "nota": "por omision contaba como SL; 1 ventana de 4.839"}
H.to_csv(f"{M2}/HIPOTESIS.tsv", sep="\t", index=False)
print("filas:", len(H), "| preregistrada:", H.preregistrada.value_counts().to_dict())
