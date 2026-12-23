"""Siete celdas contadas aparte (C2, C6, C18, C19, C20, C26, C35), desde las matrices y sin usar los guiones del estudio ni los del envoltorio.

Cada una recibe la base TAL COMO LLEGA y los huecos en minutos; los quita ella misma. De prestado solo la prevision de volatilidad (vara.sigma_m1) en C26.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ORIGEN = pd.Timestamp("2020-01-01", tz="UTC")
PERP, CONTADO = ["bin_perp", "byb_perp", "okx_perp"], ["bin_spot", "byb_spot", "okx_spot"]


def m(x: str) -> int:
    return int((pd.Timestamp(x, tz="UTC") - ORIGEN).total_seconds() // 60)


def serie(base: Path, nombre: str, fuera: list[tuple] = ()) -> np.ndarray:
    x = np.array(np.load(base / f"{nombre}.npy"), float)
    for a, z in fuera:
        x[m(a): m(z)] = np.nan
    return x


def velas5(base: Path, h: dict, a: str, z: str) -> pd.DataFrame:
    """Velas de 5 min de BTC con cambio, flujo de futuros y de contado (MUSD), solo las que tienen sus cinco minutos."""
    c, sc = serie(base, "BTC_c", h.get("precio", [])), serie(base, "BTC_sc", h.get("cinta_spot", []))
    p = (pd.Series(np.log(c)).ffill(limit=5) + pd.Series(np.log(sc)).ffill(limit=5)).to_numpy() / 2
    f = sum(serie(base, "BTC_d_" + k, h.get("cinta", []) if k == "bin_perp" else []) for k in PERP) / 1e6
    s = sum(serie(base, "BTC_d_" + k, h.get("cinta_spot", []) if k == "bin_spot" else []) for k in CONTADO) / 1e6
    i0, i1 = m(a), m(z)
    d = pd.DataFrame({"i": np.arange(i0, i1), "dp": p[i0:i1] - p[i0 - 1: i1 - 1], "f": f[i0:i1], "s": s[i0:i1]})
    d["ok"] = d[["dp", "f", "s"]].notna().all(axis=1)
    g = d.groupby(d["i"] // 5).agg(ok=("ok", "sum"), f=("f", "sum"), s=("s", "sum"))
    fin = g.index.to_numpy() * 5 + 4
    g["r"] = p[fin] - p[fin - 5]
    return g[(g["ok"] == 5) & g["r"].notna()].reset_index(names="v")


def c6(base, h, a, z) -> tuple[int, float]:
    """Dias enteros (el 95 % de sus minutos) de los meses que tienen buenos al menos la mitad de sus dias en la ventana."""
    c, sc = serie(base, "BTC_c", h.get("precio", [])), serie(base, "BTC_sc")
    p = (pd.Series(np.log(c)).ffill(limit=5) + pd.Series(np.log(sc)).ffill(limit=5)).to_numpy() / 2
    f = sum(serie(base, "BTC_d_" + k, h.get("cinta", []) if k == "bin_perp" else []) for k in PERP) / 1e6
    s = sum(serie(base, "BTC_d_" + k) for k in CONTADO) / 1e6
    filas = []
    for d in range(m(a) // 1440, m(z) // 1440):
        i = np.arange(d * 1440, d * 1440 + 1440)
        r = p[i[-1]] - p[i[0] - 1]
        bien = np.isfinite(p[i] - p[i - 1] + f[i] + s[i]).sum() >= 0.95 * 1440 and np.isfinite(r)
        filas.append(((ORIGEN + pd.Timedelta(days=d)).strftime("%Y-%m"), bien, r, np.nansum(f[i]), np.nansum(s[i])))
    g = pd.DataFrame(filas, columns=["mes", "bien", "r", "f", "s"])
    g = g[g["bien"] & (g.groupby("mes")["bien"].transform("mean") >= 0.5)]
    y, f, s = ((g[k] - g.groupby("mes")[k].transform("mean")) / g.groupby("mes")[k].transform("std") for k in ("r", "f", "s"))
    todo = _r2(y, f, s)
    return len(g), 100 * (_r2(y, f) + todo - _r2(y, s)) / 2 / todo - 50


def _r2(y, *x) -> float:
    x = np.column_stack([np.ones(len(y)), *x])
    return 1 - np.var(y - x @ np.linalg.lstsq(x, y, rcond=None)[0]) / np.var(y)


def c2(base, h, a, z) -> tuple[int, float]:
    g = velas5(base, h, a, z)
    mes = (ORIGEN + pd.to_timedelta(g["v"] * 5, unit="min")).dt.strftime("%Y-%m")
    y, f, s = ((g[k] - g.groupby(mes)[k].transform("mean")) / g.groupby(mes)[k].transform("std") for k in ("r", "f", "s"))
    todo = _r2(y, f, s)
    return len(g), 100 * (_r2(y, f) + todo - _r2(y, s)) / 2 / todo - 50


def c20(base, h, a, z) -> tuple[int, float]:
    g = velas5(base, h, a, z)
    b = np.linalg.lstsq(np.column_stack([np.ones(len(g)), g["f"], g["s"]]), g["r"], rcond=None)[0]
    return len(g), float(np.log(b[2] / b[1]))


def dias_de_segundos(s1: Path, malos: list[str]):
    for mes in ("2027-03", "2027-06"):
        z = {k: np.load(s1 / f"s1_{k}_BTC_{mes}.npz")["d"].astype(float) for k in ("futuros", "spot")}
        for j in range(len(z["spot"]) // 86400):
            if f"{mes}-{j + 1:02d}" not in malos:
                yield (z[k][j * 86400: (j + 1) * 86400] for k in ("futuros", "spot"))


def _luego(x: np.ndarray) -> np.ndarray:
    return np.lib.stride_tricks.sliding_window_view(x[1:], 5).sum(1)


def c18(s1, malos) -> tuple[int, float]:
    d = [np.corrcoef(f[:-5], _luego(s))[0, 1] - np.corrcoef(s[:-5], _luego(f))[0, 1] for f, s in dias_de_segundos(s1, malos)]
    return len(d), float(np.mean(d))


def c19(s1, malos) -> tuple[int, float]:
    d = []
    for f, s in dias_de_segundos(s1, malos):
        f, s = (f - f.mean()) / f.std(), (s - s.mean()) / s.std()
        x = np.column_stack([f[:-5], s[:-5]])
        bf, bs = (np.linalg.lstsq(x, _luego(w) / _luego(w).std(), rcond=None)[0] for w in (f, s))
        d.append(bf[1] - bs[0])
    return len(d), float(np.mean(d))


def c26(base, h, a, z) -> tuple[int, float]:
    """Avisos de libro cargado (1 %) y lo que se mueve la hora siguiente, en sigmas, contra todos los momentos de su trimestre, hora y tipo de dia."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tfluc/scripts"))
    import vara

    o, c = serie(base, "BTC_o", h.get("precio", [])), serie(base, "BTC_c", h.get("precio", []))
    sig = vara.sigma_m1(c)
    p = pd.read_parquet(base / "prof_BTC.parquet", columns=["t", "c1", "v1"])
    e = np.arange(m("2023-01-01"), m(z) + 1, 5)
    j = np.searchsorted(p["t"].to_numpy(), e * 60.0) - 1
    f = p.iloc[np.maximum(j, 0)]
    i = pd.Series(((f["c1"].astype(float) - f["v1"]) / (f["c1"].astype(float) + f["v1"])).to_numpy())
    i[(j < 0) | (e * 60 - f["t"].to_numpy() > 120)] = np.nan
    q = {x: i.shift().rolling(30 * 288, min_periods=int(0.8 * 30 * 288)).quantile(x) for x in (0.1, 0.5, 0.9)}
    caso = np.zeros(len(e), bool)
    for dentro in ((i > q[0.9]), (i < q[0.1])):
        caso |= (dentro & (dentro.astype(int).shift().rolling(12, min_periods=1).sum().fillna(0) == 0)).to_numpy()
    d = pd.DataFrame({"e": e, "caso": caso})[(q[0.5].notna() & i.notna()).to_numpy() & (e >= m(a)) & (e + 60 <= m(z)) & (e + 60 < len(o))]
    k = d["e"].to_numpy()
    d["y"] = np.abs(np.log(o[k + 60] / o[k])) / (sig[k // 1440] * np.sqrt(60 / 1440))
    t = ORIGEN + pd.to_timedelta(k, unit="min")
    d["g"] = [f"{x.year}-{x.quarter}-{x.hour}-{x.dayofweek >= 5}" for x in t]
    d = d[np.isfinite(d["y"])]
    y = d[d["caso"]]
    return len(y), float((y["y"] - y["g"].map(d.groupby("g")["y"].mean())).mean())


def c35(base: Path, casos: Path, a: str, z: str) -> tuple[int, float]:
    """De los casos que deja gq.py (zonas y placebos, sin quitar ventanas): fuera los que en [T - 1 min, T + 73 h) tienen un minuto sin precio."""
    d = pd.read_parquet(casos)
    d = d[(d["e"] >= m(a)) & (d["e"] + 3 * 1440 <= m(z)) & (d["t1"] != -2)]
    entra = np.zeros(len(d), bool)
    for s in d["s"].unique():
        x = np.stack([serie(base, f"{s}_{k}") for k in "ohlc"]).sum(0)
        q = np.flatnonzero(d["s"] == s)
        entra[q] = [np.isfinite(x[e - 1: e + 73 * 60]).all() for e in d["e"].to_numpy()[q]]
    d = d[entra & (d["t1"] >= 0) & (d["t2"] > 0)].copy()
    t = ORIGEN + pd.to_timedelta(d["e"], unit="min")
    d["g"], d["y"] = d["s"] + t.dt.year.astype(str) + t.dt.quarter.astype(str), 100.0 * (d["t3"] > 0)
    y = d[d["juego"] == 0]
    return len(y), float((y["y"] - y["g"].map(d[d["juego"] > 0].groupby("g")["y"].mean())).mean())
