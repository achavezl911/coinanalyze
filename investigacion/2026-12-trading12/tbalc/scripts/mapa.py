"""El mapa de volumen por precio (preregistro/C.md): cubos en sigmas, zonas cargadas y zona fria. Solo dias cerrados."""

from __future__ import annotations

import numpy as np
from lib import carga
from sucesos import ALEJA, DIA, Serie, primero

CUBO = 0.05  # sigmas
SEPARA = 6  # cubos entre centros de zonas cargadas (0,30 s)
EDAD = 14 * DIA


def reparte(lo: np.ndarray, hi: np.ndarray, v: np.ndarray, bordes: np.ndarray) -> np.ndarray:
    """Volumen por cubo con cada v repartido por igual en [lo, hi]. Un minuto sin rango cae entero en su cubo."""
    hi = np.maximum(hi, lo + 1e-9)
    d = v / (hi - lo)
    F = np.zeros(len(bordes))
    for x, sg in ((lo, 1.0), (hi, -1.0)):
        k = np.searchsorted(bordes, x, side="right")  # primer borde por encima de x
        a = np.cumsum(np.bincount(k, d, len(bordes) + 1))[:-1]
        b = np.cumsum(np.bincount(k, d * (x - bordes[0]), len(bordes) + 1))[:-1]
        F += sg * ((bordes - bordes[0]) * a - b)
    return np.diff(F)


def cargadas(v: np.ndarray, n: int = 5) -> list[int]:
    """Centros (indice de cubo) de las n zonas de 3 cubos con mas volumen, de mayor a menor, separados >= SEPARA."""
    z = np.convolve(v, np.ones(3), "same")
    z[[0, -1]] = -1.0
    out: list[int] = []
    for k in np.argsort(-z, kind="stable"):
        if z[k] <= 0 or len(out) == n:
            break
        if all(abs(int(k) - c) >= SEPARA for c in out):
            out.append(int(k))
    return out


def fria(v: np.ndarray, top: list[int]) -> int | None:
    """Centro de la zona de 3 cubos con menos volumen entre las cargadas, sin solaparse con ninguna."""
    k = [i for i in range(min(top) + 3, max(top) - 2) if all(abs(i - c) >= 3 for c in top)]
    if not k:
        return None
    z = np.convolve(v, np.ones(3), "same")
    return min(k, key=lambda i: (z[i], i))


class Mapa:
    """El mapa que existe en el minuto t (t incluido como limite: solo minutos anteriores)."""

    def __init__(self, S: Serie, vol: np.ndarray, t: int, dias: int = 7, corre: int = 0, bordes: np.ndarray | None = None):
        self.s, self.p = S.s(t), float(S.c[t - 1])
        a, b = t - corre - dias * DIA, t - corre
        self.vale = False
        if a < 0 or not np.isfinite(self.s) or not np.isfinite(self.p):
            return
        self.lo, self.hi, self.v = S.l[a:b], S.h[a:b], vol[a:b]
        ok = np.isfinite(self.lo) & np.isfinite(self.hi) & np.isfinite(self.v)
        if ok.mean() < 0.95:
            return
        self.v = np.where(ok, self.v, 0.0)
        self.lo, self.hi = np.where(ok, self.lo, self.p), np.where(ok, self.hi, self.p)
        w = CUBO * self.s
        if bordes is None:
            k0, k1 = np.floor((self.lo.min() - self.p) / w) - 2, np.ceil((self.hi.max() - self.p) / w) + 2
            bordes = self.p + (np.arange(k0, k1 + 1) - 0.5) * w
        self.w, self.bordes = w, bordes
        self.h = reparte(self.lo, self.hi, self.v, bordes)
        self.vale = True

    def zona(self, k: int) -> tuple[float, float]:
        return float(self.bordes[k - 1]), float(self.bordes[k + 2])


def volumen(activo: str, hasta: int | None = None) -> np.ndarray:
    return np.asarray(carga(activo, "compra_usd")[:hasta], float) + np.asarray(carga(activo, "venta_usd")[:hasta], float)


def toque(S: Serie, t: int, lo: float, hi: float, s: float, fin: int) -> dict | None:
    """Primer toque de [lo, hi] (ln) despues de t, viniendo de >= 0,25 s: lado, minuto, edad, aguanta (1/0/-1), minutos
    hasta resolverse, retorno a 4 h desde el toque y si algun cierre llego a pasar al otro lado de la zona."""
    d = ALEJA * s
    a, b = t - 1, min(t + EDAD, fin)
    c = S.c[a:b]
    arriba, abajo = c >= hi + d, c <= lo - d
    i = primero(arriba | abajo)
    if i < 0:
        return None
    lado = 1 if arriba[i] else -1
    k = primero(S.l[a + i + 1:b] <= hi) if lado > 0 else primero(S.h[a + i + 1:b] >= lo)
    if k < 0:
        return None
    k += a + i + 1
    L, H = (lo, hi) if lado > 0 else (-hi, -lo)
    h, m, c = S.espejo(lado, k, min(k + DIA, fin))
    roto = primero(m <= L - d)
    sube = h >= H + d
    sube[:1] = False
    sube = primero(sube)
    r = -1 if roto < 0 and sube < 0 else int(sube >= 0 and (roto < 0 or sube < roto))
    n = {-1: len(c), 0: roto, 1: sube}[r]
    r4 = abs(S.c[k + 240] - S.c[k]) / (s * np.sqrt(4 / 24)) if k + 240 < fin else np.nan
    return {"lado": lado, "t": k, "edad": k - t, "aguanta": r, "min": n, "r4": r4, "cruza": bool((c[: n + 1] < L).any())}
