"""Piezas comunes del estudio tbal (continuado en tbalc): rejilla de minutos, sigma M1, remuestreo por bloques, Holm y registros.

Todo instante es UTC. La rejilla cuenta minutos desde T0; la fila i es el minuto [T0+i, T0+i+1) y se CONOCE en i+1.
Un dato ausente es NaN, nunca 0.
"""

from __future__ import annotations

import csv
import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent.parent  # investigacion/2026-12-trading12/tbalc
DATOS = Path(os.environ.get("TBAL_DATOS", "/datos/investigacion/trading12/tbalc"))
V2 = "/datos/derivados/v2"
SEMILLA = 32052
REPLICAS = 10_000
ACTIVOS = ("BTC", "ETH", "SOL")
BOLSAS = ("binance", "bybit", "okx")
T0 = datetime(2020, 1, 1, tzinfo=UTC)
FIN = datetime.fromisoformat(os.environ.get("TBAL_FIN", "2026-11-13")).replace(tzinfo=UTC)  # corte de la cinta publica (excluido)
N_MIN = int((FIN - T0).total_seconds() // 60)
N_DIA = N_MIN // 1440
COSTE_PB = 11.0  # comision ida y vuelta
FRICCION_PB = 1.5  # diferencial 1 pb + deslizamiento 0,5 pb (los de la revision de T46)
ESTRES_PB = 2.0


def minuto(texto: str) -> int:
    """Minuto de la rejilla de una fecha ISO UTC."""
    t = datetime.fromisoformat(texto)
    t = t.replace(tzinfo=UTC) if t.tzinfo is None else t
    return int((t - T0).total_seconds() // 60)


# Tramos del encargo (R3), en minutos de la rejilla. La cinta publica acaba el 2026-11-13.
TRAMOS = {
    "ajuste": (0, minuto("2024-01-01")),
    "seleccion": (minuto("2024-01-01"), minuto("2025-07-01")),
    "usado": (minuto("2025-07-01"), min(N_MIN, minuto("2026-11-13"))),
}


def carga(activo: str, col: str, bolsa: str = "binance", mercado: str = "perpetuo") -> np.ndarray:
    """Una columna de la rejilla (la escribe rejilla.py), mapeada en memoria."""
    return np.load(DATOS / "min" / f"{activo}_{bolsa}_{mercado}_{col}.npy", mmap_mode="r")


# ------------------------------------------------------------------ sigma diaria (M1 y su arranque)
def rv_diaria(cierre: np.ndarray) -> np.ndarray:
    """RV de cada dia UTC con 288 retornos de 5 min, cierre a cierre. NaN si falta alguno."""
    c5 = cierre[4::5]
    r = np.diff(np.log(c5), prepend=np.nan)
    m = r[: len(r) // 288 * 288].reshape(-1, 288)
    ok = np.isfinite(m).all(axis=1)
    out = np.full(len(m), np.nan)
    out[ok] = (m[ok] ** 2).sum(axis=1)
    out[out <= 0] = np.nan
    return out


def sigma_m1(rv: np.ndarray, minimo: int = 365) -> tuple[np.ndarray, np.ndarray]:
    """Sigma prevista para cada dia d con datos hasta d-1. M1 = HAR en ln RV (ayer, media 7 d, media 30 d), reajuste
    mensual (cada 30 dias) expansivo desde `minimo` filas; antes, EWMA 0,9 de ln RV (el control de M1). Devuelve
    (sigma, es_m1). Sin 30 dias previos con al menos 25 validos, NaN."""
    y = np.log(rv)
    n = len(y)
    sig = np.full(n, np.nan)
    es = np.zeros(n, bool)
    x = np.full((n, 4), np.nan)
    ew = np.full(n, np.nan)
    e = np.nan
    for d in range(n):
        if d >= 30:
            v7, v30 = y[d - 7:d], y[d - 30:d]
            if np.isfinite(y[d - 1]) and np.isfinite(v7).sum() >= 6 and np.isfinite(v30).sum() >= 25:
                x[d] = (1.0, y[d - 1], np.nanmean(v7), np.nanmean(v30))
        if d >= 30 and np.isfinite(e):
            ew[d] = e
        if np.isfinite(y[d]):
            e = y[d] if not np.isfinite(e) else 0.9 * e + 0.1 * y[d]
    b = None
    for d in range(n):
        if d % 30 == 0:
            filas = np.where(np.isfinite(x[:d]).all(axis=1) & np.isfinite(y[:d]))[0]
            if len(filas) >= minimo:
                b = np.linalg.lstsq(x[filas], y[filas], rcond=None)[0]
        if b is not None and np.isfinite(x[d]).all():
            sig[d], es[d] = np.exp(0.5 * (x[d] @ b)), True
        elif np.isfinite(ew[d]):
            sig[d] = np.exp(0.5 * ew[d])
    return sig, es


def tercil_previo(s: np.ndarray, ventana: int = 365, minimo: int = 90) -> np.ndarray:
    """Tercil (0 calma, 1 normal, 2 movido) de s[d] con los cortes de los `ventana` dias ANTERIORES; -1 sin dato."""
    out = np.full(len(s), -1)
    for d in range(len(s)):
        h = s[max(0, d - ventana):d]
        h = h[np.isfinite(h)]
        if len(h) >= minimo and np.isfinite(s[d]):
            a, b = np.quantile(h, (1 / 3, 2 / 3))
            out[d] = 0 if s[d] <= a else (1 if s[d] <= b else 2)
    return out


# ------------------------------------------------------------------ inferencia
def remuestrea(valores: np.ndarray, bloque: np.ndarray, control: np.ndarray | None = None,
               bloque_c: np.ndarray | None = None, replicas: int = REPLICAS, semilla: int = SEMILLA) -> dict:
    """Media de `valores` (menos la de `control`) con remuestreo de bloques enteros, los MISMOS para los dos brazos.
    Devuelve efecto, IC 95 % percentil, p bilateral centrada con correccion de uno, n y bloques."""
    v, bl = np.asarray(valores, float), np.asarray(bloque)
    ok = np.isfinite(v)
    v, bl = v[ok], bl[ok]
    if control is not None:
        c, bc = np.asarray(control, float), np.asarray(bloque_c)
        ok = np.isfinite(c)
        c, bc = c[ok], bc[ok]
    else:
        c, bc = np.zeros(0), np.zeros(0, bl.dtype)
    if len(v) == 0 or (control is not None and len(c) == 0):
        return {"n": len(v), "nc": len(c), "n_ef": 0.0, "bloques": 0, "media": np.nan, "control": np.nan, "efecto": np.nan,
                "lo": np.nan, "hi": np.nan, "p": np.nan}
    u = np.unique(np.concatenate([bl, bc]))
    i, j = np.searchsorted(u, bl), np.searchsorted(u, bc)
    k = len(u)
    sv, nv = np.bincount(i, v, k), np.bincount(i, minlength=k).astype(float)
    sc, nc = np.bincount(j, c, k), np.bincount(j, minlength=k).astype(float)
    rng = np.random.default_rng(semilla)
    est = sv.sum() / nv.sum() - (sc.sum() / nc.sum() if len(c) else 0.0)
    reps = np.empty(replicas)
    for a in range(0, replicas, 500):
        w = rng.multinomial(k, np.full(k, 1 / k), size=min(500, replicas - a)).astype(float)
        with np.errstate(invalid="ignore", divide="ignore"):
            reps[a:a + len(w)] = (w @ sv) / (w @ nv) - ((w @ sc) / (w @ nc) if len(c) else 0.0)
    reps = reps[np.isfinite(reps)]
    lo, hi = np.percentile(reps, (2.5, 97.5))
    p = (1 + np.sum(np.abs(reps - est) >= abs(est))) / (1 + len(reps))
    # n efectivo: cuantas observaciones independientes darian la misma incertidumbre
    ee = reps.std()
    var = v.var(ddof=1) / len(v) if len(v) > 1 else np.nan
    if len(c) > 1:
        var += c.var(ddof=1) / len(c)
    n_ef = min(float(len(v)), len(v) * var / ee ** 2) if ee > 0 else float(len(v))
    return {"n": len(v), "nc": len(c), "n_ef": n_ef, "bloques": int((nv > 0).sum()), "media": sv.sum() / nv.sum(),
            "control": sc.sum() / nc.sum() if len(c) else np.nan, "efecto": est, "lo": lo, "hi": hi, "p": p}


def holm(ps: list[float]) -> list[float]:
    """p ajustadas de Holm; los NaN (no medible) cuentan en el tamano de la familia y salen NaN."""
    m = len(ps)
    orden = sorted((p, i) for i, p in enumerate(ps) if np.isfinite(p))
    out, mayor = [np.nan] * m, 0.0
    for r, (p, i) in enumerate(orden):
        mayor = max(mayor, min(1.0, (m - r) * p))
        out[i] = mayor
    return out


# ------------------------------------------------------------------ registros
def sha256(ruta: Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def escribe_tsv(nombre: str, filas: list[dict], cabecera: list[str] | None = None) -> None:
    """Escribe AQUI/nombre con las claves de la primera fila (o `cabecera`); flotantes a 6 cifras significativas."""
    cab = cabecera or list(filas[0])
    ruta = AQUI / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(cab)
        for x in filas:
            w.writerow([f"{v:.6g}" if isinstance(v, float) else v for v in (x.get(k, "") for k in cab)])


def exige_preregistro(nombre: str) -> None:
    """No se mide sin el plan registrado y con su sha intacto (R2)."""
    with open(AQUI / "PREREGISTROS.tsv", encoding="utf-8") as f:
        filas = [x for x in csv.DictReader(f, delimiter="\t") if x["fichero"] == f"preregistro/{nombre}"]
    if not filas or filas[-1]["sha256"] != sha256(AQUI / "preregistro" / nombre):
        raise SystemExit(f"{nombre}: sin preregistro vigente")
