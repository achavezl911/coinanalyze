"""T33 · Cuanto se mueve el precio por cada millon de flujo neto: la lambda de Kyle, con futuros y spot por separado.

Es una REGLA DE LIQUIDEZ, no una senal: dice cuanto movimiento acompano al flujo, no hacia donde ira el precio (medido
antes: no lo predice). La cifra de /api/market-impact es un cociente de dos valores absolutos: estalla con poco flujo,
pierde el signo, mira un solo venue y no dice cuanto del movimiento explica el flujo. Aqui es la pendiente de una regresion.

Un bloque de 5 min vale si su hora tiene la marca de N1 (orderflow_minuto_hecha), los nueve venues tienen sus cinco
minutos oidos enteros y estan las cinco velas, ninguna en un hueco declarado. Lo que falta deja el bloque fuera: nunca es 0.
Un minuto oido entero (60 s) y sin operaciones si es flujo 0: eso esta medido."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import asyncpg

from app.config import get_settings
from app.data_gaps import declared_gap_windows
from app.orderflow import VENUES_CELDA, VENUES_SPOT
from app.orderflow_lectura import COINALYZE

BLOQUE = timedelta(minutes=5)
MINUTOS = 5
DIA = timedelta(days=1)
HORA = timedelta(hours=1)
BLOQUES_DIA = 288
MIN_PCT = 70  # de los bloques de 24 h; con menos no hay lambda, ni hoy ni en un dia de la comparacion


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








