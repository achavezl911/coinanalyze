"""Precios inventados para probar la vara: con un efecto plantado de tamano conocido tras cada spring, sin efecto, y precio real barajado.

`sin_efecto`: paseo sin direccion con volatilidad que se agrupa; los rangos salen solos, por azar, y nada depende de ellos.
`plantado`: el mismo paseo, y tras cada PRIMER spring de un rango (con la regla de lib.py) el precio recibe un empujon de `delta` sigmas de vela
repartido en las 12 velas siguientes. Como los avisos no miran adelante, empujar el futuro no cambia los avisos ya dados: se planta de uno en uno.
"""
from __future__ import annotations

import lib as L
import numpy as np

M = 30  # minutos por vela en las series inventadas


def camino(velas: int, rng: np.random.Generator) -> np.ndarray:
    """ln precio por minuto. La volatilidad de cada vela es un AR(1) en logaritmo."""
    z = np.zeros(velas)
    ruido = rng.normal(0, 0.12, velas)
    for i in range(1, velas):
        z[i] = 0.98 * z[i - 1] + ruido[i]
    sig = 0.006 * np.exp(z - z.var() / 2) / np.sqrt(M)
    return np.cumsum(rng.normal(0, 1, (velas, M)) * sig[:, None])


def a_base(x: np.ndarray, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Del camino por minuto a velas de 1 min coherentes: abre donde cerro la anterior; mecha pequena."""
    c = 100 * np.exp(x)
    o = np.r_[100.0, c[:-1]]
    mecha = np.abs(rng.normal(0, 1e-5, (2, len(c))))
    v = rng.lognormal(3, 0.5, len(c))
    return {"o": o, "c": c, "h": np.maximum(o, c) * (1 + mecha[0]), "l": np.minimum(o, c) * (1 - mecha[1]), "v": v, "d": v * rng.uniform(-1, 1, len(c)), "fund": np.zeros(len(c))}


def springs(b: dict) -> np.ndarray:
    """Velas de alerta de los primeros springs de las dos definiciones."""
    v = L.velas({k: b[k] for k in "ohlc"}, M)
    a = []
    for d in L.DEFINICIONES:
        r, x = L.rangos(v, d)
        ev = L.eventos(r, x)
        a.append(ev.loc[ev["lado"] == 1, "a"].to_numpy())
    return np.unique(np.concatenate(a))


def serie(velas: int, semilla: int, delta: float) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(semilla)
    x = camino(velas, rng)
    estado = rng.bit_generator.state
    hecho = -1
    while True:
        rng.bit_generator.state = estado  # la misma mecha y el mismo volumen en cada vuelta
        b = a_base(x, rng)
        if not delta:
            return b
        a = springs(b)
        a = a[a > hecho]
        if not len(a) or (a[0] + 1) * M >= len(x):
            return b
        hecho = a[0]
        s = L.velas({k: b[k] for k in "ohlc"}, M)["s"][hecho]
        e = (hecho + 1) * M
        rampa = np.clip((np.arange(len(x)) - e + 1) / (L.PLAZO * M), 0, 1)
        x = x + delta * s * rampa


def baraja(b: dict[str, np.ndarray], m: int, bloque: int, semilla: int) -> dict[str, np.ndarray]:
    """Precio real barajado por bloques de `bloque` velas de m minutos: conserva cada bloque por dentro y rompe lo que une unos con otros."""
    largo = bloque * m
    n = len(b["c"]) // largo
    c = b["c"][: n * largo]
    ant = np.r_[b["o"][0], c[:-1]]
    orden = np.random.default_rng(semilla).permutation(n)
    ix = (orden[:, None] * largo + np.arange(largo)).ravel()
    cierre = np.cumsum(np.log(c / ant)[ix])
    previo = np.r_[0.0, cierre[:-1]]
    out = {k: 100 * np.exp(previo + np.log(b[k][: n * largo] / ant)[ix]) for k in ("o", "h", "l")}
    return {**out, "c": 100 * np.exp(cierre), "v": b["v"][ix], "d": b["d"][ix], "fund": np.zeros(n * largo)}
