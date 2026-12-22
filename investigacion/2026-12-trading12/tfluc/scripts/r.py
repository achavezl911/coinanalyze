"""Pruebas de robustez R1 a R5 (preregistro/R-robustez.md). Escribe tablas/R.tsv y tablas/R5_muros.tsv."""
from __future__ import annotations

import sys

import e2
import numpy as np
import pandas as pd
import vara as V
from comun import (
    ACTIVOS,
    SALIDA,
    TABLAS,
    a_fecha,
    anota,
    carga,
    congelado,
    mes_de,
    meses,
    pide,
    sigma_diaria,
    sigma_en,
    tramo_de,
)
from e import SEMANA, limites
from empuje import productos, reparto, series, sumas, tipifica, velas
from eq import FILAS, fila
from f import estados, fotos, muros
from libro import U, filas
from zonas import ANCHO

T, SUF = pide(sys.argv[1:])


def vol60(c: np.ndarray) -> np.ndarray:
    """Elemento e = raiz de la suma de los 60 retornos de 1 min anteriores a e, al cuadrado."""
    r2 = np.r_[np.nan, np.diff(np.log(c)) ** 2]
    ac, n = np.r_[0, np.cumsum(np.nan_to_num(r2))], np.r_[0, np.cumsum(np.isfinite(r2))]
    out = np.full(len(c) + 1, np.nan)
    out[60:] = np.where(n[60:] - n[:-60] >= 57, np.sqrt(ac[60:] - ac[:-60]), np.nan)
    return out


def r1() -> None:
    b, sig, d = carga("BTC", ["o", "c"]), sigma_diaria("BTC"), fotos()
    v = vol60(b["c"])
    for banda in ("1", "5"):
        x = estados(d, banda, len(b["o"]) - 1)
        for h, nom in ((5, "5 min"), (60, "1 h"), (240, "4 h")):
            g = x[x["listo"] & (x["e"] + h < len(b["o"]))]
            e = g["e"].to_numpy()
            mag = np.abs(np.log(b["o"][e + h] / b["o"][e])) / sigma_en(sig, e, h)
            rel = v[e] / sigma_en(sig, e, 60)
            tr, m = tramo_de(e, h), mes_de(e)
            q5 = np.digitize(rel, np.nanquantile(rel[tramo_de(e) == "ajuste"], [0.2, 0.4, 0.6, 0.8]))
            c = ((m // 3) * 6 + a_fecha(e).hour.to_numpy() // 4) * 5 + q5
            w = (g["compras"] | g["ventas"]).to_numpy()
            for t in T:
                q = (tr == t) & np.isfinite(rel)
                k = V.contra_estratos(mag[q & w], m[q & w], c[q & w], mag[q], m[q], c[q], meses(t, "2023-01-01"))
                fila("R1 magnitud con el libro cargado, a igual volatilidad de la hora previa", f"BTC {banda} % a {nom}", t, k, "robustez", mag[q & w].mean(), mag[q & w].mean() - k["x"], V.n_efectivo(e[q & w], h), "sigmas")


def ultima_visita(h: np.ndarray, low: np.ndarray, e: int, lo: float, hi: float) -> int:
    """Horas desde el ultimo minuto antes de e en que el precio estuvo dentro de [lo, hi], con tope de 168."""
    a = max(0, e - 168 * 60)
    x = (h[a:e] >= lo) & (low[a:e] <= hi)
    return int((e - a - np.flatnonzero(x)[-1]) // 60) if x.any() else 999


def r2() -> None:
    d = pd.read_parquet(SALIDA / "gq_casos.parquet")
    d = d[d["t1"] >= 0].reset_index(drop=True)
    d["vis"], d["v60"] = -1, np.nan
    for s in ACTIVOS:
        b, sig = carga(s, ["h", "l", "c"]), sigma_diaria(s)
        v = vol60(b["c"])
        q = np.flatnonzero(d["s"] == s)
        x = []
        for e, z in zip(d["e"].to_numpy()[q], d["z"].to_numpy()[q], strict=True):
            px = b["c"][e - 1]
            x.append(ultima_visita(b["h"], b["l"], e, px * (1 + z - ANCHO), px * (1 + z + ANCHO)))
        d.loc[q, "vis"] = x
        t1 = d["t1"].to_numpy()[q]
        d.loc[q, "v60"] = v[t1] / sigma_en(sig, t1, 60)
    cortes = d.loc[(d["tramo"] == "ajuste") & (d["juego"] == 0), "v60"].quantile([1 / 3, 2 / 3]).to_numpy()
    vis = np.digitize(d["vis"], [24, 72, 168.5])
    d["est2"] = (d["est"] * 4 + vis) * 3 + np.digitize(d["v60"], cortes)
    d = d[np.isfinite(d["v60"])]
    for t in T:
        g = d[d["tramo"] == t]
        a, c = g[g["juego"] == 0], g[g["juego"] > 0]
        nota = f"sin visitar en 7 dias: zona {100 * (a['vis'] > 168).mean():.0f} %, placebo {100 * (c['vis'] > 168).mean():.0f} %"
        r = V.contra_estratos(a["mov60"], a["mes"], a["est2"], c["mov60"], c["mes"], c["est2"], meses(t))
        fila("R2 movimiento tras tocar la zona, a igual tiempo sin visitarla y volatilidad previa", "tres monedas", t, r, "robustez", a["mov60"].mean(), a["mov60"].mean() - r["x"], V.n_efectivo(a["t1"], 60), "sigmas de 60 min", nota)
        a, c = a[a["t2"] > 0], c[c["t2"] > 0]
        y, yc = (a["t3"] > 0).astype(float), (c["t3"] > 0).astype(float)
        r = V.contra_estratos(y, a["mes"], a["est2"], yc, c["mes"], c["est2"], meses(t))
        fila("R2 volver a la zona ya barrida, a igual tiempo sin visitarla y volatilidad previa", "tres monedas", t, r, "robustez", 100 * y.mean(), 100 * (y.mean() - r["x"]), V.n_efectivo(a["t2"], 1440), "puntos de %", escala=100)


def cruzado(f: np.ndarray, s: np.ndarray) -> float:
    """Coeficiente tipificado contado -> futuros menos futuros -> contado (suma de los 5 s siguientes, con los dos flujos en t)."""
    f, s = ((x - x.mean()) / x.std() for x in (np.nan_to_num(f), np.nan_to_num(s)))
    y = []
    for w in (f, s):
        ac = np.r_[0, np.cumsum(w)]
        y.append(ac[6:] - ac[1:-5])
    x = np.stack([f[:-5], s[:-5]], 1)
    b = np.linalg.solve(x.T @ x, x.T @ np.stack([z / z.std() for z in y], 1))
    return float(b[1, 0] - b[0, 1])


def r3() -> None:
    for t in T:
        dias = []
        for mes in e2.MESES[t]:
            g = {k: np.load(f"{e2.REJILLAS}/s1_{k}_BTC_{mes}.npz")["d"] for k in ("futuros", "spot")}
            dias += [cruzado(g["futuros"][i * 86400: (i + 1) * 86400], g["spot"][i * 86400: (i + 1) * 86400]) for i in range(len(g["spot"]) // 86400)]
        i = np.arange(len(dias))
        r = V.media(dias, i, i)
        fila("R3 contado se adelanta en flujo (1-5 s), descontada la persistencia de cada uno", "BTC 1 s Binance", t, r, "robustez", r["x"], 0, unidad="coeficiente tipificado")


def r4() -> None:
    azar = np.random.default_rng(V.SEMILLA)
    for s in ACTIVOS:
        z, sig = series(s), sigma_diaria(s)
        for nom, m in (("5m", 5), ("1h", 60)):
            v = velas(z, m)
            for t in T:
                a, f = limites(t)
                q = v["ok"] & (v["e"] >= a) & (v["e"] + m <= f)
                e, r = v["e"][q], v["r"][q]
                mes = mes_de(e)
                y = {k: tipifica(v[k][q], mes) for k in ("r", "F", "S")}
                sd = pd.Series(r).groupby(mes).transform("std").to_numpy()
                sem, k = (e - a) // SEMANA, int((f - a - 1) // SEMANA) + 1
                lim = 2 * sigma_en(sig, e, m)

                def dif(rt, y=y, sem=sem, k=k, lim=lim, sd=sd):
                    x, g = productos(rt, y["F"], y["S"]), np.abs(rt * sd) > lim
                    return sumas(x[g], sem[g], k), sumas(x[~g], sem[~g], k), g.sum()
                g1, g0, n = dif(y["r"])
                p = reparto((g1 + g0).sum(0))
                fit = p["lf"] * y["F"] + p["ls"] * y["S"]
                res, orden = y["r"] - fit, np.argsort(mes, kind="stable")
                sim = []
                for _ in range(20):
                    o = np.lexsort((azar.random(len(res)), mes))
                    rs = np.empty(len(res))
                    rs[orden] = res[o]
                    h1, h0, _n = dif(fit + rs)
                    sim.append(reparto(h1.sum(0))["parte"] - reparto(h0.sum(0))["parte"])
                w = V.pesos(k)
                obs = reparto(g1.sum(0))["parte"] - reparto(g0.sum(0))["parte"]
                bs = reparto(w @ g1)["parte"] - reparto(w @ g0)["parte"]
                x = obs - np.mean(sim)
                lo, hi, pv = V._p(x, bs - np.mean(sim))
                fila("R4 parte de futuros, vela grande menos resto, descontado lo que da quedarse con las grandes", f"{s} {nom}", t, {"n": int(n), "x": x, "li": lo, "ls": hi, "p": pv}, "robustez", obs, float(np.mean(sim)), int((g1[:, 0] > 0).sum()), "puntos de %")


def r5() -> None:
    d = muros()
    m = d[d["muro"]].copy()
    m["fin_t"] = m["i"] + m["desaparece"]
    apar = {k: (g["i"].to_numpy(), g["k"].to_numpy(), g["usd"].to_numpy()) for k, g in m.sort_values("i", kind="stable").groupby(["bolsa", "s", "cual"])}
    out = []
    van = m[m["fin"] == "desaparece"]
    van = van.iloc[np.random.default_rng(V.SEMILLA).permutation(len(van))[:200_000]]
    for clave, g in van.groupby(["bolsa", "s", "cual"]):
        i, k, u = apar[clave]
        for t, kk, uu in zip(g["fin_t"].to_numpy(), g["k"].to_numpy(), g["usd"].to_numpy(), strict=True):
            par = []
            for tt in (t, t + 30):
                q = slice(*np.searchsorted(i, (tt, tt + 1)))
                par.append(bool(((np.abs(k[q] - kk) <= 5) & (k[q] != kk) & (u[q] <= 1.5 * uu) & (u[q] >= uu / 1.5)).any()))
            out.append((clave[1], "contado" if clave[0].endswith("spot") else "futuros", *par))
    x = pd.DataFrame(out, columns=["moneda", "tipo", "misma", "despues"])
    f = [{"medida": "muros que desaparecen con otro parecido que aparece a <= 5 niveles en la misma foto", "celda": f"{s} {t}", "n": len(g), "valor_%": 100 * g["misma"].mean(), "comparador_%": 100 * g["despues"].mean()}
         for (s, t), g in [(("tres", "todo"), x), *x.groupby(["moneda", "tipo"])]]
    q = d[(d["tocado"] < 99999) & (d["tocado"] <= d[["desaparece", "perdido"]].min(axis=1)) & d["frena"].notna()]
    r = V.contra_estratos(q.loc[q["muro"], "frena"], q.loc[q["muro"], "bl"], q.loc[q["muro"], "est"], q.loc[~q["muro"], "frena"], q.loc[~q["muro"], "bl"], q.loc[~q["muro"], "est"], np.unique(d["bl"]))
    f.append({"medida": "frena al precio 15 min: muro contra nivel corriente tocado", "celda": f"tres todo; dif {100 * r['x']:+.1f} [{100 * r['li']:.1f}; {100 * r['ls']:.1f}]", "n": r["n"], "valor_%": 100 * q.loc[q["muro"], "frena"].mean(),
              "comparador_%": 100 * (q.loc[q["muro"], "frena"].mean() - r["x"])})
    for s in ACTIVOS:
        tot = {}
        for j, (_i, ve, _c, _v, paso, nc, cs, nv, vs, _ac, _av) in enumerate(filas(s)):
            if j % 97 or not len(cs) or not len(vs):
                continue
            u = np.r_[cs * (nc - paso * np.arange(len(cs))), vs * (nv + paso * np.arange(len(vs)))]
            a = tot.setdefault("contado" if ve.endswith("spot") else "futuros", [0, 0])
            a[0] += int((u >= U[s][int(ve.endswith("spot"))]).sum())
            a[1] += len(u)
        f += [{"medida": "niveles guardados que llegan a U", "celda": f"{s} {k}", "n": a[1], "valor_%": 100 * a[0] / a[1], "comparador_%": np.nan} for k, a in tot.items()]
    pd.DataFrame(f).to_csv(TABLAS / "R5_muros.tsv", sep="\t", index=False, float_format="%.4g")
    print(pd.DataFrame(f).to_string(max_colwidth=90))


if __name__ == "__main__":
    FILAS.clear()
    for f in [r1, r2, r3, r4, r5] if "ajuste" in T else [f for f in (r1, r2, r3) if f.__name__.upper() in set(congelado()["familia"])]:
        f()
        print(f.__name__, "hecho", flush=True)
    for f in FILAS:
        f["familia"] = f["hipotesis"][:2]
    x = anota(FILAS, f"R{SUF}.tsv")
    x["p_holm"] = np.nan
    for _, i in x.groupby(["familia", "tramo"]).groups.items():
        x.loc[i, "p_holm"] = V.holm(x.loc[i, "p"].to_numpy())
    print(x.drop(columns=["estado", "unidad"]).to_string(max_colwidth=90))
