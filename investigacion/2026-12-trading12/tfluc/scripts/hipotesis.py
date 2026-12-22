"""Junta las tablas de las mediciones en HIPOTESIS.tsv con la p de Holm (por familia y tramo), la clase y el motivo si baja. `hipotesis.py ver E1 T50-Q` imprime."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import vara as V
from comun import AQUI, TABLAS

TABLA = ["E1", "E2", "E3", "E4", "E5", "E6", "T50Q", "G1", "T58Q", "F1", "T55Q", "R"]
CUENTAN = ("preregistrado", "robustez")
CLAVE = ["familia", "hipotesis", "celda"]
# (familia, principio de la hipotesis, final de la celda) que pasa Holm y aun asi no vale: por que
BAJA = {
    ("E2", "cuota de futuros (informacion", ""): "cotas medias de 18 a 90-98: no identifica nada",
    ("E3", "vela grande", ""): "R4: quedarse con las velas grandes ya fabrica esa diferencia",
    ("G1", "GB: parte", "trasplante"): "no gana al otro control (espejo) y hacian falta los dos",
    ("T58-Q", "Q3 movimiento", ""): "R2: eran precios sin visitar hacia dias; a igual tiempo sin visitarlos no hay diferencia",
    ("F1", "magnitud", "5 % a 4 h"): "R1: a igual volatilidad previa no pasa en el ajuste",
}
DESCARTADAS = [
    ("E5", "indicador con la regla «B fuera de 0..100 = no se distingue»", "tres monedas", "un caso sintetico la hacia callar siempre; se cambio antes de medir"),
    ("T55-Q", "muro = basta con llegar a U (sin exigir que aparezca de golpe)", "tres monedas", "un nivel que oscila junto a U nacia y moria cada minuto; se cambio antes de medir"),
]


def clase_de(a, s) -> str:
    """Clase de una celda con su fila de ajuste (a) y de seleccion (s), o None si falta. Regla de preregistro/00-comun.md."""
    if a is None or s is None or min(a["n"], s["n"], a["n_ef"], s["n_ef"]) < 30:
        return "SIN CALIBRAR"
    if not (a["p_holm"] < 0.05 and s["p_holm"] < 0.05 and a["efecto"] * s["efecto"] > 0):
        return "RUIDO"
    gana = a["efecto"] > 0 and s["efecto"] > 0 and a["neto_li"] > 0 and s["neto_li"] > 0
    return "CANDIDATA" if gana else "DESCRIPTOR"


def junta() -> pd.DataFrame:
    d = pd.concat([pd.read_csv(TABLAS / f"{t}{s}.tsv", sep="\t") for t in TABLA for s in ("", "_usado") if (TABLAS / f"{t}{s}.tsv").exists()], ignore_index=True)
    d["p_holm"] = np.nan
    vale = d["estado"].isin(CUENTAN)
    for _, i in d[vale].groupby(["familia", "tramo"]).groups.items():
        d.loc[i, "p_holm"] = V.holm(d.loc[i, "p"].to_numpy())
    clase, motivo = {}, {}
    for k, g in d[vale].groupby(CLAVE):
        x = {r["tramo"]: r for _, r in g.iterrows()}
        clase[k] = clase_de(x.get("ajuste"), x.get("seleccion"))
        for (f, h, fin), por in BAJA.items():
            if clase[k] in ("DESCRIPTOR", "CANDIDATA") and k[0] == f and k[1].startswith(h) and (k[2].endswith(fin) or k[1].endswith(fin)):
                clase[k], motivo[k] = "RUIDO", por
    for nom, x in (("clase", clase), ("motivo", motivo)):
        d[nom] = [x.get(tuple(r), "") for r in d[CLAVE].itertuples(index=False)]
    return pd.concat([d, pd.DataFrame([dict(zip([*CLAVE, "motivo"], x, strict=True), estado="descartada sin medir") for x in DESCARTADAS])], ignore_index=True)


if __name__ == "__main__":
    d = junta()
    if sys.argv[1:2] == ["ver"]:
        q = d[d["familia"].isin(sys.argv[2:])]
        for r in q.itertuples():
            print(f"{r.familia}|{r.hipotesis[:70]}|{r.celda}|{r.tramo}|n {r.n} ({r.n_ef})|{r.valor:.4g} vs {r.control:.4g}|{r.efecto:+.3g} [{r.li:.3g}; {r.ls:.3g}] p {r.p:.3g} H {r.p_holm:.3g}|{r.clase} {r.motivo}|{r.nota}")
    else:
        d.to_csv(AQUI / "HIPOTESIS.tsv", sep="\t", index=False, float_format="%.6g")
        u = d.drop_duplicates(CLAVE)
        print(len(d), "filas;", len(u), "hipotesis distintas (todo lo probado);", u["estado"].value_counts().to_dict())
        for est in CUENTAN:
            print(est, u.loc[u["estado"] == est].groupby(["familia", "clase"]).size().to_dict())
