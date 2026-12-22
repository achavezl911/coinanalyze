"""T50, familia E2: quien descubre el precio en segundos, BTC, futuros contra contado de Binance (preregistro/E-quien-empuja.md).

Lee las rejillas de 1 segundo ya construidas por la medicion de contexto (T54/T56): p = ultimo precio del segundo, d = compra
menos venta agresora en USD. Modelo de correccion del error por dia con 30 retardos.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
import vara as V
from comun import TABLAS, anota

REJILLAS = os.environ.get("TFLU_REJILLAS", "/datos/investigacion/trading12/tctx")
MESES = {"ajuste": ["2023-03", "2023-09"], "seleccion": ["2024-03", "2024-09", "2025-03"], "usado": ["2025-09", "2026-03", "2026-09"], "futuro": os.environ.get("TFLU_MESES", "2027-03,2027-06").split(",")}
RETARDOS = 30


def un_dia(pf: np.ndarray, ps: np.ndarray, ff: np.ndarray, fs: np.ndarray, k: int = RETARDOS) -> dict:
    """Cuotas de futuros en el descubrimiento del precio (componentes y punto medio de las cotas de informacion) y adelanto del flujo."""
    y = np.stack([np.log(pf), np.log(ps)], 1)
    d = np.diff(y, axis=0)
    z = y[:, 0] - y[:, 1]
    col = [z[k:-1], np.ones(len(d) - k)] + [d[k - j: len(d) - j, c] for j in range(1, k + 1) for c in (0, 1)]
    x, u = np.stack(col, 1), d[k:]
    ok = np.isfinite(x).all(1) & np.isfinite(u).all(1)
    if ok.mean() < 0.9:
        return {}
    x, u = x[ok], u[ok]
    b = np.linalg.solve(x.T @ x, x.T @ u)
    res = u - x @ b
    om = res.T @ res / len(res)
    af, as_ = b[0]
    g = np.array([as_, -af]) / (as_ - af)
    cotas = []
    for orden in ((0, 1), (1, 0)):  # cada orden de Cholesky da una cota de la cuota de informacion de futuros
        c = np.linalg.cholesky(om[np.ix_(orden, orden)])
        v = (g[list(orden)] @ c) ** 2
        cotas.append(100 * v[orden.index(0)] / v.sum())
    a, s = np.nan_to_num(ff), np.nan_to_num(fs)

    def corr(u, w):
        return float(np.corrcoef(u, w)[0, 1])

    def suma5(w):
        ac = np.r_[0, np.cumsum(w)]
        return ac[6:] - ac[1:-5]  # w[t+1..t+5]

    return {"componentes": 100 * g[0], "informacion": float(np.mean(cotas)), "cota_baja": min(cotas), "cota_alta": max(cotas),
            "adelanto_flujo": corr(a[:-5], suma5(s)) - corr(s[:-5], suma5(a)), "corr_mismo_segundo": corr(a, s), "alfa_fut": af, "alfa_spot": as_}


def main() -> None:
    dias = []
    for t in [t for t in MESES if t in (sys.argv[1:] or ["ajuste", "seleccion"])]:
        for mes in MESES[t]:
            g = {k: np.load(f"{REJILLAS}/s1_{k}_BTC_{mes}.npz") for k in ("futuros", "spot")}
            p = {k: pd.Series(g[k]["p"]).ffill(limit=60).to_numpy(float) for k in g}
            for d in range(len(p["spot"]) // 86400):
                q = slice(d * 86400, (d + 1) * 86400)
                r = un_dia(p["futuros"][q], p["spot"][q], g["futuros"]["d"][q], g["spot"]["d"][q])
                if r:
                    dias.append({"tramo": t, "dia": f"{mes}-{d + 1:02d}"} | r)
            print(mes, "hecho", flush=True)
    d = pd.DataFrame(dias)
    suf = "" if (d["tramo"] == "ajuste").any() else "_" + d["tramo"].iloc[-1]
    d.to_csv(TABLAS / f"E2_dias{suf}.tsv", sep="\t", index=False, float_format="%.5g")
    filas = []
    for t, g in d.groupby("tramo", sort=False):
        i = np.arange(len(g))
        for col, base, nom in (("componentes", 50, "cuota de futuros (componentes) menos 50"), ("informacion", 50, "cuota de futuros (informacion, punto medio) menos 50"),
                               ("adelanto_flujo", 0, "corr(futuros t, contado t+1..5 s) menos la inversa")):
            r = V.media(g[col] - base, i, i)
            filas.append({"familia": "E2", "hipotesis": nom, "celda": "BTC 1 s Binance", "estado": "preregistrado", "tramo": t, "n": r["n"], "n_ef": r["n"], "valor": g[col].mean(), "control": base,
                          "efecto": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"], "unidad": "puntos de %" if base else "correlacion",
                          "nota": f"cotas medias {g['cota_baja'].mean():.0f}-{g['cota_alta'].mean():.0f}; dias fuera de 0..100 {int(((g['componentes'] < 0) | (g['componentes'] > 100)).sum())}"})
    anota(filas, f"E2{suf}.tsv")


if __name__ == "__main__":
    main()
