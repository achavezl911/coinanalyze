"""T53-B y T53-C · las lecturas del panel de colas: el perfil horario de los 90 días anteriores (velas de 5 min), las σ que se han
pronosticado, para saber desde cuándo está el mercado en su tercil, y las 3 últimas horas minuto a minuto. No escribe nada.

El pronóstico de hoy y el motivo de que no lo haya los da app/rutas/volatilidad.py: aquí no se repiten."""

from __future__ import annotations

from datetime import date, datetime

import asyncpg

# Por clase de día y hora UTC: cuántas horas enteras (sus 12 retornos, el primero contra la última vela de la hora anterior) y la suma
# de sus varianzas. Una vela que falta se lleva su hora y, si era la última, también la siguiente: no se une el hueco con un salto.
PERFIL_SQL = """
SELECT extract(isodow FROM h.hora) >= 6 AS finde, extract(hour FROM h.hora)::int AS hora, count(*)::int AS n, sum(h.varianza) AS suma,
       (count(*) FILTER (WHERE h.hora >= ($2::date - 1)::timestamp))::int AS de_ayer
  FROM (SELECT date_trunc('hour', v.ts AT TIME ZONE 'UTC') AS hora, sum(power(ln(v.cierre / v.antes), 2)) AS varianza
          FROM (SELECT ts, close::float8 AS cierre, lag(close::float8) OVER w AS antes, lag(ts) OVER w AS ts_antes
                  FROM ohlcv
                 WHERE symbol = $1 AND interval = '5min' AND close > 0
                   AND ts >= ($2::date - 90)::timestamp AT TIME ZONE 'UTC' - interval '5 minutes'
                   AND ts < $2::date::timestamp AT TIME ZONE 'UTC'
                WINDOW w AS (ORDER BY ts)) v
         WHERE v.ts >= ($2::date - 90)::timestamp AT TIME ZONE 'UTC' AND v.ts_antes = v.ts - interval '5 minutes'
         GROUP BY 1 HAVING count(*) = 12) h
 GROUP BY 1, 2"""
SIGMAS_SQL = """
SELECT dia, sqrt(f[1]) AS sigma FROM volatilidad_pronostico
 WHERE symbol = $1 AND metodo = 'har' AND version = $2 AND dia <= $3 AND escrito <= $4
 ORDER BY dia DESC LIMIT 400"""
CIERRES_SQL = """
SELECT close::float8 AS cierre FROM ohlcv
 WHERE symbol = $1 AND interval = '1min' AND close > 0 AND ts >= $2::timestamptz - $3 * interval '1 minute' AND ts < $2 ORDER BY ts"""


async def horas(conn: asyncpg.Connection, symbol: str, hoy: date) -> tuple[dict[tuple[bool, int], tuple[int, float]], int]:
    """((fin de semana, hora UTC) -> (horas enteras, suma de sus varianzas) de los 90 días UTC anteriores a hoy, cuántas son de ayer)."""
    filas = await conn.fetch(PERFIL_SQL, symbol, hoy)
    return {(f["finde"], f["hora"]): (f["n"], f["suma"]) for f in filas}, sum(f["de_ayer"] for f in filas)


async def cierres(conn: asyncpg.Connection, symbol: str, hasta: datetime, minutos: int) -> list[float]:
    """Los cierres de 1 min de los `minutos` anteriores a `hasta`, en orden; los que falten, faltan."""
    return [f["cierre"] for f in await conn.fetch(CIERRES_SQL, symbol, hasta, minutos)]


async def sigmas(conn: asyncpg.Connection, symbol: str, version: str, hoy: date, ahora: datetime) -> list[tuple[date, float]]:
    """Las σ de un día pronosticadas hasta hoy, de la más nueva a la más vieja."""
    return [(f["dia"], f["sigma"]) for f in await conn.fetch(SIGMAS_SQL, symbol, version, hoy, ahora)]
