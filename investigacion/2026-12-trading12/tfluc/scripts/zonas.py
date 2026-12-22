"""T58: las dos rutas de produccion reproducidas (GA y GB) y la unica regla de estimacion (GC). Ver preregistro/G-zonas-liquidacion.md.

Uso: zonas.py -> escribe gc_{S}.parquet con las zonas GC de cada hora en punto. Una zona = centro y media anchura, en tanto por uno
del precio de T. Todo lo que se usa en T es de minutos < T.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from comun import ACTIVOS, SALIDA, a_minuto, carga

APAL = np.array([10, 25, 50, 100])
MANT = 0.005
CUBO = 0.001  # en logaritmo del precio; la zona son tres cubos
CADUCA = 7 * 288
D_MIN, D_MAX = 0.005, 0.05


def ruta_ga(p_ev: np.ndarray, usd: np.ndarray, px: float, cuantas: int = 12, pb: int = 10) -> tuple[np.ndarray, float]:
    """app/scalp_logic.py:3783 (y, con 50, app/rutas/scalp.py:386): centros de los cubos con mas USD liquidados y su anchura.

    `p_ev` y `usd` son las liquidaciones de la ventana ya recortada. Orden: mas USD primero."""
    paso = px * pb / 10000.0
    k = np.round(p_ev / paso)
    cub, inv = np.unique(k, return_inverse=True)
    tot = np.bincount(inv, usd)
    o = np.argsort(-tot, kind="stable")[:cuantas]
    return cub[o] * paso, paso


class MapaGC:
    """Contratos vivos por precio de liquidacion estimado. Se avanza de 5 en 5 minutos con `paso` y se pregunta con `zona`."""

    def __init__(self, ln_min: float, ln_max: float):
        self.k0 = int(np.floor((ln_min - 0.15) / CUBO))
        self.nb = int(np.floor((ln_max + 0.15) / CUBO)) - self.k0 + 1
        self.vacia()

    def vacia(self) -> None:
        self.d = np.zeros((2, len(APAL), self.nb))  # lado 0 = largos (abajo), 1 = cortos (arriba); en unidades de contratos / g
        self.t = np.zeros((2, self.nb))  # suma de contratos x paso de apertura (para la edad)
        self.borrado = np.full((2, self.nb), -1, dtype=np.int64)
        self.g = 1.0
        self.cola: dict[int, tuple] = {}

    def _k(self, ln_p):
        return (np.floor(np.asarray(ln_p) / CUBO)).astype(int) - self.k0

    def paso(self, n: int, d_oi: float, oi_antes: float, precio: float, minimo: float, maximo: float) -> None:
        """Paso n: cambio de OI y precio medio de sus 5 minutos; minimo y maximo del precio en los 5 minutos siguientes."""
        viejo = self.cola.pop(n - CADUCA, None)
        if viejo is not None:
            w, ks = viejo
            for lado in (0, 1):
                vive = self.borrado[lado][ks[lado]] < n - CADUCA
                for j in np.flatnonzero(vive):
                    self.d[lado, j, ks[lado][j]] = max(0.0, self.d[lado, j, ks[lado][j]] - w)
                    self.t[lado, ks[lado][j]] -= w * (n - CADUCA)
        if d_oi < 0:
            self.g *= max(1 + d_oi / oi_antes, 1e-3)
            if self.g < 1e-100:  # se reescala para que los pesos guardados no desborden
                self.d *= self.g
                self.t *= self.g
                self.cola = {k: (w * self.g, ks) for k, (w, ks) in self.cola.items()}
                self.g = 1.0
        elif d_oi > 0:
            w = d_oi / len(APAL) / self.g
            ks = (self._k(np.log(precio * (1 - 1 / APAL + MANT))), self._k(np.log(precio * (1 + 1 / APAL - MANT))))
            for lado in (0, 1):
                self.d[lado, np.arange(len(APAL)), ks[lado]] += w
                np.add.at(self.t[lado], ks[lado], w * n)
            self.cola[n] = (w, ks)
        a, z = max(int(self._k(np.log(minimo))), 0), int(self._k(np.log(maximo))) + 1
        for lado, corte in ((0, slice(a, None)), (1, slice(None, z))):  # todo largo con liquidacion >= minimo ya salto
            self.d[lado, :, corte] = 0
            self.t[lado, corte] = 0
            self.borrado[lado, corte] = n

    def zona(self, n: int, px: float) -> list[tuple]:
        """Por lado: centro (tanto por uno sobre px), contratos, parte del lado entre D_MIN y D_MAX, edad (h) y apalancamiento que mas pone."""
        out, lp = [], np.log(px)
        for lado, signo in ((0, -1), (1, 1)):
            lo, hi = sorted((lp + signo * D_MIN, lp + signo * D_MAX))
            a, z = int(np.ceil(lo / CUBO)) - self.k0, int(np.floor(hi / CUBO)) - self.k0  # cubos enteros dentro
            x = self.d[lado, :, a:z]
            tot = x.sum(0)
            if z - a < 3 or tot.sum() <= 0:
                out.append((np.nan, 0.0, np.nan, np.nan, np.nan))
                continue
            v = tot[:-2] + tot[1:-1] + tot[2:]
            j = int(np.argmax(v))
            peso, te = v[j], self.t[lado, a + j: a + j + 3].sum()
            centro = (a + j + 1.5 + self.k0) * CUBO
            out.append((float(np.exp(centro - lp) - 1), float(peso * self.g), float(peso / tot.sum()), float((n - te / peso) / 12), float(APAL[np.argmax(x[:, j: j + 3].sum(1))])))
        return out


ANCHO = float(np.exp(1.5 * CUBO) - 1)  # media anchura de la zona GC


def zonas_gc(s: str, hasta: int | None = None, cada: int = 60) -> pd.DataFrame:
    b = carga(s, ["h", "l", "c", "oi"], hasta)
    c, oi = b["c"], np.where(b["oi"] > 0, b["oi"], np.nan)  # un OI de cero es un fallo de la fuente, no un dato
    n5 = len(c) // 5
    ini = int(np.argmax(np.isfinite(oi))) // 5 + 3
    m = MapaGC(np.log(np.nanmin(b["l"])), np.log(np.nanmax(b["h"])))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # tramos sin velas: NaN
        medio = np.nanmean(c[: n5 * 5].reshape(n5, 5), 1)
        bajo, alto = np.nanmin(b["l"][: n5 * 5].reshape(n5, 5), 1), np.nanmax(b["h"][: n5 * 5].reshape(n5, 5), 1)
    ult, hueco, filas = np.nan, 0, []
    for k in range(ini, n5 + 1):  # k*5 = minuto "ahora"; OI sabido en la fila k*5 - 1 = foto de k*5 - 5
        o, dato = oi[k * 5 - 1], np.isfinite(bajo[k - 1]) and np.isfinite(medio[k - 2])
        if not np.isfinite(o) or not dato:
            hueco += 1
            if hueco > 12:
                m.vacia()
                ult = np.nan
            elif dato:
                m.paso(k, 0.0, 1.0, medio[k - 2], bajo[k - 1], alto[k - 1])
            continue
        hueco = 0
        m.paso(k, 0.0 if np.isnan(ult) else o - ult, ult, medio[k - 2], bajo[k - 1], alto[k - 1])
        ult = o
        if k * 5 % cada == 0:
            px = c[k * 5 - 1]
            if np.isfinite(px):
                (ab, *ra), (ar, *rr) = m.zona(k, px)
                filas.append((k * 5, px, o, ab, *ra, ar, *rr))
    return pd.DataFrame(filas, columns=["e", "px", "oi", "abajo", "ab_contratos", "ab_parte", "ab_edad_h", "ab_apal", "arriba", "ar_contratos", "ar_parte", "ar_edad_h", "ar_apal"])


def sigma_24h(c: np.ndarray, e: np.ndarray) -> np.ndarray:
    """Volatilidad realizada de las 24 h anteriores a e (retornos de 5 min), en tanto por uno de 24 h; NaN si falta mas del 5 %."""
    n5 = len(c) // 5
    x = np.log(c[4: n5 * 5: 5])
    r2 = np.r_[np.nan, np.diff(x) ** 2]
    s = pd.Series(r2).rolling(288, min_periods=274).mean().to_numpy() * 288
    return np.sqrt(s[np.asarray(e) // 5 - 1])


if __name__ == "__main__":
    for s in ACTIVOS:
        d = zonas_gc(s)
        d.to_parquet(SALIDA / f"gc_{s}.parquet")
        q = d["e"] >= a_minuto("2024-01-01")
        dist = " / ".join(f"{100 * d.loc[q, k].median():.2f} %" for k in ("arriba", "abajo"))
        print(s, len(d), "horas sin zona:", int(d["abajo"].isna().sum()), int(d["arriba"].isna().sum()), "| 2024+, distancia mediana arriba / abajo", dist,
              "| apalancamiento de la de arriba", d.loc[q, "ar_apal"].value_counts(normalize=True).round(2).to_dict(), flush=True)
