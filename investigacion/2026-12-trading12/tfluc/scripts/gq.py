"""Banco T58-Q1 a Q4 con la zona estimada GC (preregistro/G-zonas-liquidacion.md). La Q5 sale de g.py. Escribe tablas/T58Q*.tsv."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import vara as V
from comun import (
    ACTIVOS,
    COSTE,
    SALIDA,
    TABLAS,
    a_minuto,
    anota,
    carga,
    mes_de,
    meses,
    pide,
    posiciones,
    sigma_diaria,
    sigma_en,
    tramo_de,
)
from eq import FILAS, estrato, fila
from g import eventos, sin_captura
from zonas import ANCHO, sigma_24h

T, SUF = pide(sys.argv[1:])
DIA, PLACEBOS = 1440, 5


def casos(s: str, c: np.ndarray, azar: np.random.Generator) -> pd.DataFrame:
    """Una fila por T (cada 4 h), lado (+1 zona de cortos arriba, -1 de largos abajo) y juego: 0 la zona, 1..5 los placebos."""
    g = pd.read_parquet(SALIDA / f"gc_{s}.parquet").query("e % 240 == 0").reset_index(drop=True)
    g["sig"] = sigma_24h(c, g["e"].to_numpy())
    trim, partes = mes_de(g["e"]) // 3, []
    for lado, col, pre in ((1, "arriba", "ar"), (-1, "abajo", "ab")):
        q = np.flatnonzero(np.isfinite(g[col]) & np.isfinite(g["sig"]))
        z, sig, e = g[col].to_numpy()[q], g["sig"].to_numpy()[q], g["e"].to_numpy()[q]
        base = pd.DataFrame({"s": s, "e": e, "lado": lado, "juego": 0, "z": z, "sig": sig, **{k: g[f"{pre}_{k}"].to_numpy()[q] for k in ("contratos", "parte", "edad_h", "apal")}, "oi": g["oi"].to_numpy()[q]})
        partes.append(base)
        for t in np.unique(trim[q]):
            m = np.flatnonzero(trim[q] == t)
            if len(m) < 20:
                continue
            for j in range(1, PLACEBOS + 1):
                o = m[azar.integers(0, len(m), len(m))]
                zz = z[o] * sig[m] / sig[o]
                ok = (np.abs(e[o] - e[m]) >= DIA) & (np.abs(zz - z[m]) > 2 * ANCHO) & (np.abs(zz) > 2 * ANCHO)
                partes.append(pd.DataFrame({"s": s, "e": e[m][ok], "lado": lado, "juego": j, "z": zz[ok], "sig": sig[m][ok]}))
    return pd.concat(partes, ignore_index=True)


def recorrido(b: dict, d: pd.DataFrame) -> pd.DataFrame:
    """Primer toque de la zona en 24 h, si luego el precio se aleja 0,5 sigmas de 24 h y si vuelve a tocarla en las 24 h siguientes."""
    h, low, c = b["h"], b["l"], b["c"]
    out = np.full((len(d), 3), -1, dtype=np.int64)
    n = len(c)
    for i, (e, z, sig) in enumerate(zip(d["e"].to_numpy(), d["z"].to_numpy(), d["sig"].to_numpy(), strict=True)):
        if e + 3 * DIA + 60 > n:
            out[i] = -2
            continue
        px = c[e - 1]
        lo, hi = px * (1 + z - ANCHO), px * (1 + z + ANCHO)
        x = (h[e: e + DIA] >= lo) & (low[e: e + DIA] <= hi)
        a = int(np.argmax(x))
        if not x[a]:
            continue
        t1 = e + a
        y = np.abs(c[t1: t1 + DIA] / px - 1 - z) >= 0.5 * sig
        k = int(np.argmax(y))
        out[i, 0] = t1
        if not y[k]:
            continue
        t2 = t1 + k
        x = (h[t2 + 1: t2 + 1 + DIA] >= lo) & (low[t2 + 1: t2 + 1 + DIA] <= hi)
        out[i, 1], out[i, 2] = t2, t2 + 1 + int(np.argmax(x)) if x.any() else 0
    d["t1"], d["t2"], d["t3"] = out.T
    return d


def prepara() -> pd.DataFrame:
    f = SALIDA / "gq_casos.parquet"
    todo = []
    for s in ACTIVOS:
        b = carga(s, ["o", "h", "l", "c", "fund"])
        d = recorrido(b, casos(s, b["c"], np.random.default_rng(V.SEMILLA)))
        cerca = np.abs(d["z"].to_numpy()) - ANCHO
        p = posiciones(b, d["e"], d["lado"], cerca, cerca, DIA)
        d["neto"], d["gana"] = p["pb"] - p["fund"] - COSTE, np.where(np.isfinite(p["res"]), p["res"] == 1, np.nan)
        d["d_sig"] = cerca / d["sig"]
        sm = sigma_diaria(s)
        t1 = d["t1"].to_numpy()
        q = t1 >= 0
        d["mov60"] = np.nan
        d.loc[q, "mov60"] = np.abs(np.log(b["c"][t1[q] + 60] / b["c"][t1[q]])) / sigma_en(sm, t1[q], 60)
        d["est"], d["mes"], d["tramo"] = estrato(s, d["e"]), mes_de(d["e"]), tramo_de(d["e"], 3 * DIA)
        todo.append(d)
        print(s, "casos", len(d), flush=True)
    d = pd.concat(todo, ignore_index=True)
    d.to_parquet(f)
    return d


def q1(d: pd.DataFrame) -> None:
    clave = ["s", "e", "lado"]
    a = d[(d["juego"] == 0) & np.isfinite(d["neto"])]
    c = d[(d["juego"] > 0) & np.isfinite(d["neto"])].groupby(clave)[["neto", "gana", "d_sig"]].mean().rename(columns=lambda k: "c_" + k)
    m = a.merge(c, left_on=clave, right_index=True)
    for t in T:
        g = m[m["tramo"] == t]
        for celda, q, est in [("tres monedas", g, "preregistrado")] + [(s, g[g["s"] == s], "descriptivo") for s in ACTIVOS]:
            r = V.media(q["neto"] - q["c_neto"], q["mes"], meses(t))
            fila("Q1 objetivo en la zona menos objetivo a la misma distancia sin zona", celda, t, r, est, q["neto"].mean(), q["c_neto"].mean(), V.n_efectivo(q["e"], DIA), "pb netos",
                 f"llega antes al objetivo {100 * q['gana'].mean():.1f} % contra {100 * q['c_gana'].mean():.1f} %; distancia media {q['d_sig'].mean():.2f} contra {q['c_d_sig'].mean():.2f} sigmas de 24 h",
                 neto=V.media(q["neto"], q["mes"], meses(t)))


def q3q4(d: pd.DataFrame) -> None:
    d = d[d["t1"] != -2]
    for t in T:
        g = d[d["tramo"] == t]
        a, c = g[g["juego"] == 0], g[g["juego"] > 0]
        r = V.contra_estratos(a["mov60"], a["mes"], a["est"], c["mov60"], c["mes"], c["est"], meses(t))
        ta, tc = a[a["t1"] >= 0], c[c["t1"] >= 0]
        fila("Q3 movimiento en los 60 min tras tocar la zona, sin importar hacia donde, menos placebo", "tres monedas", t, r, valor=ta["mov60"].mean(), control=ta["mov60"].mean() - r["x"], n_ef=V.n_efectivo(ta["t1"], 60),
             unidad="sigmas de 60 min", nota=f"la tocan en 24 h {100 * len(ta) / len(a):.0f} % contra {100 * len(tc) / len(c):.0f} %")
        a, c = ta[ta["t2"] > 0], tc[tc["t2"] > 0]
        r = V.contra_estratos((a["t3"] > 0).astype(float), a["mes"], a["est"], (c["t3"] > 0).astype(float), c["mes"], c["est"], meses(t))
        fila("Q4 la zona ya barrida se vuelve a tocar en 24 h, menos placebo", "tres monedas", t, r, valor=100 * (a["t3"] > 0).mean(), control=100 * ((a["t3"] > 0).mean() - r["x"]), n_ef=V.n_efectivo(a["t2"], DIA),
             unidad="puntos de %", escala=100)


def propia(d: pd.DataFrame) -> None:
    """Q2 (exploratoria) y la parte de Q4 con dolares de verdad: solo la captura propia, sin sus huecos."""
    malo = np.r_[0, np.cumsum(sin_captura())]
    d = d[(d["e"] >= a_minuto("2026-11-09")) & (d["t1"] >= 0) & (d["juego"] == 0)].copy()
    d = d[(malo[d["t1"] + 31] - malo[d["t1"] - 30]) == 0]
    usd = {}
    for s in ACTIVOS:
        ev = eventos(s)["propia"]
        c = np.load(SALIDA / "base" / f"{s}_c.npy", mmap_mode="r")
        m, p, u = ev["i"].to_numpy(), ev["precio"].to_numpy(), ev["usd"].to_numpy()
        for i, x in d[d["s"] == s].iterrows():
            px = c[x["e"] - 1]
            lo, hi = px * (1 + x["z"] - ANCHO), px * (1 + x["z"] + ANCHO)

            def suma(a, z, m=m, p=p, u=u, lo=lo, hi=hi):
                q = slice(*np.searchsorted(m, (a, z)))
                return float(u[q][(p[q] >= lo) & (p[q] <= hi)].sum())
            usd[i] = (suma(x["t1"] - 30, x["t1"] + 31), suma(x["t1"], x["t2"]) if x["t2"] > 0 else np.nan,
                      suma(x["t3"], x["t3"] + 60) if x["t3"] > 0 and malo[x["t3"] + 60] == malo[x["t1"]] else np.nan)
    d[["usd_toque", "usd_primero", "usd_segundo"]] = pd.DataFrame(usd, index=["a", "b", "c"]).T.reindex(d.index).to_numpy()
    d["contratos_rel"] = d["contratos"] / d["oi"] * 100
    filas = []
    for celda, q in [("tres monedas", d)] + [(s, d[d["s"] == s]) for s in ACTIVOS]:
        for nom, g in (("sin liquidaciones", q[q["usd_toque"] == 0]), ("con liquidaciones", q[q["usd_toque"] > 0])):
            filas.append({"celda": celda, "grupo": nom, "n": len(g), "edad_mediana_h": g["edad_h"].median(), "contratos_%_del_OI": g["contratos_rel"].median(), "parte_del_lado_%": 100 * g["parte"].median(),
                          "distancia_mediana_%": 100 * g["z"].abs().median(), "horas_hasta_el_toque": ((g["t1"] - g["e"]) / 60).median(), "apal_100x_%": 100 * (g["apal"] == 100).mean(), "apal_10_25x_%": 100 * (g["apal"] <= 25).mean(),
                          "usd_mediana": g["usd_toque"].median()})
    pd.DataFrame(filas).to_csv(TABLAS / "T58Q2_exploratorio.tsv", sep="\t", index=False, float_format="%.4g")
    g = d[np.isfinite(d["usd_segundo"]) & (d["usd_primero"] > 0)]
    pd.DataFrame([{"zonas_barridas_dos_veces": len(g), "dias": int((g["e"] // DIA).nunique()), "usd_primero_mediana": g["usd_primero"].median(), "usd_segundo_mediana": g["usd_segundo"].median(),
                   "usd_segundo_entre_primero_total": g["usd_segundo"].sum() / g["usd_primero"].sum(), "segundo_menor_%": 100 * (g["usd_segundo"] < g["usd_primero"]).mean(),
                   "segundo_sin_nada_%": 100 * (g["usd_segundo"] == 0).mean()}]).to_csv(TABLAS / "T58Q4_dolares.tsv", sep="\t", index=False, float_format="%.4g")


if __name__ == "__main__":
    FILAS.clear()
    d = prepara() if "ajuste" in T or "futuro" in T else pd.read_parquet(SALIDA / "gq_casos.parquet")
    q1(d)
    q3q4(d)
    if "ajuste" in T:
        propia(d)
    for f in FILAS:
        f["familia"] = "T58-Q"
    x = anota(FILAS, f"T58Q{SUF}.tsv")
    print(x.drop(columns=["familia", "unidad"]).to_string(max_colwidth=120))
