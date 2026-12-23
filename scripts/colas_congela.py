"""T53-B y T53-C · CONGELA la tabla del panel de colas: config/volatilidad/colas-2.json, byte a byte, desde la cinta pública.

Se corre A MANO en el servidor de investigación, nunca en producción: necesita la cinta (duckdb y numpy). La lee app/colas.py,
que explica qué es cada cosa; aquí está cómo se cuenta, y el porqué de cada regla, en investigacion/2026-12-colas/PREREGISTRO.md.
Cambiar los pesos de la σ, la cinta o la regla es una tabla NUEVA (colas-3.json): esta no se reescribe con otros datos.

  python scripts/colas_congela.py                     escribe el fichero si no existe
  python scripts/colas_congela.py --comprueba         lo rehace en memoria y compara byte a byte (rc 1 si difiere)
  python scripts/colas_congela.py --tablas <carpeta>  además, las celdas y los cuantiles con su intervalo, en TSV

La σ de cada día se hace con `log_usable` y `camino` de app/volatilidad.py -la cuenta y la regla de días cortos de producción- y con
los pesos reajustados cada mes solo con días anteriores. La probabilidad que se juzga es la que da `parte` de app/colas.py con los
nodos ya redondeados: se etiqueta lo que se sirve, no algo parecido. Cada etiqueta se juzga con 20 semillas y con dos σ, la de los
pesos de cada mes («mes») y la de har-1 («har»), que es la que se sirve."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import toques_tabla as G

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from app import colas as C  # noqa: E402
from app import volatilidad as V  # noqa: E402

ACTIVOS = ("BTC", "ETH", "SOL")
CINTA = G.CINTA
HASTA = "2026-11-12"  # último día UTC que entra
TRAMOS = {"ajuste": ("2020-01-01", "2023-12-31"), "seleccion": ("2024-01-01", "2025-06-30"), "usado": ("2025-07-01", "2026-11-12")}
SALIDA = RAIZ / f"config/volatilidad/{C.VERSION}.json"
CINTA_DE_HAR = RAIZ / f"config/volatilidad/{V.VERSION}.json"
SEMILLAS, REPLICAS = tuple(range(32053, 32073)), 10_000  # la etiqueta se sostiene con todas o no se da
FUERA = ("seleccion", "usado")  # los tramos que la tabla no ha visto
ANCHO = 0.05  # media anchura del intervalo por debajo de la cual hay etiqueta
BAJA = 0.05  # y por debajo de esta probabilidad dicha, además la mitad de lo dicho
TOPE_P95 = 0.08  # lo más que se puede pasar un p95 MEDIDO en cualquier hora de entrada o con cualquier cociente
CASOS_MIN, SEMANAS_MIN, COLA_MIN = 30, 10, 5
TERCIL_DIAS, TERCIL_MIN = 365, 180
DIA = 1440
ROCE = 1e-12


# ------------------------------------------------------------------------------------------------- la σ de cada día
def varianzas(c: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(varianza, retornos que hay, [día, hora] con la varianza de cada hora entera o NaN) de los días UTC cerrados."""
    r = G.varianza_5m(c)
    d = len(c) // DIA
    x = r[: d * 288].reshape(d, 288)
    return np.nansum(x, 1), np.isfinite(x).sum(1), x.reshape(d, 24, 12).sum(2)


def pesos_del_mes(var: np.ndarray, n: np.ndarray) -> Callable[[int], np.ndarray | None]:
    """Los pesos que se habrían tenido el día i: del ajuste hecho al empezar su mes con los días < i. None si no hay 365 filas."""
    z, X = G.regresores(np.where(n == 288, var, np.nan))
    ok = np.isfinite(X).all(1) & np.isfinite(z)
    hechos: dict[int, np.ndarray] = {}

    def w(i: int) -> np.ndarray | None:
        mes = G.meses(np.array([i * DIA]))[0]
        if mes not in hechos:
            j = np.flatnonzero(ok[:i])
            if len(j) < 365:
                return None
            hechos[mes] = np.linalg.lstsq(X[j], z[j], rcond=None)[0]
        return hechos[mes]
    return w


def sigmas(var: np.ndarray, n: np.ndarray, fijos: Sequence[float] | None = None) -> np.ndarray:
    """La σ de cada día, con lo que se sabía a sus 00:00Z; NaN si no la habría. Un elemento más que días cerrados: el que empieza."""
    logs = [V.log_usable(float(v), int(k), V.REGLA) for v, k in zip(var, n, strict=True)]
    w = pesos_del_mes(var, n) if fijos is None else lambda i: fijos
    sale = np.full(len(logs) + 1, np.nan)
    for i in range(V.HISTORIA, len(logs) + 1):
        if logs[i - 1] is None or sum(x is not None for x in logs[i - V.HISTORIA:i]) < V.REGLA.dias_min:
            continue
        pesos = w(i)
        if pesos is not None:
            f = V.camino(logs[i - V.HISTORIA:i], pesos, V.REGLA, 1)
            sale[i] = V.sigma(f, 1)
    return sale


def limites(sigma: np.ndarray, i: int) -> tuple[float, float] | None:
    """Los terciles de las σ de los 365 días anteriores al día i (sin el propio)."""
    x = sigma[max(0, i - TERCIL_DIAS):i]
    x = x[np.isfinite(x)]
    return tuple(float(q) for q in np.quantile(x, (1 / 3, 2 / 3))) if len(x) >= TERCIL_MIN else None


def terciles(sigma: np.ndarray) -> np.ndarray:
    """0 tranquilo, 1 medio, 2 movido; -1 sin σ o sin historia."""
    sale = np.full(len(sigma), -1)
    for i in np.flatnonzero(np.isfinite(sigma)):
        lim = limites(sigma, int(i))
        if lim:
            sale[i] = C.TERCILES.index(C.tercil(float(sigma[i]), lim))
    return sale


def finde(d) -> np.ndarray:
    return (np.asarray(d) + 2) % 7 >= 5  # el día 0, 2020-01-01, fue miércoles


def perfiles(horas: np.ndarray) -> np.ndarray:
    """[día, clase, hora]: el perfil con el que se habría entrado ese día (`perfil` de app/colas.py); NaN si no lo habría."""
    d = len(horas)
    sale = np.full((d + 1, 2, 24), np.nan)
    hay, suma, f = np.isfinite(horas), np.where(np.isfinite(horas), horas, 0.0), finde(np.arange(d))
    for i in range(C.PERFIL_DIAS, d + 1):
        a = slice(i - C.PERFIL_DIAS, i)
        p = C.perfil({(bool(k), h): (int(hay[a, h][f[a] == k].sum()), float(suma[a, h][f[a] == k].sum())) for k in (0, 1) for h in range(24)})
        if p is not None:
            sale[i] = p
    return sale


def factores(perfil: np.ndarray, e: np.ndarray, m: int, dia: np.ndarray | None = None) -> np.ndarray:
    """`factor` de app/colas.py en cada minuto de entrada, con el perfil del día de la entrada o con el del día que se diga."""
    if m >= DIA:
        return np.ones(len(e))
    d, h = e // DIA, e % DIA // 60
    de, suma = d if dia is None else dia, np.zeros(len(e))
    for k in range(max(1, m // 60)):
        suma += perfil[de, finde(d + (h + k) // 24).astype(int), (h + k) % 24]
    return suma / max(1, m // 60)


# ------------------------------------------------------------------------------------------------- los recorridos
def recorridos(cinta: Mapping[str, np.ndarray], m: int, fase: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(entrada, sube, baja): lo más que se alejan el máximo y el mínimo de la apertura en m minutos, en fracción. NaN si falta el
    precio de algún minuto."""
    o, hi, lo = cinta["o"], cinta["h"], cinta["l"]
    e = np.arange(fase, len(o) - m + 1, m)
    vh, vl = (np.lib.stride_tricks.sliding_window_view(x, m) for x in (hi, lo))
    trozos = np.array_split(e, max(1, len(e) * m // 20_000_000))  # cada trozo se copia entero
    with np.errstate(invalid="ignore"):
        sube = np.concatenate([vh[k].max(1) for k in trozos]) / o[e] - 1
        baja = 1 - np.concatenate([vl[k].min(1) for k in trozos]) / o[e]
    malo = ~(np.isfinite(sube) & np.isfinite(baja) & np.isfinite(o[e]))
    return e, np.where(malo, np.nan, np.maximum(sube, 0)), np.where(malo, np.nan, np.maximum(baja, 0))


def tramo(e: np.ndarray, m: int) -> np.ndarray:
    """El tramo de cada caso; '' si el plazo cruza el final o cae fuera."""
    sale = np.full(len(e), "", "<U9")
    for nom, (a, z) in TRAMOS.items():
        sale[(e >= G.minuto(a)) & (e + m <= G.minuto(z) + DIA)] = nom
    return sale


def semana(e) -> np.ndarray:
    """La semana, de lunes a domingo UTC."""
    return (np.asarray(e) // DIA + 2) // 7


# ------------------------------------------------------------------------------------------------- los intervalos
@lru_cache(maxsize=4)
def _pesos(k: int) -> np.ndarray:
    """[semilla, réplica, bloque]: cuántas veces sale cada bloque."""
    return np.stack([np.random.default_rng(s).multinomial(k, [1 / k] * k, REPLICAS).astype(float) for s in SEMILLAS])


def bloques(nombre: str, hasta: int, de: Callable = semana) -> np.ndarray:
    """Todos los bloques de un tramo, tengan casos o no."""
    a, z = TRAMOS[nombre]
    return np.unique(de(np.arange(G.minuto(a), min(G.minuto(z) + DIA, hasta), DIA)))


def intervalo(dif: np.ndarray, bloque: np.ndarray, todos: np.ndarray, semillas: int | None = None) -> np.ndarray:
    """[semilla, (abajo, arriba)]: el 95 % de la media, remuestreando bloques enteros. Con todas las semillas o con las primeras."""
    i, k = np.searchsorted(todos, bloque), len(todos)
    w = _pesos(k)[:semillas]
    n, s = w @ np.bincount(i, minlength=k), w @ np.bincount(i, dif, k)
    return np.array([np.quantile(b[a > 0] / a[a > 0], (0.025, 0.975)) for a, b in zip(n, s, strict=True)])


def mira(dicho: np.ndarray, visto: np.ndarray, e: np.ndarray, nombre: str, hasta: int, de: Callable = semana, semillas: int | None = None
         ) -> dict[str, Any]:
    """Lo dicho contra lo visto en un tramo, con el intervalo de la diferencia si hay casos y semanas bastantes: el de la primera
    semilla (li, ls) y, si se miran todas, lo peor de ellas (el li más alto, el ls más bajo y la media anchura mayor)."""
    b = de(e)
    r: dict[str, Any] = {"n": len(e), "ventanas": len(np.unique(e)), "semanas": len(np.unique(semana(e))), "dicho": None, "visto": None,
                         **dict.fromkeys(("li", "ls", "li_max", "ls_min", "semi_max"))}
    if len(e):
        r |= {"dicho": float(dicho.mean()), "visto": float(visto.mean())}
    if r["ventanas"] >= CASOS_MIN and r["semanas"] >= SEMANAS_MIN:
        x = intervalo(visto - dicho, b, bloques(nombre, hasta, de), semillas)
        r |= {"li": float(x[0, 0]), "ls": float(x[0, 1])}
        if semillas is None:
            r |= {"li_max": float(x[:, 0].max()), "ls_min": float(x[:, 1].min()), "semi_max": float((x[:, 1] - x[:, 0]).max() / 2)}
    return r


def juzga(sel: Mapping[str, Any], usado: Mapping[str, Any], tope: float = ANCHO, todas: bool = False) -> str | None:
    """None si es MEDIDO; si no, el motivo (app/colas.py MOTIVOS). «Usado» solo puede quitar. `todas`: con lo peor de las 20 semillas."""
    if sel["li"] is None:
        return "pocos"
    li, ls = ("li_max", "ls_min") if todas else ("li", "ls")
    if not sel[li] <= 0 <= sel[ls]:
        return "ic"
    if not (sel["semi_max"] if todas else (sel["ls"] - sel["li"]) / 2) < tope:
        return "ancho"
    if usado["li"] is not None and not usado[li] <= 0 <= usado[ls]:
        return "usado"
    return None


Tramos = Mapping[str, tuple[np.ndarray, np.ndarray, np.ndarray]]  # por tramo: lo dicho, lo visto y la entrada de cada caso


def decide(casos: Mapping[str, Tramos], hasta: int, tope: float, baja: bool = False, de: Callable = semana) -> tuple[str | None, dict[str, Any]]:
    """(el motivo de una etiqueta o None, las columnas de su fila). La regla con la primera semilla; si pasa, con las 20; y si pasa, con
    la σ de har-1 y las 20. `baja`: lo dicho no llega a 5 de cada 100, y el tope es la mitad de lo dicho."""
    r = {"mes": {t: mira(*x, t, hasta, de, 1) for t, x in casos["mes"].items()}}

    def juicio(w: str, todas: bool) -> str | None:
        dicho = r[w]["seleccion"]["dicho"] or 0.0
        return juzga(r[w]["seleccion"], r[w]["usado"], min(tope, dicho / 2) if baja else tope, todas)
    motivo = juicio("mes", False)
    for w, si_no in (("mes", "semilla"), ("har", "pesos")):
        if motivo is None:
            r[w] = {t: mira(*x, t, hasta, de) for t, x in casos[w].items()}
            motivo = juicio(w, True) and si_no
    return motivo, columnas(r)


def columnas(r: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> dict[str, Any]:
    """Las columnas de una fila de los TSV. Lo de las 20 semillas y lo de har-1, vacío si la etiqueta ya había caído antes."""
    sale = {f"{t[:3]}_{k}": v for t, x in r["mes"].items() for k, v in x.items() if k not in ("ventanas", "semanas")}
    return sale | {f"har_{t[:3]}_{k}": r["har"][t][k] if "har" in r else None for t in FUERA for k in ("dicho", "visto", "li_max", "ls_min", "semi_max")}


# ------------------------------------------------------------------------------------- lo que se ha movido hoy
def cocientes(horas: np.ndarray, sigma: np.ndarray, perfil: np.ndarray) -> np.ndarray:
    """Por hora desde el origen: `cociente` de app/colas.py al empezar esa hora, con la σ y el perfil de su día. NaN si no se sabe."""
    v, h = horas.ravel(), np.arange(len(perfil) * 24)
    d, real, previsto = h // 24, np.full(len(h), np.nan), np.zeros(len(h))
    real[C.HORAS_RITMO:len(v) + 1] = np.lib.stride_tricks.sliding_window_view(v, C.HORAS_RITMO).sum(1)
    for k in range(1, C.HORAS_RITMO + 1):
        previsto += perfil[d, finde((h - k) // 24).astype(int), (h - k) % 24]
    return real / (sigma[d] ** 2 / 24 * previsto)


def grupos_de(e: np.ndarray, m: int, coc: np.ndarray) -> np.ndarray:
    """[caso, instante]: el grupo del cociente en cada hora en que se puede preguntar por ese caso; -1 sin cociente. A menos de un día,
    la de la entrada; por el día UTC se pregunta a cualquiera de sus 24."""
    r = coc[(e // 60)[:, None] + np.arange(24 if m == DIA else 1)]
    a, b, c = C.COCIENTES
    return np.where(np.isfinite(r), (r >= a).astype(int) + (r > b) + (r > c), -1)


def deprisa(y: np.ndarray, g: np.ndarray, p: np.ndarray | None = None, grupos: Sequence[int] = (2, 3)) -> list[list[Any]]:
    """Lo visto (y lo dicho, si va caso a caso) con las 3 horas anteriores a más del doble, y a más de 4 veces, de lo previsto."""
    sale = []
    for k in grupos:
        n = (g == k).sum(1)
        total = int(n.sum())
        sale.append([*(redondo(float(v @ n) / total) if total else None for v in ([] if p is None else [p]) + [y]), total])
    return sale


def calma(y: np.ndarray, g: np.ndarray, p: np.ndarray | None = None) -> list[Any]:
    """Lo mismo, a menos de la mitad de lo previsto."""
    return deprisa(y, g, p, (0,))[0]


def ocho(pasa: np.ndarray, hora: np.ndarray, g: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(las horas de entrada, 24, y los grupos del cociente, 4, en los que se pasa más de 8 de cada 100 veces)."""
    sale = []
    for i, w, k in ((hora, pasa, 24), (g[g >= 0], np.broadcast_to(pasa[:, None], g.shape)[g >= 0], 4)):
        n = np.bincount(i, minlength=k)
        sale.append(np.bincount(i, w, k) > TOPE_P95 * n)
    return sale[0], sale[1]


# ------------------------------------------------------------------------------------------------------- una moneda
def distribucion(x: np.ndarray, niveles: tuple[float, ...], n_efectivo: int) -> dict[str, Any]:
    x = np.sort(x)
    v = [round(float(x[k]) * C.UNIDAD) for k in C.nodos(len(x), niveles)]
    return {"n": len(x), "n_efectivo": n_efectivo, "v": v}


Casos = Mapping[str, Mapping[str, tuple[np.ndarray, np.ndarray]]]


def cuantil(d: Mapping[str, Any], niveles: tuple[float, ...], q: int, casos: Casos, hasta: int) -> tuple[list[Any], dict[str, Any]]:
    """(lo que va en la tabla, la fila entera): la parte de los casos de cada tramo que pasa el cuantil q del ajuste. `casos`: por σ y
    por tramo, (recorrido en σ, entrada)."""
    corte, dicho = C.valor(d, niveles, q), (d["n"] - C.puesto(d["n"], q)) / d["n"]
    y = {w: {t: (np.full(len(x), dicho), (x >= corte).astype(float), e) for t, (x, e) in de.items()} for w, de in casos.items()}
    nominal = (100 - q) / 100
    motivo, fila = decide(y, hasta, min(ANCHO, nominal / 2 if nominal < BAJA else dicho))
    if d["n_efectivo"] * dicho < COLA_MIN:
        motivo = "cola"
    return [motivo or C.MEDIDO, redondo(fila["sel_visto"]), fila["sel_n"]], {"cuantil": q, "sigmas": corte, "motivo": motivo, **fila}


def se_pasa_sola(fila: Mapping[str, Any]) -> bool:
    """Si una etiqueta de p95, ella sola, se ha pasado más de 8 de cada 100 veces en un tramo con una de las dos σ."""
    return any(fila[k] is not None and fila[k] > TOPE_P95 for k in ("sel_visto", "usa_visto", "har_sel_visto", "har_usa_visto"))


def redondo(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def casos_probabilidad(x: np.ndarray, e: np.ndarray, sigma: np.ndarray, tr: np.ndarray, d: Mapping[str, Any]) -> dict[str, dict[str, np.ndarray]]:
    """Por tramo, un caso por ventana y X: entrada, X, lo dicho con la tabla ya congelada y si pasó."""
    sale = {}
    for t in ("seleccion", "usado"):
        k = np.flatnonzero(tr == t)
        p = np.array([[C.parte(d["v"], d["n"], C.NIVELES, x_ / 100 / s) for x_ in C.X_PCT] for s in sigma[k]]).reshape(len(k), len(C.X_PCT))
        y = x[k][:, None] + ROCE >= np.array(C.X_PCT) / 100
        ex, ix = np.meshgrid(e[k], np.arange(len(C.X_PCT)), indexing="ij")
        sale[t] = {"e": ex.ravel(), "x": ix.ravel(), "p": p.ravel(), "y": y.ravel().astype(float),
                   "g": np.array([C.grupo(v) for v in p.ravel()], dtype=int)}
    return sale


def celdas(casos: Mapping[str, Mapping[str, Mapping[str, np.ndarray]]], hasta: int, m: int, coc: np.ndarray, de: Callable = semana
           ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(lo que va en la tabla, por grupo y X; las filas enteras, también la del grupo entero). `casos`: por σ y por tramo."""
    tabla, filas = {}, []

    def suyos(c: Mapping[str, np.ndarray], g: int, x: int | None) -> np.ndarray:
        return (c["g"] == g) & (True if x is None else c["x"] == x)

    def fila(g: int, x: int | None) -> dict[str, Any]:
        y = {w: {t: (c["p"][k], c["y"][k], c["e"][k]) for t, c in por.items() for k in [suyos(c, g, x)]} for w, por in casos.items()}
        motivo, columnas_ = decide(y, hasta, ANCHO, g == 0, de)
        return {"grupo": g, "x": x, "motivo": motivo, **columnas_}

    for g in range(len(C.GRUPOS) - 1):
        entera = fila(g, None)
        if not entera["sel_n"]:
            continue
        filas.append(entera)
        for i, x in enumerate(C.X_PCT):
            f = fila(g, i)
            if not f["sel_n"]:
                continue
            f["motivo"] = f["motivo"] or ("celda" if entera["motivo"] else None)
            filas.append(f)
            c = casos["mes"]["seleccion"]
            k = suyos(c, g, i)
            asi = c["y"][k], grupos_de(c["e"][k], m, coc), c["p"][k]
            tabla[f"{g}:{x:g}"] = [f["motivo"] or C.MEDIDO, redondo(f["sel_dicho"]), redondo(f["sel_visto"]), f["sel_n"], deprisa(*asi), calma(*asi)]
    return tabla, filas


def en_punto(cinta: Mapping[str, np.ndarray], horas: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """`recorridos` de una entrada en cada hora en punto: del máximo y el mínimo de cada hora, que a 72 h no cabrían minuto a minuto."""
    n = len(cinta["o"]) // 60
    e = np.arange(n - horas + 1) * 60
    hi, lo = (np.lib.stride_tricks.sliding_window_view(f(cinta[k][:n * 60].reshape(n, 60), 1), horas) for k, f in (("h", np.max), ("l", np.min)))
    with np.errstate(invalid="ignore"):
        sube, baja = hi.max(1) / cinta["o"][e] - 1, 1 - lo.min(1) / cinta["o"][e]
    malo = ~(np.isfinite(sube) & np.isfinite(baja))
    return e, np.where(malo, np.nan, np.maximum(sube, 0)), np.where(malo, np.nan, np.maximum(baja, 0))


class Moneda:
    """Lo que hace falta de una moneda: las dos σ de cada día, su tercil, el perfil y el cociente de cada hora."""

    def __init__(self, cinta: Mapping[str, np.ndarray], fijos: Sequence[float]) -> None:
        self.cinta, self.fin = cinta, len(cinta["c"])
        self.var, n, horas = varianzas(cinta["c"])
        self.perfil = perfiles(horas)
        self.sigma = {"mes": sigmas(self.var, n), "har": sigmas(self.var, n, fijos)}
        self.tercil = {w: terciles(s) for w, s in self.sigma.items()}
        self.cociente = {w: cocientes(horas, s, self.perfil) for w, s in self.sigma.items()}


def movimientos(z: Moneda, filas: list[dict[str, Any]], avisa: dict[str, set[int]]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    mov, cel, fuera = {}, {}, {}
    for m in C.MINUTOS:
        e, sube, baja = recorridos(z.cinta, m)
        x, tr = np.maximum(sube, baja), tramo(e, m)
        f = np.sqrt(m / DIA * factores(z.perfil, e, m))
        s = {w: v[e // DIA] * f for w, v in z.sigma.items()}
        vale = np.isfinite(x) & np.isfinite(s["mes"])
        fuera[str(m)] = {"sin_precio": int((~np.isfinite(x) & (tr != "")).sum()),
                         "sin_sigma": int((np.isfinite(x) & ~np.isfinite(s["mes"]) & (tr != "")).sum())}
        aj = vale & (tr == "ajuste")
        d = distribucion(x[aj] / s["mes"][aj], C.NIVELES, int(aj.sum())) | {"desde": G.texto(e[aj][0])[:10], "hasta": G.texto(e[aj][-1])[:10]}
        por = {w: {t: (x[k] / s[w][k], e[k]) for t in FUERA for k in [vale & np.isfinite(s[w]) & (tr == t)]} for w in s}
        d["q"], d["deprisa"], d["calma"], suyas = {}, {}, {}, {}
        xs, es = por["mes"]["seleccion"]
        for q in C.CUANTILES:
            d["q"][str(q)], fila = cuantil(d, C.NIVELES, q, por, z.fin)
            asi = (xs >= C.valor(d, C.NIVELES, q)).astype(float), grupos_de(es, m, z.cociente["mes"])
            d["deprisa"][str(q)], d["calma"][str(q)] = deprisa(*asi), calma(*asi)
            suyas[q] = {"que": "movimiento", "minutos": m, "horas": "todas", **fila}  # la misma fila que se publica: si cae después, cae en los dos
            filas.append(suyas[q])
        if d["q"]["95"][0] == C.MEDIDO:
            todas = por
            if m == 240:  # la tabla sale de la rejilla de 4 h; el tope de 8 se mira a todas las horas, que es cuando se pregunta
                e4, sube, baja = en_punto(z.cinta, 4)
                x4, f4 = np.maximum(sube, baja), np.sqrt(m / DIA * factores(z.perfil, e4, m))
                todas = {w: {t: (y[k], e4[k]) for y in [x4 / (v[e4 // DIA] * f4)] for t in FUERA for k in [np.isfinite(y) & (tramo(e4, m) == t)]}
                         for w, v in z.sigma.items()}
            corte = C.valor(d, C.NIVELES, 95)
            malas = [ocho((y >= corte).astype(float), i // 60 % 24, grupos_de(i, m, z.cociente[w])) for w, u in todas.items() for y, i in u.values()]
            if any(h.any() or g[:2].any() for h, g in malas):
                d["q"]["95"][0] = suyas[95]["motivo"] = "ocho"
            elif any(g[2:].any() for _, g in malas):
                avisa["movimientos"].add(m)
            if d["q"]["95"][0] == C.MEDIDO and se_pasa_sola(suyas[95]):
                d["q"]["95"][0] = suyas[95]["motivo"] = "ocho"
        mov[str(m)] = d
        if m in C.PLAZOS:
            casos = {w: casos_probabilidad(x, e, s[w], np.where(vale & np.isfinite(s[w]), tr, ""), d) for w in s}
            cel[str(m)], ff = celdas(casos, z.fin, m, z.cociente["mes"])
            filas += [{"que": "celda", "minutos": m, **f_} for f_ in ff]
    return mov, cel, fuera


def en_contra(z: Moneda, pregunta: str, lado: str, h: int, filas: list[dict[str, Any]], avisa: dict[str, set[int]]) -> dict[str, dict[str, Any]]:
    """{tercil: la distribución a h horas, con la etiqueta de cada cuantil por grupo de hora de entrada}."""
    e, sube, baja = en_punto(z.cinta, h)
    x, tr, hora = baja if lado == "largo" else sube, tramo(e, 60 * h), e // 60 % 24
    pide = e if pregunta == "entro" else e + 60 * h  # cuándo se pregunta: al abrirla o al cumplir la edad
    dia, grupo = pide // DIA, np.array([C.grupo_hora(k) for k in range(24)])[hora]
    f = np.sqrt(h / 24 * factores(z.perfil, e, 60 * h, dia)) if h in C.EDADES_PERFIL else 1.0
    en_s = {w: x / (v[dia] * f) for w, v in z.sigma.items()}
    ritmo = {w: grupos_de(pide, 60, c) for w, c in z.cociente.items()}
    sale, suyas = {}, {}
    for i, t in enumerate(C.TERCILES):
        k = {w: {nom: np.isfinite(en_s[w]) & (z.tercil[w][dia] == i) & (tr == nom) for nom in TRAMOS} for w in en_s}
        aj, se = k["mes"]["ajuste"], k["mes"]["seleccion"]
        d = distribucion(en_s["mes"][aj], C.NIVELES_EDAD, G.T.sin_solape(e[aj].tolist(), 60 * h)) | {"q": {}, "deprisa": {}, "calma": {}}
        for q in (20, *C.CUANTILES_EDAD):
            d["q"][str(q)] = []
            for g in range(len(C.GRUPOS_HORA)):
                casos = {w: {nom: (en_s[w][b], e[b]) for nom in FUERA for b in [k[w][nom] & (grupo == g)]} for w in en_s}
                va, fila = cuantil(d, C.NIVELES_EDAD, q, casos, z.fin)
                d["q"][str(q)].append(va)
                suyas[t, q, g] = {"que": f"{pregunta} {lado} {t}", "minutos": 60 * h, "horas": "{:02d}-{:02d}".format(*C.GRUPOS_HORA[g]), **fila}
                filas.append(suyas[t, q, g])
            asi = (en_s["mes"][se] >= C.valor(d, C.NIVELES_EDAD, q)).astype(float), ritmo["mes"][se]
            d["deprisa"][str(q)], d["calma"][str(q)] = deprisa(*asi), calma(*asi)
        sale[t] = d

    def malas() -> list[tuple[np.ndarray, np.ndarray]]:
        """Entre los casos que hoy llevan MEDIDO en su p95, juntando terciles; por σ y por tramo."""
        todas = []
        for w, v in en_s.items():
            corte = np.array([C.valor(sale[t], C.NIVELES_EDAD, 95) for t in C.TERCILES])[z.tercil[w][dia]]
            si = np.array([[c[0] == C.MEDIDO for c in sale[t]["q"]["95"]] for t in C.TERCILES])[z.tercil[w][dia], grupo]
            for nom in FUERA:
                b = np.isfinite(v) & (z.tercil[w][dia] >= 0) & si & (tr == nom)
                todas.append(ocho((v[b] >= corte[b]).astype(float), hora[b], ritmo[w][b]))
        return todas

    def quita(grupos: Sequence[int]) -> None:
        for t in C.TERCILES:
            for g in grupos:
                if sale[t]["q"]["95"][g][0] == C.MEDIDO:
                    sale[t]["q"]["95"][g][0] = suyas[t, 95, g]["motivo"] = "ocho"

    def revisa() -> None:
        quita(sorted({C.grupo_hora(int(j)) for por_hora, _ in malas() for j in np.flatnonzero(por_hora)}))
        if any(g[:2].any() for _, g in malas()):
            quita(range(len(C.GRUPOS_HORA)))
        if any(g[2:].any() for _, g in malas()):
            avisa[pregunta].add(h)
    revisa()
    # Una a una, después: quitada antes, su hora podía bajar de 8 y dejar con MEDIDO a otras que sin esto la perdían. Y se vuelve a mirar sin ella
    for (t, q, g), fila in suyas.items():
        if q == 95 and sale[t]["q"]["95"][g][0] == C.MEDIDO and se_pasa_sola(fila):
            sale[t]["q"]["95"][g][0] = fila["motivo"] = "ocho"
    revisa()
    return sale


def una_moneda(cinta: Mapping[str, np.ndarray], fijos: Sequence[float], filas: list[dict[str, Any]] | None = None,
               avisa: dict[str, set[int]] | None = None) -> dict[str, Any]:
    """Todo lo de una moneda. `fijos`: los pesos de har-1, los de la σ que se sirve: ponen los límites de los terciles y juzgan cada
    etiqueta por segunda vez. En `avisa`, los plazos a los que tiene que llegar el aviso de que hoy se mueve más de lo previsto."""
    filas, avisa = [] if filas is None else filas, avisos() if avisa is None else avisa
    z = Moneda(cinta, fijos)
    mov, cel, fuera = movimientos(z, filas, avisa)
    contra: dict[str, Any] = {p: {s: {t: {} for t in C.TERCILES} for s in C.LADOS} for p in C.PREGUNTAS}
    for p in C.PREGUNTAS:
        for s in C.LADOS:
            for h in C.EDADES_H:
                for t, d in en_contra(z, p, s, h, filas, avisa).items():
                    contra[p][s][t][str(h)] = d
    ultimo, suyas = len(z.var), z.sigma["har"]
    lim = limites(suyas, ultimo)
    if lim is None:
        raise SystemExit("no hay historia para los límites de los terciles")
    return {"terciles": {"limites": [float(f"{x:.6g}") for x in lim], "desde": G.texto((ultimo - TERCIL_DIAS) * DIA)[:10],
                         "hasta": G.texto((ultimo - 1) * DIA)[:10], "n": int(np.isfinite(suyas[ultimo - TERCIL_DIAS:ultimo]).sum())},
            "fuera": fuera, "movimientos": mov, "celdas": cel, "contra": contra}


def avisos() -> dict[str, set[int]]:
    """Los plazos en los que el aviso vale siempre; los demás, si la medida lo pide (PREREGISTRO.md, apéndice, 3)."""
    return {"movimientos": {m for m in C.MINUTOS if m <= 240}, **{p: set(C.EDADES_PERFIL) for p in C.PREGUNTAS}}


def pueden_fallar(filas: Sequence[Mapping[str, Any]]) -> tuple[int, int]:
    """(cuántas llevan MEDIDO, cuántas de ellas pueden tener un error verdadero de más de 5 puntos). El error de cada una, normal de
    media 0 y una desviación común, la que más verosímil hace lo visto en todas las de su clase, las que pasan y las que no."""
    con = [f for f in filas if f["sel_li"] is not None]
    d = np.array([f["sel_visto"] - f["sel_dicho"] for f in con])
    v = np.array([max((f["sel_ls"] - f["sel_li"]) / 2 / 1.96, 1e-6) for f in con]) ** 2
    t2 = max((k / 2000 for k in range(1, 401)), key=lambda t: float(-(np.log(t * t + v) + d * d / (t * t + v)).sum())) ** 2
    suma = 0.0
    for f, x, w in zip(con, d, v, strict=True):
        if not f["motivo"]:
            centro, s = x * t2 / (t2 + w), math.sqrt(t2 * w / (t2 + w))
            suma += 1 - (math.erf((ANCHO - centro) / s / math.sqrt(2)) + math.erf((ANCHO + centro) / s / math.sqrt(2))) / 2
    return sum(not f["motivo"] for f in filas), max(1, math.ceil(round(suma, 6)))


# -------------------------------------------------------------------------------------------------------- el fichero
CLASES = {"probabilidad": lambda f: f["que"] == "celda" and f["x"] is not None, "movimiento": lambda f: f["que"] == "movimiento",
          "contra": lambda f: f["que"] not in ("celda", "movimiento") and f["cuantil"] in C.CUANTILES_EDAD}  # el p20 no se sirve


def construye(cintas: Mapping[str, Mapping[str, np.ndarray]], fuente: Mapping[str, Any], filas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    activos, todas, avisa = {}, [] if filas is None else filas, avisos()
    for m, cinta in cintas.items():
        suyas: list[dict[str, Any]] = []
        activos[m] = una_moneda(cinta, V.coeficientes()["activos"][m]["w"], suyas, avisa)
        todas += [{"moneda": m, **f} for f in suyas]
    return {
        "version": C.VERSION, "sigma_version": V.VERSION,
        "metodo": "recorridos del ajuste divididos por la σ de cada día (HAR reajustado cada mes con días anteriores, regla de días cortos de "
                  "app/volatilidad.py) y, a menos de medio día, por la raíz del perfil horario de 90 días; etiquetas medidas en selección, con 20 "
                  "semillas y con la σ reajustada cada mes y la de har-1",
        "preregistro": "investigacion/2026-12-colas/PREREGISTRO.md",
        **fuente, "tramos": {k: list(v) for k, v in TRAMOS.items()},
        "x_pct": list(C.X_PCT), "grupos": list(C.GRUPOS), "motivos": sorted(C.MOTIVOS), "columnas": C.COLUMNAS,
        "cocientes": list(C.COCIENTES), "avisa": {k: sorted(v) for k, v in avisa.items()},
        "medidas": {k: list(pueden_fallar([f for f in todas if es(f)])) for k, es in CLASES.items()}, "activos": activos,
    }


def lee(cinta: Path, hasta: str, publicados: dict[str, int]) -> dict[str, dict[str, np.ndarray]]:
    fin = datetime.combine(date.fromisoformat(hasta) + timedelta(days=1), time(), UTC)
    if not (Path(cinta) / G.PUBLICADAS).exists():
        raise SystemExit(f"{cinta} no trae {G.PUBLICADAS}: los minutos sin dato se quedarían sin su precio")
    return {m: G.lee_cinta(cinta, m, fin, publicados) for m in ACTIVOS}


def escribe(doc: Mapping[str, Any]) -> bytes:
    """Siempre el mismo texto para los mismos datos: una línea por distribución."""
    def j(x: Any) -> str:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    def nivel(x: Mapping[str, Any], hondo: int) -> str:
        return ",\n".join(f"{j(k)}:{j(v)}" if hondo == 1 else f"{j(k)}:{{{nivel(v, hondo - 1)}}}" for k, v in x.items())
    cabeza = j({k: v for k, v in doc.items() if k != "activos"})[:-1]
    trozos = []
    for m, a in doc["activos"].items():
        mov = ",\n".join(f"{j(k)}:{j(v)}" for k, v in a["movimientos"].items())
        cel = ",\n".join(f"{j(k)}:{j(v)}" for k, v in a["celdas"].items())
        con = nivel(a["contra"], 4)
        trozos.append(f'{j(m)}:{{"terciles":{j(a["terciles"])},\n"fuera":{j(a["fuera"])},\n"movimientos":{{\n{mov}}},\n"celdas":{{\n{cel}}},\n"contra":{{\n{con}}}}}')
    return (cabeza + ',\n"activos":{\n' + ",\n".join(trozos) + "}}\n").encode()


def congela(cinta: Path = CINTA, hasta: str = HASTA, filas: list[dict[str, Any]] | None = None) -> bytes:
    lista, publicados = G.ficheros(cinta), {}
    huella = hashlib.sha256(lista.encode()).hexdigest()
    de_har = json.loads(CINTA_DE_HAR.read_text(encoding="utf-8"))["cinta"]["ficheros"]["sha256"]
    if huella != de_har:
        raise SystemExit(f"la cinta de {cinta} es {huella[:12]} y {V.VERSION} se ajustó con {de_har[:12]}: no se congela nada")
    doc = construye(lee(cinta, hasta, publicados), {
        "programa": {"ruta": "scripts/colas_congela.py", "sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        "fuente": "cinta pública v2 reparada, velas de 1 min del perpetuo de Binance; el minuto sin dato, con la vela publicada",
        "cinta": {"ficheros": {"n": lista.count("\n"), "sha256": huella}, "hasta": hasta, "minutos_de_la_vela_publicada": publicados}}, filas)
    if G.ficheros(cinta) != lista:
        raise SystemExit("la cinta ha cambiado mientras se leía: no se congela nada")
    return escribe(doc)


def tsv(filas: Sequence[Mapping[str, Any]], ruta: Path) -> None:
    def t(x: Any) -> str:
        return "" if x is None else f"{x:.4g}" if isinstance(x, float) else str(x)
    claves = list(filas[0])
    ruta.write_text("".join("\t".join(x) + "\n" for x in [claves, *([t(f[k]) for k in claves] for f in filas)]), encoding="utf-8")


def escribe_tablas(filas: Sequence[dict[str, Any]], carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    cel = [f for f in filas if f["que"] == "celda"]
    for f in cel:  # el error que esa celda detectaría 8 de cada 10 veces: (1,96 + 0,84) errores típicos
        f["detecta"] = None if f["sel_li"] is None else (f["sel_ls"] - f["sel_li"]) / 2 * 2.8 / 1.96
        f["grupo"], f["x"] = f"{C.GRUPOS[f['grupo']]}-{C.GRUPOS[f['grupo'] + 1]}", "todos" if f["x"] is None else f"{C.X_PCT[f['x']]:g}"
        f["etiqueta"] = C.SIN_CALIBRAR if f["motivo"] else C.MEDIDO
    tsv(cel, carpeta / "CELDAS.tsv")
    tsv([f for f in filas if f["que"] != "celda"], carpeta / "CUANTILES.tsv")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comprueba", action="store_true")
    p.add_argument("--cinta", type=Path, default=CINTA)
    p.add_argument("--hasta", default=HASTA, help="último día UTC que entra; con otro que el de siempre solo se imprime la huella")
    p.add_argument("--tablas", type=Path)
    a = p.parse_args()
    filas: list[dict[str, Any]] = []
    nuevo = congela(a.cinta, a.hasta, filas)
    sha = hashlib.sha256(nuevo).hexdigest()
    if a.tablas:
        escribe_tablas(filas, a.tablas)
    if a.hasta != HASTA:
        print(f"hasta {a.hasta}: {sha}, {len(nuevo)} bytes; no se escribe")
        return 0
    if a.comprueba:
        igual = SALIDA.exists() and SALIDA.read_bytes() == nuevo
        print("igual byte a byte" if igual else "DISTINTO", sha)
        return 0 if igual else 1
    if SALIDA.exists() and SALIDA.read_bytes() != nuevo:
        print(f"{SALIDA} ya existe y es otro: otra tabla es un fichero nuevo con su versión", file=sys.stderr)
        return 1
    SALIDA.write_bytes(nuevo)
    print(SALIDA, sha, len(nuevo), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

