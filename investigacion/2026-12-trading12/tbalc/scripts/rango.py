"""Rango y micro rango (preregistro/B.md): se confirman a la hora t con lo anterior a t, y desde ahi sus bordes no se mueven."""

from __future__ import annotations

import numpy as np
from lib import carga
from puntos import W
from sucesos import DIA, Serie, vivos

TAM = {"micro": 24, "rango": 168}  # horas
ANCHO = 1.2  # veces s x raiz(L/24)
FUERA = 0.10  # del ancho
LIMITE = 5  # veces L
E = ("E1", "E2", "E3", "E4", "E5", "E6")


def vueltas(c5: np.ndarray, lo: float, hi: float) -> int:
    """Cuantas veces cambia de lado la serie de visitas al tercio de arriba y al de abajo."""
    x = (c5[np.isfinite(c5)] - lo) / (hi - lo)
    s = np.where(x > 2 / 3, 1, np.where(x < 1 / 3, -1, 0))
    s = s[s != 0]
    return int((np.diff(s) != 0).sum())


def salida(S: Serie, t: int, lo: float, hi: float, horas: int) -> tuple[int, int]:
    """(minuto en que se conoce la salida, lado); lado 0 si no sale en el limite."""
    d = FUERA * (hi - lo)
    c = S.c[t:t + LIMITE * horas * 60]
    with np.errstate(invalid="ignore"):
        f = np.flatnonzero((c > hi + d) | (c < lo - d))
    return (t + int(f[0]) + 1, 1 if c[f[0]] > hi else -1) if len(f) else (t + len(c), 0)


def confirma(S: Serie, L: int) -> list[dict]:
    """Todos los rangos de L horas, uno detras de otro y sin compartir datos."""
    nh = len(S.c) // 60
    h, m = S.h[: nh * 60].reshape(-1, 60), S.l[: nh * 60].reshape(-1, 60)
    va = np.isfinite(S.c[: nh * 60]).reshape(-1, 60).sum(axis=1)
    H = np.where(np.isfinite(h), h, -np.inf).max(axis=1)
    M = np.where(np.isfinite(m), m, np.inf).min(axis=1)
    v = np.lib.stride_tricks.sliding_window_view
    alto, bajo = v(H, L).max(axis=1), v(M, L).min(axis=1)  # la fila k es [k, k + L) y se conoce en k + L
    hay = v(va, L).sum(axis=1) >= 0.95 * L * 60
    k = np.arange(len(alto))
    s = S.sig[np.minimum((k + L) // 24, len(S.sig) - 1)]
    with np.errstate(invalid="ignore"):
        ok = np.flatnonzero(hay & (alto - bajo <= ANCHO * s * np.sqrt(L / 24)) & (alto > bajo))
    out, libre = [], 0
    for q in ok:
        t = int(q + L) * 60
        if q * 60 < libre or not np.isfinite(S.c[t - 1]):
            continue
        lo, hi = float(bajo[q]), float(alto[q])
        if vueltas(S.c[t - L * 60 + 4:t:5], lo, hi) < 3:
            continue
        fin, lado = salida(S, t, lo, hi, L)
        out.append({"t": t, "L": L, "lo": lo, "hi": hi, "s": float(s[q]), "x": (float(S.c[t - 1]) - lo) / (hi - lo), "fin": fin, "sale": lado})
        libre = fin
    return out


def etiquetas(P: Serie, X: Serie, r: dict, oi: np.ndarray, fund: np.ndarray) -> dict:
    """Las seis etiquetas y el conjunto con lo sabido en t. P = perpetuo, X = spot. 0 = no hay etiqueta."""
    t, a = r["t"], r["t"] - r["L"] * 60
    e = {}
    for nom, S in (("E1", X), ("E2", P)):
        d = S.v["D"][a // W:t // W]
        e[nom] = int(np.sign(np.nansum(d))) if len(d) and np.isfinite(d).mean() >= 0.9 else 0
    neto = vivo = 0.0
    for S in (P, X):
        i, j = np.searchsorted((S.pj + 1) * W, (a, t), side="right")
        neto += float((S.plado[i:j] * S.pusd[i:j]).sum())
        for lado in (1, -1):
            for y, f in vivos(S, t, lado):
                if np.log(y["bajo0"]) >= r["lo"] and np.log(y["alto0"]) <= r["hi"]:
                    vivo += lado * f * y["usd0"]
    e["E3"], e["E6"] = int(np.sign(neto)), int(np.sign(vivo))

    def ultimo(i: int) -> float:
        """Ultimo OI conocido en la hora anterior a i. Un OI <= 0 es un fallo de la fuente, no el ultimo dato."""
        x = oi[max(i - 60, 0):i]
        x = x[np.isfinite(x) & (x > 0)]
        return float(x[-1]) if len(x) else np.nan

    d = ultimo(t) - ultimo(a)
    e["E4"] = int(np.sign(d) * e["E2"]) if np.isfinite(d) else 0
    f, g = fund[a:t], fund[max(a - 30 * DIA, 0):a]
    f, g = f[np.isfinite(f)], g[np.isfinite(g)]
    e["E5"] = int(-np.sign(f.mean() - np.median(g))) if len(f) and len(g) >= 60 else 0
    q = [v for v in e.values() if v]
    e["CONJUNTO"] = int(np.sign(sum(q))) if len(q) >= 4 else 0
    return e


def entradas(activo: str, hasta: int | None = None) -> tuple[Serie, Serie, np.ndarray, np.ndarray]:
    return (Serie(activo, "perpetuo", hasta), Serie(activo, "spot", hasta), np.asarray(carga(activo, "oi_base")[:hasta], float),
            np.asarray(carga(activo, "funding_tasa")[:hasta], float))
