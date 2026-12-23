"""Las cifras que el estudio dio en frases (no en tablas), antes y ahora: reparto de TODO el movimiento, orden de entrada, subidas de 4 h y horas con lider.

  REP_BRAZO=<brazo> frases.py subidas   cada subida de 4 h con su veredicto (la cuenta de eq.q1, guardada caso a caso) en <datos>/subidas-<brazo>.parquet
  frases.py                             tablas/FRASES.tsv y tablas/QUIEN_EMPUJA.tsv (la tabla del dueno)
"""
from __future__ import annotations

import re
import sys

import numpy as np
import pandas as pd
import rep  # antes que los modulos del estudio

# isort: split
import comun as C
import eq

MARCOS = ["1m", "5m", "15m", "1h", "4h", "1d"]
TRAMOS = ["ajuste", "seleccion", "usado"]


def subidas() -> None:
    """Se deja correr eq.q1 tal cual y se recoge la tabla de casos que el junta por dentro (pd.concat de las tres monedas)."""
    rep.instala()
    visto, junta = [], pd.concat

    def espia(x, *a, **k):
        d = junta(x, *a, **k)
        if isinstance(d, pd.DataFrame) and "caso" in d.columns:
            visto.append(d.copy())
        return d
    eq.pd.concat = espia
    try:
        eq.T[:] = []
        eq.q1()
    finally:
        eq.pd.concat = junta
    d = visto[0]
    d["tramo"] = C.tramo_de(d["e"], 240)
    d["futuros"] = 100 - d["spot"] > d["p95"]  # el barajado es simetrico: cambiar los ocho bloques da el espejo
    d[d["e"] < C.a_minuto(rep.CIEGO)].to_parquet(rep.DATOS / f"subidas-{rep.BRAZO}.parquet")


def e1(brazo: str) -> pd.DataFrame:
    """Celdas de E1 (precio medio) con el reparto de todo el movimiento y las dos ordenes de entrada, sacados de su nota."""
    de = rep.ESTUDIO / "tablas" if brazo == "antes" else rep.DATOS / "tablas" / brazo  # «antes» = lo publicado, que incluye el usado de ETH 4 h y 1 d
    d = pd.concat([pd.read_csv(de / f"{f}.tsv", sep="\t") for f in ("E1", "E1_usado")])
    d = d[d["familia"] == "E1"].copy()
    x = d["nota"].str.extract(r"R2 solo futuros ([\d.]+); solo contado ([\d.]+); juntos ([\d.]+)").astype(float)
    d["moneda"], d["marco"] = d["celda"].str.split().str[0], d["celda"].str.split().str[1]
    d["todo_futuros"], d["todo_contado"], d["todo_nadie"] = d["valor"] * x[2], (100 - d["valor"]) * x[2], 100 * (1 - x[2])
    d["futuros_primero"], d["futuros_ultimo"] = 100 * x[0] / x[2], 100 * (1 - x[1] / x[2])
    return d


def frases(brazo: str) -> dict[str, str]:
    d, s, h = e1(brazo), pd.read_parquet(rep.DATOS / f"subidas-{brazo}.parquet"), pd.read_csv(rep.DATOS / f"tablas/{brazo}/E5.tsv", sep="\t")
    n5 = pd.read_csv(rep.DATOS / f"tablas/{brazo}/E5_normal.tsv", sep="\t")
    est = pd.read_csv(rep.DATOS / f"tablas/{brazo}/E5_estados.tsv", sep="\t")

    def r(x, f="{:.0f}"):
        return f"{f.format(x.min())}-{f.format(x.max())}"
    out = {}
    dos = d  # los tres tramos, como lo publicado; ETH 4 h y 1 d ya no se leen en el usado (salieron del congelado)
    for m in C.ACTIVOS:
        out[f"parte de futuros de lo explicado, {m}, todos los marcos y tramos (%)"] = r(dos.loc[dos["moneda"] == m, "valor"])
    for k, nom in (("todo_futuros", "futuros"), ("todo_contado", "contado"), ("todo_nadie", "ninguno")):
        out[f"de todo el movimiento, {nom}, todos los marcos y tramos (%)"] = r(dos[k])
    out["parte de futuros si entra primero (%)"], out["parte de futuros si entra el ultimo (%)"] = r(dos["futuros_primero"], "{:.1f}"), r(dos["futuros_ultimo"])
    s2 = s[s["tramo"].isin(TRAMOS)]
    for nom, x in (("ajuste", s2[s2["tramo"] == "ajuste"]), ("seleccion", s2[s2["tramo"] == "seleccion"]), ("usado", s2[s2["tramo"] == "usado"]), ("los tres tramos", s2)):
        out[f"subidas de 4 h apoyadas en contado, {nom} (casos de n)"] = f"{int(x['caso'].sum())} de {len(x)}"
        out[f"subidas de 4 h con futuros claramente delante, {nom} (%)"] = f"{100 * x['futuros'].mean():.1f}"
        out[f"subidas de 4 h: parte mediana de contado y umbral, {nom} (%)"] = f"{x['spot'].median():.1f}; {x['p95'].median():.1f}"
        out[f"subidas de 4 h que habria dado el barajado, {nom} (casos)"] = f"{int(x['placebo'].sum())}"
    out["horas con lider nombrado (%)"], out["horas con lider nombrado, barajado (%)"] = r(h["valor"]), r(h["control"])
    out["lo normal de una hora con movimiento: parte mediana de futuros X (%)"] = "; ".join(f"{m} {r(n5.loc[n5['moneda'] == m, 'X_p50'])}" for m in C.ACTIVOS)
    out["horas sin empuje (%)"], out["horas en que no se distingue (%)"] = r(est["sin empuje"]), r(est["no se distingue"])
    out["horas con spot nombrado (%)"] = r(est["spot"], "{:.2f}")
    return out


def main() -> None:
    f = {b: frases(b) for b in ("antes", "nuevo", "mes90")}
    d = pd.DataFrame(f).rename_axis("frase").rename(columns={"nuevo": "ahora"}).reset_index()
    d.to_csv(rep.REP / "tablas/FRASES.tsv", sep="\t", index=False)
    print(d.to_string(max_colwidth=110))
    c = ["n", "n_ef", "valor", "li", "ls", "todo_futuros", "todo_contado", "todo_nadie"]
    k = ["moneda", "marco", "tramo"]
    t = {b: e1(b)[k + c] for b in ("antes", "nuevo", "mes90")}
    x = t["antes"].merge(t["nuevo"], on=k, how="left", suffixes=("_antes", "_ahora")).merge(t["mes90"].rename(columns={y: f"{y}_mes90" for y in c}), on=k, how="left")
    for b in t:
        b = "ahora" if b == "nuevo" else b
        x[f"li_{b}"], x[f"ls_{b}"] = x[f"li_{b}"] + 50, x[f"ls_{b}"] + 50
    for y in [y for y in x.columns if y.startswith("n_")]:
        x[y] = x[y].astype("Int64")
    x["orden"] = x["tramo"].map(TRAMOS.index) * 100 + x["moneda"].map(C.ACTIVOS.index) * 10 + x["marco"].map(MARCOS.index)
    x.sort_values("orden").drop(columns="orden").to_csv(rep.REP / "tablas/QUIEN_EMPUJA.tsv", sep="\t", index=False, float_format="%.4g")


if __name__ == "__main__":
    assert re.match(r"^(subidas)?$", " ".join(sys.argv[1:]))
    np.seterr(all="ignore")
    subidas() if sys.argv[1:] else main()
