"""T50: reparto del movimiento entre futuros y contado. Momentos, reparto de Shapley, empuje y el indicador en vivo.

Todo se calcula desde diez sumas por bloque (n, r, F, S, rr, FF, SS, rF, rS, FS), que se pueden sumar, remuestrear e intercambiar.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from comun import a_minuto, carga, mes_de, sigma_diaria, sigma_en

FUT = ["bin_perp", "byb_perp", "okx_perp"]
SPOT = ["bin_spot", "byb_spot", "okx_spot"]
DESDE = a_minuto("2023-01-01")
INTERCAMBIO = [0, 1, 3, 2, 4, 6, 5, 8, 7, 9]  # las diez sumas con F y S cambiados de sitio
R2_MIN = 0.149  # F(2, 57) al 1 % con 60 minutos
VENTANA, MINIMOS, PREVIO = 60, 54, 7 * 1440


def series(s: str, hasta: int | None = None, precio: str = "medio") -> dict:
    """Por minuto: p (log del precio), r, F y S en MUSD y ok (los seis mercados y los dos precios medidos)."""
    b = carga(s, ["c", "sc", *("d_" + m for m in FUT + SPOT)], hasta)
    with np.errstate(all="ignore"):
        pf, ps = (pd.Series(np.log(b[k])).ffill(limit=5).to_numpy() for k in ("c", "sc"))
    p = {"medio": (pf + ps) / 2, "futuros": pf, "contado": ps}[precio]
    f, c = (sum(b["d_" + m] for m in g) / 1e6 for g in (FUT, SPOT))
    r = np.r_[np.nan, np.diff(p)]
    return {"p": p, "r": r, "F": f, "S": c, "ok": np.isfinite(r) & np.isfinite(f) & np.isfinite(c)}


def velas(z: dict, m: int) -> dict:
    """Velas de m minutos ancladas a las 00:00Z del 2020-01-01; sin dato si falta mas del 5 % de los minutos."""
    n = len(z["r"]) // m
    ok = z["ok"][: n * m].reshape(n, m).mean(1) >= 0.95
    out = {"e": np.arange(n) * m}
    for k in "FS":
        out[k] = np.where(ok, np.nansum(z[k][: n * m].reshape(n, m), 1), np.nan)
    fin = z["p"][m - 1: n * m: m]
    out["r"] = np.where(ok, fin - np.r_[np.nan, fin[:-1]], np.nan)
    out["ok"] = np.isfinite(out["r"] + out["F"] + out["S"])
    return out


def meses_sin_dato(v: dict, m: int, a: int, z: int) -> list[int]:
    """Enmienda 1: meses (ano * 12 + mes - 1) con menos de la mitad de sus velas validas, de las que caben enteras en [a, z)."""
    q = (v["e"] >= a) & (v["e"] + m <= z)
    if not q.any():
        return []
    mes = mes_de(v["e"][q])
    ini = int(mes.min())
    validas, todas = np.bincount(mes - ini, v["ok"][q]), np.bincount(mes - ini)
    return [ini + int(i) for i in np.flatnonzero(2 * validas < todas)]


def productos(r, f, s) -> np.ndarray:
    return np.stack([np.ones(len(r)), r, f, s, r * r, f * f, s * s, r * f, r * s, f * s], 1)


def sumas(x: np.ndarray, grupo: np.ndarray, k: int) -> np.ndarray:
    return np.stack([np.bincount(grupo, x[:, j], k) for j in range(10)], 1)


def _cov(m: np.ndarray):
    n = m[..., 0]
    a = [m[..., i] / n for i in (1, 2, 3)]
    return [m[..., 4] / n - a[0] ** 2, m[..., 5] / n - a[1] ** 2, m[..., 6] / n - a[2] ** 2,
            m[..., 7] / n - a[0] * a[1], m[..., 8] / n - a[0] * a[2], m[..., 9] / n - a[1] * a[2]]


def reparto(m: np.ndarray) -> dict:
    """De las diez sumas (ultima dimension): R2 solo F, solo S y juntos, parte de futuros (Shapley, en %) y las dos lambdas."""
    with np.errstate(all="ignore"):
        rr, ff, ss, rf, rs, fs = _cov(np.asarray(m, float))
        det = ff * ss - fs * fs
        lf, ls = (rf * ss - rs * fs) / det, (rs * ff - rf * fs) / det
        r2f, r2s, r2 = rf * rf / rr / ff, rs * rs / rr / ss, (lf * rf + ls * rs) / rr
        return {"r2f": r2f, "r2s": r2s, "r2": r2, "parte": 100 * ((r2f + r2 - r2s) / 2) / r2, "lf": lf, "ls": ls}


def tipifica(x: np.ndarray, grupo: np.ndarray) -> np.ndarray:
    g = pd.Series(x).groupby(grupo)
    return ((x - g.transform("mean")) / g.transform("std")).to_numpy()


def _movil(x: np.ndarray, m: int) -> np.ndarray:
    """Fila i = suma de las m filas anteriores a i (x[i-m:i]); con menos de m filas, NaN."""
    ac = np.vstack([np.zeros(x.shape[1]), np.cumsum(x, 0)])
    out = np.full_like(ac, np.nan)
    out[m:] = ac[m:] - ac[:-m]
    return out


def indicador(z: dict, sig: np.ndarray, e: np.ndarray, ventana: int = VENTANA) -> pd.DataFrame:
    """Quien empuja en los `ventana` minutos cerrados antes de e. Solo usa minutos < e. X = parte de futuros en %."""
    ok = z["ok"]
    x = productos(*(np.where(ok, z[k], 0.0) for k in ("r", "F", "S"))) * ok[:, None]
    m = _movil(x, ventana)[e]
    v5 = velas(z, 5)
    x5 = productos(*(np.where(v5["ok"], v5[k], 0.0) for k in ("r", "F", "S"))) * v5["ok"][:, None]
    m5 = _movil(x5, PREVIO // 5)[e // 5]
    lam = reparto(np.where(m5[:, :1] >= 0.8 * PREVIO / 5, m5, np.nan))
    a = reparto(m)
    ef, es = lam["lf"] * m[:, 2], lam["ls"] * m[:, 3]
    mov = m[:, 1]
    with np.errstate(all="ignore"):
        b = 100 * ef / (ef + es)
        s = sigma_en(sig, e, ventana)
        falta = ~(m[:, 0] >= MINIMOS / VENTANA * ventana) | ~np.isfinite(b) | ~np.isfinite(s)
        quieto = np.abs(mov) < 0.5 * s
        nada = ~(a["r2"] >= R2_MIN)
        choca = (np.abs(a["parte"] - b) > 20) | ((a["parte"] - 50) * (b - 50) < 0) | ((ef + es) * mov < 0)
        xx = np.clip((a["parte"] + b) / 2, 0, 100)
    est = np.select([falta, quieto, nada, choca, xx >= 60, xx <= 40], ["sin dato", "sin empuje", "no se explica", "no se distingue", "futuros", "spot"], "los dos")
    return pd.DataFrame({"e": e, "estado": est, "A": a["parte"], "B": b, "X": xx, "R": mov * 1e4, "r2": a["r2"], "n": m[:, 0]})


def lider(estado: np.ndarray) -> np.ndarray:
    """Ultimo lider nombrado hasta cada hora (1 futuros, -1 spot, 0 ninguno todavia)."""
    v = pd.Series(np.select([estado == "futuros", estado == "spot"], [1.0, -1.0], np.nan))
    return v.ffill().fillna(0).to_numpy(int)


def barajado(z: dict, bloque: int, azar: np.random.Generator) -> tuple[dict, dict]:
    """Flujos entre su desviacion de los 7 dias anteriores (una por dia) y los mismos con F y S cambiados al azar por bloques."""
    n = len(z["r"])
    dia = np.arange(n) // 1440
    out = dict(z)
    for k in "FS":
        x = np.where(z["ok"], z[k], np.nan)
        d = pd.DataFrame({"x": x, "x2": x * x, "n": np.isfinite(x)}).groupby(dia).sum().rolling(7).sum().shift()
        sd = np.sqrt(d["x2"] / d["n"] - (d["x"] / d["n"]) ** 2).to_numpy()
        out[k] = z[k] / sd[dia]
    out["ok"] = z["ok"] & np.isfinite(out["F"] + out["S"])
    cambia = azar.random(n // bloque + 1)[np.arange(n) // bloque] < 0.5
    bar = dict(out)
    bar["F"], bar["S"] = np.where(cambia, out["S"], out["F"]), np.where(cambia, out["F"], out["S"])
    return out, bar


def prepara(s: str, hasta: int | None = None) -> tuple[dict, np.ndarray]:
    return series(s, hasta), sigma_diaria(s, hasta)
