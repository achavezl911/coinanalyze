"""T33 · Cuanto se mueve el precio por cada millon de flujo neto: la lambda de Kyle, con futuros y spot por separado.

Es una REGLA DE LIQUIDEZ, no una senal: dice cuanto movimiento acompano al flujo, no hacia donde ira el precio (medido
antes: no lo predice). La cifra de /api/market-impact es un cociente de dos valores absolutos: estalla con poco flujo,
pierde el signo, mira un solo venue y no dice cuanto del movimiento explica el flujo. Aqui es la pendiente de una regresion.

Un bloque de 5 min vale si su hora tiene la marca de N1 (orderflow_minuto_hecha), los nueve venues tienen sus cinco
minutos oidos enteros y estan las cinco velas, ninguna en un hueco declarado. Lo que falta deja el bloque fuera: nunca es 0.
Un minuto oido entero (60 s) y sin operaciones si es flujo 0: eso esta medido."""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import asyncpg

from app.config import get_settings
from app.data_gaps import declared_gap_windows
from app.orderflow import VENUES_CELDA, VENUES_SPOT
from app.orderflow_lectura import COINALYZE, _instantanea, activo_de, iso

BLOQUE = timedelta(minutes=5)
MINUTOS = 5
DIA = timedelta(days=1)
HORA = timedelta(hours=1)
BLOQUES_DIA = 288
BLOQUES_HORA = 12
MIN_PCT = 70  # de los bloques de 24 h; con menos no hay lambda, ni hoy ni en un dia de la comparacion
DIAS_COMPARA = 30
MIN_DIAS = 20
# N1 marca una hora entre 11 y 71 min despues de cerrarse (ORDERFLOW_VUELTA_MARGEN_S y la vuelta horaria). Con dos vueltas
# perdidas la ventana ya no es «hoy».
EDAD_MAX = timedelta(hours=3)
COMPARA_TTL_S = 3600
# Lo mas que dura una cuenta. Por encima de lo peor visto en produccion: 3,2 s la lectura de 30 dias, 9,6 s si la piden las tres
# monedas a la vez, que la hacen por turno. Por debajo de lo que espera el cliente, 30 s (proxy_read_timeout de nginx), tambien
# para quien esperaba la cuenta de otro y la repite una vez: 2 x 14 = 28 s.
LIMITE_S = 14
Z95 = 1.959964
GRANDE_PCT = 25  # un bloque que cambia la pendiente mas que esto se avisa en la lectura
SIN_CALIBRAR = "SIN CALIBRAR"
NOMBRES = ("futuros", "spot")

FIN_SQL = """
SELECT max(ts) + interval '1 hour' FROM orderflow_minuto_hecha
 WHERE symbol = $1 AND ts <= $2::timestamptz - interval '1 hour' AND hecha <= $2"""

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


def pesa_mucho(cambio: float, pend: float, error: float, por_errores: bool) -> bool:
    """Si quitar un bloque cambia la pendiente mas de GRANDE_PCT. Cerca de 0 un tanto por ciento no dice nada: ahi
    (`por_errores`) lo que cuenta es que la cambie mas que lo que ya admite su intervalo."""
    return abs(cambio) > (Z95 * error if por_errores else GRANDE_PCT / 100 * abs(pend))


def _coeficiente(validos: dict[int, dict[str, Any]], ajuste: dict[str, Any], nombre: str) -> dict[str, Any]:
    pend, error = ajuste["pendientes"][nombre], error_robusto(list(validos), ajuste, nombre)
    bajo, alto = pend - Z95 * error, pend + Z95 * error
    # Lo que seria la pendiente sin cada bloque, exacto y sin repetir el ajuste. Con peso 1 el bloque es toda la variacion.
    cambios = [(x * e / ajuste["propia"][nombre] / (1 - h) if 1 - h > 1e-9 else math.inf, ts)
               for x, e, h, ts in zip(ajuste["limpia"][nombre], ajuste["residuos"], ajuste["peso"],
                                      (b["ts"] for b in validos.values()), strict=True)]
    cambio, ts = max(cambios, key=lambda c: abs(c[0]))
    mayor = next(b for b in validos.values() if b["ts"] == ts)
    contiene = bajo <= 0 <= alto
    return {"bp_por_musd": _r(pend), "ic95": [_r(bajo), _r(alto)], "error_robusto": _r(error),
            "contiene_cero": contiene,
            "bloque_que_mas_pesa": {"desde": iso(ts), "neto_musd": _r(mayor[nombre], 3), "movimiento_bp": _r(mayor["bp"], 2),
                                    "bp_por_musd_sin_el": None if math.isinf(cambio) else _r(pend - cambio),
                                    "cambio_pct": _r(100 * abs(cambio / pend), 1) if pend and not math.isinf(cambio) else None,
                                    "aviso": pesa_mucho(cambio, pend, error, contiene or len(ajuste["pendientes"]) > 1)}}


NO_EXPLICA = "el flujo no explica el movimiento: el intervalo del 95 % contiene el 0"


def _intervalo(c: dict[str, Any]) -> str:
    return f"intervalo del 95 %: {_coma(c['ic95'][0], 3, True)} a {_coma(c['ic95'][1], 3, True)}"


def _lectura(nombre: str, c: dict[str, Any]) -> str:
    if c["contiene_cero"]:
        return f"{nombre}: {NO_EXPLICA}"
    return (f"{nombre}: por cada millon neto de compra el precio se movio {_coma(c['bp_por_musd'], 3, True)} pb en el mismo "
            f"bloque ({_intervalo(c)})")


def _aviso(cifra: str, c: dict[str, Any]) -> str:
    """`cifra`: el nombre de la pendiente de la que habla. El mismo bloque puede pesar en la suelta y en la conjunta, y sin el
    cada una se mueve a su manera: cada aviso dice cual es la suya y la escribe con el bloque y sin el."""
    b = c["bloque_que_mas_pesa"]
    if not b["aviso"]:
        return ""
    sin, neto = b["bp_por_musd_sin_el"], b["neto_musd"]
    lado = (" de compra" if neto > 0 else " de venta") if round(neto, 2) else ""
    return (f". Aviso: un solo bloque pesa mucho, el de los 5 min desde las {b['desde'][11:16]} UTC del {b['desde'][:10]} "
            f"({_coma(abs(neto))} M USD netos{lado} y el precio {_coma(b['movimiento_bp'], 1, True)} pb): "
            f"{cifra} es {_coma(c['bp_por_musd'], 3, True)} pb por millon; sin ese bloque "
            + ("no habria pendiente que medir" if sin is None else f"seria {_coma(sin, 3, True)}"))


def _del_reves(c: dict[str, Any], solo: dict[str, Any]) -> bool:
    """Suelta y conjunta con signos contrarios, y ninguno de los dos intervalos con el 0 dentro."""
    return not c["contiene_cero"] and not solo["contiene_cero"] and c["bp_por_musd"] * solo["bp_por_musd"] < 0


def _giro(cs: dict[str, Any], sueltas: dict[str, Any], corr: dict[str, Any]) -> str:
    """El porque del signo contrario, antes de las cifras. Solo le puede pasar a uno de los dos flujos: para que les pasara a
    los dos haria falta una correlacion mayor que 1."""
    for nombre in (k for k in NOMBRES if _del_reves(cs[k], sueltas[k])):
        otro = next(k for k in NOMBRES if k != nombre)
        return (f"El flujo de {nombre} sale con un signo por si solo y con el contrario en la cuenta conjunta porque los dos flujos se "
                f"mueven {'juntos' if corr['r'] >= 0 else 'en sentidos contrarios'} (correlacion {_coma(corr['r'], 2, True)} en "
                f"{corr['n_bloques']} bloques): por si solo carga tambien con lo que acompana al de {otro}. ")
    return ""


def _lectura_conjunta(nombre: str, c: dict[str, Any], solo: dict[str, Any]) -> str:
    """Lo que anade un flujo cuando ya se cuenta el otro, y lo que explica el solo. Son dos preguntas: con los dos flujos
    moviendose juntos, no anadir nada medible no es no explicar nada."""
    if not c["contiene_cero"]:
        return _lectura(f"{nombre}, en la cuenta conjunta", c) + (
            "; por si solo no explica el movimiento" if solo["contiene_cero"]
            else f"; por si solo, {_coma(solo['bp_por_musd'], 3, True)} pb" if _del_reves(c, solo) else "")
    otro = next(k for k in NOMBRES if k != nombre)
    texto = f"{nombre}: no anade nada medible a lo que ya cuenta el flujo de {otro} ({_intervalo(c)}, contiene el 0)"
    if solo["contiene_cero"]:
        return texto + ", y por si solo tampoco explica el movimiento"
    return (texto + f"; por si solo si lo explica: {_coma(solo['bp_por_musd'], 3, True)} pb por cada millon neto de compra, "
            f"R2 {_coma(solo['r2'])}")


def correlacion(validos: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """De Pearson, entre el flujo neto de futuros y el de spot de los mismos bloques."""
    (a, saa, _), (b, sbb, _) = (_centra([v[k] for v in validos.values()]) for k in NOMBRES)
    quietos = [k for k, s in zip(NOMBRES, (saa, sbb), strict=True)
               if s <= 1e-20 * math.fsum(v[k] * v[k] for v in validos.values())]  # como en ajusta
    if quietos:
        return {"r": None, "n_bloques": len(a), "motivo": f"el flujo neto de {' y el de '.join(quietos)} no vario en la ventana"}
    r = math.fsum(u * v for u, v in zip(a, b, strict=True)) / math.sqrt(saa * sbb)
    return {"r": _r(max(-1.0, min(1.0, r))), "n_bloques": len(a), "motivo": None}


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
                         "motivo": None, "lectura": _lectura(nombre, c) + _aviso(f"con el flujo de {nombre} solo, la pendiente", c)}
    ajuste, corr = ajusta(y, flujos), correlacion(validos)
    if isinstance(ajuste, str):
        fuera["conjunta"] = {"futuros": None, "spot": None, "n_bloques": len(y), "motivo": ajuste, "correlacion_flujos": corr}
    else:
        cs = {k: _coeficiente(validos, ajuste, k) for k in NOMBRES}
        fuera["conjunta"] = {**cs, "ordenada_bp": _r(ajuste["ordenada"]), "r2": _r(ajuste["r2"]), "n_bloques": len(y),
                             "motivo": None, "correlacion_flujos": corr,
                             "lectura": _giro(cs, fuera, corr)
                             + ". ".join(_lectura_conjunta(k, c, fuera[k])
                                         + _aviso(f"en la cuenta conjunta la pendiente de {k}", c) for k, c in cs.items())
                             + ". Cada una, con el flujo del otro mercado ya descontado; la correlacion entre los dos flujos es "
                             f"{_coma(corr['r'], 2, True)} en {len(y)} bloques"}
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
# Las cuentas en marcha. La API es un solo proceso (--workers 1): con la memoria del proceso basta.
_EN_CURSO: dict[tuple[str, datetime | None], asyncio.Task[Any]] = {}
# Las lecturas de 30 dias, de una en una entre todas las monedas: nunca ocupan mas de una conexion de las PG_POOL_MAX.
_TURNO_PESADO = asyncio.Lock()


def _acabada(clave: tuple[str, datetime | None], tarea: asyncio.Task[Any]) -> None:
    if _EN_CURSO.get(clave) is tarea:
        del _EN_CURSO[clave]
    if not tarea.cancelled():
        tarea.exception()  # vista: si nadie la esperaba ya, que no acabe en el registro como error sin recoger


async def _compartida(clave: tuple[str, datetime | None], calcula: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
    """Una cuenta por clave a la vez, y su resultado para todos los que la pidan mientras dura.

    Corre en su propia tarea: si se va quien la arranco, sigue para los demas. Si falla, quien la arranco recibe su error y
    los que esperaban la repiten una vez, juntos; si vuelve a fallar, el error es de todos. Un error no se guarda."""
    propia = False
    for ultima in (False, True):
        tarea = _EN_CURSO.get(clave)
        if tarea is None or tarea.done():
            propia = True
            tarea = _EN_CURSO[clave] = asyncio.create_task(calcula(), name=f"impacto-flujo-{clave[0]}")
            tarea.add_done_callback(partial(_acabada, clave))
        try:
            return await asyncio.shield(tarea)
        except asyncio.CancelledError:
            yo = asyncio.current_task()
            if not tarea.cancelled() or (yo and yo.cancelling()):
                raise  # se va quien esperaba, no la cuenta
            if propia or ultima:
                raise RuntimeError("la cuenta compartida de impacto-flujo se cancelo") from None
        except Exception:
            if propia or ultima:
                raise
    raise AssertionError("inalcanzable")


# Las lecturas en marcha, tambien las que ya no espera nadie: el bucle solo guarda una referencia debil de cada tarea.
_LECTURAS: set[asyncio.Task[Any]] = set()


def _leida(tarea: asyncio.Task[Any]) -> None:
    _LECTURAS.discard(tarea)
    if not tarea.cancelled():
        tarea.exception()  # vista, como en _acabada


async def _sin_atarse(lectura: Coroutine[Any, Any, Any]) -> Any:
    """Espera una lectura sin depender de que acabe: si vence el limite o se cancela la cuenta, la cancela y no espera a que se
    recoja. Con una conexion perdida sin cierre el driver no vuelve ni al cancelarlo, y tendria presos la moneda y el turno."""
    tarea = asyncio.create_task(lectura, name="impacto-flujo-lectura")
    _LECTURAS.add(tarea)
    tarea.add_done_callback(_leida)
    try:
        await asyncio.wait((tarea,))
    finally:
        tarea.cancel()  # si ya acabo, no hace nada
    return tarea.result()


@asynccontextmanager
async def _foto(pool: asyncpg.Pool) -> AsyncIterator[asyncpg.Connection]:
    async with pool.acquire() as conn, _instantanea(conn):
        # Sin compilar: la lectura de un dia dura menos que su JIT. Con is_local, muere con la transaccion.
        await conn.execute("SELECT set_config('jit', 'off', true)")
        yield conn


def _en_memoria(clave: tuple[str, datetime]) -> tuple[dict[str, list[float]], str] | None:
    hit = _COMPARA_CACHE.get(clave)
    return (hit[1], hit[2]) if hit and time.monotonic() - hit[0] < COMPARA_TTL_S else None


async def _lee_previas(pool: asyncpg.Pool, activo: str, fin: datetime, ahora: datetime) -> dict[int, dict[str, Any]]:
    async with _foto(pool) as conn:
        return (await _lee(conn, activo, fin - (DIAS_COMPARA + 1) * DIA, fin - DIA, ahora))[0]


async def _previas(pool: asyncpg.Pool, activo: str, fin: datetime, ahora: datetime) -> tuple[dict[str, list[float]], str]:
    """Las pendientes de los 30 tramos anteriores. Quien espera el turno no tiene conexion, y lo que ya esta en memoria no lo espera."""
    if hay := _en_memoria((activo, fin)):
        return hay
    async with _TURNO_PESADO:
        if hay := _en_memoria((activo, fin)):  # la calculo otro mientras esta esperaba
            return hay
        reloj = time.monotonic()
        validos = await _sin_atarse(_lee_previas(pool, activo, fin, ahora))
        previas, cuando = pendientes_por_dia(validos), iso(ahora)
        for clave in [k for k, v in _COMPARA_CACHE.items() if reloj - v[0] >= COMPARA_TTL_S]:
            del _COMPARA_CACHE[clave]
        _COMPARA_CACHE[(activo, fin)] = (reloj, previas, cuando)
        return previas, cuando


FUENTES = {
    "flujo": "orderflow_minuto (compra - venta del agresor, USD), solo horas con marca en orderflow_minuto_hecha",
    "precio": "ohlcv 1min del perpetuo de Binance (Coinalyze .A): de la apertura del primer minuto al cierre del ultimo",
    "cobertura": "orderflow_cobertura (60 s oidos de cada minuto y venue) y data_gap ohlcv_1min",
}
METODO = {
    "lambda": "pendiente de minimos cuadrados, con ordenada, del movimiento de 5 min (pb) sobre el flujo neto con signo de los "
              "mismos 5 min (millones de USD), en las 24 h que acaban en hasta; conjunta, con los dos flujos a la vez",
    "correlacion_flujos": "de Pearson, entre el flujo neto de futuros y el de spot de los mismos bloques de 5 min: cuanto mas cerca "
                          "de 1, menos le queda por anadir a cada uno en conjunta aunque por si solo explique el movimiento",
    "ic95": "Newey-West (nucleo de Bartlett, 4·(n/100)^(2/9) retardos de reloj): los residuos de bloques seguidos se parecen y "
            "su varianza cambia con la hora, y el error clasico saldria corto",
    "bloque_que_mas_pesa": "no se recorta ningun bloque: se dice el que mas mueve la pendiente y cuanto valdria sin el. "
                           f"aviso: quitarlo la cambia mas de un {GRANDE_PCT} %; en conjunta, o si el intervalo contiene el 0, mas de 1,96 "
                           "errores, porque el tanto por ciento de una pendiente casi 0 no dice nada",
    "comparacion": "porcentaje de los 30 tramos de 24 h anteriores, acabados a la misma hora UTC, con una lambda igual o menor",
    "absorcion": "movimiento real de la ultima hora cerrada menos lambda x flujo neto de esa hora, entre la sigma de los residuos "
                 "de 5 min x raiz de 12. La ordenada (ordenada_bp, por bloque) queda fuera: es la deriva del dia, no liquidez. Contarla "
                 "moveria residuo_sigmas entre 0,09 y 0,20 en la mediana (1.595 horas de produccion, medido el 2026-12-22)",
}
LIMITACIONES = [
    "Es una medida de liquidez de lo ya ocurrido: no dice que hara el precio.",
    "Flujo y precio son del mismo bloque: es asociacion, no causa.",
    "El precio es el del perpetuo de Binance tambien para el flujo spot.",
]


async def impacto(pool: asyncpg.Pool, *, symbol: str, ahora: datetime | None = None) -> dict[str, Any]:
    """GET /api/impacto-flujo. La ventana acaba en la ultima hora que marco N1: el bloque en curso no entra nunca.

    Dos peticiones a la vez de la misma moneda comparten la cuenta. Con `ahora` puesto solo la comparten las del mismo
    instante: nadie recibe lo que se supo despues del suyo. La edad si es la de cada una."""
    activo = activo_de(symbol)
    llegada = ahora or datetime.now(UTC)
    fin, sal = await _compartida((activo, ahora), lambda: _calcula(pool, activo, llegada))
    return {**sal, "edad_s": round((llegada - fin).total_seconds(), 3) if fin else None}


async def _ultimo_dia(pool: asyncpg.Pool, activo: str, ahora: datetime
                      ) -> tuple[datetime | None, tuple[dict[int, dict[str, Any]], dict[str, Any]] | None]:
    """El cierre de la ultima hora marcada y, si no es vieja, sus 24 h de bloques con su cobertura."""
    async with _foto(pool) as conn:
        fin = await conn.fetchval(FIN_SQL, activo, ahora)
        if fin is None or ahora - fin > EDAD_MAX:
            return fin, None
        return fin, await _lee(conn, activo, fin - DIA, fin, ahora)


async def _calcula(pool: asyncpg.Pool, activo: str, ahora: datetime) -> tuple[datetime | None, dict[str, Any]]:
    """La cuenta entera, en LIMITE_S como mucho; si vence, TimeoutError: el mismo 500 que una consulta que pasa de su tope."""
    async with asyncio.timeout(LIMITE_S):
        fin, dia = await _sin_atarse(_ultimo_dia(pool, activo, ahora))
        sal: dict[str, Any] = {
            "symbol": activo, "desde": iso(fin - DIA) if fin else None, "hasta": iso(fin) if fin else None,
            "edad_s": None, "motivo": None, "cobertura": None,
            "lambda": None, "absorcion": None, "comparacion": None, "fuentes": FUENTES, "metodo": METODO,
            "limitaciones": LIMITACIONES}
        if fin is None:
            return fin, {**sal, "motivo": "sin dato: ninguna hora de flujo por minuto marcada"}
        if dia is None:
            return fin, {**sal, "motivo": f"sin dato: la ultima hora de flujo marcada acabo hace mas de {EDAD_MAX // HORA} h"}
        validos, sal["cobertura"] = dia
        if not basta(len(validos), BLOQUES_DIA):
            return fin, {**sal, "motivo": f"sin dato: {len(validos)} de {BLOQUES_DIA} bloques validos, menos del {MIN_PCT} %"}
        # aqui ya no hay conexion: la de 30 dias coge la suya cuando le toca
        previas, cuando = await _previas(pool, activo, fin, ahora)
    servidas, ajustes = lambdas(validos)
    for nombre in NOMBRES:
        servidas[nombre]["comparacion"] = comparacion(servidas[nombre]["bp_por_musd"], previas[nombre])
        if junta := servidas["conjunta"][nombre]:
            junta["comparacion"] = comparacion(junta["bp_por_musd"], previas["conjunta." + nombre])
    return fin, {**sal, "lambda": servidas, "absorcion": absorcion(validos, ajustes, servidas, fin),
                 "comparacion": {"dias_pedidos": DIAS_COMPARA, "minimo_dias": MIN_DIAS, "calculada": cuando,
                                 "desde": iso(fin - (DIAS_COMPARA + 1) * DIA), "hasta": iso(fin - DIA)}}
