"""El interes abierto en MONEDAS: la unica cuenta de su cambio (PAN-2).

`open_interest` y `oi_bybit` guardan USD: los contratos de la barra por UN precio, el ultimo de la barra (la formula medida esta
en app/data_gaps.py, L62). Un cambio de esos USD lleva dentro el cambio del precio: con el precio +6 % y los mismos contratos, el
interes abierto «subia» un 6 % y la pantalla lo contaba como posiciones nuevas. Aqui se divide cada cifra por el precio de SU barra
y se compara lo que queda, que son contratos.

Medido (18 de agosto a 10 de diciembre de 2026, Binance, contra las monedas que publica la bolsa cada 5 min): el nivel difiere
0,03-8 puntos basicos de mediana segun el mes. El precio es el cierre de la vela de 5 min de la misma hora: en las unas 102.000 barras
que tienen las dos velas, es el mismo que el del ultimo minuto.

Las dos escrituras de la cuenta, SQL y Python, hacen las mismas operaciones en el mismo orden y dan el mismo flotante. Sin el precio
de la barra no hay monedas y no hay cambio: None, nunca el cambio en USD, nunca 0 y nunca una direccion.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

import asyncpg


def _finito(valor: object) -> float | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def monedas(oi_usd: object, precio: object) -> float | None:
    """El interes abierto de una barra en monedas: sus USD entre el ultimo precio de ESA barra."""
    usd, px = _finito(oi_usd), _finito(precio)
    if usd is None or px is None or usd < 0 or px <= 0:
        return None
    return usd / px


def cambio_pct(antes: float | None, ahora: float | None) -> float | None:
    """El % de cambio entre dos cantidades en monedas. Sin una de las dos, o partiendo de 0, no hay porcentaje."""
    if antes is None or ahora is None or antes <= 0:
        return None
    return (ahora / antes - 1) * 100


def cambio_de_sesion(antes: Mapping[str, Any] | None, sesion: Mapping[str, Any]) -> float | None:
    """El % de cambio de una sesion diaria: de su cierre anterior al suyo, cada uno entre el precio de cierre de su sesion.

    No sale de la apertura guardada: `oi_open` lleva el precio del FINAL de la primera barra, que la fila no tiene, y con `price_open`
    en su lugar el signo salia al reves en 5-10 de cada 100 sesiones. Con el cierre anterior, en ninguna de 336. Si la sesion de la
    vispera no esta, no hay cambio: la de mas atras es otra ventana.
    """
    if antes is None or sesion["session_date"] - antes["session_date"] != timedelta(days=1):
        return None
    return cambio_pct(monedas(antes["oi_close"], antes["price_close"]), monedas(sesion["oi_close"], sesion["price_close"]))


def monedas_sql(oi_usd: str, precio: str) -> str:
    """`monedas` en SQL. En Postgres NaN es mayor que Infinity: los dos topes dejan fuera los dos."""
    return (f"(CASE WHEN {oi_usd} >= 0 AND {oi_usd} < 'Infinity' AND {precio} > 0 AND {precio} < 'Infinity'"
            f" THEN {oi_usd} / {precio} END)")


def cambio_pct_sql(antes: str, ahora: str) -> str:
    """`cambio_pct` en SQL."""
    return f"(CASE WHEN {antes} > 0 THEN ({ahora} / {antes} - 1) * 100 END)"


def precio_de_barra_sql(barra: str) -> str:
    """El ultimo precio de una barra de 5 min de interes abierto (`barra` es su alias): el cierre de la vela de la misma hora."""
    return f"(SELECT v.close FROM ohlcv v WHERE v.symbol={barra}.symbol AND v.interval='5min' AND v.ts={barra}.ts)"


async def cambio_de_ventana(
    conn: asyncpg.Connection, symbol: str, seconds: int, corte: datetime, cadencia: timedelta, edad_maxima: timedelta
) -> float | None:
    """El % de cambio, en monedas, entre la ultima barra CERRADA de Binance y la de `seconds` antes.

    L6 (Z3-09): la actual es la ultima cerrada (ts es el inicio: ts + cadencia <= corte) y con edad <= edad_maxima, el borde
    incluido. La referencia cae en (cur.ts-ventana-cadencia, cur.ts-ventana]: en la rejilla de 5 min, solo la exacta. Si falta
    alguna, o el precio de alguna: None, nunca 0 ni la de mas atras.
    """
    cur, ago = monedas_sql("cur.oi_close", "cur.precio"), monedas_sql("ago.oi_close", "ago.precio")
    valor = await conn.fetchval(
        f"""
        WITH cur AS (
          SELECT oi.ts,oi.oi_close,{precio_de_barra_sql("oi")} AS precio
          FROM open_interest oi WHERE oi.symbol=$1 AND oi.interval='5min'
            AND oi.ts <= $3::timestamptz-$4::interval AND oi.ts >= $3::timestamptz-$5::interval
          ORDER BY oi.ts DESC LIMIT 1
        ), ago AS (
          SELECT oi.oi_close,{precio_de_barra_sql("oi")} AS precio
          FROM open_interest oi,cur WHERE oi.symbol=$1 AND oi.interval='5min'
            AND oi.ts <= cur.ts-($2::int*interval '1 second') AND oi.ts > cur.ts-($2::int*interval '1 second')-$4::interval
          ORDER BY oi.ts DESC LIMIT 1
        )
        SELECT {cambio_pct_sql(ago, cur)}
        FROM cur LEFT JOIN ago ON true
        """,
        symbol, seconds, corte, cadencia, edad_maxima,
    )
    return _finito(valor)
