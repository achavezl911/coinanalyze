"""Funciones de medida de la investigacion 2026-12 (solo numpy y biblioteca estandar).

Todo instante es UTC en segundos enteros. Un dato ausente nunca vale 0: las funciones devuelven NaN o
excluyen la observacion, y los llamadores informan del N efectivo.
"""
from __future__ import annotations

import io
import math
import os
import re
import zipfile

import numpy as np

SEMILLA = 32052
N_BOOT = 10000
DIA = 86400


# ---------------------------------------------------------------- lectura de zips de Binance Vision
def a_segundos(t) -> np.ndarray:
    """Marca de tiempo en s, ms o us (segun magnitud, valor a valor) -> segundos enteros."""
    t = np.asarray(t, dtype=np.int64).copy()
    us = t >= 10**14
    ms = (t >= 10**11) & ~us
    t[us] //= 10**6
    t[ms] //= 1000
    return t


def ficheros(directorio: str, simbolo: str, tipo: str) -> list[str]:
    """Zips `<simbolo>-<tipo>-AAAA-MM[-DD].zip` bajo `directorio` (recursivo), ordenados por nombre."""
    patron = re.compile(rf"^{re.escape(simbolo)}-{re.escape(tipo)}-\d{{4}}-\d{{2}}(-\d{{2}})?\.zip$")
    out = []
    for raiz, _dirs, fs in os.walk(directorio):
        out += [os.path.join(raiz, f) for f in fs if patron.match(f)]
    return sorted(out, key=os.path.basename)


def _matriz_zip(ruta: str, columnas: tuple[int, ...]) -> np.ndarray:
    with zipfile.ZipFile(ruta) as z:
        datos = z.read(z.namelist()[0])
    if not datos.strip():
        return np.empty((0, len(columnas)))
    salta = 0 if datos[:1].isdigit() or datos[:1] == b"-" else 1
    m = np.loadtxt(io.BytesIO(datos), delimiter=",", skiprows=salta, usecols=columnas, ndmin=2)
    return m


def lee_klines(directorio: str, simbolo: str, intervalo: str = "1m") -> dict[str, np.ndarray]:
    """Velas de Binance Vision (con o sin cabecera; ms o us). Devuelve t (inicio, s), o, h, l, c, v, tb
    (volumen y compra agresora en base), ordenadas y sin duplicados (se queda la primera aparicion)."""
    partes = [_matriz_zip(f, (0, 1, 2, 3, 4, 5, 9)) for f in ficheros(directorio, simbolo, intervalo)]
    if not partes:
        raise FileNotFoundError(f"sin velas {intervalo} de {simbolo} en {directorio}")
    m = np.vstack(partes)
    t = a_segundos(m[:, 0].astype(np.int64))
    orden = np.argsort(t, kind="stable")
    t, m = t[orden], m[orden]
    unico = np.concatenate([[True], t[1:] != t[:-1]])
    t, m = t[unico], m[unico]
    return {"t": t, "o": m[:, 1], "h": m[:, 2], "l": m[:, 3], "c": m[:, 4], "v": m[:, 5], "tb": m[:, 6],
            "duplicados": int((~unico).sum())}


def lee_funding(directorio: str, simbolo: str) -> dict[str, np.ndarray]:
    """Funding de Binance Vision: t (instante del pago, s, redondeado a la hora), horas del intervalo, tasa (fraccion)."""
    partes = [_matriz_zip(f, (0, 1, 2)) for f in ficheros(directorio, simbolo, "fundingRate")]
    if not partes:
        return {"t": np.empty(0, dtype=np.int64), "horas": np.empty(0), "tasa": np.empty(0)}
    m = np.vstack(partes)
    t = a_segundos(m[:, 0].astype(np.int64))
    t = ((t + 1800) // 3600) * 3600
    orden = np.argsort(t, kind="stable")
    t, m = t[orden], m[orden]
    unico = np.concatenate([[True], t[1:] != t[:-1]])
    return {"t": t[unico], "horas": m[unico, 1], "tasa": m[unico, 2]}


# ---------------------------------------------------------------- barras y varianza realizada
def barras(t, o, h, l, c, paso: int = 300) -> dict[str, np.ndarray]:
    """Agrega velas de 1 min a cubos de `paso` s (alineados a la epoca). Solo salen cubos con algun minuto;
    `n` = minutos presentes. Apertura del primer minuto presente, cierre del ultimo."""
    k = t - t % paso
    ini = np.concatenate([[True], k[1:] != k[:-1]])
    idx = np.flatnonzero(ini)
    fin = np.concatenate([idx[1:], [len(t)]]) - 1
    return {"t": k[idx], "o": o[idx], "h": np.maximum.reduceat(h, idx), "l": np.minimum.reduceat(l, idx),
            "c": c[fin], "n": fin - idx + 1}


def rv_diaria(t5, c5, paso: int = 300, min_n: int = 250) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """RV diaria UTC = suma de r^2 de cubos CONSECUTIVOS (r = ln C_k/C_{k-1}), asignada al dia del cubo k.
    Devuelve (dia en dias desde la epoca, rv, n de retornos) solo de los dias con n >= min_n."""
    r = np.log(c5[1:] / c5[:-1])
    ok = (t5[1:] - t5[:-1]) == paso
    dia = t5[1:][ok] // DIA
    r2 = r[ok] ** 2
    dias, inv = np.unique(dia, return_inverse=True)
    rv = np.bincount(inv, weights=r2)
    n = np.bincount(inv)
    vale = n >= min_n
    return dias[vale], rv[vale], n[vale]


def tramo_de_dia(dias) -> np.ndarray:
    """P23: 0 = antes de 2020, 1 = ajuste (2020-01..2023-12), 2 = seleccion (2024-01..2025-06), 3 = sellado (2025-07-01..)."""
    d = np.asarray(dias, dtype=np.int64)
    out = np.zeros(len(d), dtype=np.int64)
    out[d >= 18262] = 1   # 2020-01-01
    out[d >= 19723] = 2   # 2024-01-01
    out[d >= 20270] = 3   # 2025-07-01
    return out


TRAMOS = {1: "ajuste", 2: "seleccion", 3: "SELLADO"}


def mes_de_dia(dias) -> np.ndarray:
    """Clave AAAAMM de cada dia (dias desde la epoca)."""
    f = np.asarray(dias, dtype="datetime64[D]")
    return f.astype("datetime64[M]").astype(np.int64) + 1970 * 12


def har_expansivo(lnrv, dias, min_ent: int = 365, lam: float = 0.9, horizonte: int = 1) -> dict[str, np.ndarray]:
    """HAR sobre ln RV (regresores: ayer, media 7 d, media 30 d), ajuste expansivo con reentreno al cambiar de mes y
    al menos `min_ent` filas de entrenamiento. Controles: ayer y EWMA(lam) de ln RV. Todo con informacion <= dia i-1.
    `horizonte` h > 1: el objetivo es ln de la MEDIA de RV de los dias i..i+h-1 (prevision directa); las filas de
    entrenamiento usadas en el dia i son solo las de objetivo ya conocido (purga de h-1 dias).
    Devuelve vectores del largo de lnrv (NaN donde no hay prevision): har, ayer, ewma, s2 (varianza residual del
    entrenamiento, para la correccion de Jensen), objetivo."""
    L = np.asarray(lnrv, dtype=float)
    n = len(L)
    meses = mes_de_dia(dias)
    ew = np.empty(n)
    e = L[0]
    for i in range(n):
        ew[i] = e
        e = lam * e + (1 - lam) * L[i]
    cs = np.concatenate([[0.0], np.cumsum(L)])
    X = np.full((n, 4), np.nan)
    for i in range(30, n):
        X[i] = (1.0, L[i - 1], (cs[i] - cs[i - 7]) / 7, (cs[i] - cs[i - 30]) / 30)
    if horizonte == 1:
        y = L.copy()
    else:
        rv = np.exp(L)
        cr = np.concatenate([[0.0], np.cumsum(rv)])
        y = np.full(n, np.nan)
        for i in range(n - horizonte + 1):
            y[i] = math.log((cr[i + horizonte] - cr[i]) / horizonte)
    out = {k: np.full(n, np.nan) for k in ("har", "ayer", "ewma", "s2")}
    out["objetivo"] = y
    beta = None
    s2 = np.nan
    mes_fit = None
    for i in range(30, n):
        fin = i - (horizonte - 1)          # filas [30, fin) tienen el objetivo conocido al cierre del dia i-1
        if fin - 30 >= min_ent:
            if meses[i] != mes_fit:
                A, b = X[30:fin], y[30:fin]
                beta = np.linalg.lstsq(A, b, rcond=None)[0]
                s2 = float(np.mean((b - A @ beta) ** 2))
                mes_fit = meses[i]
            out["har"][i] = X[i] @ beta
            out["s2"][i] = s2
            out["ayer"][i] = L[i - 1]
            out["ewma"][i] = ew[i]
    return out


def qlike(rv, prevista) -> np.ndarray:
    """QLIKE = rv/f - ln(rv/f) - 1 (0 si acierta; penaliza mas quedarse corto)."""
    x = np.asarray(rv, dtype=float) / np.asarray(prevista, dtype=float)
    return x - np.log(x) - 1.0


# ---------------------------------------------------------------- primer toque
def primer_toque(hi, lo, precio_tp: float, precio_sl: float, lado: int = 1) -> tuple[str, int, bool]:
    """Primer toque de barrera en una secuencia de barras (maximos `hi`, minimos `lo`, en orden de tiempo).
    Largo (lado +1): TP si hi >= precio_tp, SL si lo <= precio_sl. Corto (lado -1): TP si lo <= precio_tp,
    SL si hi >= precio_sl. Devuelve (resultado, indice de la barra, ambiguo): resultado 'TP', 'SL' o 'VEN'
    (vencimiento: ninguna barrera; indice = ultima barra). `ambiguo` = las DOS barreras en la misma barra; en ese
    caso resultado = 'SL' (R5) y el llamador puede publicar la otra cota contando los ambiguos como TP."""
    hi = np.asarray(hi)
    lo = np.asarray(lo)
    if lado > 0:
        tp = hi >= precio_tp
        sl = lo <= precio_sl
    else:
        tp = lo <= precio_tp
        sl = hi >= precio_sl
    toca = tp | sl
    if not toca.any():
        return "VEN", len(hi) - 1, False
    i = int(np.argmax(toca))
    if sl[i]:
        return "SL", i, bool(tp[i])
    return "TP", i, False


# ---------------------------------------------------------------- remuestreo, colas y multiples pruebas
def es_cola(x, q: float = 0.05) -> float:
    """Media del peor q de los resultados (los mas bajos). NaN si no hay datos."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) == 0:
        return float("nan")
    k = max(1, int(math.ceil(q * len(x))))
    return float(np.mean(np.partition(x, k - 1)[:k]))


def bootstrap_bloques(bloques, estadistico, n: int = N_BOOT, semilla: int = SEMILLA) -> tuple[np.ndarray, np.ndarray]:
    """Bootstrap por bloques PAREADO: cada replica remuestrea bloques enteros con reemplazo (tantos como hay) y
    llama a estadistico(indices) -> escalar o vector; como los indices son comunes a todas las series que mire el
    estadistico, las diferencias quedan pareadas. Devuelve (valor en la muestra, matriz replicas x k)."""
    bloques = np.asarray(bloques)
    _, inv = np.unique(bloques, return_inverse=True)
    orden = np.argsort(inv, kind="stable")
    cortes = np.flatnonzero(np.concatenate([[True], inv[orden][1:] != inv[orden][:-1], [True]]))
    grupos = [orden[cortes[j]:cortes[j + 1]] for j in range(len(cortes) - 1)]
    B = len(grupos)
    rng = np.random.default_rng(semilla)
    base = np.atleast_1d(np.asarray(estadistico(np.arange(len(bloques))), dtype=float))
    reps = np.empty((n, len(base)))
    for r in range(n):
        idx = np.concatenate([grupos[g] for g in rng.integers(0, B, B)])
        reps[r] = estadistico(idx)
    return base, reps


def ic95(reps) -> tuple[np.ndarray, np.ndarray]:
    return np.nanpercentile(reps, 2.5, axis=0), np.nanpercentile(reps, 97.5, axis=0)


def p_bilateral(reps, nulo: float = 0.0) -> np.ndarray:
    """p bilateral de remuestreo para H0: estadistico = nulo (cuenta de replicas a cada lado, con +1)."""
    reps = np.asarray(reps, dtype=float)
    n = np.sum(~np.isnan(reps), axis=0)
    abajo = (np.nansum(reps <= nulo, axis=0) + 1) / (n + 1)
    arriba = (np.nansum(reps >= nulo, axis=0) + 1) / (n + 1)
    return np.minimum(1.0, 2 * np.minimum(abajo, arriba))


def holm(p) -> np.ndarray:
    """p ajustadas de Holm (monotonas), en el orden de entrada."""
    p = np.asarray(p, dtype=float)
    m = len(p)
    orden = np.argsort(p)
    aj = np.empty(m)
    previo = 0.0
    for rango, i in enumerate(orden):
        previo = max(previo, min(1.0, (m - rango) * p[i]))
        aj[i] = previo
    return aj
