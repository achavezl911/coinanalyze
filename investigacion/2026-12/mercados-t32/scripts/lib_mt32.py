"""Fontaneria comun del modulo mercados-t32: rejillas, tramos, bootstrap vectorizado por sumas de bloque."""
from __future__ import annotations

import csv
import math
import os

import numpy as np

SEMILLA = 32052
N_BOOT = 10000
T0 = 1577836800            # 2020-01-01 00:00Z
T_SEL = 1704067200         # 2024-01-01
T_SELLADO = 1751328000     # 2025-07-01
T_CORTE = 1794528000       # 2026-11-13 (corte publico de las operaciones, excluido)
PRIV = "/datos/investigacion/fable-1216/mercados-t32"
PUB = "/home/impl/wt-fable-investigacion/investigacion/2026-12/mercados-t32"
SIMBOLOS = ("BTC", "ETH", "SOL")
TRAMO_NOMBRE = {1: "ajuste", 2: "seleccion", 3: "SELLADO", 12: "DESARROLLO"}


def tramo_de_t(t):
    t = np.asarray(t)
    out = np.ones(t.shape, dtype=np.int8)
    out[t >= T_SEL] = 2
    out[t >= T_SELLADO] = 3
    return out


def mes_de_t(t):
    d = (np.asarray(t) // 86400).astype("datetime64[D]")
    return d.astype("datetime64[M]").astype(np.int64)


def anio_de_t(t):
    d = (np.asarray(t) // 86400).astype("datetime64[D]")
    return d.astype("datetime64[Y]").astype(np.int64) + 1970


def sumas_por_bloque(bloque, columnas):
    """columnas: matriz n x k (ya con ceros donde no cuenta). Devuelve (claves, sumas B x k)."""
    claves, inv = np.unique(bloque, return_inverse=True)
    S = np.zeros((len(claves), columnas.shape[1]))
    for j in range(columnas.shape[1]):
        S[:, j] = np.bincount(inv, weights=columnas[:, j], minlength=len(claves))
    return claves, S


_PESOS = {}


def pesos(B):
    """10.000 vectores multinomiales (remuestreo de B bloques con reemplazo), semilla fija: pareado entre estadisticos."""
    if B not in _PESOS:
        rng = np.random.default_rng(SEMILLA)
        _PESOS[B] = rng.multinomial(B, np.full(B, 1.0 / B), size=N_BOOT).astype(np.float32)
        if len(_PESOS) > 6:
            _PESOS.pop(next(iter(_PESOS)))
    return _PESOS[B]


def boot(S, f):
    """S: sumas por bloque (B x k). f: funcion de un array (..., k) de sumas totales -> (..., m) estadisticos.
    Devuelve dict de arrays de largo m: valor, inf, sup, se, p (normal bilateral de valor/se)."""
    S = np.asarray(S, dtype=float)
    B = S.shape[0]
    base = np.atleast_1d(f(S.sum(axis=0)))
    if B < 3:
        nan = np.full(base.shape, np.nan)
        return {"valor": base, "inf": nan, "sup": nan, "se": nan, "p": nan, "B": B}
    W = pesos(B)
    R = W.astype(np.float64) @ S
    with np.errstate(all="ignore"):
        reps = f(R)
    if reps.ndim == 1:
        reps = reps[:, None]
    inf = np.nanpercentile(reps, 2.5, axis=0)
    sup = np.nanpercentile(reps, 97.5, axis=0)
    se = np.nanstd(reps, axis=0, ddof=1)
    with np.errstate(all="ignore"):
        z = base / se
    p = np.array([math.erfc(abs(v) / math.sqrt(2)) if np.isfinite(v) else np.nan for v in z])
    return {"valor": base, "inf": inf, "sup": sup, "se": se, "p": p, "B": B}


CAMPOS = ["id", "familia", "hipotesis", "variante", "muestra", "n_efectivo", "bloques", "estadistico", "valor",
          "ic95_inf", "ic95_sup", "se", "p_bruta", "en_holm", "nota"]


class Pruebas:
    def __init__(self):
        self.filas = []

    def pon(self, id, familia, hipotesis, variante, muestra, n, B, estadistico, r, j=0, en_holm="SI", nota=""):
        g = lambda k: float(np.atleast_1d(r[k])[j])
        self.filas.append({"id": id, "familia": familia, "hipotesis": hipotesis, "variante": variante,
                           "muestra": muestra, "n_efectivo": int(n), "bloques": int(B), "estadistico": estadistico,
                           "valor": g("valor"), "ic95_inf": g("inf"), "ic95_sup": g("sup"), "se": g("se"),
                           "p_bruta": g("p"), "en_holm": en_holm, "nota": nota})

    def escribe(self, ruta):
        escribe_tsv(ruta, self.filas, CAMPOS)


def fmt(v):
    if isinstance(v, (float, np.floating)):
        if not np.isfinite(v):
            return "NA"
        return f"{v:.6g}"
    return str(v)


def escribe_tsv(ruta, filas, campos=None):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    campos = campos or list(filas[0].keys())
    with open(ruta, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(campos)
        for f in filas:
            w.writerow([fmt(f.get(c, "")) for c in campos])


def lee_tsv(ruta):
    with open(ruta, encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def cierre_cubo(c, s):
    """Cierre de cubos de s minutos = ultimo cierre no nulo DENTRO del cubo (NaN si ninguno). len(c) multiplo de s."""
    if s == 1:
        return c
    m = c.reshape(-1, s)
    out = m[:, -1].copy()
    for j in range(s - 2, -1, -1):
        falta = np.isnan(out)
        out[falta] = m[falta, j]
    return out
