"""La vara comun: sigma prevista M1, remuestreo por bloques, controles por estratos, n efectivo y Holm.

Son las mismas funciones de la medicion de divergencias (T47, investigacion/2026-12-trading12/tdiv/scripts/lib.py), copiadas sin
cambiar la cuenta para que las cifras de las dos tareas se puedan comparar.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

ORIGEN = pd.Timestamp("2020-01-01", tz="UTC")
SEMILLA, REPLICAS = 32052, 10_000


def rv_diaria(c: np.ndarray) -> np.ndarray:
    """Suma de los 288 retornos de 5 min al cuadrado de cada dia UTC (cierre a cierre); NaN si falta alguno."""
    n5 = len(c) // 5
    c5 = c[4: n5 * 5: 5]
    r2 = np.full(n5, np.nan)
    r2[1:] = np.diff(np.log(c5)) ** 2
    d = n5 // 288
    x = r2[: d * 288].reshape(d, 288)
    return x.sum(1)


def sigma_m1(c: np.ndarray) -> np.ndarray:
    """Sigma diaria prevista por M1 (HAR en ln RV: ayer, 7 d, 30 d; reajuste mensual, 365 dias minimos).

    Elemento d = prevision para el dia UTC d hecha con dias < d: existe desde las 00:00Z del dia d. Un elemento de mas:
    el dia en curso, que todavia no tiene RV. Es la misma cuenta que investigacion/2026-12-revision/scripts/m1.py.
    """
    rv = rv_diaria(c)
    dias = len(c) // 1440 + 1
    z = np.full(dias, np.nan)
    with np.errstate(all="ignore"):
        z[: len(rv)] = np.log(np.where(rv > 0, rv, np.nan))
    s = pd.Series(z)
    x = np.stack([np.ones(dias), *[s.shift().rolling(k).mean().to_numpy() for k in (1, 7, 30)]], 1)
    ok = np.isfinite(x).all(1)
    ent = ok & np.isfinite(z)
    fechas = ORIGEN + pd.to_timedelta(np.arange(dias), unit="D")
    mes = fechas.year.to_numpy() * 12 + fechas.month.to_numpy()
    f = np.full(dias, np.nan)
    w, hecho = None, None
    for i in range(dias):
        if not ok[i]:
            continue
        if hecho != mes[i]:
            j = np.flatnonzero(ent[:i])
            if len(j) < 365:
                continue
            w = np.linalg.lstsq(x[j], z[j], rcond=None)[0]
            hecho = mes[i]
        f[i] = x[i] @ w
    return np.sqrt(np.exp(f))


_PESOS: dict[int, np.ndarray] = {}


def pesos(k: int) -> np.ndarray:
    if k not in _PESOS:
        _PESOS[k] = np.random.default_rng(SEMILLA).multinomial(k, [1 / k] * k, REPLICAS).astype(float)
    return _PESOS[k]


def _p(x: float, bs: np.ndarray) -> tuple[float, float, float]:
    bs = bs[np.isfinite(bs)]
    if len(bs) < REPLICAS / 2 or not np.isfinite(x):
        return np.nan, np.nan, np.nan
    lo, hi = np.quantile(bs, [0.025, 0.975])
    return lo, hi, (1 + (np.abs(bs - x) >= abs(x)).sum()) / (1 + len(bs))


def media(y: np.ndarray, bloque: np.ndarray, todos: np.ndarray) -> dict:
    """Media con IC 95 % por remuestreo de bloques. `todos` = los bloques del tramo (tambien los que no tienen casos)."""
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    y, i = y[ok], np.searchsorted(todos, np.asarray(bloque)[ok])
    k = len(todos)
    if len(y) == 0:
        return {"n": 0, "x": np.nan, "li": np.nan, "ls": np.nan, "p": np.nan}
    w = pesos(k)
    with np.errstate(all="ignore"):
        bs = (w @ np.bincount(i, y, k)) / (w @ np.bincount(i, minlength=k))
    lo, hi, p = _p(y.mean(), bs)
    return {"n": len(y), "x": y.mean(), "li": lo, "ls": hi, "p": p}


def contra_estratos(y, bloque, estrato, yc, bloque_c, estrato_c, todos) -> dict:
    """Media de los casos menos la de su control, estrato a estrato (peso de cada estrato = casos), remuestreada a la vez."""
    y, yc = np.asarray(y, float), np.asarray(yc, float)
    a, c = np.isfinite(y), np.isfinite(yc)
    y, bloque, estrato = y[a], np.asarray(bloque)[a], np.asarray(estrato)[a]
    yc, bloque_c, estrato_c = yc[c], np.asarray(bloque_c)[c], np.asarray(estrato_c)[c]
    comunes = np.intersect1d(estrato, estrato_c)
    a, c = np.isin(estrato, comunes), np.isin(estrato_c, comunes)
    y, bloque, estrato, yc, bloque_c, estrato_c = y[a], bloque[a], estrato[a], yc[c], bloque_c[c], estrato_c[c]
    if len(y) == 0:
        return {"n": 0, "nc": 0, "x": np.nan, "li": np.nan, "ls": np.nan, "p": np.nan}
    k, q = len(todos), len(comunes)

    def tabla(v, bl, es):
        ij = np.searchsorted(todos, bl) * q + np.searchsorted(comunes, es)
        return np.bincount(ij, v, k * q).reshape(k, q), np.bincount(ij, minlength=k * q).reshape(k, q)

    sy, ny = tabla(y, bloque, estrato)
    sc, nc = tabla(yc, bloque_c, estrato_c)
    w = np.vstack([np.ones(k), pesos(k)])
    with np.errstate(all="ignore"):
        cn = w @ ny
        mc = np.divide(w @ sc, w @ nc)
        falta = (cn > 0) & ~np.isfinite(mc)  # estrato con casos y sin control en esa replica: fuera de esa replica
        cn = np.where(falta, 0, cn)
        mc = np.where(np.isfinite(mc), mc, 0)
        sumy = np.where(falta, 0, w @ sy).sum(1)
        tot = cn.sum(1)
        d = sumy / tot - (cn * mc).sum(1) / tot
    lo, hi, p = _p(d[0], d[1:])
    return {"n": len(y), "nc": len(yc), "x": d[0], "li": lo, "ls": hi, "p": p, "control": float(y.mean() - d[0])}


def n_efectivo(e: np.ndarray, m_h: int) -> int:
    """Casos que no se pisan: se recorren en orden de hora (las monedas juntas) y cuenta el que entra tras vencer el anterior."""
    libre, n = -1, 0
    for x in np.sort(np.asarray(e)):
        if x >= libre:
            n, libre = n + 1, x + m_h
    return n


def holm(p: np.ndarray) -> np.ndarray:
    """p ajustada de Holm; las NaN no cuentan como prueba."""
    p = np.asarray(p, float)
    out = np.full(len(p), np.nan)
    v = np.flatnonzero(np.isfinite(p))
    o = v[np.argsort(p[v], kind="stable")]
    ac = 0.0
    for r, i in enumerate(o):
        ac = max(ac, min(1.0, (len(o) - r) * p[i]))
        out[i] = ac
    return out
