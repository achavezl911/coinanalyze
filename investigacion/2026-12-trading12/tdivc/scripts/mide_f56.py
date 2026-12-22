"""F6 (perfil de volumen) y F5 (roturas y figuras) contra la tasa base y contra niveles FALSOS a la misma distancia."""
from __future__ import annotations

import sys
from multiprocessing import Pool

import familias as F
import lib as L
import mide as M
import numpy as np
import pandas as pd
import perfil as P

FALSOS_F6, AZAR_A, FALSOS_F5 = 10, 5, 5
L.MARCOS |= {k: v // L.HORIZONTE for k, v in P.PLAZO.items()}  # el horizonte de F6 no son 10 velas: es su plazo
CLASE_F6 = {"poc": "poc", "vah": "borde", "val": "borde", "lvn": "lvn"}


# ------------------------------------------------------------------ F6
def _salida(b: dict, sig: np.ndarray, e: np.ndarray, lado: np.ndarray, h: int) -> pd.DataFrame:
    u = L.desenlaces(b, e, h, L.sigma_en(sig, e, h))
    d = L.con_lado(u, np.arange(len(e)), lado)
    d["tp1"], d["tp2"] = (np.where(np.isfinite(d["res" + q]), d["res" + q] == 1, np.nan) for q in "12")
    return d


def _al_azar(e: np.ndarray, g: np.random.Generator, n: int) -> np.ndarray:
    """Minutos al azar del mismo trimestre, hora UTC y clase de dia que e."""
    t = L.a_fecha(e)
    trim = t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3
    finde = t.dayofweek.to_numpy() >= 5
    dias = L.a_fecha(np.arange(n // 1440) * 1440)
    dt, df = dias.year.to_numpy() * 4 + (dias.month.to_numpy() - 1) // 3, dias.dayofweek.to_numpy() >= 5
    out = np.empty(len(e), dtype=np.int64)
    for k in np.unique(trim * 2 + finde):
        q = np.flatnonzero(trim * 2 + finde == k)
        out[q] = g.choice(np.flatnonzero(dt * 2 + df == k), len(q)) * 1440
    return out + (np.asarray(e) % 1440) // 60 * 60 + g.integers(0, 60, len(e))


def toques_f6(s: str, per: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    b = L.carga(s, series=["o", "h", "l", "c", "v", "fund"])
    sig = np.load(L.SALIDA / "base" / f"{s}_sigma.npy")
    g = np.random.default_rng([L.SEMILLA, L.ACTIVOS.index(s), L.MARCOS[per]])
    h, vida, n = P.PLAZO[per], P.VIDA[per], len(b["c"])
    v = P.niveles(b, sig, per)
    v["clase"] = v["clase"].map(CLASE_F6)
    v["lado"] = np.where(v["delta"] < 0, 1, -1)  # el precio estaba encima: el rebote es hacia arriba
    ano = L.a_fecha(v["nace"]).year.to_numpy()
    f = v.loc[v.index.repeat(FALSOS_F6)].reset_index(drop=True)
    f_ano = np.repeat(ano, FALSOS_F6)
    d2 = np.full(len(f), np.nan)
    llave = v["clase"] + "|" + v["lado"].astype(str) + "|" + ano.astype(str)
    llave_f = f["clase"] + "|" + f["lado"].astype(str) + "|" + f_ano.astype(str)
    for k, x in v.groupby(llave):
        q = np.flatnonzero(llave_f == k)
        d2[q] = g.choice(x["delta"].to_numpy(), len(q))
    d2[np.abs(d2 - f["delta"]) < P.LEJOS] = np.nan
    f["delta"], f["nivel"] = d2, f["p0"] * np.exp(d2 * f["sig"])
    f = f[np.isfinite(f["delta"])].reset_index(drop=True)
    trozos = []
    for x, real in ((v, True), (f, False)):
        x = x.assign(toque=P.toques(b, x["nace"].to_numpy(), x["nivel"].to_numpy(), vida), div=real, ctrl=not real)
        x["e"] = x["toque"] + 1
        y = x[x["toque"] >= 0].reset_index(drop=True)
        y = pd.concat([y, _salida(b, sig, y["e"].to_numpy(), y["lado"].to_numpy(), h)], axis=1)
        if real:
            e5 = _al_azar(np.repeat(y["e"].to_numpy(), AZAR_A), g, n)
            a = _salida(b, sig, e5, np.repeat(y["lado"].to_numpy(), AZAR_A), h)
            a = a.groupby(np.repeat(np.arange(len(y)), AZAR_A)).mean()
            for c in ("r", "rec", "neto1", "neto2", "bruto1", "tp1", "tp2"):
                y[c + "_a"] = a[c].to_numpy()
        trozos.append((x, y))
    todo = pd.concat([x for x, _ in trozos], ignore_index=True).assign(s=s)  # tambien los que no se tocan
    todo["tramo"] = L.tramo_de(todo["nace"].to_numpy(), vida)
    d = pd.concat([y for _, y in trozos], ignore_index=True).assign(s=s)
    d["tramo"], d["bloque"] = L.tramo_de(d["e"].to_numpy(), h), L.bloque_de(d["e"].to_numpy(), 1)
    d = d[(d["tramo"] != "") & np.isfinite(d["r"])]
    d["estrato"] = L.ACTIVOS.index(s) * 10 + (d["lado"] > 0)
    return d, todo


def _f6(x: tuple[str, str]):
    return x, toques_f6(*x)


def f6() -> None:
    with Pool(5) as p:
        r = dict(p.map(_f6, [(s, k) for k in P.PLAZO for s in L.ACTIVOS], chunksize=1))
    filas, des = [], []
    for per in P.PLAZO:
        d = pd.concat([r[s, per][0] for s in L.ACTIVOS], ignore_index=True)
        t = pd.concat([r[s, per][1] for s in L.ACTIVOS], ignore_index=True)
        d.to_parquet(L.SALIDA / "eventos" / f"F6_{per}.parquet")
        for clase in ("poc", "borde", "lvn"):
            q, w = d[d["clase"] == clase], t[t["clase"] == clase]
            for tr in M.ABIERTOS:
                cab = {"familia": "F6", "variante": clase, "marco": per, "tramo": tr}
                z = w[(w["tramo"] == tr) & np.isfinite(w["sig"])]
                toca = z.groupby("div")["toque"].agg(lambda y: (y >= 0).mean())
                filas.append({**cab, **M.resume(q, per, tr), "toca": toca.get(True), "toca_falso": toca.get(False)})
                des += [{**cab, **y} for y in M.desglose(q, per, tr)]
    M.escribe(M.clases(pd.DataFrame(filas)), "F6")
    M.escribe(pd.DataFrame(des), "F6_desglose")


# ------------------------------------------------------------------ F5
def falsos_f5(v: dict, a: pd.DataFrame, s: str, marco: str, g: np.random.Generator) -> pd.DataFrame:
    """Por cada rotura, niveles nacidos en otra vela del mismo trimestre a la misma distancia en sigmas y con la misma vida."""
    m, c = L.MARCOS[marco], v["c"]
    sig = np.load(L.SALIDA / "base" / f"{s}_sigma.npy")
    e = (np.arange(len(c)) + 1) * m
    sh = L.sigma_en(sig, e, L.HORIZONTE * m)
    t = L.a_fecha(e)
    trim = t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3 if m < 4320 else t.year.to_numpy()
    a = a[np.isfinite(sh[a["nace"]])]
    f = a.loc[a.index.repeat(FALSOS_F5)].reset_index(drop=True)
    nace = f["nace"].to_numpy()
    delta = np.log(f["nivel"].to_numpy() / c[nace]) / sh[nace]
    nuevo = np.full(len(f), -1)
    for k in np.unique(trim[nace]):
        q = np.flatnonzero(trim[nace] == k)
        nuevo[q] = g.choice(np.flatnonzero((trim == k) & np.isfinite(sh) & np.isfinite(c)), len(q))
    f["nace"], f["nivel"] = nuevo, c[nuevo] * np.exp(delta * sh[nuevo])
    for w in f["w"].unique():
        q = (f["w"] == w).to_numpy()
        f.loc[q, "j"] = F.primer_cierre(c, nuevo[q], f["nivel"].to_numpy()[q], f["lado"].to_numpy()[q], int(w))
    return f[f["j"] > 0].reset_index(drop=True)


def _f5(marco: str):
    trozos = []
    for s in L.ACTIVOS:
        v = L.velas(L.carga(s, series=["o", "h", "l", "c", "v"]), L.MARCOS[marco])
        g = np.random.default_rng([L.SEMILLA, L.ACTIVOS.index(s), L.MARCOS[marco], 5])
        a = pd.concat([F.roturas(v), F.figuras(v)], ignore_index=True)
        f = falsos_f5(v, a, s, marco, g)
        trozos += [M.con_desenlace(s, marco, a).assign(div=True, ctrl=False), M.con_desenlace(s, marco, f).assign(div=False, ctrl=True)]
    d = pd.concat(trozos, ignore_index=True)
    d["estrato"] = d["s"].map({"BTC": 0, "ETH": 1, "SOL": 2}) * 10 + (d["lado"] > 0)
    filas, des = [], []
    for clase in ("bos", "choch", "doble", "hch"):
        q = d[d["clase"] == clase]
        for tr in M.ABIERTOS:
            cab = {"familia": "F5", "variante": clase, "marco": marco, "tramo": tr}
            filas.append({**cab, **M.resume(q, marco, tr)})
            des += [{**cab, **y} for y in M.desglose(q, marco, tr)]
    return filas, des


def f5() -> None:
    with Pool(4) as p:
        r = p.map(_f5, [k for k in L.MARCOS if k not in P.PLAZO], chunksize=1)
    M.escribe(M.clases(pd.DataFrame([x for a, _ in r for x in a])), "F5")
    M.escribe(pd.DataFrame([x for _, b in r for x in b]), "F5_desglose")


if __name__ == "__main__":
    for nombre in sys.argv[1:]:
        {"F5": f5, "F6": f6}[nombre]()
