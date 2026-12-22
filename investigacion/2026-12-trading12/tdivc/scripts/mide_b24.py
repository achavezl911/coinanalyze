"""B24: los mismos avisos con barreras a 1 y 2 sigmas de UN dia y 24 h de plazo (preregistro/R-continuacion.md).

De paso, sobre los mismos avisos: el maximo a favor y en contra por separado y `bos`/`choch` solo con el ultimo pivote confirmado.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from multiprocessing import Pool

import familias as F
import lib as L
import mide as M
import mide_f56 as F56
import numpy as np
import pandas as pd

PLAZO = 1440
DIA = "24h"
L.MARCOS |= {DIA: PLAZO // L.HORIZONTE}  # para que n efectivo, bloque y purga usen 24 h
MARCOS = ["3m", "9m", "15m", "1h", "4h", "8h", "1d"]
CELDAS = [(f, v) for f in ("F1", "F2", "F3", "F4") for v in F.VARIANTES[f]] + [("F5", ""), ("F7", "E"), ("F7", "D")]


def ruta(s: str):
    return L.SALIDA / "universo" / f"{s}_24h.npz"


def _salida(s: str, e: np.ndarray, b: dict | None = None) -> dict:
    b = b or L.carga(s, series=["o", "h", "l", "c", "fund"])
    sig = np.load(L.SALIDA / "base" / f"{s}_sigma.npy")
    return L.desenlaces(b, e, PLAZO, L.sigma_en(sig, e, PLAZO))


def universo24(s: str) -> str:
    e = np.arange(15, L.a_minuto("2025-07-01"), 15)
    u = _salida(s, e)
    np.savez(ruta(s), e=e, **{k: v.astype(np.float64 if k == "p0" else np.float32) for k, v in u.items()})
    return s


@lru_cache(3)
def base24(s: str) -> pd.DataFrame:
    """Medias por tramo y celda de entrar al cierre de cada vela de 15m (control A)."""
    with np.load(ruta(s)) as z:
        u = {k: z[k] for k in z.files}
    e, i = u["e"], np.arange(len(u["e"]))
    d = pd.DataFrame({"tramo": L.tramo_de(e, PLAZO), "celda": L.celda_de(e, 144)})
    for lado, q in ((1, "L"), (-1, "C")):
        x = L.con_lado(u, i, np.full(len(e), lado))
        for c in ("r", "rec", "neto1", "neto2", "bruto1", "mfe", "mae"):
            d[c + q] = x[c].to_numpy()
        for k in "12":
            d[f"tp{k}{q}"] = np.where(np.isfinite(x["res" + k]), x["res" + k] == 1, np.nan)
    return d[(d["tramo"] != "") & np.isfinite(d["rL"])].groupby(["tramo", "celda"]).mean()


def con_desenlace24(s: str, marco: str, a: pd.DataFrame) -> pd.DataFrame:
    """Los avisos (j, lado) de un marco con su desenlace a 24 h y su control A."""
    e = (a["j"].to_numpy(dtype=np.int64) + 1) * L.MARCOS[marco]
    q = np.flatnonzero(e < L.a_minuto("2025-07-01"))
    a, e = a.iloc[q].reset_index(drop=True), e[q]
    u = _salida(s, e)
    d = pd.concat([a, L.con_lado(u, np.arange(len(e)), a["lado"].to_numpy(dtype=int))], axis=1)
    d["s"], d["e"], d["sig"] = s, e, u["sig"]
    d["tramo"], d["bloque"], d["celda"] = L.tramo_de(e, PLAZO), L.bloque_de(e, 144), L.celda_de(e, 144)
    d["tp1"], d["tp2"] = (np.where(np.isfinite(d["res" + k]), d["res" + k] == 1, np.nan) for k in "12")
    d = d[(d["tramo"] != "") & np.isfinite(d["r"])]
    b = base24(s).reindex(pd.MultiIndex.from_frame(d[["tramo", "celda"]]))
    for c in ("r", "rec", "neto1", "neto2", "bruto1", "tp1", "tp2", "mfe", "mae"):
        d[c + "_a"] = np.where(d["lado"] > 0, b[c + "L"], b[c + "C"])
    return d


def _todos(tramo: str) -> np.ndarray:
    return L.bloques_tramo(tramo, 144, min(M.primer_sigma(s) for s in L.ACTIVOS))


def ultimo_pivote(v: dict, a: pd.DataFrame) -> np.ndarray:
    """True si el nivel roto es el del ULTIMO pivote confirmado de ese lado en la vela anterior a la rotura."""
    n = len(v["c"])
    nac = {1: np.zeros(n, bool), -1: np.zeros(n, bool)}
    for lado, x in ((1, v["h"]), (-1, -v["l"])):
        nac[lado][L.pivotes(x)[L.pivotes(x) + L.K < n] + L.K] = True
    ult = {k: np.maximum.accumulate(np.where(y, np.arange(n), -1)) for k, y in nac.items()}
    j, lado = a["j"].to_numpy(dtype=int), a["lado"].to_numpy(dtype=int)
    return np.where(lado > 0, ult[1][j - 1], ult[-1][j - 1]) == a["nace"].to_numpy(dtype=int)


def trabajo(x: tuple[str, str, str]) -> dict[str, list[dict]]:
    fam, var, marco = x
    a24, propio = [], []
    for s in L.ACTIVOS:
        v = L.velas(L.carga(s), L.MARCOS[marco])
        if fam == "F5":
            a = pd.concat([F.roturas(v), F.figuras(v)], ignore_index=True)
            g = np.random.default_rng([L.SEMILLA, L.ACTIVOS.index(s), L.MARCOS[marco], 5])  # los mismos niveles falsos que en F5
            f = F56.falsos_f5(v, a, s, marco, g)
            a = pd.concat([a.assign(div=True, ctrl=False, ultimo=ultimo_pivote(v, a)), f.assign(div=False, ctrl=True, ultimo=False)], ignore_index=True)
        elif fam == "F7":
            a = F.giros(F.TENDENCIAS[var](v)).assign(div=True, ctrl=False, clase=var, dp=0.0)
        else:
            a = F.avisos(fam, var, v, marco)
            if a is None:
                return {}
            a["clase"] = var
        a24.append(con_desenlace24(s, marco, a))
        d = M.con_desenlace(s, marco, a[a["div"]].reset_index(drop=True))
        u, (_, b) = L.universo(s, marco), _base_recorridos(s, marco)
        w = b.reindex(pd.MultiIndex.from_frame(d[["tramo", "celda"]]))
        for c in ("mfe", "mae"):
            d[c + "_a"] = np.where(d["lado"] > 0, w[c + "L"], w[c + "C"])
        assert len(u["e"])
        propio.append(d)
    d, p = pd.concat(a24, ignore_index=True), pd.concat(propio, ignore_index=True)
    if fam == "F5":
        d["estrato"] = d["s"].map({"BTC": 0, "ETH": 1, "SOL": 2}) * 10 + (d["lado"] > 0)
    else:
        d["estrato"] = M.estratos(d)
    filas, rec, ult = [], [], []
    for clase in ("bos", "choch", "doble", "hch") if fam == "F5" else (var,):
        for t in M.ABIERTOS:
            cab = {"familia": fam, "variante": clase, "marco": marco, "tramo": t}
            filas.append({**cab, **M.resume(d[d["clase"] == clase], DIA, t, control_b=fam != "F7")})
            y = p[(p["tramo"] == t) & ((p["clase"] == clase) if "clase" in p and fam in ("F5", "F7") else True)]
            todos = L.bloques_tramo(t, L.MARCOS[marco], min(M.primer_sigma(s) for s in L.ACTIVOS))
            f = {**cab, "n": len(y), "n_ef": L.n_efectivo(y["e"], L.HORIZONTE * L.MARCOS[marco]), "por_semana": len(y) / M.semanas(t)}
            for c in ("mfe", "mae"):
                r = L.media(y[c] - y[c + "_a"], y["bloque"], todos)
                f |= {c: y[c].mean(), c + "_dif": r["x"], c + "_li": r["li"], c + "_ls": r["ls"]}
            f |= {"bruto1": y["bruto1"].mean(), "bruto2": y["bruto2"].mean(), "neto1": y["neto1"].mean(), "neto2": y["neto2"].mean(),
                  "neto1_estres": y["neto1"].mean() - L.ESTRES, "neto2_estres": y["neto2"].mean() - L.ESTRES}
            rec.append(f)
            if clase in ("bos", "choch"):
                z = y[y["ultimo"].astype(bool)]
                r, q = L.media(z["r"] - z["r_a"], z["bloque"], todos), L.media(z["neto1"], z["bloque"], todos)
                ult.append({**cab, "n_todas": len(y), "n_ultimo": len(z), "n_ef": L.n_efectivo(z["e"], L.HORIZONTE * L.MARCOS[marco]), "por_semana": len(z) / M.semanas(t),
                            "dir_A_todas": (y["r"] - y["r_a"]).mean(), "dir_A": r["x"], "li": r["li"], "ls": r["ls"],
                            "neto1": q["x"], "neto1_li": q["li"], "neto1_ls": q["ls"]})
    return {"b24": filas, "rec": rec, "ult": ult}


@lru_cache(27)
def _base_recorridos(s: str, marco: str) -> tuple[None, pd.DataFrame]:
    """Maximo a favor y en contra de la tasa base del propio marco."""
    m, u = L.MARCOS[marco], L.universo(s, marco)
    e, i = u["e"], np.arange(len(u["e"]))
    d = pd.DataFrame({"tramo": L.tramo_de(e, L.HORIZONTE * m), "celda": L.celda_de(e, m)})
    for lado, q in ((1, "L"), (-1, "C")):
        x = L.con_lado(u, i, np.full(len(e), lado))
        d["mfe" + q], d["mae" + q] = x["mfe"].to_numpy(), x["mae"].to_numpy()
    return None, d[(d["tramo"] != "") & np.isfinite(d["mfeL"])].groupby(["tramo", "celda"]).mean()


def clases(t: pd.DataFrame) -> pd.DataFrame:
    """Holm sobre DIR en cada tramo, todas las celdas calibradas juntas, y la clase del documento comun."""
    t = t.copy()
    llave = ["familia", "variante", "marco"]
    vale = t.groupby(llave)["n_ef"].transform("min") >= 30
    t["h_dir"] = np.nan
    for _, g in t[vale].groupby("tramo"):
        t.loc[g.index, "h_dir"] = L.holm(g["p_dir"].to_numpy())
    t["clase"] = "SIN CALIBRAR"
    for _, g in t[vale].groupby(llave):
        si = (g["h_dir"] < 0.05).all() and abs(np.sign(g["dir_A"]).sum()) == len(g)
        paga = any((g[y + "_li"] > 0).all() for y in M.COLS_NETO)
        t.loc[g.index, "clase"] = "CANDIDATA" if si and (g["dir_A"] > 0).all() and paga else "DESCRIPTOR" if si else "RUIDO"
    return t


def main() -> None:
    with Pool(3) as p:
        print(p.map(universo24, L.ACTIVOS), flush=True)
    with Pool(5) as p:
        r = p.map(trabajo, [(f, v, k) for f, v in CELDAS for k in MARCOS], chunksize=1)
    t = {k: pd.DataFrame([y for x in r for y in x.get(k, [])]) for k in ("b24", "rec", "ult")}
    b = clases(t["b24"]).drop(columns=["p_mag"])
    M.escribe(b, "B24")
    M.escribe(t["rec"], "recorridos")
    M.escribe(t["ult"], "F5_ultimo_pivote")
    print(b.groupby("clase").size().floordiv(2).to_dict())


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
