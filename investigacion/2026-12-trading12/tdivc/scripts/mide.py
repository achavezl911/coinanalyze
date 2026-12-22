"""Mide una familia de avisos contra la tasa base (A) y su control (B) y le pone clase.

Uso: mide.py F1 F2 F3 F4 [--explora]     tramos de ajuste y seleccion. El tramo ya usado solo lo abre usado.py.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import familias as F
import lib as L
import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parents[1]
ABIERTOS = ("ajuste", "seleccion")
COLS_NETO = ("neto1", "neto2")


@lru_cache(8)
def base_tasa(s: str, marco: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(universo con su celda y tramo, medias por tramo x celda) de entrar al cierre de todas las velas."""
    m = L.MARCOS[marco]
    u = L.universo(s, marco)
    e = u["e"]
    d = pd.DataFrame({"e": e, "celda": L.celda_de(e, m), "tramo": L.tramo_de(e, L.HORIZONTE * m)})
    j = np.arange(len(e))
    for lado, z in ((1, "L"), (-1, "C")):
        x = L.con_lado(u, j, np.full(len(e), lado))
        for c in ("r", "rec", "neto1", "neto2", "bruto1"):
            d[c + z] = x[c].to_numpy()
        d["tp1" + z] = np.where(np.isfinite(x["res1"]), x["res1"] == 1, np.nan)
        d["tp2" + z] = np.where(np.isfinite(x["res2"]), x["res2"] == 1, np.nan)
    d = d[(d["tramo"] != "") & np.isfinite(d["rL"])]
    return d, d.drop(columns=["e"]).groupby(["tramo", "celda"]).mean()


def con_desenlace(s: str, marco: str, a: pd.DataFrame) -> pd.DataFrame:
    """Anade a los avisos (j, lado) su desenlace, su tasa base (sufijo _a), tramo y bloque; fuera lo purgado o sin sigma."""
    m = L.MARCOS[marco]
    u = L.universo(s, marco)
    a = a[a["j"] < len(u["e"])].reset_index(drop=True)
    j, lado = a["j"].to_numpy(dtype=int), a["lado"].to_numpy(dtype=int)
    d = pd.concat([a, L.con_lado(u, j, lado)], axis=1)
    d["s"], d["e"], d["sig"] = s, u["e"][j], u["sig"][j]
    d["tramo"] = L.tramo_de(d["e"].to_numpy(), L.HORIZONTE * m)
    d["bloque"], d["celda"] = L.bloque_de(d["e"].to_numpy(), m), L.celda_de(d["e"].to_numpy(), m)
    d["tp1"], d["tp2"] = (np.where(np.isfinite(d["res" + q]), d["res" + q] == 1, np.nan) for q in "12")
    d = d[(d["tramo"] != "") & np.isfinite(d["r"])]
    _, base = base_tasa(s, marco)
    q = base.reindex(pd.MultiIndex.from_frame(d[["tramo", "celda"]]))
    for c in ("r", "rec", "neto1", "neto2", "bruto1", "tp1", "tp2"):
        d[c + "_a"] = np.where(d["lado"] > 0, q[c + "L"], q[c + "C"])
    return d


def primer_sigma(s: str) -> int:
    return int(np.flatnonzero(np.isfinite(np.load(L.SALIDA / "base" / f"{s}_sigma.npy")))[0]) * 1440


def semanas(tramo: str) -> float:
    """Semanas-moneda con sigma en el tramo."""
    a, z = (L.a_minuto(x) for x in L.TRAMOS[tramo])
    return sum((z - max(a, primer_sigma(s))) / 10080 for s in L.ACTIVOS)


def resume(d: pd.DataFrame, marco: str, tramo: str, control_b: bool = True) -> dict:
    """Una celda: d trae los avisos (div) y las parejas de control (ctrl), con los estratos en la columna `estrato`."""
    m = L.MARCOS[marco]
    todos = L.bloques_tramo(tramo, m, min(primer_sigma(s) for s in L.ACTIVOS))
    d = d[d["tramo"] == tramo]
    a, c = d[d["div"]], d[d["ctrl"]]
    f = {"n": len(a), "n_ef": L.n_efectivo(a["e"], L.HORIZONTE * m), "n_ctrl": len(c), "por_semana": len(a) / semanas(tramo)}
    if len(a) < 5:
        return f
    for h, y in (("dir", "r"), ("mag", "rec")):
        ra = L.media(a[y] - a[y + "_a"], a["bloque"], todos)
        f |= {f"{h}_A": ra["x"], f"{h}_A_li": ra["li"], f"{h}_A_ls": ra["ls"], f"{h}_A_p": ra["p"]}
        if control_b:
            rb = L.contra_estratos(a[y], a["bloque"], a["estrato"], c[y], c["bloque"], c["estrato"], todos)
            f |= {f"{h}_B": rb["x"], f"{h}_B_li": rb["li"], f"{h}_B_ls": rb["ls"], f"{h}_B_p": rb["p"]}
            f[f"p_{h}"] = max(ra["p"], rb["p"]) if ra["x"] * rb["x"] > 0 else (np.nan if np.isnan(ra["x"] * rb["x"]) else 1.0)
        else:
            f[f"p_{h}"] = ra["p"]
    f |= {"tp1": a["tp1"].mean(), "tp1_base": a["tp1_a"].mean(), "tp2": a["tp2"].mean(), "tp2_base": a["tp2_a"].mean(),
          "bruto1": a["bruto1"].mean(), "neto1_base": a["neto1_a"].mean()}
    for y in COLS_NETO:
        r = L.media(a[y], a["bloque"], todos)
        f |= {y: r["x"], y + "_li": r["li"], y + "_ls": r["ls"], y + "_estres": r["x"] - L.ESTRES}
    return f


def desglose(d: pd.DataFrame, marco: str, tramo: str) -> list[dict]:
    """Descriptivo por moneda, lado y ano."""
    a = d[(d["tramo"] == tramo) & d["div"]]
    out = []
    trozos = [("moneda", a["s"]), ("lado", a["lado"].map({1: "alcista", -1: "bajista"})), ("ano", L.a_fecha(a["e"]).year)]
    for eje, g in trozos:
        for k, x in a.groupby(np.asarray(g)):
            w = semanas(tramo) / 3 if eje == "moneda" else semanas(tramo)
            out.append({"eje": eje, "valor": k, "n": len(x), "n_ef": L.n_efectivo(x["e"], L.HORIZONTE * L.MARCOS[marco]),
                        "por_semana": len(x) / w if eje != "ano" else np.nan, "dir_A": (x["r"] - x["r_a"]).mean(),
                        "mag_A": (x["rec"] - x["rec_a"]).mean(), "tp1": x["tp1"].mean(), "neto1": x["neto1"].mean()})
    return out


def estratos(d: pd.DataFrame) -> pd.Series:
    """Moneda x lado x quintil de la distancia entre extremos (en sigmas), con cortes sacados de los propios avisos del tramo."""
    x = d["dp"] / d["sig"]
    q = pd.Series(0, index=d.index)
    for _, g in d.groupby("tramo"):
        cortes = np.quantile(x[g.index][g["div"]], [0.2, 0.4, 0.6, 0.8]) if g["div"].sum() >= 5 else [np.inf]
        q[g.index] = np.searchsorted(cortes, x[g.index])
    return d["s"].map({"BTC": 0, "ETH": 1, "SOL": 2}) * 100 + (d["lado"] > 0) * 10 + q


def eventos(fam: str, var: str, marco: str) -> pd.DataFrame | None:
    trozos = []
    for s in L.ACTIVOS:
        a = F.avisos(fam, var, L.velas(L.carga(s), L.MARCOS[marco]), marco)
        if a is None:
            return None
        trozos.append(con_desenlace(s, marco, a))
    d = pd.concat(trozos, ignore_index=True)
    d["estrato"] = estratos(d)
    return d


def _trabajo(x: tuple[str, str, str]) -> tuple[list[dict], list[dict]]:
    fam, var, marco = x
    d = eventos(fam, var, marco)
    if d is None:
        return [], []
    (L.SALIDA / "eventos").mkdir(exist_ok=True)
    d[["s", "marco"] if "marco" in d else ["s", "e", "j", "lado", "div", "ctrl"]].to_parquet(L.SALIDA / "eventos" / f"{fam}_{var}_{marco}.parquet")
    cab = {"familia": fam, "variante": var, "marco": marco}
    return ([{**cab, "tramo": t, **resume(d, marco, t)} for t in ABIERTOS],
            [{**cab, "tramo": t, **f} for t in ABIERTOS for f in desglose(d, marco, t)])


def clases(t: pd.DataFrame) -> pd.DataFrame:
    """Holm por familia y tramo y la clase de cada celda (preregistro comun). Una fila por celda y tramo."""
    t = t.copy()
    llave = ["familia", "variante", "marco"]
    vale = t.groupby(llave)["n_ef"].transform("min") >= 30
    for h in ("dir", "mag"):
        t[f"h_{h}"] = np.nan
    for _, g in t[vale].groupby(["familia", "tramo"]):
        p = L.holm(np.r_[g["p_dir"], g["p_mag"]])
        t.loc[g.index, "h_dir"], t.loc[g.index, "h_mag"] = p[: len(g)], p[len(g):]
    t["clase"] = ""
    for _, g in t.groupby(llave):
        if not vale[g.index].all():
            c = "SIN CALIBRAR"
        else:
            si = {h: (g[f"h_{h}"] < 0.05).all() and abs(np.sign(g[f"{h}_A"]).sum()) == len(g) for h in ("dir", "mag")}
            paga = any((g[y + "_li"] > 0).all() for y in COLS_NETO)
            c = "CANDIDATA" if si["dir"] and (g["dir_A"] > 0).all() and paga else "DESCRIPTOR" if si["dir"] or si["mag"] else "RUIDO"
        t.loc[g.index, "clase"] = c
    return t


def escribe(t: pd.DataFrame, nombre: str) -> None:
    (AQUI / "tablas").mkdir(exist_ok=True)
    t.to_csv(AQUI / "tablas" / f"{nombre}.tsv", sep="\t", index=False, float_format="%.5g", na_rep="NA")


EXPLORA = [("F2", v) for v in ("solo_perp", "solo_spot", "perp3", "spot3")] + [("F3", "oi_bybit")]


def main() -> None:
    fams = [a for a in sys.argv[1:] if not a.startswith("--")]
    explora = "--explora" in sys.argv
    variantes = EXPLORA if explora else [(f, v) for f in fams for v in F.VARIANTES[f]]
    trabajos = [(f, v, k) for f, v in variantes for k in L.MARCOS]
    with Pool(5) as p:
        r = p.map(_trabajo, trabajos, chunksize=1)
    t, g = pd.DataFrame([x for a, _ in r for x in a]), pd.DataFrame([x for _, b in r for x in b])
    if explora:
        escribe(t, "exploratorio_div")
        escribe(g, "exploratorio_div_desglose")
        return
    t = clases(t)
    for f in fams:
        escribe(t[t["familia"] == f], f)
        escribe(g[g["familia"] == f], f + "_desglose")
        print(t[t["familia"] == f].groupby("clase").size().floordiv(2).to_dict(), f)


if __name__ == "__main__":
    main()
