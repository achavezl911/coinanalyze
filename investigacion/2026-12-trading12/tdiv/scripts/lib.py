"""Piezas comunes de TDIV: velas por marco, pivotes confirmados, sigma de M1, desenlaces y contrastes.

Convenio de tiempo (R1): el minuto i va de ORIGEN + i a ORIGEN + i + 1 min. La vela j de un marco de m minutos cubre los
minutos [j*m, (j+1)*m) y se conoce en el minuto (j+1)*m. Un aviso que nace al cierre de la vela j entra a la apertura
del minuto (j+1)*m. Nada de lo que devuelve este modulo para el instante T usa un minuto >= T, salvo los desenlaces.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from base import ACTIVOS, ORIGEN, SALIDA, carga
from numpy.lib.stride_tricks import sliding_window_view

MARCOS = {"3m": 3, "9m": 9, "15m": 15, "1h": 60, "4h": 240, "8h": 480, "1d": 1440, "3d": 4320, "9d": 12960}
K = 3  # velas a cada lado de un pivote (la misma k que usa ya produccion en _pivot_structure)
SEPARACION = 60  # velas como mucho entre los dos pivotes que se comparan
HORIZONTE = 10  # velas del propio marco
COSTE = 11 + 1 + 0.5  # pb ida y vuelta: comision + diferencial + deslizamiento (200 USD); el funding va aparte
ESTRES = 2.0
SEMILLA, REPLICAS = 32052, 10_000
TRAMOS = {"ajuste": ("2020-01-01", "2024-01-01"), "seleccion": ("2024-01-01", "2025-07-01"),
          "usado": ("2025-07-01", "2026-12-16")}


def a_minuto(fecha: str) -> int:
    return int((pd.Timestamp(fecha, tz="UTC") - ORIGEN).total_seconds() // 60)


def a_fecha(i):
    return ORIGEN + pd.to_timedelta(np.asarray(i), unit="min")


# ------------------------------------------------------------------ velas, OI y sigma
def velas(b: dict, m: int) -> dict[str, np.ndarray]:
    """Velas CERRADAS de m minutos. Vela con menos del 90 % de sus minutos con precio: NaN."""
    n = len(b["c"]) // m
    f = {k: b[k][: n * m].reshape(n, m) for k in b}
    c = f["c"]
    hay = np.isfinite(c)
    ok = hay.mean(1) >= 0.9
    out = {"ok": ok}
    with np.errstate(all="ignore"):
        prim = np.argmax(hay, 1)
        ult = m - 1 - np.argmax(hay[:, ::-1], 1)
        filas = np.arange(n)
        out["o"] = np.where(ok, f["o"][filas, prim], np.nan)
        out["c"] = np.where(ok, c[filas, ult], np.nan)
        out["h"] = np.where(ok, np.fmax.reduce(f["h"], 1), np.nan)
        out["l"] = np.where(ok, np.fmin.reduce(f["l"], 1), np.nan)
        for k in ("v", "dperp", "vspot", "dspot", "vperp3", "dperp3", "vspot3", "dspot3"):
            if k in f:
                x = f[k]
                sano = np.isfinite(x).mean(1) >= 0.9
                out[k] = np.where(sano & ok, np.nansum(x, 1), np.nan)
        for k in ("oi", "oi_bybit"):
            if k in f:  # ultimo OI conocido al cierre, de hace 10 min como mucho
                cola = f[k][:, -min(m, 10):]
                v = np.isfinite(cola)
                j = cola.shape[1] - 1 - np.argmax(v[:, ::-1], 1)
                out[k] = np.where(v.any(1), cola[filas, j], np.nan)
    return out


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


# ------------------------------------------------------------------ pivotes y pares
def pivotes(x: np.ndarray, k: int = K) -> np.ndarray:
    """Indices de los maximos fractales de x: mayor que las k velas anteriores y no menor que las k siguientes.

    El pivote de la vela p solo EXISTE al cierre de la vela p + k. Con NaN en la ventana no hay pivote. Minimos: pivotes(-l).
    """
    n = len(x)
    if n < 2 * k + 1:
        return np.empty(0, dtype=int)
    w = sliding_window_view(x, 2 * k + 1)
    centro = w[:, k]
    izq, der = w[:, :k].max(1), w[:, k + 1:].max(1)  # max propaga NaN: comparacion falsa
    with np.errstate(invalid="ignore"):
        return np.flatnonzero((centro > izq) & (centro >= der)) + k


def pares(p: np.ndarray, malas: np.ndarray, separacion: int = SEPARACION, k: int = K) -> tuple[np.ndarray, np.ndarray]:
    """Pivotes consecutivos (p1, p2) a <= `separacion` velas y sin ninguna vela mala desde p1 hasta la confirmacion."""
    if len(p) < 2:
        return np.empty(0, dtype=int), np.empty(0, dtype=int)
    p1, p2 = p[:-1], p[1:]
    ac = np.r_[0, np.cumsum(malas)]
    ok = (p2 - p1 <= separacion) & (ac[np.minimum(p2 + k + 1, len(malas))] - ac[p1] == 0)
    return p1[ok], p2[ok]


def divergencias(v: dict, ind: np.ndarray, tipo: str, sin_signo: bool = False, extremo=None) -> pd.DataFrame:
    """Pares de pivotes con el patron de precio de `tipo`, y si el indicador lo desmiente (div) o lo confirma.

    tipo 'regular': maximo mas alto (lado -1, aviso bajista) o minimo mas bajo (lado +1). 'oculta': maximo mas bajo
    (lado -1) o minimo mas alto (lado +1). `sin_signo` (volumen, OI): el segundo extremo se desmiente si el indicador es
    MENOR en los dos lados. `extremo` = (alto, bajo): solo cuenta si el indicador en p1 esta en esa zona.
    Columnas: j (vela de confirmacion), lado, p1, p2, dp (|ln| entre extremos), div.
    """
    trozos = []
    malas = ~v["ok"]
    for lado, x in ((-1, v["h"]), (1, -v["l"])):
        p1, p2 = pares(pivotes(x), malas)
        with np.errstate(invalid="ignore"):
            a, b = x[p1], x[p2]
            i1, i2 = ind[p1], ind[p2]
            patron = b > a if tipo == "regular" else b < a
            if sin_signo:
                div = i2 < i1
            elif tipo == "regular":
                div = i2 < i1 if lado == -1 else i2 > i1
            else:
                div = i2 > i1 if lado == -1 else i2 < i1
            usa = patron & np.isfinite(i1) & np.isfinite(i2)
            if extremo is not None:
                usa &= i1 >= extremo[0] if lado == -1 else i1 <= extremo[1]
        d = pd.DataFrame({"j": p2 + K, "lado": lado, "p1": p1, "p2": p2, "dp": np.abs(np.log(np.abs(b) / np.abs(a))), "div": div})
        trozos.append(d[usa & (p2 + K < len(v["ok"]))])
    return pd.concat(trozos).sort_values(["j", "lado"], ignore_index=True)


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    """RSI de Wilder sobre cierres; se reinicia tras una vela mala y necesita n variaciones."""
    out = np.full(len(c), np.nan)
    d = np.diff(c, prepend=np.nan)
    ini = 0
    malos = np.flatnonzero(~np.isfinite(d))
    for a, z in zip(malos, np.r_[malos[1:], len(c)], strict=True):
        ini = a + 1
        if z - ini < n:
            continue
        x = d[ini:z]
        g, p = np.clip(x, 0, None), np.clip(-x, 0, None)
        eg, ep = np.empty(len(x)), np.empty(len(x))
        for s, e in ((g, eg), (p, ep)):
            semilla = s[:n].mean()
            y = np.r_[semilla, s[n:]]
            e[n - 1:] = pd.Series(y).ewm(alpha=1 / n, adjust=False).mean().to_numpy()
        with np.errstate(all="ignore"):
            r = 100 - 100 / (1 + eg[n - 1:] / ep[n - 1:])
        r = np.where((ep[n - 1:] == 0) & (eg[n - 1:] == 0), 50.0, r)
        out[ini + n - 1: z] = r
    return out


# ------------------------------------------------------------------ desenlaces
CAMPOS = ["p0", "sig", "ret", "sube", "baja"] + [f"{a}{q}" for a in ("L1", "L2", "C1", "C2") for q in ("_pb", "_res", "_fund")]


def desenlaces(b: dict, e: np.ndarray, horas_min, sigma_h: np.ndarray, trozo: int = 6_000_000) -> dict[str, np.ndarray]:
    """Lo que paso tras entrar a la apertura del minuto e: barreras a 1 y 2 sigma_h, salida al vencer a `horas_min` minutos.

    ret = retorno simple al vencer; sube/baja = recorrido maximo a cada lado (todo fraccion). L1/L2/C1/C2 = largo o corto con
    objetivo a 1 o 2 sigma y stop a 1 sigma: _pb bruto en pb, _res (1 objetivo, -1 stop, 0 vence), _fund pagado en pb. Las dos
    barreras en el mismo minuto = stop. Si el minuto abre mas alla del stop, sale a esa apertura.
    """
    n = len(e)
    e = np.asarray(e, dtype=np.int64)
    out = {k: np.full(n, np.nan) for k in CAMPOS}
    m = int(horas_min)
    ac_malos = np.r_[0, np.cumsum(~np.isfinite(b["c"]))]
    fund = np.where(np.isfinite(b["fund"]), b["fund"], 0.0)
    ac_f = np.r_[0, np.cumsum(fund)] * 1e4  # ac_f[i] = pagos en minutos < i
    sin_f = np.r_[0, np.cumsum(~np.isfinite(b["fund"]))]
    dentro = (e >= 0) & (e + m <= len(b["c"]))
    val = np.flatnonzero(dentro)
    p0 = b["o"][e[val]]
    faltan = ac_malos[e[val] + m] - ac_malos[e[val]]
    val = val[np.isfinite(p0) & np.isfinite(sigma_h[val]) & (sigma_h[val] > 0) & (faltan <= 0.05 * m)]
    paso = max(1, trozo // m)
    rel = np.arange(m)
    for a in range(0, len(val), paso):
        q = val[a: a + paso]
        ee, s = e[q], sigma_h[q]
        ix = ee[:, None] + rel
        p = b["o"][ee]
        hi = b["h"][ix] / p[:, None] - 1
        lo = 1 - b["l"][ix] / p[:, None]
        hi[~np.isfinite(hi)] = -1
        lo[~np.isfinite(lo)] = -1
        c = b["c"][ix[:, ::-1]]
        ult = np.argmax(np.isfinite(c), 1)
        ret = c[np.arange(len(q)), ult] / p - 1
        out["p0"][q], out["sig"][q], out["ret"][q] = p, s, ret
        out["sube"][q], out["baja"][q] = np.maximum(hi.max(1), 0), np.maximum(lo.max(1), 0)

        def primero(x, nivel):
            t = x >= nivel[:, None]
            i = np.argmax(t, 1)
            return np.where(t[np.arange(len(t)), i], i, m)

        tu1, tu2, td1, td2 = primero(hi, s), primero(hi, 2 * s), primero(lo, s), primero(lo, 2 * s)
        for nom, signo, tp, sl, kt in (("L1", 1, tu1, td1, 1), ("L2", 1, tu2, td1, 2), ("C1", -1, td1, tu1, 1), ("C2", -1, td2, tu1, 2)):
            gana, pierde = tp < sl, (sl <= tp) & (sl < m)
            sal = np.where(gana, tp, np.where(pierde, sl, m - 1))
            abre = signo * (b["o"][ee + sal] / p - 1)
            stop = np.where(np.isfinite(abre), np.minimum(-s, abre), -s)
            r = np.where(gana, kt * s, np.where(pierde, stop, signo * ret))
            out[nom + "_pb"][q] = r * 1e4
            out[nom + "_res"][q] = np.where(gana, 1, np.where(pierde, -1, 0))
            # pagos despues de entrar y hasta el final del minuto de salida, incluido (como en T46)
            z = np.minimum(ee + sal + 2, len(ac_f) - 1)
            fp = signo * (ac_f[z] - ac_f[ee + 1])
            out[nom + "_fund"][q] = np.where(sin_f[z] == sin_f[ee + 1], fp, np.nan)
    return out


def sigma_en(sig: np.ndarray, e: np.ndarray, m: int) -> np.ndarray:
    """Sigma de M1 vigente en el minuto e, llevada a un horizonte de m minutos con la raiz del tiempo."""
    d = np.asarray(e) // 1440
    s = np.full(len(d), np.nan)
    ok = d < len(sig)
    s[ok] = sig[d[ok]]
    return s * np.sqrt(m / 1440)


def con_lado(u: dict, i: np.ndarray, lado: np.ndarray) -> pd.DataFrame:
    """Desenlace visto desde el lado del aviso: r (sigmas a favor al vencer), mfe, mae, rec (el mayor de los dos) y barreras."""
    lado = np.asarray(lado)
    s = u["sig"][i]
    largo = lado > 0
    d = pd.DataFrame({"r": lado * u["ret"][i] / s, "mfe": np.where(largo, u["sube"][i], u["baja"][i]) / s,
                      "mae": np.where(largo, u["baja"][i], u["sube"][i]) / s})
    d["rec"] = d[["mfe", "mae"]].max(axis=1)
    for q in ("1", "2"):
        pb = np.where(largo, u["L" + q + "_pb"][i], u["C" + q + "_pb"][i])
        fu = np.where(largo, u["L" + q + "_fund"][i], u["C" + q + "_fund"][i])
        d["res" + q] = np.where(largo, u["L" + q + "_res"][i], u["C" + q + "_res"][i])
        d["bruto" + q] = pb
        d["neto" + q] = pb - fu - COSTE
    return d


# ------------------------------------------------------------------ universo por marco (todas las velas como entrada)
def ruta_universo(s: str, marco: str):
    return SALIDA / "universo" / f"{s}_{marco}.npz"


def universo(s: str, marco: str) -> dict[str, np.ndarray]:
    with np.load(ruta_universo(s, marco)) as z:
        return {k: z[k] for k in z.files}


def tramo_de(e: np.ndarray, m_h: int) -> np.ndarray:
    """Tramo del minuto de entrada, vacio si el horizonte cruza el final del tramo (purga)."""
    out = np.full(len(e), "", dtype=object)
    for nom, (a, z) in TRAMOS.items():
        out[(e >= a_minuto(a)) & (e + m_h <= a_minuto(z))] = nom
    return out


def bloque_de(e: np.ndarray, m: int) -> np.ndarray:
    """Bloque del remuestreo: mes natural; trimestre en 3d y ano en 9d (siempre >= horizonte)."""
    t = a_fecha(e)
    if m >= 12960:
        return t.year.to_numpy()
    if m >= 4320:
        return t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3
    return t.year.to_numpy() * 12 + t.month.to_numpy()


def celda_de(e: np.ndarray, m: int) -> np.ndarray:
    """Celda de la tasa base: trimestre x hora UTC x (fin de semana o no); ano entero en 3d y 9d."""
    t = a_fecha(e)
    if m >= 4320:
        return t.year.to_numpy()
    trim = t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3
    return (trim * 24 + t.hour.to_numpy()) * 2 + (t.dayofweek.to_numpy() >= 5)


# ------------------------------------------------------------------ contrastes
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


def bloques_tramo(tramo: str, m: int, desde: int) -> np.ndarray:
    """Los bloques de un tramo desde el primer minuto con sigma."""
    a, z = (a_minuto(x) for x in TRAMOS[tramo])
    return np.unique(bloque_de(np.arange(max(a, desde), z, 1440), m))


__all__ = ["ACTIVOS", "carga"]
