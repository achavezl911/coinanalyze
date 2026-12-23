"""T51 · EL CONTEXTO DE UNA OPERACION: lo que se sabia al abrir, y nada de despues. Cada campo es {valor, hora, fuente, estado}
(la hora de cada insumo al lado de su valor, como app/entradas/foto.py horas_de_insumos) y ninguna hora pasa de la apertura.

  estado  ok            el dato, dentro de su limite de edad
          viejo         el dato, con edad_s por encima de limite_s
          sin_dato      no se sabe, con su motivo (y `ultima`, la hora del ultimo bueno, si lo hay)
          sin_calcular  su fuente aun no esta en la base (SIN_FUENTE), con su motivo
Nunca un null solo y nunca un 0 en lugar de lo que falta: faltas() lo comprueba antes de escribir.

EL CORTE es `abierta` (el reloj de la bolsa; de donde sale y cuando no se sabe, en app/registro/apertura.py: entonces todo lo que
depende del instante es sin_dato, NO_VISTA) y vale igual al abrir que dias despues: velas ya CERRADAS a esa hora; filas
con hora de recibo o de escritura (derivados_vivo.recibido, orderflow_cobertura.escrito, orderflow_minuto_hecha.hecha,
bot_evento.ts), si su hora no es posterior; y el minuto DEFINITIVO del order-flow, que se escribe 70 s despues de cerrar.
Un minuto repuesto o rehecho despues de abrir no se sabia al abrir: sin_dato.
"""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from app.config import MARKET_SYMBOL_CATALOG

VERSION = "contexto-1"
ESTADOS = ("ok", "viejo", "sin_dato", "sin_calcular")
MINUTO = timedelta(minutes=1)
PRECIO_S = CINTA_S = 120  # limites de edad del diseno (DISENO.md, seccion 5): precio y cinta, 2 min
DERIVADOS_S = 600  # OI y funding, 10 min
SIGMA_S = 600  # la ultima vela de 5 min de la sigma: la que se esta formando y la anterior
EMPUJE_S = 10800  # quien empuja va por horas cerradas, que se suman de 43 a 70 min despues de acabar (muestra de produccion)
LECTURA_S = 120  # el stop y el objetivo son los de la entrada si la primera lectura llego en 2 min
TARDE_S = 300  # registrada mas de 5 min despues de abrir: cada campo lleva su registrada_en
ATRAS = timedelta(days=7)  # una vida mas vieja se cuenta (analitica.py) y no se escribe: casi nada de su entrada queda ya
SEGUNDOS_BOLSA = 30  # order-flow y libro: cada bolsa con 30 s o mas en el ultimo minuto
# De cerrar el minuto a que sea definitivo: 70 s (app/orderflow.py REESCRIBE_S) y lo que tarda en escribirse, medido en la
# muestra de produccion: 271.077 de 271.917 filas a los 70 o 71 s, ninguna despues de 72. El libro, a los 2 a 4 s.
MARGEN_FLUJO = timedelta(seconds=80)
MARGEN_LIBRO = timedelta(seconds=10)
SIGMA_DIAS, SIGMA_MINIMO = 7, 0.95
EMPUJE_H, EMPUJE_VENTANAS, EMPUJE_MINIMO, EMPUJE_Z = 4, 720, 360, 0.5
EMPUJE_HORAS, EMPUJE_TRAMO = 724, 121  # las horas que caben en 30 dias y sus 4, pedidas de 121 en 121 (el porque, en EMPUJE_SQL)
SIGMA_CLASE = "medida-7d"  # que sigma es: dos clases distintas no se promedian juntas (analitica.py)
NUEVA_YORK = ZoneInfo("America/New_York")

BOLSAS_CONTADO = ("binance_spot", "bybit_spot", "okx_spot", "coinbase_spot")
BOLSAS_FUTUROS = ("binance_usdm", "bybit_linear", "okx_swap", "bitget_usdt", "deribit_perp")
BOLSAS = BOLSAS_CONTADO + BOLSAS_FUTUROS
DERIVADOS = {"binance": "binance_usdm", "bybit": "bybit_linear"}

# Lo que el diseno pide y aun no tiene fuente en la base. Al entrar la suya, el campo pasa a una funcion de FUENTES, se
# quita de aqui y sube VERSION: las filas ya escritas se quedan como estaban.
SIN_FUENTE = {
    "tendencia_4h": "la tendencia por marco (T32) aún no está en la base",
    "tendencia_1d": "la tendencia por marco (T32) aún no está en la base",
    "tercil_volatilidad": "el tercil sale de la previsión de volatilidad (T53), que aún no está en la base",
    "rango_vivo": "los rangos vivos (T52) aún no están en la base",
    "zonas": "las zonas al entrar aún no se guardan en la base",
    "funding_okx": "el funding de OKX aún no se captura",
}
CAMPOS = ("precio", "contado", "futuros", "oi_binance", "oi_bybit", "funding_binance", "funding_bybit", "funding_okx",
          "flujo", "libro", "empuja", "sigma_d", "tercil_volatilidad", "plan", "stop_sigmas", "objetivo_sigmas", "sesion",
          "avisos_24h", "tendencia_4h", "tendencia_1d", "rango_vivo", "zonas")
NO_VISTA = ("la apertura no se vio: el bot no tenía una lectura buena sin esta posición en los 90 s anteriores a la primera, y la"
            " hora que da la bolsa cambia al mover el stop o con el funding")
NO_LO_TRAE = "este contexto no trae ese campo"
DEL_BOT = ("plan", "stop_sigmas", "objetivo_sigmas")  # llevan la hora de la primera lectura de la posicion: hasta LECTURA_S

PRECIO_SQL = """
SELECT ts, close FROM ohlcv
 WHERE symbol = $1 AND interval = '1min' AND ts > $2::timestamptz - interval '1 day' AND ts <= $2::timestamptz - interval '1 minute'
 ORDER BY ts DESC LIMIT 1"""
CONTADO_SQL = """
SELECT ts, buy_vol_usd AS compra, sell_vol_usd AS venta FROM spot_trades_agg
 WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min'
   AND ts > $2::timestamptz - interval '1 day' AND ts <= $2::timestamptz - interval '1 minute'
 ORDER BY ts DESC LIMIT 1"""
FUTUROS_SQL = """
SELECT ts, buy_vol_usd AS compra, sell_vol_usd AS venta FROM futures_trades_agg
 WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min'
   AND ts > $2::timestamptz - interval '1 day' AND ts <= $2::timestamptz - interval '1 minute'
 ORDER BY ts DESC LIMIT 1"""
DERIVADOS_SQL = """
SELECT v.venue, d.recibido, d.oi_base, d.funding_previsto, d.funding_proximo
  FROM unnest($2::text[]) AS v(venue)
  LEFT JOIN LATERAL (SELECT recibido, oi_base, funding_previsto, funding_proximo FROM derivados_vivo x
                      WHERE x.symbol = $1 AND x.venue = v.venue AND x.ts > $3::timestamptz - interval '1 day' AND x.ts <= $3
                        AND x.recibido <= $3
                      ORDER BY x.ts DESC LIMIT 1) d ON true"""
COBERTURA_FLUJO_SQL = "SELECT venue, segundos, definitivo, escrito FROM orderflow_cobertura WHERE symbol = $1 AND ts = $2"
CELDAS_SQL = """
SELECT venue, sum(compra_usd)::float8 AS compra, sum(venta_usd)::float8 AS venta
  FROM orderflow_celda WHERE symbol = $1 AND ts = $2 GROUP BY venue"""
COBERTURA_LIBRO_SQL = "SELECT venue, segundos, escrito FROM libro_cobertura WHERE symbol = $1 AND ts = $2"
LIBRO_SQL = """
SELECT compra::float8, venta::float8 FROM libro_minuto
 WHERE symbol = $1 AND venue = 'bybit_linear' AND minuto = $2 AND ts <= $3 AND ts_libro <= $3"""
# Horas que ya estaban sumadas al abrir (hecha <= $2), con sus 60 minutos en cada mercado: lo comprueba empuje().
# Primero se suma por horas y luego se cruza por igualdad: cruzar por tramos es cuadratico en cuanto faltan estadisticas (34 s
# medidos). Se pide a tramos [$3, $4) de horas enteras: los 30 dias de una vez pasan del tope de una consulta (escritor.tope_ms)
EMPUJE_SQL = """
WITH horas AS MATERIALIZED (
  SELECT date_bin('1 hour', m.ts, 'epoch') AS hora, m.venue, count(*) AS minutos, sum(m.compra_usd - m.venta_usd)::float8 AS neto
    FROM orderflow_minuto m
   WHERE m.symbol = $1 AND m.ts >= $3 AND m.ts < $4 AND m.venue IN ('binance_spot', 'binance_usdm')
   GROUP BY 1, 2)
SELECT x.hora, x.venue, x.minutos, x.neto
  FROM horas x JOIN orderflow_minuto_hecha h ON h.symbol = $1 AND h.ts = x.hora
 WHERE h.ts >= $3 AND h.ts < $4 AND h.hecha <= $2"""
SIGMA_SQL = """
SELECT count(*) AS n, sum(r * r) AS suma, max(ts) AS ultima
  FROM (SELECT ts, CASE WHEN ts - lag(ts) OVER w = interval '5 minutes' THEN ln(close / lag(close) OVER w) END AS r
          FROM ohlcv WHERE symbol = $1 AND interval = '5min'
           AND ts >= $2::timestamptz - interval '7 days 10 minutes' AND ts <= $2::timestamptz - interval '5 minutes'
        WINDOW w AS (ORDER BY ts)) v
 WHERE r IS NOT NULL AND ts > $2::timestamptz - interval '7 days 5 minutes'"""
AVISOS_SQL = """
SELECT tipo, minuto, lado FROM bot_evento
 WHERE ((tipo = 'rafaga' AND symbol = $1) OR tipo = 'arranque') AND ts > $2::timestamptz - interval '1 day' AND ts <= $2
 ORDER BY ts DESC LIMIT 200"""


def utc(ms: int | float) -> datetime:
    return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=int(ms))


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z") if t else None


def instante(x: Any) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def partes(posicion: str) -> tuple[str, int, int] | None:
    """(symbol, lado, apertura en ms) del identificador de una vida, «<symbol>:<Buy|Sell>:<ms>» (app/bot/vidas.py)."""
    s, _, resto = str(posicion).partition(":")
    lado, _, ms = resto.partition(":")
    if not s.isalnum() or lado not in ("Buy", "Sell") or not (ms.isascii() and ms.isdigit()) or len(ms) > 14:
        return None
    return s, 1 if lado == "Buy" else -1, int(ms)


def moneda(par: str) -> tuple[str, str] | None:
    """(simbolo de ohlcv, activo) del par lineal del bot, o None si la base no sigue esa moneda."""
    return next(((m.symbol, m.base_asset) for m in MARKET_SYMBOL_CATALOG if m.futures_pair == par), None)


# ------------------------------------------------------------------------------------------------------- un campo
def sin_dato(motivo: str, fuente: str, ultima: datetime | None = None) -> dict:
    return {"valor": None, "hora": None, "fuente": fuente, "estado": "sin_dato", "motivo": motivo} | (
        {"ultima": iso(ultima)} if ultima else {})


def sin_calcular(motivo: str) -> dict:
    return {"valor": None, "hora": None, "fuente": None, "estado": "sin_calcular", "motivo": motivo}


def campo(valor: Any, hora: datetime, fuente: str, abierta: datetime, limite_s: float | None = None) -> dict:
    """Un dato con su hora: ok hasta limite_s de edad (el limite incluido), viejo despues."""
    edad = (abierta - hora).total_seconds()
    c = {"valor": valor, "hora": iso(hora), "fuente": fuente, "estado": "ok", "edad_s": round(edad, 3)}
    if limite_s is not None:
        c["limite_s"] = limite_s
        if edad > limite_s:
            c |= {"estado": "viejo", "motivo": f"el último dato tenía {edad:.0f} s y el límite son {limite_s:.0f} s"}
    return c


def finito(x: Any) -> float | None:
    if x is None or isinstance(x, bool):
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


# ------------------------------------------------------------------------------------------------------ las fuentes
async def velas(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    f = await conn.fetchrow(PRECIO_SQL, simbolo, abierta)
    fuente = "ohlcv 1min: cierre de la última vela cerrada"
    return {"precio": sin_dato("sin velas de 1 min en las 24 h anteriores", fuente) if f is None else
            campo(f["close"], f["ts"] + MINUTO, fuente, abierta, PRECIO_S)}


async def cinta(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    out = {}
    for nombre, sql, clave in (("contado", CONTADO_SQL, activo), ("futuros", FUTUROS_SQL, simbolo)):
        fuente = ("spot" if nombre == "contado" else "futures") + "_trades_agg 1min: Binance y Bybit, último minuto cerrado"
        f = await conn.fetchrow(sql, clave, abierta)
        out[nombre] = sin_dato("sin minutos con las dos bolsas en las 24 h anteriores", fuente) if f is None else campo(
            {"compra_usd": f["compra"], "venta_usd": f["venta"]}, f["ts"] + MINUTO, fuente, abierta, CINTA_S)
    return out


async def derivados(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    filas = {f["venue"]: f for f in await conn.fetch(DERIVADOS_SQL, activo, list(DERIVADOS.values()), abierta)}
    out = {}
    for nombre, venue in DERIVADOS.items():
        f, fuente = filas[venue], f"derivados_vivo {venue}"
        if f["recibido"] is None:
            nada = sin_dato("sin filas en las 24 h anteriores", fuente)
            out[f"oi_{nombre}"], out[f"funding_{nombre}"] = nada, dict(nada)
            continue
        out[f"oi_{nombre}"] = (campo({"oi_base": float(f["oi_base"])}, f["recibido"], fuente, abierta, DERIVADOS_S)
                               if f["oi_base"] > 0 else
                               sin_dato("la bolsa dio 0 contratos abiertos: es un fallo, no un dato", fuente, f["recibido"]))
        falta = (f["funding_proximo"] - abierta).total_seconds()
        c = campo({"previsto_pct": float(f["funding_previsto"]) * 100, "falta_min": round(falta / 60, 2),
                   "proximo": iso(f["funding_proximo"])}, f["recibido"], fuente, abierta, DERIVADOS_S)
        if c["estado"] == "ok" and falta <= 0:
            c |= {"estado": "viejo", "motivo": "el pago que preveía ya había pasado"}
        out[f"funding_{nombre}"] = c
    return out


def cortas(filas: dict, abierta: datetime, exige_definitivo: bool) -> list[str]:
    """Las bolsas que no dan el minuto: sin fila, sin cerrar, escrita despues de abrir o con menos de SEGUNDOS_BOLSA."""
    malas = []
    for b in BOLSAS:
        f = filas.get(b)
        if f is None:
            malas.append(f"{b} sin fila")
        elif f["escrito"] > abierta:
            malas.append(f"{b} escrita después de abrir")
        elif exige_definitivo and not f["definitivo"]:
            malas.append(f"{b} sin cerrar")
        elif f["segundos"] < SEGUNDOS_BOLSA:
            malas.append(f"{b} con {f['segundos']} s")
    return malas


def ultimo_minuto(abierta: datetime, margen: timedelta) -> datetime:
    """El inicio del ultimo minuto cerrado y ya escrito a esa hora."""
    return (abierta - MINUTO - margen).astimezone(UTC).replace(second=0, microsecond=0)


async def flujo(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    m, fuente = ultimo_minuto(abierta, MARGEN_FLUJO), "orderflow_celda y orderflow_cobertura: último minuto definitivo"
    filas = {f["venue"]: f for f in await conn.fetch(COBERTURA_FLUJO_SQL, activo, m)}
    if malas := cortas(filas, abierta, True):
        return {"flujo": sin_dato(f"minuto {m:%H:%M} UTC incompleto: " + ", ".join(malas), fuente)}
    netos = {f["venue"]: f["compra"] - f["venta"] for f in await conn.fetch(CELDAS_SQL, activo, m)}
    if not netos:  # con la cobertura entera, 9 bolsas sin una sola operacion son celdas ya podadas (30 dias), no calma
        return {"flujo": sin_dato("las celdas de ese minuto ya no están guardadas", fuente)}
    neto = lambda bolsas: sum(netos[b] for b in bolsas if b in netos)  # noqa: E731 - sin celdas y con cobertura: no hubo operaciones
    return {"flujo": campo({"neto_contado_usd": round(neto(BOLSAS_CONTADO), 2), "neto_futuros_usd": round(neto(BOLSAS_FUTUROS), 2),
                            "segundos_min": min(f["segundos"] for f in filas.values())}, m + MINUTO, fuente, abierta)}


async def libro(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    m, fuente = ultimo_minuto(abierta, MARGEN_LIBRO), "libro_minuto y libro_cobertura: último minuto cerrado, precios de Bybit"
    filas = {f["venue"]: f for f in await conn.fetch(COBERTURA_LIBRO_SQL, activo, m)}
    if malas := cortas(filas, abierta, False):
        return {"libro": sin_dato(f"minuto {m:%H:%M} UTC incompleto (los completos se borran a los 3 días): " + ", ".join(malas), fuente)}
    f = await conn.fetchrow(LIBRO_SQL, activo, m, abierta)
    if f is None:
        return {"libro": sin_dato("sin foto de Bybit en ese minuto", fuente)}
    return {"libro": campo({"compra": f["compra"], "venta": f["venta"],
                            "diferencial_pb": round((f["venta"] - f["compra"]) / (f["venta"] + f["compra"]) * 2e4, 4),
                            "segundos_min": min(x["segundos"] for x in filas.values())}, m + MINUTO, fuente, abierta)}


def empuje(filas: list, abierta: datetime) -> dict:
    """QUIEN EMPUJA (preregistro T51): el mercado de Binance, contado o futuros, con mayor |z| del neto agresor en las 4 h
    cerradas anteriores, si pasa de 0,5; z = esa suma entre la desviacion de las 720 sumas horarias de antes (minimo 360).
    Una hora sin sus 60 minutos en los dos mercados no cuenta, y con ella ninguna suma que la toque."""
    fuente = "orderflow_minuto de Binance, contado y futuros, por horas cerradas"
    horas: dict = {}
    for f in filas:
        if f["minutos"] == 60:
            horas.setdefault(f["hora"], {})[f["venue"]] = f["neto"]
    horas = {h: v for h, v in horas.items() if len(v) == 2}
    if not horas:
        return {"empuja": sin_dato("sin horas completas en los 30 días anteriores", fuente)}
    ultima, z = max(horas), {}
    for nombre, venue in (("contado", "binance_spot"), ("futuros", "binance_usdm")):
        sumas = []
        for k in range(EMPUJE_VENTANAS + 1):
            tramo = [horas.get(ultima - timedelta(hours=k + j)) for j in range(EMPUJE_H)]
            sumas.append(None if None in tramo else sum(t[venue] for t in tramo))
        previas = [s for s in sumas[1:] if s is not None]
        if sumas[0] is None:
            return {"empuja": sin_dato("falta alguna de las 4 últimas horas cerradas", fuente, ultima + timedelta(hours=1))}
        if len(previas) < EMPUJE_MINIMO:
            return {"empuja": sin_dato(f"{len(previas)} ventanas de historia y hacen falta {EMPUJE_MINIMO}", fuente)}
        d = statistics.stdev(previas)
        if not d:
            return {"empuja": sin_dato("la historia no varía: no se puede comparar", fuente)}
        z[nombre] = sumas[0] / d
    quien = max(z, key=lambda k: abs(z[k]))
    if abs(z[quien]) <= EMPUJE_Z:
        valor = {"mercado": "nadie", "sentido": None}
    else:
        valor = {"mercado": quien, "sentido": 1 if z[quien] > 0 else -1}
    return {"empuja": campo(valor | {"z_contado": round(z["contado"], 4), "z_futuros": round(z["futuros"], 4)},
                            ultima + timedelta(hours=1), fuente, abierta, EMPUJE_S)}


async def empuja(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    fin = abierta.astimezone(UTC).replace(minute=0, second=0, microsecond=0)  # las horas ya cerradas al abrir
    filas: list = []
    for k in range(EMPUJE_HORAS, 0, -EMPUJE_TRAMO):
        filas += await conn.fetch(EMPUJE_SQL, activo, abierta, fin - timedelta(hours=k), fin - timedelta(hours=max(k - EMPUJE_TRAMO, 0)))
    return empuje(filas, abierta)


async def volatilidad(conn: Any, simbolo: str, activo: str, abierta: datetime) -> dict:
    """La sigma de un dia, en %: raiz de la varianza realizada por dia con retornos de 5 min de los 7 dias anteriores. Es
    lo MEDIDO, no la prevision del estudio (T53, volatilidad_dia), que aun no esta en la base."""
    fuente = "ohlcv 5min: varianza realizada de los 7 días anteriores (medida, no prevista)"
    f = await conn.fetchrow(SIGMA_SQL, simbolo, abierta)
    esperadas = SIGMA_DIAS * 288
    if f["n"] < esperadas * SIGMA_MINIMO:
        return {"sigma_d": sin_dato(f"{f['n']} velas de 5 min seguidas de {esperadas}: hacen falta {math.ceil(esperadas * SIGMA_MINIMO)}", fuente)}
    if not f["suma"]:
        return {"sigma_d": sin_dato("el precio no se movió en 7 días: velas repetidas, no calma", fuente)}
    return {"sigma_d": campo(round(100 * math.sqrt(f["suma"] / f["n"] * 288), 6), f["ultima"] + timedelta(minutes=5), fuente,
                             abierta, SIGMA_S) | {"clase": SIGMA_CLASE}}


FUENTES: tuple[tuple[Callable[..., Awaitable[dict]], tuple[str, ...]], ...] = (
    (velas, ("precio",)), (cinta, ("contado", "futuros")),
    (derivados, ("oi_binance", "oi_bybit", "funding_binance", "funding_bybit")),
    (flujo, ("flujo",)), (libro, ("libro",)), (empuja, ("empuja",)), (volatilidad, ("sigma_d",)))


async def avisos(conn: Any, par: str, abierta: datetime, a_tiempo: bool) -> dict:
    fuente = "bot_evento: ráfagas que el bot dio en las 24 h anteriores"
    if not a_tiempo:
        return {"avisos_24h": sin_dato("el bot no estaba leyendo al abrir: los avisos de ese rato no se dieron", fuente)}
    filas = await conn.fetch(AVISOS_SQL, par, abierta)
    rafagas = [f for f in filas if f["tipo"] == "rafaga"]
    return {"avisos_24h": campo({"rafagas": len(rafagas), "arranques_del_bot": len(filas) - len(rafagas),
                                 "ultimas": [{"minuto": iso(f["minuto"]), "lado": f["lado"]} for f in rafagas[:5]]},
                                abierta, fuente, abierta)}


# --------------------------------------------------------------------------------------- lo que no sale de la base
def sesion(abierta: datetime) -> dict:
    """Los tramos del estudio (operaciones.sql): fin de semana UTC, la bolsa de Nueva York en SU hora (cambia con el
    horario de verano), madrugada de 06 a 12 UTC y el resto."""
    t, ny = abierta.astimezone(UTC), abierta.astimezone(NUEVA_YORK)
    minuto = ny.hour * 60 + ny.minute
    v = ("finde" if t.isoweekday() >= 6 else "eeuu" if 570 <= minuto < 960 else "madrugada" if 6 <= t.hour < 12 else "resto")
    return campo(v, abierta, "la hora de apertura", abierta)


def plan(lado: int, primera: dict | None, sigma: dict, abierta: datetime) -> dict:
    """Entrada, cantidad, stop y objetivo de la PRIMERA lectura del bot, si llego en LECTURA_S: mas tarde pudieron cambiar.
    Las distancias, en sigmas de un dia y con signo: negativa es un stop ya en ganancia o un objetivo ya pasado."""
    fuente = "la primera lectura de la posición"
    nada = lambda m: {k: sin_dato(m, fuente) for k in DEL_BOT}  # noqa: E731
    visto = finito((primera or {}).get("visto"))
    if visto is None:
        return nada("no se guardó la primera lectura")
    visto = utc(visto)
    if (visto - abierta).total_seconds() > LECTURA_S:
        return nada(f"la primera lectura llegó {(visto - abierta).total_seconds():.0f} s después de abrir: el stop pudo cambiar")
    entrada, cantidad = finito(primera.get("entrada")), finito(primera.get("cantidad"))
    if not entrada or not cantidad or entrada < 0 or cantidad < 0:
        return nada("la lectura no trae la entrada o la cantidad")
    if "stop" not in primera:
        return nada("la lectura que quedó no trae el stop")
    hora = max(visto, abierta)  # el reloj de la bolsa puede ir por delante: la lectura no es de antes de abrir
    c = lambda v: campo(v, hora, fuente, abierta) | {"edad_s": 0.0, "lectura_s": round((hora - abierta).total_seconds(), 3)}  # noqa: E731
    stop, objetivo = finito(primera.get("stop")), finito(primera.get("objetivo"))
    out = {"plan": c({"entrada": entrada, "cantidad": cantidad, "stop": stop, "objetivo": objetivo})}
    for nombre, precio, signo in (("stop", stop, -1), ("objetivo", objetivo, 1)):
        if precio is None:
            x = sin_dato(f"sin {nombre} puesto en la primera lectura", fuente)
        elif sigma["estado"] != "ok":
            x = sin_dato(f"sin sigma del día: {sigma['motivo']}", fuente)
        else:
            x = c(round(signo * lado * (precio - entrada) / entrada * 100 / sigma["valor"], 6))
        out[f"{nombre}_sigmas"] = x
    return out


# ------------------------------------------------------------------------------------------------------ el conjunto
async def contexto(conn: Any, posicion: str, primera: dict | None, ahora: datetime, abierta: datetime | None = None,
                   conocida: bool = True) -> tuple[dict, list[str]]:
    """({campo: {valor, hora, fuente, estado}}, fuentes que fallaron) de una vida, al corte de su apertura. Cada fuente va en
    su punto de guardado: una que falla no se lleva a las demas, sale sin_dato y quien llama decide si reintenta. Sin la
    apertura `conocida` no se pregunta nada: un contexto de otra hora no es el de la entrada."""
    par, lado, ms = partes(posicion)
    abierta, datos, fallos = abierta or utc(ms), {k: sin_calcular(m) for k, m in SIN_FUENTE.items()}, []
    if not conocida:
        datos = {k: datos.get(k) or sin_dato(NO_VISTA, "la apertura") for k in CAMPOS}
        return {k: v | {"registrada_en": iso(ahora)} for k, v in datos.items()}, []
    m = moneda(par)
    for fuente, campos in FUENTES:
        if m is None:
            datos |= {c: sin_dato("la base no sigue esta moneda", "catálogo") for c in campos}
            continue
        try:
            async with conn.transaction():
                datos |= await fuente(conn, *m, abierta)
        except asyncpg.PostgresError as e:  # solo la clase: el texto puede llevar valores
            fallos.append(fuente.__name__)
            datos |= {c: sin_dato(f"la consulta falló ({type(e).__name__})", fuente.__name__) for c in campos}
    visto = finito((primera or {}).get("visto"))
    a_tiempo = visto is not None and (utc(visto) - abierta).total_seconds() <= LECTURA_S
    try:
        async with conn.transaction():
            datos |= await avisos(conn, par, abierta, a_tiempo)
    except asyncpg.PostgresError as e:
        fallos.append("avisos")
        datos["avisos_24h"] = sin_dato(f"la consulta falló ({type(e).__name__})", "bot_evento")
    datos["sesion"] = sesion(abierta)
    datos |= plan(lado, primera, datos["sigma_d"], abierta)
    if (ahora - abierta).total_seconds() > TARDE_S:
        datos = {k: v | {"registrada_en": iso(ahora)} for k, v in datos.items()}
    return {k: datos[k] for k in CAMPOS}, fallos


def lee(datos: dict, nombre: str) -> dict:
    """Un campo de un contexto ya guardado, de cualquier version: el que no viene es sin_dato, nunca un KeyError."""
    c = datos.get(nombre)
    return c if isinstance(c, dict) and c.get("estado") in ESTADOS else sin_dato(NO_LO_TRAE, "el contexto guardado")


def horas(datos: dict) -> list[tuple[str, str]]:
    """(campo, hora) de cada insumo que lo declara: el contrato de app/entradas/foto.py horas_de_insumos."""
    return [(k, v["hora"]) for k, v in datos.items() if v.get("hora") is not None]


def faltas(datos: dict, abierta: datetime) -> list[str]:
    """Lo que incumple el contrato (vacio: vale). No lleva valores: puede ir a un registro."""
    malas = [f"falta {k}" for k in CAMPOS if k not in datos] + [f"sobra {k}" for k in datos if k not in CAMPOS]
    for k, v in datos.items():
        if v.get("estado") not in ESTADOS or not {"valor", "hora", "fuente", "estado"} <= set(v):
            malas.append(f"{k}: forma")
        elif v["estado"] in ("ok", "viejo"):
            if v["valor"] is None or v["hora"] is None or not v["fuente"]:
                malas.append(f"{k}: {v['estado']} sin valor, hora o fuente")
        elif v["valor"] is not None or not v.get("motivo"):
            malas.append(f"{k}: {v['estado']} con valor o sin motivo")
    for k, h in horas(datos):
        t, tope = instante(h), abierta + timedelta(seconds=LECTURA_S if k in DEL_BOT else 0)
        # la hora va redondeada al milisegundo, como la apertura
        if t is None or t > tope:
            malas.append(f"{k}: hora ilegible o posterior a la apertura")
    try:
        json.dumps(datos, allow_nan=False)
    except ValueError:
        malas.append("un número que no es finito")
    return malas
