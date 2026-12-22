"""Segunda cuenta de T53, sin base.py ni comun.py: sigma M1, Brier de P(mover > 1 %) a 1 h y Q4 a 24 h en la seleccion, desde los zip.

Tiene que dar lo publicado en T53_contrastes.tsv: brier_sigma-base_1h -0,01804 (n 39.384) y Q4a_24h -0,0798 (n 8.172 y 5.092).
"""
from __future__ import annotations

import glob

import numpy as np
import pandas as pd

RAIZ = "/datos/externo/binance-vision/klines"
FIN = "2025-07-01"
COLS = ["t", "o", "h", "l", "c", "x5", "x6", "x7", "x8", "x9", "x10", "x11"]


def precio(s: str) -> pd.DataFrame:
    partes = []
    for f in sorted(glob.glob(f"{RAIZ}/{s}USDT-1m-*.zip")):
        d = pd.read_csv(f, header=None, usecols=COLS[:5], names=COLS, low_memory=False)
        d = d[pd.to_numeric(d["t"], errors="coerce").notna()].astype(float)
        d["t"] = np.where(d["t"] > 1e14, d["t"] / 1000, d["t"])
        partes.append(d)
    d = pd.concat(partes).drop_duplicates("t")
    d.index = pd.to_datetime(d["t"], unit="ms", utc=True)
    return d.sort_index()[["o", "h", "l", "c"]].reindex(pd.date_range("2020-01-01", FIN, freq="min", tz="UTC", inclusive="left"))


def sigma(c: pd.Series) -> pd.Series:
    """Prevision diaria: regresion de ln RV sobre ayer, 7 y 30 dias, con lo anterior al primer dia del mes (365 casos minimos)."""
    r = np.log(c.resample("5min").last()).diff() ** 2
    rv = r.resample("1D").sum().where(r.resample("1D").count() >= 288)
    dias = pd.date_range("2020-01-01", FIN, freq="1D", tz="UTC")
    y = np.log(rv.where(rv > 0)).reindex(dias)
    x = pd.DataFrame({"uno": 1.0, "d": y.shift(1), "s": y.shift(1).rolling(7).mean(), "m": y.shift(1).rolling(30).mean()})
    out = pd.Series(np.nan, dias)
    for _, g in x.groupby([dias.year, dias.month]):
        for ini in g.index:  # el primer mes empieza el dia en que ya hay 365 casos
            ent = x[x.index < ini].assign(y=y).dropna()
            if len(ent) >= 365:
                a = ent[x.columns].to_numpy()
                w = np.linalg.solve(a.T @ a, a.T @ ent["y"].to_numpy())
                g = g[g.index >= ini]
                out[g.index] = np.exp(g.to_numpy() @ w / 2)
                break
    return out


def main() -> None:
    brier, casos = [], []
    for s in ("BTC", "ETH", "SOL"):
        p = precio(s)
        sg = sigma(p["c"])
        hora = p.resample("1h").agg({"o": "first", "h": "max", "l": "min"})
        d = pd.DataFrame({"x": np.maximum(hora["h"] / hora["o"] - 1, 1 - hora["l"] / hora["o"]), "s": sg.reindex(hora.index.floor("1D")).to_numpy() / 24**0.5}).dropna()
        ent, z = d[d.index < "2024-01-01"], d[d.index >= "2024-01-01"]
        r = (ent["x"] / ent["s"]).to_numpy()
        dicho, y = np.array([(r >= q).mean() for q in 0.01 / z["s"]]), (z["x"] >= 0.01).astype(float)
        brier.append(pd.DataFrame({"base": ((ent["x"] >= 0.01).mean() - y) ** 2, "sigma": (dicho - y) ** 2}))
        q1, q2 = (sg.shift(1).rolling(365, min_periods=180).quantile(q) for q in (1 / 3, 2 / 3))
        ter = pd.Series(np.where(sg.notna() & q1.notna(), (sg > q1).astype(int) + (sg > q2), -1), sg.index)
        v = p.resample("4h").agg({"o": "first", "h": "max", "l": "min"})
        alto, bajo = v["h"][::-1].rolling(6).max()[::-1], v["l"][::-1].rolling(6).min()[::-1]
        v = v.assign(corto=alto / v["o"] - 1, largo=1 - bajo / v["o"])["2024-01-01":"2025-06-28 00:00"]  # cabe el plazo de 72 h
        dia = v.index.floor("1D")
        for lado in ("largo", "corto"):
            casos.append(pd.DataFrame({"s": s, "lado": lado, "h": v.index.hour, "ter": ter.reindex(dia).to_numpy(),
                                       "dos": (v[lado].to_numpy() >= 2 * sg.reindex(dia).to_numpy()).astype(float)}))
    b, c = pd.concat(brier), pd.concat(casos)
    print(f"brier_sigma-base_1h seleccion: {(b['sigma'] - b['base']).mean():.5f} (n {len(b)})")
    a, z, k = c[c["ter"] == 2], c[c["ter"] == 0], ["s", "lado", "h"]
    control = (a.groupby(k).size() / len(a) * z.groupby(k)["dos"].mean()).sum()
    print(f"Q4a_24h seleccion: {a['dos'].mean() - control:.4f} (n {len(a)} y {len(z)}, control {control:.4f})")


if __name__ == "__main__":
    main()
