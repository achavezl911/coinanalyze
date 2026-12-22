"""Que pasa despues de una zona: volver y aguantar, inventario estimado, repartir media, moverse. Precios en ln.

Un lado -1 se lee en espejo (se cambia el signo del ln del precio), asi que todo el codigo habla de la compra pasiva.
"""

from __future__ import annotations

from bisect import bisect_left

import numpy as np
from lib import ACTIVOS, N_DIA, SEMILLA, TRAMOS, carga, rv_diaria, sigma_m1, tercil_previo
from puntos import W, episodios, ventanas

SEMANA = 7 * 1440
DIA = 1440
ALEJA = 0.25  # sigmas diarias para dar por alejado, aguantado o roto
PURGA = 7 * 1440


class Serie:
    """Una moneda y un mercado sobre la rejilla: ln de cierre, maximo y minimo por minuto, sigma por dia, puntos."""

    def __init__(self, activo: str, mercado: str, hasta: int | None = None):
        self.activo, self.mercado = activo, mercado
        with np.errstate(invalid="ignore"):
            self.c = np.log(np.asarray(carga(activo, "cierre", "binance", mercado)[:hasta], float))
            self.h = np.log(np.asarray(carga(activo, "maximo", "binance", mercado)[:hasta], float))
            self.l = np.log(np.asarray(carga(activo, "minimo", "binance", mercado)[:hasta], float))
        rv = rv_diaria(carga(activo, "cierre")[:hasta])  # la sigma sale siempre del perpetuo
        self.sig = np.full(N_DIA + 1, np.nan)
        s, _ = sigma_m1(np.append(rv, np.nan))
        self.sig[: len(s)] = s[: N_DIA + 1]
        self.tercil = tercil_previo(self.sig)
        self.v = ventanas(activo, mercado, hasta)
        self.ep = episodios(self.v)
        j = np.flatnonzero(self.v["punto"])
        self.pj, self.plado = j, self.v["punto"][j]
        self.pusd = self.v["absorbido"][j]
        with np.errstate(invalid="ignore"):
            self.palto, self.pbajo = np.log(self.v["alto"][j]), np.log(self.v["bajo"][j])

    def s(self, t: int) -> float:
        return float(self.sig[t // DIA])

    def espejo(self, lado: int, a: int, b: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(maximo, minimo, cierre) de [a, b) vistos desde el lado."""
        return (self.h[a:b], self.l[a:b], self.c[a:b]) if lado > 0 else (-self.l[a:b], -self.h[a:b], -self.c[a:b])


def primero(x: np.ndarray) -> int:
    i = int(np.argmax(x)) if len(x) else 0
    return i if len(x) and x[i] else -1


def vuelve(S: Serie, t: int, lo: float, hi: float, lado: int, s: float, fin: int) -> tuple[int, int]:
    """(minuto en que vuelve a tocar la zona, resultado): 1 aguanta, 0 no aguanta, -1 no volvio o no se resolvio.
    lo, hi en ln y ya en espejo. Nada pasa de `fin`."""
    d = ALEJA * s
    b = min(t + SEMANA, fin)
    h, m, c = S.espejo(lado, t, b)
    i = primero(c >= hi + d)
    if i < 0:
        return -1, -1
    k = primero(m[i + 1:] <= hi)
    if k < 0:
        return -1, -1
    k += i + 1
    h, m, _ = S.espejo(lado, t + k, min(t + k + DIA, fin))
    roto = primero(m <= lo - d)
    arriba = h >= hi + d
    arriba[:1] = False  # el maximo del minuto del toque pudo ser anterior al toque
    sube = primero(arriba)
    if roto < 0 and sube < 0:
        return t + k, -1
    return t + k, int(sube >= 0 and (roto < 0 or sube < roto))


def repartido(S: Serie, t: int, hi: float, lado: int, hasta: int) -> tuple[np.ndarray, np.ndarray]:
    """Puntos del lado contrario conocidos en (t, hasta] con la zona entera al otro lado de hi: (minuto en que se
    conocen, USD). hi en espejo."""
    a, b = np.searchsorted((S.pj + 1) * W, (t, hasta), side="right")
    k = np.arange(a, b)
    borde = S.pbajo[k] if lado > 0 else -S.palto[k]
    k = k[(S.plado[k] == -lado) & (borde >= hi)]
    return (S.pj[k] + 1) * W, S.pusd[k]


def sumado(S: Serie, e: dict, hasta: int) -> float:
    """USD del episodio conocidos en `hasta`: el primer punto y los que se le unieron despues."""
    if e["n"] == 1:
        return e["usd0"]
    a, b = np.searchsorted(S.pj, (e["j"], e["ult"] + 1))
    k = np.arange(a, b)
    k = k[(S.plado[k] == e["lado"]) & ((S.pj[k] + 1) * W <= max(hasta, (e["j"] + 1) * W))]
    return float(S.pusd[k].sum())


def vivos(S: Serie, t: int, lado: int, dias: int = 7) -> list[tuple[dict, float]]:
    """Episodios de un lado abiertos en los `dias` previos cuyo inventario estimado en t sigue >= 50 %, con esa fraccion."""
    a = bisect_left(S.ep, t - dias * DIA, key=lambda y: (y["j"] + 1) * W)
    b = bisect_left(S.ep, t, key=lambda y: (y["j"] + 1) * W)
    out = []
    for y in S.ep[a:b]:
        if y["lado"] != lado:
            continue
        hi = np.log(y["alto0"]) if lado > 0 else -np.log(y["bajo0"])
        f = 1.0 - repartido(S, (y["j"] + 1) * W, hi, lado, t)[1].sum() / sumado(S, y, t)
        if f >= 0.5:
            out.append((y, f))
    return out


def tramo(nombre: str) -> tuple[int, int]:
    return TRAMOS[nombre]


def eventos(S: Serie, nombre: str, purga: int = PURGA) -> list[dict]:
    """Episodios del tramo con sigma, dejando `purga` minutos antes del final. t = cierre de su primera ventana."""
    a, b = TRAMOS[nombre]
    out = []
    for e in S.ep:
        t = (e["j"] + 1) * W
        if a <= t < b - purga and np.isfinite(S.s(t)) and np.isfinite(S.c[t - 1]):
            x = np.log((e["bajo0"], e["alto0"]))
            lo, hi = (x[0], x[1]) if e["lado"] > 0 else (-x[1], -x[0])
            out.append(e | {"t": t, "s": S.s(t), "lo": lo, "hi": hi, "p": e["lado"] * S.c[t - 1], "q": float(S.v["Q"][e["j"]])})
    return out


def azar(S: Serie, evs: list[dict], nombre: str, k: int = 20, purga: int = PURGA, semilla: int = SEMILLA) -> list[list[dict]]:
    """k instantes al azar por suceso: mismo activo, tramo, minuto del dia y clase de dia, con la zona a las mismas
    distancias en sigmas del cierre y el mismo tamano en veces Q."""
    rng = np.random.default_rng(semilla + ACTIVOS.index(S.activo) + (10 if S.mercado == "spot" else 0))
    a, b = TRAMOS[nombre]
    dias = np.arange(a // DIA, (b - purga) // DIA)
    finde = np.isin((dias + 2) % 7, (5, 6))  # el dia 5 de la rejilla fue lunes
    q = S.v["Q"]
    out = []
    for e in evs:
        md, d0 = e["t"] % DIA, e["t"] // DIA
        pool = dias[(finde == ((d0 + 2) % 7 in (5, 6))) & (np.abs(dias - d0) >= 1)]
        cs = []
        for d in rng.permutation(pool):
            t = int(d) * DIA + md
            if t < a or t >= b - purga or not np.isfinite(S.sig[d]) or not np.isfinite(S.c[t - 1]) or not np.isfinite(q[t // W - 1]):
                continue
            p, s = e["lado"] * S.c[t - 1], float(S.sig[d])
            cs.append({"t": t, "s": s, "lado": e["lado"], "p": p, "lo": p + (e["lo"] - e["p"]) / e["s"] * s,
                       "hi": p + (e["hi"] - e["p"]) / e["s"] * s, "usd0": e["usd0"] / e["q"] * float(q[t // W - 1]), "n": 1})
            if len(cs) == k:
                break
        out.append(cs)
    return out


def flujo_igual(S: Serie, evs: list[dict], nombre: str, k: int = 5, purga: int = PURGA) -> list[list[int]]:
    """Para cada suceso, las k ventanas del tramo a +-180 dias con |D| >= Q y el precio siguiendo al flujo, de |D|/Q
    mas parecido. Devuelve sus indices de ventana."""
    a, b = TRAMOS[nombre]
    v = S.v
    with np.errstate(invalid="ignore"):
        j = np.flatnonzero(v["valido"] & (np.abs(v["D"]) >= v["Q"]) & (v["D"] * v["r"] > 0))
    t = (j + 1) * W
    j = j[(t >= a) & (t < b - purga)]
    x = np.log(np.abs(v["D"][j]) / v["Q"][j])
    out = []
    for e in evs:
        c = np.flatnonzero(np.abs(j - e["j"]) * W <= 180 * DIA)
        y = np.log(e["usd0"] / e["q"])
        out.append([int(i) for i in j[c[np.argsort(np.abs(x[c] - y), kind="stable")[:k]]]])
    return out


def magnitud(S: Serie, t: int, horas: float = 4) -> float:
    """|retorno| a `horas` en sigmas de ese plazo. NaN si falta el precio."""
    return abs(con_signo(S, t, 1, horas))


def con_signo(S: Serie, t: int, lado: int, horas: float = 4) -> float:
    k = t + int(horas * 60)
    if k > len(S.c):
        return np.nan
    return float(lado * (S.c[k - 1] - S.c[t - 1]) / (S.s(t) * np.sqrt(horas / 24)))
