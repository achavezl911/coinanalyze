"""Antes y ahora, celda a celda, con su clase. Junta las tablas de cada brazo con las que no se repiten y usa la regla de clases del estudio.

  compara.py clases   HIPOTESIS.tsv, tablas/ANTES_AHORA.tsv y tablas/CAMBIAN.tsv
  compara.py congela  ademas reescribe ../tfluc/preregistro/CONGELADO.tsv con lo que sigue siendo DESCRIPTOR (regla en preregistro/REP1.md)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rep  # antes que los modulos del estudio

# isort: split
import hipotesis as H

CLAVE = ["familia", "hipotesis", "celda"]
CIFRAS = ["n", "n_ef", "valor", "control", "efecto", "li", "ls", "p", "p_holm", "neto", "neto_li", "neto_ls", "clase", "nota"]
SIN_HOLM = [k for k in CIFRAS[:-2] if k != "p_holm"]
ENTERAS = ["E1", "E3", "E4", "E5", "T50Q"]
PARTE = {"R": lambda d: d["familia"] == "R4", "T55Q": lambda d: d["hipotesis"].str.startswith(("Q1", "Q4"))}
SUELTAS = {"E5_estados": ["moneda", "tramo"], "E5_normal": ["moneda", "tramo"], "T50Q3_sesiones": ["tramo", "moneda", "grupo"]}
PUB = rep.ESTUDIO / "tablas"
MOTIVO = {"E2": "rejillas de 1 s hechas de los ficheros mensuales, no de la cinta", "E6": "captura propia", "R3": "rejillas de 1 s hechas de los ficheros mensuales, no de la cinta",
          "F1": "velas y profundidad publicadas y funding de BTC: identicos", "F2": "velas y profundidad publicadas: identicas", "R1": "velas y profundidad publicadas: identicas",
          "G1": "zonas: fuera del encargo; cuanto cambian, en tablas/ZONAS.tsv", "T58-Q": "zonas: fuera del encargo; cuanto cambian, en tablas/ZONAS.tsv", "R2": "zonas: fuera del encargo; cuanto cambian, en tablas/ZONAS.tsv",
          "T55-Q": "Q2: velas, profundidad y funding de BTC identicos; Q3 y Q5: libro propio"}


def junta(brazo: str) -> pd.DataFrame:
    """Todas las filas del estudio con las repetidas cambiadas por las de este brazo, ya con Holm y clase."""
    mio, d = rep.DATOS / f"tablas{rep.VUELTA}" / brazo, rep.DATOS / f"tablas{rep.VUELTA}" / f"junto-{brazo}"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for f in PUB.glob("*.tsv"):
        shutil.copy(f, d / f.name)
    for t in ENTERAS:
        for suf in ("", "_usado"):
            if (mio / f"{t}{suf}.tsv").exists():
                shutil.copy(mio / f"{t}{suf}.tsv", d / f"{t}{suf}.tsv")
            elif suf and (d / f"{t}{suf}.tsv").exists():
                (d / f"{t}{suf}.tsv").unlink()  # tramo usado todavia sin repetir
    for t, q in PARTE.items():
        v, n = pd.read_csv(d / f"{t}.tsv", sep="\t"), pd.read_csv(mio / f"{t}.tsv", sep="\t")
        pd.concat([v[~q(v)], n], ignore_index=True).to_csv(d / f"{t}.tsv", sep="\t", index=False)
    H.TABLAS = Path(d)
    return sin_cifra(H.junta())


def sin_cifra(d: pd.DataFrame) -> pd.DataFrame:
    """Enmienda 1: una celda que sale SIN CIFRA en ajuste o seleccion es SIN CALIBRAR («sin ajuste/seleccion», 00-comun.md). `clase_de` la llama
    RUIDO porque una p vacia no es < 0,05; no se habia visto porque la cinta de antes no dejaba ninguna asi. Lo que dice el programa queda en `clase_programa`."""
    d["clase_programa"] = d["clase"]
    q = d["estado"].isin(H.CUENTAN) & d["tramo"].isin(["ajuste", "seleccion"]) & d["efecto"].isna()
    vacias = set(d.loc[q, CLAVE].itertuples(index=False, name=None))
    es = np.array([tuple(r) in vacias for r in d[CLAVE].itertuples(index=False)]) & (d["clase"] != "").to_numpy()
    d.loc[es, "clase"], d.loc[es, "motivo"] = "SIN CALIBRAR", "sin cifra: un mes con una sola vela valida no se puede tipificar"
    r4 = (d["familia"] == "R4") & (d["clase"] == "DESCRIPTOR")
    d.loc[r4, "motivo"] = "prueba de robustez: no crea clase ni se congela; signo contrario al de E3"
    return d


def se_repite(d: pd.DataFrame) -> np.ndarray:
    f, h = d["familia"], d["hipotesis"].fillna("")
    return (f.isin(["E1", "E1-sens", "E3", "E4", "E5", "T50-Q", "R4"]) | ((f == "T55-Q") & h.str.startswith(("Q1", "Q4")))).to_numpy() & (d["estado"] != "descartada sin medir").to_numpy()


def todo_lo_probado(n: pd.DataFrame, m: pd.DataFrame) -> pd.DataFrame:
    """Lo repetido en el brazo que decide, en `mes90`, con el OI como se leia antes, y lo exploratorio de la enmienda. Lo que no se repitio esta en ../tfluc/HIPOTESIS.tsv."""
    foto = pd.concat([pd.read_csv(rep.DATOS / f"tablas{rep.VUELTA}/foto/{t}.tsv", sep="\t") for t in ("T50Q", "T55Q")])
    s = pd.read_csv(rep.REP / "tablas/SIN_CIFRA.tsv", sep="\t").query("cuenta != 'como el programa' and meses_de_una_vela.notna()")
    s = pd.DataFrame({"familia": "E1", "hipotesis": "parte de futuros menos 50, sin los meses de una sola vela", "celda": s["celda"], "tramo": "ajuste", "n": s["n"], "n_ef": s["semanas"],
                      "valor": s["parte"], "control": 50.0, "efecto": s["efecto"], "li": s["li"], "ls": s["ls"], "p": s["p"], "unidad": "puntos de %"})
    q = pd.read_csv(rep.REP / "tablas/Q1_EXACTO.tsv", sep="\t").query("cinta == 'nuevo'")
    q = pd.DataFrame({"familia": "T50-Q", "hipotesis": "Q1 con el valor exacto del barajado (13 de 256)", "celda": "tres monedas", "tramo": q["tramo"], "n": q["n"], "valor": 100 * q["casos"] / q["n"],
                      "control": q["sorteo_exacto_%"], "efecto": q["efecto_exacto"], "li": q["li"], "ls": q["ls"], "unidad": "puntos de %"})
    partes = [n[se_repite(n)].assign(brazo="nuevo (decide)"), m[se_repite(m)].assign(brazo="mes90 (al lado)"), foto.assign(brazo="foto (OI como antes)", estado="sensibilidad"),
              pd.concat([s, q]).assign(brazo="exploratorio", estado="exploratorio")]
    d = pd.concat(partes, ignore_index=True)
    return d[["brazo", *[c for c in d.columns if c != "brazo"]]]


def tabla() -> pd.DataFrame:
    a = pd.read_csv(rep.ESTUDIO / "HIPOTESIS.tsv", sep="\t")
    n, m = junta("nuevo"), junta("mes90")
    todo_lo_probado(n, m).to_csv(rep.REP / "HIPOTESIS.tsv", sep="\t", index=False, float_format="%.6g")
    c = [*CLAVE, "estado", "tramo"]
    d = a[c + CIFRAS + ["unidad"]].merge(n[c + CIFRAS], on=c, how="outer", suffixes=("_antes", "_ahora"), indicator=True)
    d = d.merge(m[c + CIFRAS[:-1]].rename(columns={k: f"{k}_mes90" for k in CIFRAS}), on=c, how="left")
    rep_ = se_repite(d)
    d["repetida"] = np.where(rep_, "si", "no: " + d["familia"].map(MOTIVO).fillna("no se midio"))
    x, y = (d.loc[:, [f"{k}_{t}" for k in SIN_HOLM]].to_numpy(float) for t in ("antes", "ahora"))
    igual = np.isclose(x, y, rtol=2e-5, atol=1e-9, equal_nan=True).all(1)
    d["cambia"] = np.where(igual, "no", "si")
    for t in ("antes", "ahora", "mes90"):
        d[f"clase_{t}"] = d[f"clase_{t}"].fillna("")
    return d


def sueltas() -> pd.DataFrame:
    """Las tablas descriptivas, en largo: una fila por cifra."""
    out = []
    for t, k in SUELTAS.items():
        for suf in ("", "_usado"):
            f = [p / f"{t}{suf}.tsv" for p in (PUB, rep.DATOS / f"tablas{rep.VUELTA}/nuevo", rep.DATOS / f"tablas{rep.VUELTA}/mes90")]
            if not (f[0].exists() and f[1].exists()):
                continue
            a, n, m = (pd.read_csv(x, sep="\t").melt(k, var_name="cifra", value_name=v) if x.exists() else None for x, v in zip(f, ("antes", "ahora", "mes90"), strict=True))
            d = a.merge(n, on=[*k, "cifra"], how="outer")
            d = d.merge(m, on=[*k, "cifra"], how="left") if m is not None else d.assign(mes90=np.nan)
            d.insert(0, "tabla", t)
            out.append(d)
    return pd.concat(out, ignore_index=True).reindex(columns=["tabla", "tramo", "moneda", "grupo", "cifra", "antes", "ahora", "mes90"])


def congela(d: pd.DataFrame) -> None:
    f = rep.ESTUDIO / "preregistro/CONGELADO.tsv"
    c = pd.read_csv(f, sep="\t")
    una = d.drop_duplicates(CLAVE)[CLAVE + ["estado", "clase_ahora"]]
    rep_ = una[se_repite(una)]
    fuera = c.merge(rep_[~rep_["clase_ahora"].isin(["DESCRIPTOR", "CANDIDATA"])], on=CLAVE)["id"].tolist()
    entran = rep_[rep_["clase_ahora"].isin(["DESCRIPTOR", "CANDIDATA"])].merge(c[CLAVE + ["id"]], on=CLAVE, how="left")
    print("salen del congelado:", fuera)
    print("son DESCRIPTOR y no estaban congeladas:", entran.loc[entran["id"].isna(), CLAVE].to_string() if entran["id"].isna().any() else "ninguna")
    signo = c.merge(d[d["tramo"].isin(["ajuste", "seleccion"])][CLAVE + ["tramo", "efecto_ahora"]], on=CLAVE)
    signo = signo[~signo["id"].isin(fuera) & (np.sign(signo["efecto_ahora"]) != signo["signo"])]
    assert signo.empty, signo
    texto = f.read_text().splitlines(keepends=True)
    f.write_text("".join(x for x in texto if x.split("\t")[0] not in fuera))  # las demas lineas, byte a byte


def main() -> None:
    d = tabla()
    d.drop(columns="_merge").to_csv(rep.REP / "tablas/ANTES_AHORA.tsv", sep="\t", index=False, float_format="%.6g")
    s = sueltas()
    s.to_csv(rep.REP / "tablas/ANTES_AHORA_SUELTAS.tsv", sep="\t", index=False, float_format="%.5g")
    una = d[d["tramo"].isin(["ajuste", "seleccion"]) & (d["repetida"] == "si")]
    cambian = una[(una["clase_antes"] != una["clase_ahora"]) | (una["clase_ahora"] != una["clase_mes90"])]
    c = [*CLAVE, "tramo", *(f"{k}_{t}" for t in ("antes", "ahora", "mes90") for k in ("n", "n_ef", "efecto", "li", "ls", "p_holm", "clase"))]
    cambian[c].to_csv(rep.REP / "tablas/CAMBIAN.tsv", sep="\t", index=False, float_format="%.4g")
    print(len(d), "filas;", int((d["repetida"] == "si").sum()), "repetidas;", int((d["cambia"] == "si").sum()), "con alguna cifra distinta")
    print("no repetidas con otra cifra (tiene que ser 0):", int(((d["repetida"] != "si") & (d["cambia"] == "si")).sum()))
    for r in cambian[cambian["tramo"] == "ajuste"].itertuples():
        print(f"{r.familia} | {r.hipotesis[:40]} | {r.celda} | {r.clase_antes} -> {r.clase_ahora} (mes90: {r.clase_mes90})")
    if sys.argv[1:] == ["congela"]:
        congela(d)


if __name__ == "__main__":
    main()
