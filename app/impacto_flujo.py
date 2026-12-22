"""T33 · Cuanto se mueve el precio por cada millon de flujo neto: la lambda de Kyle, con futuros y spot por separado.

Es una REGLA DE LIQUIDEZ, no una senal: dice cuanto movimiento acompano al flujo, no hacia donde ira el precio (medido
antes: no lo predice). La cifra de /api/market-impact es un cociente de dos valores absolutos: estalla con poco flujo,
pierde el signo, mira un solo venue y no dice cuanto del movimiento explica el flujo. Aqui es la pendiente de una regresion.

Un bloque de 5 min vale si su hora tiene la marca de N1 (orderflow_minuto_hecha), los nueve venues tienen sus cinco
minutos oidos enteros y estan las cinco velas, ninguna en un hueco declarado. Lo que falta deja el bloque fuera: nunca es 0.
Un minuto oido entero (60 s) y sin operaciones si es flujo 0: eso esta medido."""

from __future__ import annotations

import math
import time
from datetime import datetime, timedelta
from typing import Any

import asyncpg

from app.config import get_settings
from app.data_gaps import declared_gap_windows
from app.orderflow import VENUES_CELDA, VENUES_SPOT
from app.orderflow_lectura import COINALYZE, iso

BLOQUE = timedelta(minutes=5)
MINUTOS = 5
DIA = timedelta(days=1)
HORA = timedelta(hours=1)
BLOQUES_DIA = 288
BLOQUES_HORA = 12
MIN_PCT = 70  # de los bloques de 24 h; con menos no hay lambda, ni hoy ni en un dia de la comparacion
DIAS_COMPARA = 30
MIN_DIAS = 20
COMPARA_TTL_S = 3600
Z95 = 1.959964
SIN_CALIBRAR = "SIN CALIBRAR"
NOMBRES = ("futuros", "spot")


# Una fila por bloque de 5 min. `sanos`: los venues con sus cinco minutos oidos enteros. La poda borra de orderflow_cobertura
# solo los minutos de 60 s pasados ORDERFLOW_CELL_RETENTION_DAYS ($6): desde ahi, un minuto con flujo y sin fila de cobertura
# era de 60 s; uno sin ninguna de las dos no se sabe y no cuenta. El 0 de un minuto entero sin operaciones esta medido.
BLOQUES_SQL = """
WITH horas AS (
    SELECT ts FROM orderflow_minuto_hecha WHERE symbol = $1 AND ts >= $2 AND ts < $3 AND hecha <= $4
), flujo AS (
    SELECT ts, venue, compra_usd - venta_usd AS neto FROM orderflow_minuto WHERE symbol = $1 AND ts >= $2 AND ts < $3
), oido AS (
    SELECT ts, venue, segundos = 60 AND definitivo AS entero FROM orderflow_cobertura
     WHERE symbol = $1 AND ts >= $2 AND ts < $3
), por_venue AS (
    SELECT date_bin('5 minutes', ts, timestamptz '2000-01-01 00:00:00+00') AS bloque, venue,
           sum(CASE WHEN o.entero AND f.neto IS NULL THEN 0 ELSE f.neto END) AS neto,
           count(*) FILTER (WHERE coalesce(o.entero, ts < $6::timestamptz)) AS enteros
      FROM flujo f FULL JOIN oido o USING (ts, venue)
     GROUP BY 1, 2
), por_bloque AS (
    SELECT bloque, array_agg(venue) FILTER (WHERE enteros = 5) AS sanos,
           (sum(neto) FILTER (WHERE venue <> ALL ($7::text[])))::float8 AS futuros,
           (sum(neto) FILTER (WHERE venue = ANY ($7::text[])))::float8 AS spot
      FROM por_venue GROUP BY 1
), velas AS (
    SELECT date_bin('5 minutes', ts, timestamptz '2000-01-01 00:00:00+00') AS bloque, count(*) AS velas,
           (array_agg(open ORDER BY ts))[1] AS abre, (array_agg(close ORDER BY ts DESC))[1] AS cierra
      FROM ohlcv
     WHERE symbol = $5 AND interval = '1min' AND ts >= $2 AND ts < $3 AND ts = date_trunc('minute', ts)
     GROUP BY 1
)
SELECT g.ts, h.ts IS NOT NULL AS marcada, b.sanos, b.futuros, b.spot, v.velas, v.abre, v.cierra
  FROM generate_series($2::timestamptz, $3::timestamptz - interval '5 minutes', interval '5 minutes') AS g(ts)
  LEFT JOIN horas h ON h.ts = date_bin('1 hour', g.ts, timestamptz '2000-01-01 00:00:00+00')
  LEFT JOIN por_bloque b ON b.bloque = g.ts
  LEFT JOIN velas v ON v.bloque = g.ts
 ORDER BY g.ts"""


# ------------------------------------------------------------------------------------------------- cuentas (puras)
def bloques_validos(filas: list[Any], huecos: list[tuple[datetime, datetime]], inicio: datetime
                    ) -> tuple[dict[int, dict[str, Any]], dict[str, Any]]:
    """Los bloques que entran, por su numero desde `inicio`, y la cuenta de los que no y por que. Un bloque puede faltar por
    varios motivos y venues a la vez: los motivos no suman el total."""
    validos: dict[int, dict[str, Any]] = {}
    motivos = {"hora_sin_marca": 0, "sin_vela": 0, "vela_en_hueco_declarado": 0}
    por_venue = dict.fromkeys(VENUES_CELDA, 0)
    for f in filas:
        ts = f["ts"]
        fallos = 0
        if not f["marcada"]:  # sus minutos pueden estar a medio rehacer: no se miran
            motivos["hora_sin_marca"] += 1
            fallos += 1
        else:
            for venue in set(VENUES_CELDA) - set(f["sanos"] or ()):
                por_venue[venue] += 1
                fallos += 1
        if f["velas"] != MINUTOS:
            motivos["sin_vela"] += 1
            fallos += 1
        if any(a < ts + BLOQUE and b > ts for a, b in huecos):
            motivos["vela_en_hueco_declarado"] += 1
            fallos += 1
        if not fallos:
            validos[(ts - inicio) // BLOQUE] = {
                "ts": ts, "abre": f["abre"], "cierra": f["cierra"], "bp": (f["cierra"] / f["abre"] - 1) * 1e4,
                "futuros": f["futuros"] / 1e6, "spot": f["spot"] / 1e6}
    n = len(filas)
    return validos, {"bloques_esperados": n, "bloques_validos": len(validos),
                     "pct": round(100 * len(validos) / n, 1) if n else None, "minimo_pct": MIN_PCT,
                     "fuera": {"total": n - len(validos), **motivos, "por_venue": por_venue}}


def basta(validos: int, esperados: int) -> bool:
    return esperados > 0 and validos * 100 >= esperados * MIN_PCT


def _centra(x: list[float]) -> tuple[list[float], float, float]:
    media = math.fsum(x) / len(x)
    c = [v - media for v in x]
    return c, math.fsum(v * v for v in c), media


def ajusta(y: list[float], xs: dict[str, list[float]]) -> dict[str, Any] | str:
    """Minimos cuadrados con ordenada en el origen y una o dos variables, o el motivo por el que no hay pendiente.

    Cada pendiente sale de su variable con lo comun a la otra ya quitado (Frisch-Waugh): `limpia` es esa parte propia, y con
    ella salen tambien el error robusto y lo que mueve cada bloque, sin invertir matrices."""
    if len(y) < len(xs) + 2:
        return "muy pocos bloques para una pendiente"
    yc, syy, ymedia = _centra(y)
    cent, medias = {}, {}
    for nombre, x in xs.items():
        cent[nombre], sxx, medias[nombre] = _centra(x)
        # por debajo de 1e-20 de su tamano, la variacion es redondeo
        if sxx <= 1e-20 * math.fsum(v * v for v in x):
            return f"el flujo neto de {nombre} no vario en la ventana: no hay pendiente que medir"
    limpia = dict(cent)
    if len(cent) == 2:
        (a, xa), (b, xb) = cent.items()
        saa, sbb = math.fsum(v * v for v in xa), math.fsum(v * v for v in xb)
        sab = math.fsum(u * v for u, v in zip(xa, xb, strict=True))
        if saa * sbb - sab * sab <= 1e-10 * saa * sbb:
            return "los dos flujos se movieron a la par: no se puede repartir el movimiento entre ellos"
        limpia = {a: [u - sab / sbb * v for u, v in zip(xa, xb, strict=True)],
                  b: [v - sab / saa * u for u, v in zip(xa, xb, strict=True)]}
    propia = {k: math.fsum(v * v for v in x) for k, x in limpia.items()}
    pend = {k: math.fsum(u * v for u, v in zip(limpia[k], yc, strict=True)) / propia[k] for k in xs}
    resid = [v - math.fsum(pend[k] * cent[k][i] for k in xs) for i, v in enumerate(yc)]
    ssr = math.fsum(e * e for e in resid)
    if ssr <= 1e-20 * syy:
        ssr = 0.0
    # peso de cada bloque en su propio ajuste (diagonal de la matriz sombrero)
    primero, *otro = xs
    peso = [1 / len(y) + u * u / propia[primero] for u in limpia[primero]]
    if otro:
        s = math.fsum(v * v for v in cent[otro[0]])
        peso = [p + v * v / s for p, v in zip(peso, cent[otro[0]], strict=True)]
    return {"pendientes": pend, "ordenada": ymedia - math.fsum(pend[k] * medias[k] for k in xs), "residuos": resid,
            "limpia": limpia, "propia": propia, "peso": peso, "ssr": ssr,
            "r2": 1 - ssr / syy if syy > 0 else None, "sigma": math.sqrt(ssr / (len(y) - len(xs) - 1))}


def retardos(n: int) -> int:
    """El ancho de Newey-West de siempre, 4·(n/100)^(2/9): 5 bloques (25 min) con 24 h enteras."""
    return int(4 * (n / 100) ** (2 / 9))


def error_robusto(indices: list[int], ajuste: dict[str, Any], nombre: str) -> float:
    """Error de la pendiente de Newey-West (nucleo de Bartlett): aguanta residuos con autocorrelacion y con varianza que
    cambia, que son los de bloques seguidos. La distancia entre bloques es la del RELOJ: tras un bloque que falta, los dos
    de sus lados no pasan por seguidos (el que falta aporta 0 a la suma, y la varianza no puede salir negativa)."""
    n, k = len(indices), len(ajuste["pendientes"]) + 1
    u = {i: x * e for i, x, e in zip(indices, ajuste["limpia"][nombre], ajuste["residuos"], strict=True)}
    ancho = retardos(n)
    s = math.fsum(v * v for v in u.values())
    for lag in range(1, ancho + 1):
        s += 2 * (1 - lag / (ancho + 1)) * math.fsum(v * u[i - lag] for i, v in u.items() if i - lag in u)
    return math.sqrt(max(s, 0.0) * n / (n - k)) / ajuste["propia"][nombre]


def _r(x: float | None, cifras: int = 4) -> float | None:
    return None if x is None else round(x, cifras) + 0.0  # + 0.0: sin «-0.0»


def _coma(x: float, cifras: int = 2, signo: bool = False) -> str:
    t = f"{x + 0.0:{'+' if signo else ''}.{cifras}f}"
    return ("0" + t[2:] if signo and not float(t) else t).replace(".", ",")


def _coeficiente(validos: dict[int, dict[str, Any]], ajuste: dict[str, Any], nombre: str) -> dict[str, Any]:
    pend, error = ajuste["pendientes"][nombre], error_robusto(list(validos), ajuste, nombre)
    bajo, alto = pend - Z95 * error, pend + Z95 * error
    # Lo que seria la pendiente sin cada bloque, exacto y sin repetir el ajuste. Con peso 1 el bloque es toda la variacion.
    cambios = [(x * e / ajuste["propia"][nombre] / (1 - h) if 1 - h > 1e-9 else math.inf, ts)
               for x, e, h, ts in zip(ajuste["limpia"][nombre], ajuste["residuos"], ajuste["peso"],
                                      (b["ts"] for b in validos.values()), strict=True)]
    cambio, ts = max(cambios, key=lambda c: abs(c[0]))
    mayor = next(b for b in validos.values() if b["ts"] == ts)
    return {"bp_por_musd": _r(pend), "ic95": [_r(bajo), _r(alto)], "error_robusto": _r(error),
            "contiene_cero": bajo <= 0 <= alto,
            "bloque_que_mas_pesa": {"desde": iso(ts), "neto_musd": _r(mayor[nombre], 3), "movimiento_bp": _r(mayor["bp"], 2),
                                    "bp_por_musd_sin_el": None if math.isinf(cambio) else _r(pend - cambio)}}


NO_EXPLICA = "el flujo no explica el movimiento: el intervalo del 95 % contiene el 0"


def _lectura(nombre: str, c: dict[str, Any]) -> str:
    if c["contiene_cero"]:
        return f"{nombre}: {NO_EXPLICA}"
    return (f"{nombre}: por cada millon neto de compra el precio se movio {_coma(c['bp_por_musd'], 3, True)} pb en el mismo "
            f"bloque (intervalo del 95 %: {_coma(c['ic95'][0], 3, True)} a {_coma(c['ic95'][1], 3, True)})")


def lambdas(validos: dict[int, dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Las tres regresiones servidas y los ajustes de las dos sueltas (los usa la absorcion)."""
    y = [b["bp"] for b in validos.values()]
    flujos = {k: [b[k] for b in validos.values()] for k in NOMBRES}
    fuera: dict[str, Any] = {}
    ajustes: dict[str, Any] = {}
    for nombre in NOMBRES:
        ajuste = ajustes[nombre] = ajusta(y, {nombre: flujos[nombre]})
        if isinstance(ajuste, str):
            fuera[nombre] = {"bp_por_musd": None, "n_bloques": len(y), "motivo": ajuste}
            continue
        c = _coeficiente(validos, ajuste, nombre)
        fuera[nombre] = {**c, "ordenada_bp": _r(ajuste["ordenada"]), "r2": _r(ajuste["r2"]), "n_bloques": len(y),
                         "motivo": None, "lectura": _lectura(nombre, c)}
    ajuste = ajusta(y, flujos)
    if isinstance(ajuste, str):
        fuera["conjunta"] = {"futuros": None, "spot": None, "n_bloques": len(y), "motivo": ajuste}
    else:
        cs = {k: _coeficiente(validos, ajuste, k) for k in NOMBRES}
        fuera["conjunta"] = {**cs, "ordenada_bp": _r(ajuste["ordenada"]), "r2": _r(ajuste["r2"]), "n_bloques": len(y),
                             "motivo": None, "lectura": "; ".join(_lectura(k, c) for k, c in cs.items())
                             + ". Cada una, con el flujo del otro mercado ya descontado"}
    return fuera, ajustes


def _frase(nombre: str, neto: float, movido: float, esperado: float, no_explica: bool) -> str:
    entro = (f"entraron {_coma(abs(neto))} M USD netos de {'compra' if neto > 0 else 'venta'}" if round(neto, 2)
             else "el flujo neto fue de 0,00 M USD")
    precio = f"{'subio' if movido > 0 else 'bajo'} {_coma(abs(movido), 1)} pb" if round(movido, 1) else "no se movio"
    return (f"En {nombre} {entro} y el precio {precio}; lo habitual eran {_coma(esperado, 1, True)} pb"
            + (f" ({NO_EXPLICA})" if no_explica else ""))


def absorcion(validos: dict[int, dict[str, Any]], ajustes: dict[str, Any], servidas: dict[str, Any], fin: datetime,
              bloques: int = BLOQUES_DIA) -> dict[str, Any]:
    """Lo que se aparto la ultima hora cerrada de lambda x flujo neto, en sigmas de los residuos de las 24 h. Los residuos son
    de 5 min y el de la hora suma doce: su sigma es la de un bloque por raiz de 12."""
    base = {"desde": iso(fin - HORA), "hasta": iso(fin), "movimiento_bp": None}
    hora = [validos[i] for i in range(bloques - BLOQUES_HORA, bloques) if i in validos]
    if len(hora) < BLOQUES_HORA:
        motivo = f"sin dato: la ultima hora tiene {len(hora)} de sus {BLOQUES_HORA} bloques"
        return {**base, **{k: {"residuo_sigmas": None, "motivo": motivo} for k in NOMBRES}}
    movido = (hora[-1]["cierra"] / hora[0]["abre"] - 1) * 1e4
    base["movimiento_bp"] = _r(movido, 2)
    for nombre in NOMBRES:
        neto, ajuste = math.fsum(b[nombre] for b in hora), ajustes[nombre]
        if isinstance(ajuste, str):
            base[nombre] = {"neto_musd": _r(neto, 3), "residuo_sigmas": None, "motivo": ajuste}
            continue
        esperado, sigma = ajuste["pendientes"][nombre] * neto, ajuste["sigma"] * math.sqrt(BLOQUES_HORA)
        base[nombre] = {
            "neto_musd": _r(neto, 3), "habitual_bp": _r(esperado, 2), "residuo_bp": _r(movido - esperado, 2),
            "sigma_hora_bp": _r(sigma, 3), "residuo_sigmas": _r((movido - esperado) / sigma, 2) if sigma else None,
            "n_bloques": len(validos), "calibracion": SIN_CALIBRAR,
            "motivo": None if sigma else "los residuos de las 24 h son 0: no hay sigma",
            "frase": _frase(nombre, neto, movido, esperado, servidas[nombre]["contiene_cero"])}
    return base


def pendientes_por_dia(validos: dict[int, dict[str, Any]], dias: int = DIAS_COMPARA) -> dict[str, list[float]]:
    """La lambda de cada tramo de 24 h anterior, todos acabados a la misma hora UTC que el de hoy: con las reglas de hoy."""
    fuera: dict[str, list[float]] = {"futuros": [], "spot": [], "conjunta.futuros": [], "conjunta.spot": []}
    for d in range(dias):
        dia = [validos[i] for i in range(d * BLOQUES_DIA, (d + 1) * BLOQUES_DIA) if i in validos]
        if not basta(len(dia), BLOQUES_DIA):
            continue
        y, xs = [b["bp"] for b in dia], {k: [b[k] for b in dia] for k in NOMBRES}
        for prefijo, pedidas in (("", ("futuros",)), ("", ("spot",)), ("conjunta.", NOMBRES)):
            ajuste = ajusta(y, {k: xs[k] for k in pedidas})
            if not isinstance(ajuste, str):
                for k in pedidas:
                    fuera[prefijo + k].append(ajuste["pendientes"][k])
    return fuera


def comparacion(hoy: float | None, previas: list[float]) -> dict[str, Any]:
    n = len(previas)
    if hoy is None or n < MIN_DIAS:
        return {"percentil": None, "n_dias": n, "estado": SIN_CALIBRAR,
                "motivo": "sin lambda de hoy" if hoy is None else f"{n} dias validos de los {MIN_DIAS} que hacen falta",
                "mediana": None, "minimo": None, "maximo": None}
    orden = sorted(previas)
    mediana = (orden[(n - 1) // 2] + orden[n // 2]) / 2
    return {"percentil": round(100 * sum(x <= hoy for x in previas) / n, 1), "n_dias": n, "estado": "calibrado",
            "motivo": None, "mediana": _r(mediana), "minimo": _r(orden[0]), "maximo": _r(orden[-1])}


# ------------------------------------------------------------------------------------------------------- lectura
async def _lee(conn: asyncpg.Connection, activo: str, inicio: datetime, fin: datetime, ahora: datetime
               ) -> tuple[dict[int, dict[str, Any]], dict[str, Any]]:
    """Los bloques de [inicio, fin) con lo que se sabia en `ahora`. El precio se calla con la regla de los huecos de las filas
    diarias (ohlcv_1min de binance, perpetual); el flujo, con su marca por hora y su cobertura por minuto."""
    simbolo = COINALYZE[activo]
    podado = ahora - timedelta(days=get_settings().ORDERFLOW_CELL_RETENTION_DAYS)
    filas = await conn.fetch(BLOQUES_SQL, activo, inicio, fin, ahora, simbolo, podado, sorted(VENUES_SPOT))
    huecos = await declared_gap_windows(conn, feed="ohlcv_1min", exchanges=("binance",), market="perpetual", symbol=simbolo,
                                        start=inicio, end=fin)
    return bloques_validos(filas, [(datetime.fromisoformat(h["start"]), datetime.fromisoformat(h["end"])) for h in huecos],
                           inicio)


# (activo, fin de la ventana) -> (reloj monotono, pendientes, cuando se calculo). Como scalp_persistence (app/rutas/comun.py):
# en memoria del proceso y con plazo. La clave lleva la hora de cierre, que es la hora con la que se compara.
_COMPARA_CACHE: dict[tuple[str, datetime], tuple[float, dict[str, list[float]], str]] = {}


async def _previas(conn: asyncpg.Connection, activo: str, fin: datetime, ahora: datetime) -> tuple[dict[str, list[float]], str]:
    reloj = time.monotonic()
    hit = _COMPARA_CACHE.get((activo, fin))
    if hit and reloj - hit[0] < COMPARA_TTL_S:
        return hit[1], hit[2]
    validos, _ = await _lee(conn, activo, fin - (DIAS_COMPARA + 1) * DIA, fin - DIA, ahora)
    previas, cuando = pendientes_por_dia(validos), iso(ahora)
    for clave in [k for k, v in _COMPARA_CACHE.items() if reloj - v[0] >= COMPARA_TTL_S]:
        del _COMPARA_CACHE[clave]
    _COMPARA_CACHE[(activo, fin)] = (reloj, previas, cuando)
    return previas, cuando




