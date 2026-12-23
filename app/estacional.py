"""T56-B · lo normal a esta hora del día: volumen y volatilidad por hora UTC, y la hora en curso contra sus mismos minutos.

EL PERFIL SE CALCULA EN VIVO y no se lee congelado: uno de 2025 tiene a finales de 2026 más de la mitad de sus horas fuera de su propio
intervalo (config/contexto/perfil-hora-1.json, `envejece`). Laborables y fin de semana van aparte porque se midió que difieren (ídem,
`laborable_y_finde_aparte`). Las posiciones abiertas y el flujo neto por hora no están: su patrón no se repite.

Cada hora, en veces: el valor de esa hora entre la media de las 720 anteriores (los 30 días), y de eso la media geométrica. Volatilidad es
la raíz de la suma de los retornos de 5 min al cuadrado. Una hora a la que le falta una vela no cuenta, ni se completa."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from app.config import WS_SYMBOL_MAP
from app.contexto_congelado import PERFIL, congelado

NY = ZoneInfo("America/New_York")
VARIABLES = {"volumen": "volumen en monedas del perpetuo", "volatilidad": "raíz de la suma de los retornos al cuadrado"}
TIPOS = ("laborable", "fin_de_semana")
HORA, MINUTO, DIA = timedelta(hours=1), timedelta(minutes=1), timedelta(days=1)
GRACIA = timedelta(minutes=2)  # lo que tarda en llegar una vela cerrada antes de contarla como falta
VENTANA_DIAS = 180  # de 90 a 180 días es lo que menos se equivoca (e2_error.tsv); 180 deja más de 30 días de fin de semana
BASE_HORAS, BASE_MIN = 720, 576  # los 30 días anteriores; hace falta el 80 %
CALIBRA_N, INTERVALO_SEMANAS = 30, 5
AHORA_DIAS, AHORA_MIN = 30, 5
FUENTE = {"perfil": "ohlcv: velas de 5 min del perpetuo", "ahora": "ohlcv: velas de 1 min del perpetuo"}


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def medianoche(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def tipo_de(d: date) -> str:
    return TIPOS[d.weekday() >= 5]


def t975(grados: int) -> float:
    """El cuantil 97,5 % de Student (Cornish-Fisher); con 4 grados o más se equivoca menos de un 0,5 %."""
    return 1.959964 + 2.372272 / grados + 2.822499 / grados**2 + 2.555852 / grados**3


def cuantil(orden: Sequence[float], q: float) -> float:
    k = (len(orden) - 1) * q
    i = min(int(k), len(orden) - 2)
    return orden[i] + (orden[i + 1] - orden[i]) * (k - i)


# ----------------------------------------------------------------------------------------------------- el perfil de 24 horas
def relativas(valores: Mapping[datetime, float], desde: datetime, hasta: datetime) -> dict[datetime, float]:
    """El logaritmo de cada hora de [desde, hasta) entre la media de las BASE_HORAS anteriores que existen (si llegan a BASE_MIN)."""
    suma, n, fuera = 0.0, 0, {}
    t = desde - HORA * BASE_HORAS
    while t < hasta:
        x = valores.get(t)
        if t >= desde:
            if x is not None and x > 0 and n >= BASE_MIN and suma > 0:
                fuera[t] = math.log(x / (suma / n))
            viejo = valores.get(t - HORA * BASE_HORAS)
            if viejo is not None:
                suma, n = suma - viejo, n - 1
        if x is not None:
            suma, n = suma + x, n + 1
        t += HORA
    return fuera


def casilla(ys: Sequence[tuple[int, float]]) -> dict[str, Any]:
    """Media geométrica e intervalo del 95 % de una hora. `ys`: (semana, logaritmo). El error sale de las semanas, no de los días:
    los días seguidos se parecen, y contarlos como sueltos estrecha el intervalo."""
    n = len(ys)
    if not n:
        return {"valor": None, "lo": None, "hi": None, "n": 0, "semanas": 0, "clase": "sin dato"}
    m = math.fsum(y for _, y in ys) / n
    semanas: dict[int, float] = defaultdict(float)
    for s, y in ys:
        semanas[s] += y - m
    g = len(semanas)
    lo = hi = None
    if g >= INTERVALO_SEMANAS:
        ancho = t975(g - 1) * math.sqrt(g / (g - 1) * math.fsum(x * x for x in semanas.values())) / n
        lo, hi = round(math.exp(m - ancho), 3), round(math.exp(m + ancho), 3)
    return {"valor": round(math.exp(m), 3), "lo": lo, "hi": hi, "n": n, "semanas": g, "clase": "DESCRIPTOR" if n >= CALIBRA_N else "SIN CALIBRAR"}


def perfiles(filas: Sequence[Mapping[str, Any]], desde: datetime, hasta: datetime) -> dict[str, list[dict[str, Any]]]:
    """Las 24 horas de cada tipo de día. A una hora le bastan sus 12 piezas; con 11 no hay hora."""
    valores = {f["hora"]: f["valor"] for f in filas if f["piezas"] == 12}
    grupos: dict[tuple[str, int], list[tuple[int, float]]] = defaultdict(list)
    for t, y in relativas(valores, desde, hasta).items():
        grupos[tipo_de(t.date()), t.hour].append(((t.toordinal() - 1) // 7, y))
    return {tipo: [{"hora_utc": h, **casilla(grupos[tipo, h])} for h in range(24)] for tipo in TIPOS}


# ------------------------------------------------------------------------------------------------------- la hora en curso
def _suma(minutos: Mapping[int, tuple[float, float]], cuales: Sequence[int], variable: str) -> float | None:
    """El volumen o la volatilidad de esos minutos exactos; None si falta uno. `minutos`: por minuto de la hora, (cierre, volumen);
    el -1 es el último de la hora anterior."""
    if variable == "volumen":
        return math.fsum(minutos[k][1] for k in cuales) if all(k in minutos for k in cuales) else None
    if not all(k in minutos and k - 1 in minutos for k in cuales):
        return None
    return math.sqrt(math.fsum(math.log(minutos[k][0] / minutos[k - 1][0]) ** 2 for k in cuales))


def ahora(por_dia: Mapping[date, Mapping[int, tuple[float, float]]], variable: str, t: datetime, dentro: Mapping[str, float]) -> dict[str, Any]:
    """La hora en curso, hasta su último minuto cerrado, entre la media de ESOS MISMOS minutos en los días de su tipo de los 30 anteriores
    (lo que menos se equivoca: e3_ahora.tsv). Un día al que le falta uno de esos minutos no entra."""
    hoy = t.date()
    hora = t.replace(minute=0, second=0, microsecond=0)
    suyos = por_dia.get(hoy, {})
    tipo = tipo_de(hoy)
    hay = [k for k in range(60) if k in suyos and (variable == "volumen" or k - 1 in suyos)]
    ultimo = max((k for k in suyos if k >= 0), default=-1)
    esperados = max(0, min(60, (t - GRACIA - hora) // MINUTO), ultimo + 1)
    fuera: dict[str, Any] = {
        "hora_utc": hora.hour, "desde": _iso(hora), "hasta": _iso(hora + MINUTO * (ultimo + 1)), "minutos_usados": len(hay), "faltan": esperados - len(hay),
        "tipo": tipo, "valor": None, "p10": None, "p90": None, "n": 0, "clase": "sin dato", "motivo": None, "dentro_de_p10_p90": round(dentro[tipo], 2),
    }
    if not hay:
        fuera["motivo"] = "sin dato: la hora acaba de empezar" if not esperados else f"sin dato: faltan sus {esperados} minutos"
        return fuera
    otros = [x for d, m in por_dia.items() if d != hoy and (x := _suma(m, hay, variable)) is not None]
    fuera["n"] = len(otros)
    media = math.fsum(otros) / len(otros) if otros else 0.0
    if len(otros) < AHORA_MIN:
        fuera["motivo"] = f"sin dato: {len(otros)} días con esos mismos minutos; hacen falta {AHORA_MIN}"
    elif media <= 0:
        fuera["motivo"] = "sin dato: en esos minutos no se movió ninguno de los días anteriores"
    else:
        orden, valor = sorted(x / media for x in otros), _suma(suyos, hay, variable)
        fuera |= {"valor": None if valor is None else round(valor / media, 3), "p10": round(cuantil(orden, 0.1), 3), "p90": round(cuantil(orden, 0.9), 3),
                  "clase": "DESCRIPTOR"}
    return fuera


def _viernes_santo(ano: int) -> date:
    """El domingo de Pascua gregoriano, dos días antes."""
    g, c = ano % 19, ano // 100
    h = (c - c // 4 - (8 * c + 13) // 25 + 19 * g + 15) % 30
    i = h - h // 28 * (1 - 29 // (h + 1) * ((21 - g) // 11))
    k = i - (ano + ano // 4 + i + 2 - c + c // 4) % 7
    mes = 3 + (k + 40) // 44
    return date(ano, mes, k + 28 - 31 * (mes // 4)) - 2 * DIA


def festivo_ny(d: date) -> bool:
    """¿Es uno de los diez festivos de la bolsa de Nueva York? No son los federales: cierra el Viernes Santo y abre el día de Colón y el de
    los Veteranos. De los de fecha fija, el que cae en domingo se guarda el lunes, y en sábado, el viernes, salvo el 1 de enero. Los cierres
    sin calendario (un luto) no están."""
    mes, semana, dia = d.month, (d.day - 1) // 7 + 1, d.weekday()
    if dia == 0 and (mes in (1, 2) and semana == 3 or mes == 5 and d.day > 24 or mes == 9 and semana == 1):
        return True
    if mes == 11 and dia == 3 and semana == 4 or d == _viernes_santo(d.year):
        return True
    fijos = {(1, 1), (7, 4), (12, 25)} | ({(6, 19)} if d.year >= 2022 else set())
    return bool({(mes, d.day)} & fijos or dia == 0 and (mes, d.day - 1) in fijos or dia == 4 and (mes, d.day + 1) in fijos)


def apertura_ny(d: date) -> dict[str, Any]:
    """Las 09:30 de Nueva York de ese día en UTC: 13:30 con su horario de verano, 14:30 sin él. En sus festivos no abre."""
    if tipo_de(d) == "fin_de_semana" or festivo_ny(d):
        por = "fin de semana" if tipo_de(d) == "fin_de_semana" else "festivo"
        return {"fecha": str(d), "utc": None, "hora_utc": None, "motivo": f"{por}: Nueva York no abre"}
    t = datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY).astimezone(UTC)
    return {"fecha": str(d), "utc": _iso(t), "hora_utc": f"{t:%H:%M}", "motivo": None}


# ---------------------------------------------------------------------------------------------------------------- la lectura
# Una fila por hora: cuantas de sus 12 piezas hay (velas, o retornos con la vela de cinco minutos antes) y su valor. Son dos sentencias
# porque el volumen no necesita la ventana y cuesta la mitad.
VOLUMEN_SQL = """
SELECT date_bin('1 hour', ts, '2000-01-01 00:00:00+00') AS hora, count(*)::int AS piezas, sum(volume) AS valor
  FROM ohlcv
 WHERE symbol = $1 AND interval = '5min' AND ts >= $2 AND ts < $3
 GROUP BY 1
"""
VOLATILIDAD_SQL = """
SELECT date_bin('1 hour', ts, '2000-01-01 00:00:00+00') AS hora, count(r)::int AS piezas, sqrt(sum(r * r)) AS valor
  FROM (SELECT ts, CASE WHEN lag(ts) OVER w = ts - interval '5 minutes' THEN ln(close / lag(close) OVER w) END AS r
          FROM ohlcv
         WHERE symbol = $1 AND interval = '5min' AND ts >= $2::timestamptz - interval '5 minutes' AND ts < $3
        WINDOW w AS (ORDER BY ts)) x
 WHERE ts >= $2
 GROUP BY 1
"""
MINUTOS_SQL = "SELECT ts, close, volume FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts = ANY($2::timestamptz[])"


async def respuesta(conn: asyncpg.Connection, symbol: str, variable: str, t: datetime, fecha: date | None = None) -> dict[str, Any]:
    """Todo a la hora t: horas y minutos cerrados en t. `fecha` elige el tipo de día y la apertura de Nueva York; las cifras son las de t."""
    t = t.astimezone(UTC)
    hora, doc = t.replace(minute=0, second=0, microsecond=0), congelado(PERFIL)
    estudio = doc["activos"][WS_SYMBOL_MAP[symbol]][variable]
    desde = hora - DIA * VENTANA_DIAS
    primera_hora = desde - HORA * BASE_HORAS
    filas = (await conn.fetch(VOLUMEN_SQL, symbol, primera_hora, hora) if variable == "volumen"
             else await conn.fetch(VOLATILIDAD_SQL, symbol, primera_hora, hora))
    dos = perfiles(filas, desde, hora)
    hoy = t.date()
    referencia = [hoy] + [d for k in range(1, AHORA_DIAS + 1) if tipo_de(d := hoy - DIA * k) == tipo_de(hoy)]
    por_dia: dict[date, dict[int, tuple[float, float]]] = defaultdict(dict)
    marcas = {medianoche(d) + HORA * hora.hour + MINUTO * k: (d, k) for d in referencia for k in range(-1, (t - hora) // MINUTO)}
    for f in await conn.fetch(MINUTOS_SQL, symbol, list(marcas)):
        d, k = marcas[f["ts"]]
        por_dia[d][k] = (f["close"], f["volume"])
    actual = ahora(por_dia, variable, t, estudio["ahora_dentro_de_p10_p90"])
    dia, envejecido = fecha or hoy, estudio["envejece"][1]
    normal = dos[tipo_de(dia)][hora.hour]
    primera = min((f["hora"] for f in filas), default=None)
    ojo = ", SIN CALIBRAR" if normal["clase"] == "SIN CALIBRAR" else ""
    dice = [f"Lo normal a las {hora.hour:02d} UTC{ojo}: {_veces(normal['valor'])} la media de los 30 días anteriores ({normal['n']} días)." if normal["n"]
            else f"Lo normal a las {hora.hour:02d} UTC, sin dato."]
    dice.append(f"Esta hora lleva {_veces(actual['valor'])} lo de esos mismos minutos." if actual["valor"] is not None else "Esta hora, sin dato.")
    return {
        "symbol": symbol, "variable": variable, "que": VARIABLES[variable], "corte": _iso(t), "clase": "DESCRIPTOR", "fuente": FUENTE,
        "unidad": "veces la media de los 30 días anteriores",
        "ventana": {"desde": _iso(desde), "hasta": _iso(hora), "dias": VENTANA_DIAS, "primera_hora_guardada": None if primera is None else _iso(primera)},
        "tipo_de_dia": tipo_de(dia), "perfiles": dos, "ahora": actual, "apertura_ny": apertura_ny(dia),
        "estudio": {"version": doc["version"], "desde": estudio["desde"], "hasta": estudio["hasta"], "horas": estudio["horas"],
                    "congelado_de_2025": {k: envejecido[k] for k in ("desde", "hasta", "casillas", "fuera")}},
        "texto": " ".join(dice),
    }


def _veces(x: float | None) -> str:
    return "sin dato" if x is None else f"{x:.2f}".replace(".", ",") + " veces"
