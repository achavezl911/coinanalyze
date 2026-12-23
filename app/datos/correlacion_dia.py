"""T56-B · la correlación de cada día UTC entre los tres perpetuos: cómo se saca de las velas de 5 min y la tabla correlacion_dia.

Cada función recibe el conn del llamador y lanza UNA sentencia. La lógica, en app/correlacion.py y app/correlacion_pasada.py."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime

import asyncpg

RETENCION_DIAS = 400  # los 365 del percentil y algo más de un mes; una fila de más no entra en ninguna cuenta

# Por día UTC y pareja: la correlación de los retornos de 5 min, la pendiente de la segunda contra la primera, cuántos retornos
# hay en LAS DOS y la última vela que cuenta. $1, $2 y $3 son BTC, ETH y SOL; [$4, $5) son aperturas de vela. Un retorno pide su vela y
# la de cinco minutos antes, así que una vela que falta quita dos. corr() y regr_slope() dan NULL si una de las dos no se movió.
DIAS_SQL = """
WITH v AS (
  SELECT ts, max(close) FILTER (WHERE symbol = $1) AS a, max(close) FILTER (WHERE symbol = $2) AS b, max(close) FILTER (WHERE symbol = $3) AS c
    FROM ohlcv
   WHERE interval = '5min' AND symbol IN ($1, $2, $3) AND ts >= $4::timestamptz - interval '5 minutes' AND ts < $5
     AND ts = date_bin('5 minutes', ts, '2000-01-01 00:00:00+00')
   GROUP BY ts
), r AS (
  SELECT ts, CASE WHEN sigue THEN ln(a / a0) END AS a, CASE WHEN sigue THEN ln(b / b0) END AS b, CASE WHEN sigue THEN ln(c / c0) END AS c
    FROM (SELECT ts, a, b, c, lag(a) OVER w AS a0, lag(b) OVER w AS b0, lag(c) OVER w AS c0, lag(ts) OVER w = ts - interval '5 minutes' AS sigue
            FROM v WINDOW w AS (ORDER BY ts)) x
   WHERE ts >= $4
), d AS (
  SELECT (date_bin('1 day', ts, '2000-01-01 00:00:00+00') AT TIME ZONE 'UTC')::date AS dia,
         corr(b, a) AS r_ab, regr_slope(b, a) AS m_ab, regr_count(b, a)::int AS n_ab, max(ts) FILTER (WHERE a + b IS NOT NULL) AS u_ab,
         corr(c, a) AS r_ac, regr_slope(c, a) AS m_ac, regr_count(c, a)::int AS n_ac, max(ts) FILTER (WHERE a + c IS NOT NULL) AS u_ac,
         corr(c, b) AS r_bc, regr_slope(c, b) AS m_bc, regr_count(c, b)::int AS n_bc, max(ts) FILTER (WHERE b + c IS NOT NULL) AS u_bc
    FROM r GROUP BY 1
)
SELECT d.dia, p.a, p.b, p.corr, p.beta, p.n, p.ultima
  FROM d CROSS JOIN LATERAL (VALUES ('BTC', 'ETH', r_ab, m_ab, n_ab, u_ab), ('BTC', 'SOL', r_ac, m_ac, n_ac, u_ac),
                                    ('ETH', 'SOL', r_bc, m_bc, n_bc, u_bc)) AS p(a, b, corr, beta, n, ultima)
 WHERE p.n > 0
 ORDER BY 1, 2, 3
"""
# Los días cerrados que faltan o están cortos, desde la primera vela viva y sin pasar de la retención: tras una parada, lo no
# escrito; y lo corto, por si una recuperación trajo velas.
PENDIENTES_SQL = """
SELECT g.d::date AS dia
  FROM (SELECT min(ts) AS ts FROM ohlcv WHERE symbol = $1 AND interval = '5min') p
 CROSS JOIN LATERAL generate_series(greatest((p.ts AT TIME ZONE 'UTC')::date, $2::date - $3::int)::timestamp, ($2::date - 1)::timestamp,
                                    interval '1 day') AS g(d)
 WHERE (SELECT count(*) FROM correlacion_dia c WHERE c.dia = g.d::date AND c.n = 288) < 3
 ORDER BY 1
"""
GUARDA_SQL = """
INSERT INTO correlacion_dia (dia, a, b, corr, beta, n, escrita_en) VALUES ($1, $2, $3, $4, $5, $6, clock_timestamp())
ON CONFLICT (dia, a, b) DO UPDATE SET corr = EXCLUDED.corr, beta = EXCLUDED.beta, n = EXCLUDED.n, escrita_en = EXCLUDED.escrita_en
 WHERE EXCLUDED.n > correlacion_dia.n
"""
PODA_SQL = "DELETE FROM correlacion_dia WHERE dia < $1::date - $2::int"
LEE_SQL = "SELECT dia, a, b, corr, beta, n FROM correlacion_dia WHERE dia >= $1 AND dia < $2 ORDER BY dia"


async def de_las_velas(conn: asyncpg.Connection, simbolos: Sequence[str], desde: datetime, hasta: datetime) -> list[asyncpg.Record]:
    return await conn.fetch(DIAS_SQL, *simbolos, desde, hasta)


async def pendientes(conn: asyncpg.Connection, simbolo: str, hoy: date) -> list[date]:
    return [f["dia"] for f in await conn.fetch(PENDIENTES_SQL, simbolo, hoy, RETENCION_DIAS)]


async def guarda(conn: asyncpg.Connection, filas: Iterable[tuple]) -> None:
    await conn.executemany(GUARDA_SQL, filas)


async def poda(conn: asyncpg.Connection, hoy: date) -> str:
    return await conn.execute(PODA_SQL, hoy, RETENCION_DIAS)


async def lee(conn: asyncpg.Connection, desde: date, hasta: date) -> list[asyncpg.Record]:
    return await conn.fetch(LEE_SQL, desde, hasta)
