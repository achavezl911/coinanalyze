"""T24-A · las escrituras y lecturas de volatilidad_dia y volatilidad_pronostico (y las velas de 5 min de donde salen).

Cada función recibe el conn del llamador y lanza UNA sentencia. La lógica, en app/volatilidad.py y en quien llama. La hora
de lo escrito la pone la base (clock_timestamp()), nunca el llamador: «sellado antes» no puede depender de quien sella.
Los textos van enteros y literales: ARQUITECTURA/ lee de ellos las tablas."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import asyncpg

ULTIMA_VELA_SQL = "SELECT EXISTS (SELECT 1 FROM ohlcv WHERE symbol = $1 AND interval = '5min' AND ts = $2)"
# Los días cerrados que faltan o están cortos, desde la primera vela de 5 min viva: lo no escrito, tras una parada, y lo
# corto por si una recuperación trajo velas.
PENDIENTES_SQL = """
SELECT g.d::date AS dia
  FROM (SELECT min(ts) AS ts FROM ohlcv WHERE symbol = $1 AND interval = '5min') p
 CROSS JOIN LATERAL generate_series((p.ts AT TIME ZONE 'UTC')::date::timestamp, ($2::date - 1)::timestamp, interval '1 day') AS g(d)
  LEFT JOIN volatilidad_dia v ON v.symbol = $1 AND v.dia = g.d::date
 WHERE v.dia IS NULL OR v.retornos < 288
 ORDER BY 1"""
# Las velas de esos días y la última del día anterior a cada uno.
CIERRES_SQL = """
SELECT o.ts, o.close
  FROM unnest($2::date[]) AS u(d)
 CROSS JOIN LATERAL (SELECT ts, close FROM ohlcv
                      WHERE symbol = $1 AND interval = '5min'
                        AND ts >= (u.d::timestamp AT TIME ZONE 'UTC') - interval '5 minutes'
                        AND ts < (u.d + 1)::timestamp AT TIME ZONE 'UTC') o"""
# Solo crece: con más retornos que la guardada (una recuperación) la fila mejora; con los mismos o menos, ni se toca.
DIAS_SQL = """
INSERT INTO volatilidad_dia (symbol, dia, varianza, retornos, escrito)
SELECT $1, x.dia, x.varianza, x.retornos, clock_timestamp()
  FROM unnest($2::date[], $3::float8[], $4::smallint[]) AS x(dia, varianza, retornos)
ON CONFLICT (symbol, dia) DO UPDATE SET varianza = EXCLUDED.varianza, retornos = EXCLUDED.retornos, escrito = EXCLUDED.escrito
 WHERE EXCLUDED.retornos > volatilidad_dia.retornos
RETURNING dia"""
HISTORIA_SQL = "SELECT dia, varianza, retornos FROM volatilidad_dia WHERE symbol = $1 AND dia < $2 ORDER BY dia"
ENTRADA_SQL = "SELECT dia, varianza, retornos FROM volatilidad_dia WHERE symbol = $1 AND dia < $2 AND dia >= $2::date - 30 ORDER BY dia"
# Nunca se reescribe: el que llega segundo, a la vez o al día siguiente, no hace nada (y la tabla rechaza UPDATE y DELETE).
PRONOSTICO_SQL = """
INSERT INTO volatilidad_pronostico (symbol, dia, metodo, version, f, entrada_varianzas, entrada_retornos, estado_previo, escrito)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, clock_timestamp())
ON CONFLICT (symbol, dia, metodo, version) DO NOTHING
RETURNING tarde"""
DEL_DIA_SQL = """
SELECT f, entrada_retornos, escrito, tarde FROM volatilidad_pronostico
 WHERE symbol = $1 AND dia = $2 AND metodo = 'har' AND version = $3"""
# Los días que se puntúan: los tres métodos a tiempo y el día con sus 288 retornos. Los mismos días para los tres.
PUNTUABLES_SQL = """
SELECT p.dia, v.varianza, max(p.f[1]) FILTER (WHERE p.metodo = 'har') AS har,
       max(p.f[1]) FILTER (WHERE p.metodo = 'ayer') AS ayer, max(p.f[1]) FILTER (WHERE p.metodo = 'ewma') AS ewma
  FROM volatilidad_pronostico p
  JOIN volatilidad_dia v ON v.symbol = p.symbol AND v.dia = p.dia
 WHERE p.symbol = $1 AND p.dia < $2 AND NOT p.tarde AND v.retornos = 288 AND v.varianza > 0
   AND (p.metodo, p.version) IN (('har', $3::text), ('ayer', $4::text), ('ewma', $5::text))
 GROUP BY p.dia, v.varianza HAVING count(*) = 3
 ORDER BY p.dia"""


async def hay_vela(conn: asyncpg.Connection, symbol: str, ts: datetime) -> bool:
    return await conn.fetchval(ULTIMA_VELA_SQL, symbol, ts)


async def pendientes(conn: asyncpg.Connection, symbol: str, antes_de: date) -> list[date]:
    return [f["dia"] for f in await conn.fetch(PENDIENTES_SQL, symbol, antes_de)]


async def cierres(conn: asyncpg.Connection, symbol: str, dias: Sequence[date]) -> dict[datetime, float]:
    return {f["ts"]: f["close"] for f in await conn.fetch(CIERRES_SQL, symbol, list(dias))}


async def guarda_dias(conn: asyncpg.Connection, symbol: str, filas: Sequence[tuple[date, float, int]]) -> list[date]:
    """(día, varianza, retornos) -> los que de verdad se escribieron o mejoraron."""
    dias, varianzas, retornos = zip(*filas, strict=True)
    return [f["dia"] for f in await conn.fetch(DIAS_SQL, symbol, dias, varianzas, retornos)]


async def historia(conn: asyncpg.Connection, symbol: str, antes_de: date) -> list[Any]:
    return await conn.fetch(HISTORIA_SQL, symbol, antes_de)


async def entrada(conn: asyncpg.Connection, symbol: str, antes_de: date) -> list[Any]:
    """Los 30 días anteriores que tienen fila."""
    return await conn.fetch(ENTRADA_SQL, symbol, antes_de)


async def guarda_pronostico(
    conn: asyncpg.Connection, symbol: str, dia: date, metodo: str, version: str, f: Sequence[float],
    varianzas: Sequence[float | None], retornos: Sequence[int], estado_previo: float | None,
) -> bool | None:
    """None si ya había uno; si no, si se escribió tarde."""
    return await conn.fetchval(PRONOSTICO_SQL, symbol, dia, metodo, version, list(f), list(varianzas), list(retornos), estado_previo)


async def del_dia(conn: asyncpg.Connection, symbol: str, dia: date, version: str) -> Any:
    return await conn.fetchrow(DEL_DIA_SQL, symbol, dia, version)


async def puntuables(conn: asyncpg.Connection, symbol: str, antes_de: date, versiones: dict[str, str]) -> list[Any]:
    return await conn.fetch(PUNTUABLES_SQL, symbol, antes_de, versiones["har"], versiones["ayer"], versiones["ewma"])
