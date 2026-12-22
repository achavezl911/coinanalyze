"""F6: niveles del perfil de volumen (dia, semana, rango) y su primer toque, al minuto."""
from __future__ import annotations

import numpy as np
import pandas as pd

FRANJAS, AREA, LVN_MAX, LEJOS = 50, 0.70, 0.35, 0.1
VIDA = {"dia": 1440, "semana": 7 * 1440, "rango": 2 * 1440}
PLAZO = {"dia": 240, "semana": 1440, "rango": 480}
LUNES = 5 * 1440  # 2020-01-06, primer lunes desde el origen (2020-01-01 fue miercoles)


def perfil(tipico: np.ndarray, vol: np.ndarray, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray]:
    """Volumen por franja y centro de cada franja."""
    ok = np.isfinite(tipico) & np.isfinite(vol)
    i = np.clip(((tipico[ok] - lo) / (hi - lo) * FRANJAS).astype(int), 0, FRANJAS - 1)
    return np.bincount(i, vol[ok], FRANJAS), lo + (np.arange(FRANJAS) + 0.5) * (hi - lo) / FRANJAS


def niveles_de(x: np.ndarray) -> dict[str, int]:
    """Franjas del POC, VAH, VAL y, si lo hay, LVN de un perfil."""
    poc = int(np.argmax(x))
    i = j = poc
    v, meta = x[poc], x.sum() * AREA
    while v < meta and (i > 0 or j < len(x) - 1):
        ar = x[j + 1] if j + 1 < len(x) else -1.0
        ab = x[i - 1] if i > 0 else -1.0
        if ar >= ab:
            j += 1
            v += ar
        else:
            i -= 1
            v += ab
    out = {"poc": poc, "vah": j, "val": i}
    if j - i >= 4:
        s = np.convolve(x, np.ones(3) / 3, mode="same")
        q = i + 1 + int(np.argmin(s[i + 1: j]))
        if s[q] < LVN_MAX * s[poc]:
            out["lvn"] = q
    return out


def niveles(b: dict, sig: np.ndarray, periodo: str) -> pd.DataFrame:
    """Un nivel por fila: nace (minuto en que existe), nivel, clase, p0 (precio al nacer) y delta (sigmas de un dia, con signo)."""
    n = len(b["c"])
    tip = (b["h"] + b["l"] + b["c"]) / 3
    largo = {"dia": 1440, "semana": 7 * 1440, "rango": 2 * 1440}[periodo]
    if periodo == "semana":
        nac = np.arange(LUNES + largo, n + 1, largo)
    else:
        nac = np.arange(largo, n + 1, 1440)
    filas, libre = [], 0
    for t in nac:
        d = t // 1440
        if d >= len(sig) or not np.isfinite(sig[d]) or t < libre:
            continue
        w = slice(t - largo, t)
        if np.isfinite(b["c"][w]).mean() < 0.95:
            continue
        lo, hi = np.nanmin(b["l"][w]), np.nanmax(b["h"][w])
        if not hi > lo:
            continue
        if periodo == "rango":
            if np.log(hi / lo) > 1.2 * sig[d] * np.sqrt(2):
                continue
            libre = t + VIDA["rango"]
        x, centro = perfil(tip[w], b["v"][w], lo, hi)
        p0 = b["c"][t - 1]
        for clase, q in niveles_de(x).items():
            filas.append((t, clase, centro[q], p0, np.log(centro[q] / p0) / sig[d], sig[d]))
    r = pd.DataFrame(filas, columns=["nace", "clase", "nivel", "p0", "delta", "sig"])
    return r[np.isfinite(r["delta"]) & (r["delta"].abs() >= LEJOS)].reset_index(drop=True)


def toques(b: dict, nace: np.ndarray, nivel: np.ndarray, vida: int) -> np.ndarray:
    """Primer minuto en [nace, nace + vida) cuyo rango contiene el nivel (o lo salta desde el cierre previo); -1 si ninguno."""
    n = len(b["c"])
    out = np.full(len(nace), -1)
    hi, lo = np.where(np.isfinite(b["h"]), b["h"], -np.inf), np.where(np.isfinite(b["l"]), b["l"], np.inf)
    for t in np.unique(nace):
        q = np.flatnonzero(nace == t)
        z = min(t + vida, n)
        if z <= t:
            continue
        # los niveles por encima del precio se tocan cuando el maximo acumulado los alcanza; los de abajo, con el minimo
        amax, amin = np.maximum.accumulate(hi[t:z]), np.minimum.accumulate(lo[t:z])
        p0 = b["c"][t - 1]
        for i in q:
            k = np.searchsorted(amax, nivel[i], side="left") if nivel[i] > p0 else np.searchsorted(-amin, -nivel[i], side="left")
            if k < z - t:
                out[i] = t + k
    return out
