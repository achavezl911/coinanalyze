"""Los contrastes de las familias F1-F4 y las clases, sobre las tablas de construye.py. Un contraste = casos menos control, estrato a estrato."""
from __future__ import annotations

from pathlib import Path

import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, SALIDA

AQUI = Path(__file__).resolve().parents[1]
LADOS = {1: "spring", -1: "upthrust"}
MIN_N = 30


def lee(nombre: str, marcos=tuple(L.MARCOS), carpeta: str = "tablas") -> pd.DataFrame:
    return pd.concat([pd.read_parquet(SALIDA / carpeta / f"{nombre}_{s}_{k}.parquet") for k in marcos for s in ACTIVOS], ignore_index=True)


def escribe(t: pd.DataFrame, nombre: str) -> None:
    (AQUI / "tablas").mkdir(exist_ok=True)
    t.to_csv(AQUI / "tablas" / f"{nombre}.tsv", sep="\t", index=False, float_format="%.6g")


def estrato(d: pd.DataFrame) -> np.ndarray:
    """Definicion x marco x moneda x lado x tercil de volatilidad en la alerta, en un entero."""
    cod = {"D1": 0, "D2": 1}
    return (d["definicion"].map(cod).to_numpy() * 1000 + d["m"].to_numpy() // 60 * 10_000 + d["moneda"].astype("category").cat.set_categories(ACTIVOS).cat.codes.to_numpy() * 100
            + (d["lado"].to_numpy() > 0) * 10 + d["terc"].to_numpy())


def contra_azar(ev: pd.DataFrame, ct: pd.DataFrame, y: str, bloque: str = "bloque") -> dict:
    """Casos menos rangos trasplantados. El n efectivo cuenta como UNO lo que se pisa en el plazo, con las tres monedas en la misma cola."""
    todos = np.unique(np.r_[ev[bloque], ct[bloque]])
    r = L.contra_estratos(ev[y], ev[bloque], estrato(ev), ct[y], ct[bloque], estrato(ct), todos)
    return {**r, "n_ef": n_ef(ev, y)}


def n_ef(ev: pd.DataFrame, y: str) -> int:
    velas = L.OTRO if y.startswith("o_") else L.PLAZO
    ev = ev[np.isfinite(ev[y].astype(float))]
    e, h = ev["e"].to_numpy(), ev["m"].to_numpy() * velas
    libre, n = -1, 0
    for i in np.argsort(e, kind="stable"):
        if e[i] >= libre:
            n, libre = n + 1, e[i] + h[i]
    return n


def tramo_col(y: str) -> str:
    return "tramo_o" if y.startswith("o_") else "tramo"


def contra_base(ev: pd.DataFrame, base: pd.DataFrame, y: str) -> dict:
    """Casos menos entrar igual en cualquier vela de la misma moneda, trimestre, hora y tipo de dia."""
    trozos = []
    cod = {s: i for i, s in enumerate(ACTIVOS)}
    for lado in np.unique(ev["lado"]):
        z = L.con_lado(base, np.arange(len(base)), np.full(len(base), lado))
        trozos.append(pd.DataFrame({"y": z[y], "bloque": base["bloque"].to_numpy(), "es": (base["celda"] * 10 + base["moneda"].map(cod)).to_numpy() * lado}))
    b = pd.concat(trozos)
    es = (L.celda_de(ev["e"].to_numpy()) * 10 + ev["moneda"].map(cod).to_numpy()) * ev["lado"].to_numpy()
    return L.contra_estratos(ev[y], ev["bloque"], es, b["y"], b["bloque"], b["es"], np.unique(np.r_[ev["bloque"], b["bloque"]]))


def familia(al: pd.DataFrame, ct: pd.DataFrame, ys: list[str], nombre: str) -> pd.DataFrame:
    """Una fila por definicion x marco x lado x desenlace, en los dos tramos, con Holm dentro de la familia y del tramo."""
    filas = []
    for y in ys:
        for d in L.DEFINICIONES:
            for marco in L.MARCOS:
                for lado, nom in LADOS.items():
                    f = {"familia": nombre, "definicion": d, "marco": marco, "aviso": nom, "desenlace": y}
                    for tr in ("ajuste", "seleccion"):
                        a, c = (x[(x["definicion"] == d) & (x["marco"] == marco) & (x["lado"] == lado) & (x[tramo_col(y)] == tr)] for x in (al, ct))
                        f.update({f"{k}_{tr}": q for k, q in (contra_azar(a, c, y) if len(a) else {"n": 0, "n_ef": 0}).items()})
                    filas.append(f)
    return con_holm(pd.DataFrame(filas))


def con_holm(t: pd.DataFrame) -> pd.DataFrame:
    for tr in ("ajuste", "seleccion"):
        p = t[f"p_{tr}"].astype(float).to_numpy()
        t[f"holm_{tr}"] = L.holm(np.where(t[f"n_ef_{tr}"] >= MIN_N, p, np.nan))
    return t


def clase(f: pd.Series) -> str:
    if min(f["n_ef_ajuste"], f["n_ef_seleccion"]) < MIN_N:
        return "SIN CALIBRAR"
    if not (f["holm_ajuste"] < 0.05 and f["holm_seleccion"] < 0.05 and f["x_ajuste"] * f["x_seleccion"] > 0):
        return "RUIDO"
    favor = f["x_ajuste"] > 0
    base = all(f.get(f"base_{t}", np.nan) > 0 and f.get(f"base_p_{t}", 1) < 0.05 for t in ("ajuste", "seleccion"))
    neto = all(f.get(f"neto_li_{t}", np.nan) > 0 for t in ("ajuste", "seleccion"))
    return "CANDIDATA" if favor and base and neto else "DESCRIPTOR"


def con_clase(t: pd.DataFrame, al: pd.DataFrame, bases: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Anade el neto de la operacion con barreras y la comparacion con la tasa base, y con ellas la clase."""
    memo: dict[tuple, dict] = {}
    for i, f in t.iterrows():
        for tr in ("ajuste", "seleccion"):
            c = (f["definicion"], f["marco"], f["aviso"], tr)
            a = al[(al["definicion"] == c[0]) & (al["marco"] == c[1]) & (al["lado"].map(LADOS) == c[2]) & (al["tramo"] == tr)]
            if not len(a):
                continue
            if c not in memo:
                x = L.media(a["neto"], a["bloque"], np.unique(a["bloque"]))
                memo[c] = {f"bruto_{tr}": a["pb"].mean(), f"neto_{tr}": x["x"], f"neto_li_{tr}": x["li"], f"neto_ls_{tr}": x["ls"]}
            for k, q in memo[c].items():
                t.loc[i, k] = q
            y = f["desenlace"]
            if not y.startswith("o_"):
                b = bases[c[1]]
                x = contra_base(a, b[b["tramo"] == tr], y)
                t.loc[i, f"base_{tr}"], t.loc[i, f"base_p_{tr}"] = x["x"], x["p"]
    t["clase"] = [clase(f) for _, f in t.iterrows()]
    return t


def f4(al: pd.DataFrame, ct: pd.DataFrame) -> pd.DataFrame:
    """Volumen BAJO menos volumen ALTO en la ruptura (r12). Con la misma resta en el rango al azar al lado."""
    filas = []
    for d in L.DEFINICIONES:
        for marco in L.MARCOS:
            for lado, nom in LADOS.items():
                f = {"familia": "F4", "definicion": d, "marco": marco, "aviso": nom, "desenlace": "r12 bajo-alto"}
                for tr in ("ajuste", "seleccion"):
                    a, c = (x[(x["definicion"] == d) & (x["marco"] == marco) & (x["lado"] == lado) & (x["tramo"] == tr)] for x in (al, ct))
                    f.update({f"{k}_{tr}": q for k, q in parte(a, c, a["vrel"] < 0, c["vrel"] < 0, a["vrel"].notna(), c["vrel"].notna()).items()})
                filas.append(f)
    return con_holm(pd.DataFrame(filas))


def parte(a: pd.DataFrame, c: pd.DataFrame, si, si_c, vale, vale_c, y: str = "r12", bloque: str = "bloque") -> dict:
    """Casos con la condicion menos casos sin ella, estrato a estrato, y la misma resta en el control. n_ef = el del grupo pequeno."""
    con, sin = a[si & vale], a[~si & vale]
    if len(con) < 2 or len(sin) < 2:
        return {"n": len(con), "n2": len(sin), "n_ef": 0}
    r = L.contra_estratos(con[y], con[bloque], estrato(con), sin[y], sin[bloque], estrato(sin), np.unique(a[bloque]))
    out = {**r, "n2": r.pop("nc"), "n_ef": min(n_ef(con, y), n_ef(sin, y)), "media_con": con[y].mean(), "media_sin": sin[y].mean()}
    if c is not None:
        q, z = c[si_c & vale_c], c[~si_c & vale_c]
        k = L.contra_estratos(q[y], q[bloque], estrato(q), z[y], z[bloque], estrato(z), np.unique(c[bloque]))
        out.update({"azar": k["x"], "azar_li": k["li"], "azar_ls": k["ls"]})
    return out


def main() -> None:
    al, ct = lee("alertas"), lee("alertas_c")
    al = al[al["orden"] == 1]
    bases = {k: lee("base", (k,)) for k in L.MARCOS}
    f1 = con_clase(familia(al, ct, ["r12"], "F1"), al, bases)
    escribe(f1, "F1")
    f2 = con_clase(familia(al, ct, ["r1", "r3", "r6", "tp"], "F2"), al, bases)
    escribe(f2, "F2")
    f3 = con_clase(familia(al, ct, ["o_exceso"], "F3"), al, bases)
    escribe(f3, "F3")
    t4 = f4(al, ct)
    t4["clase"] = [clase(f) for _, f in t4.iterrows()]
    escribe(t4, "F4")
    for t in (f1, f2, f3, t4):
        print(t.groupby(["familia", "clase"]).size().to_string())


if __name__ == "__main__":
    main()
