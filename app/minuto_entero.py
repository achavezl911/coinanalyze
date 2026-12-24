"""El minuto cerrado que un colector de operaciones dejo corto, o no escribio, rehecho con lo que oyo orderflow (CAP-4).

Dos procesos oyen las mismas operaciones de Binance y Bybit: app/scalp_collector.py (futuros, futures_trades_agg) o app/ws_collector.py
(contado, spot_trades_agg), y app/orderflow.py. Medido en la muestra del 2026-12-07 al 14: con los dos a 60 s sus volumenes son iguales
hasta el ultimo decimal, y de los minutos cortos de futuros de Binance orderflow tenia enteros 206 de cada 215.

QUIEN ESCRIBE. El colector dueno de la tabla, en una tarea suya, con su cerrojo de servicio y en una transaccion con testigo
(fenced_transaction): cada tabla sigue teniendo un solo proceso que la escribe (K130) y dos no se disputan una fila. De orderflow solo
se lee.

CUANDO. Cada CADA_S, los minutos de hace mas de FIRME_S, que ya nadie va a tocar: el colector escribe el suyo a M+185 s y tira las
operaciones de mas de 120 s. El que sigue en su memoria (una base caida los retiene) espera. Se busca en la base y no en la memoria: un
reinicio en medio no pierde ninguno. Despues la fila dice 60, y ni una rezagada ni el proceso que arranca detras la encogen: el WHERE
de sus escrituras no deja que una con menos segundos pise a una con mas.

QUE LO PRUEBA. orderflow_cobertura en 60 s y definitivo, tambien en el minuto de despues, y que sus celdas sumen las operaciones que
dice: van en la misma transaccion. El total del minuto (orderflow_minuto) es esa misma suma, pero se escribe una vez por hora, tarde para
esto. Las celdas y las operaciones salen de la misma memoria: cuadran tambien si a orderflow le faltan. Por eso se mira el de despues. Del
2026-12-17 al 21, de 219 minutos cortos de BTC en futuros de Binance que orderflow daba por enteros, a 9 les faltaba del 17 al 92 % del
volumen de la vela, y a los 9 les seguia uno que orderflow tenia cortado; otros 8 con el siguiente corto estaban bien y se quedan cortos.
Ese de despues tiene que traer alguna operacion, y el cero de una bolsa necesita que en ese minuto se oyera a otra moneda por la misma
conexion (CAP-8): el 2026-12-03 Bybit se quedo muda a las 21:22Z, y orderflow dio por enteros ese minuto (12.214 de 42.384 operaciones de BTC)
y el siguiente (0 de 65.397, y 0 de ETH y de SOL).
Si orderflow tampoco lo tiene entero no se toca nada, y si nosotros oimos mas que el (HOLGURA), tampoco: no se sabe cual de los dos falla.

LA CUENTA. Los dos sitios cuentan lo mismo, tambien en los futuros de Binance desde CAP-5 (aggTrade en los dos): es la de orderflow. Las
filas de los futuros de Binance de antes de CAP-5 cuentan ejecuciones sueltas, de 2 a 6 por operacion, y el dia que entra se rehacen minutos de
la hora anterior: ahi son las oidas y una mas. Asi es siempre mayor que la suma de las filas de 5 s cuando a esas les falta volumen, y con
eso CAP-3 usa el total del minuto y no las filas cortas.

LAS GRANDES. Se suman de la cinta de orderflow, operacion a operacion, con el umbral de NUESTRA columna, y solo si la cinta las trae todas.
Si no, en futuros se queda lo que oimos, que es una cota por abajo; al contado no se le toca: sus tres tramos suman el volumen, y daily_agg
guarda el de las institucionales.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.config import WS_SYMBOL_MAP
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)
CADA_S = 20.0
FIRME_S = 190.0  # los 60 del minuto, 125 de gracia y los 5 del volcado
MIRA_S = 3600.0  # lo de antes, con coin-op
HOLGURA = 1.001  # una operacion a caballo de dos minutos cae en uno o en otro segun la junte la bolsa: menos de esto
CORTA = 0.01  # CAP-6: un minuto de 60 s al que orderflow, entero, le saca mas de esto de su volumen es corto (CAP_DIF de K108)
MEDIANA_USD = 10_000.0  # el tramo medio del contado (ws_collector, Bucket.add)

Clave = tuple[str, datetime]  # (symbol de la tabla, minuto)
# Futuros: (ts, symbol, exchange, compra, venta, grandes de compra, grandes de venta, operaciones). Contado: la de spot_trades_agg.REPONE_SQL
Fila = tuple[Any, ...]


@dataclass(frozen=True)
class Mercado:
    tabla: str
    venues: dict[str, str]  # exchange de la tabla -> venue de orderflow


FUTUROS = Mercado("futures_trades_agg", {"binance": "binance_usdm", "bybit": "bybit_linear"})
CONTADO = Mercado("spot_trades_agg", {"binance": "binance_spot", "bybit": "bybit_spot"})


def entero_sql(c: str, d: str) -> str:
    """QUE PRUEBA a orderflow, en un solo sitio: `c` es la fila de orderflow_cobertura del minuto y `d` la del siguiente. La usan `busca`, la
    fila combinada de un mercado callado (`con_los_dos_enteros`), la suma de una sesion y K81 (`oido_sql`). Las operaciones contra el total las
    mira cada una con el suyo: las celdas o orderflow_minuto."""
    return f"{c}.segundos = 60 AND {c}.definitivo AND {d}.segundos = 60 AND {d}.definitivo AND {d}.operaciones > 0"


def oida_sql(c: str) -> str:
    """CAP-8 · el cero de `c` es de la moneda y no de la bolsa: en ese minuto, por la misma conexion, se oyo a otra."""
    monedas = ", ".join(f"'{m}'" for m in dict.fromkeys(WS_SYMBOL_MAP.values()))
    return (f"EXISTS (SELECT 1 FROM orderflow_cobertura o WHERE o.symbol IN ({monedas}) AND o.ts = {c}.ts AND o.venue = {c}.venue"
            " AND o.operaciones > 0)")


async def busca(conn: asyncpg.Connection, m: Mercado, activos: dict[str, str], desde: datetime, hasta: datetime) -> list[asyncpg.Record]:
    """Los minutos de [desde, hasta] que orderflow tiene enteros y aqui dicen menos de 60 s o no estan. Sin operaciones no hay fila que
    poner: esos solo salen si les falta la combinada.
    Las horas van tambien como limites de cada tabla, y las celdas se leen al final, solo las de los cortos: sin eso, con las 88.000 filas
    y las 37 particiones de produccion, leia futures_trades_agg entera y se compilaba (jit) en cada pasada, 0,3 s, o 3 s con plan generico."""
    return await conn.fetch(
        f"""
        WITH cortos AS MATERIALIZED (
          SELECT m.ts, s.symbol, s.activo, v.exchange, v.venue, c.operaciones, a.covered_seconds, a.buy_vol_usd, a.sell_vol_usd
            FROM generate_series($3::timestamptz, $4::timestamptz, interval '1 minute') AS m(ts)
           CROSS JOIN unnest($1::text[], $2::text[]) AS s(symbol, activo)
           CROSS JOIN unnest($5::text[], $6::text[]) AS v(exchange, venue)
            JOIN orderflow_cobertura c ON c.symbol = s.activo AND c.ts = m.ts AND c.venue = v.venue AND c.ts >= $3 AND c.ts <= $4
            JOIN orderflow_cobertura d ON d.symbol = s.activo AND d.ts = m.ts + interval '1 minute' AND d.venue = v.venue
                                      AND {entero_sql("c", "d")} AND d.ts > $3 AND d.ts <= $4::timestamptz + interval '1 minute'
            LEFT JOIN {m.tabla} a ON a.symbol = s.symbol AND a.exchange = v.exchange AND a.interval = '1min' AND a.ts = m.ts
                                 AND a.ts >= $3 AND a.ts <= $4
            LEFT JOIN {m.tabla} t ON t.symbol = s.symbol AND t.exchange = 'combined' AND t.interval = '1min' AND t.ts = m.ts
                                 AND t.ts >= $3 AND t.ts <= $4
           WHERE (a.ts IS NULL OR a.covered_seconds < 60) AND (c.operaciones > 0 OR t.covered_seconds IS DISTINCT FROM 60))
        SELECT a.ts, a.symbol, a.activo, a.exchange, a.venue, a.operaciones, a.covered_seconds,
               coalesce(a.buy_vol_usd, 0) AS compra, coalesce(a.sell_vol_usd, 0) AS venta,
               coalesce(o.compra, 0)::float8 AS of_compra, coalesce(o.venta, 0)::float8 AS of_venta
          FROM cortos a
         CROSS JOIN LATERAL (SELECT sum(x.compra_usd) AS compra, sum(x.venta_usd) AS venta, sum(x.compras + x.ventas) AS n
                               FROM orderflow_celda x WHERE x.symbol = a.activo AND x.ts = a.ts AND x.venue = a.venue) o
         WHERE coalesce(o.n, 0) = a.operaciones
         ORDER BY a.ts, a.symbol, a.exchange
        """,
        list(activos), list(activos.values()), desde, hasta, list(m.venues), list(m.venues.values()),
    )


def oido_sql(activo: str, m: Mercado, desde: str, hasta: str, podado: str | None = None) -> str:
    """CAP-6 · lo que orderflow oyo de cada minuto de [desde, hasta) y bolsa, en las horas que ya tiene sumadas: (ts, exchange, compra,
    venta, seg). `seg` es 60 solo si lo prueba `entero_sql`; el que dice 60 con el siguiente cortado, o sin el, oyo pero no se sabe cuanto: 59,
    como un minuto corto mas. 0 si no esta cerrado o su total no trae esas mismas operaciones.

    La poda se lleva a los ORDERFLOW_CELL_RETENTION_DAYS la fila de cobertura de los de 60 s, y deja para siempre las cortas y los huecos: un
    minuto de antes de `podado` con total, sin fila y sin un hueco abierto decia 60, y el siguiente se mira igual: con su total. Sin `podado`,
    sin fila no hay prueba. Las horas van como limite de cada tabla, como en `busca`."""
    bolsas, minuto = ", ".join(f"('{e}', '{v}')" for e, v in m.venues.items()), "interval '1 minute'"

    def hueco(ts: str) -> str:
        return f"""EXISTS (
                   SELECT 1 FROM data_gap g WHERE g.feed = 'orderflow' AND g.exchange = v.venue AND g.symbol = {activo}
                      AND g.status <> 'recovered' AND g.evidence_type <> 'queue_full'
                      AND g.start_ts < {ts} + {minuto} AND g.end_ts > {ts})"""

    sin_fila = f"""
              WHEN m.ts < {podado} AND c.ts IS NULL AND t.ts IS NOT NULL AND NOT {hueco("m.ts")}
              THEN CASE WHEN (d.segundos = 60 AND d.definitivo AND d.operaciones > 0 OR d.ts IS NULL AND EXISTS (
                     SELECT 1 FROM orderflow_minuto n WHERE n.symbol = {activo} AND n.ts = m.ts + {minuto} AND n.venue = v.venue))
                     AND NOT {hueco(f"m.ts + {minuto}")} THEN 60 ELSE 59 END""" if podado else ""
    return f"""
  SELECT m.ts, v.exchange, coalesce(t.compra_usd, 0)::float8 AS compra, coalesce(t.venta_usd, 0)::float8 AS venta,
         CASE WHEN c.definitivo AND c.operaciones = coalesce(t.compras + t.ventas, 0) AND (c.operaciones > 0 OR {oida_sql("c")})
              THEN CASE WHEN {entero_sql("c", "d")} THEN 60 ELSE least(c.segundos, 59) END{sin_fila} ELSE 0 END AS seg
    FROM generate_series({desde}::timestamptz, {hasta}::timestamptz - {minuto}, {minuto}) AS m(ts)
   CROSS JOIN (VALUES {bolsas}) AS v(exchange, venue)
    JOIN orderflow_minuto_hecha h ON h.symbol = {activo} AND h.ts = date_trunc('hour', m.ts, 'UTC')
    LEFT JOIN orderflow_minuto t ON t.symbol = {activo} AND t.ts = m.ts AND t.venue = v.venue AND t.ts >= {desde} AND t.ts < {hasta}
    LEFT JOIN orderflow_cobertura c ON c.symbol = {activo} AND c.ts = m.ts AND c.venue = v.venue AND c.ts >= {desde} AND c.ts < {hasta}
    LEFT JOIN orderflow_cobertura d ON d.symbol = {activo} AND d.ts = m.ts + {minuto} AND d.venue = v.venue
                                   AND d.ts > {desde} AND d.ts <= {hasta}
"""


def suma_de_sesion(pre: str, propias: str, activo: str, m: Mercado, desde: str, hasta: str, podado: str | None = None) -> str:
    """CAP-6 · las CTE de una sesion sumada minuto a minuto con las dos capturas: `{pre}_minutos` (ts, compra, venta, seg, de_orderflow),
    una fila por minuto con las dos bolsas. `propias` es la consulta de las filas del colector (ts, exchange, compra, venta, seg), con sus
    segundos entre 0 y 60; `activo`, `desde` y `hasta`, lo que pone cada una en la consulta de quien llama; `podado`, el de `oido_sql`.

    De cada bolsa y minuto vale la fila del colector si dice 60 s. Si es corta o no esta, lo de orderflow, si oyo mas que ella y no trae menos
    volumen (HOLGURA). Y la que dice 60 y es corta: orderflow tiene el minuto entero y le saca mas de CORTA de su volumen, sin que sea una
    operacion a caballo de dos minutos, que falta en uno y sobra en el de al lado (la regla de no_cuadran, en K108). `seg` es el menor de las
    dos bolsas: 60 menos `seg` es lo que no oyo ninguna de las dos capturas. Con la fila combinada en 60 s y sin nada que cambiar, es ella."""
    minuto = "interval '1 minute'"
    return f"""{pre}_filas AS MATERIALIZED ({propias}),
{pre}_of AS MATERIALIZED ({oido_sql(activo, m, desde, hasta, podado)}),
{pre}_juntas AS (
  SELECT ts, exchange, a.compra, a.venta, a.seg, o.compra AS of_compra, o.venta AS of_venta, coalesce(o.seg, 0) AS of_seg,
         CASE WHEN a.seg = 60 AND o.seg = 60 THEN o.compra - a.compra END AS dc,
         CASE WHEN a.seg = 60 AND o.seg = 60 THEN o.venta - a.venta END AS dv
    FROM (SELECT * FROM {pre}_filas WHERE exchange <> 'combined') a FULL JOIN {pre}_of o USING (ts, exchange)
),
{pre}_vecinos AS (
  SELECT j.*, {CORTA} * (of_compra + of_venta) AS tope,
         CASE WHEN lag(ts) OVER w = ts - {minuto} THEN lag(dc) OVER w END AS dc1,
         CASE WHEN lag(ts) OVER w = ts - {minuto} THEN lag(dv) OVER w END AS dv1,
         CASE WHEN lead(ts) OVER w = ts + {minuto} THEN lead(dc) OVER w END AS dc2,
         CASE WHEN lead(ts) OVER w = ts + {minuto} THEN lead(dv) OVER w END AS dv2
    FROM {pre}_juntas j WINDOW w AS (PARTITION BY exchange ORDER BY ts)
),
{pre}_cual AS (
  SELECT *, CASE WHEN seg IS NULL THEN of_seg > 0
                 WHEN seg < 60 THEN of_seg > seg AND compra <= of_compra * {HOLGURA} AND venta <= of_venta * {HOLGURA}
                 ELSE coalesce(dc + dv > tope, false)
                      AND NOT coalesce(abs(dc1) + abs(dv1) > tope / 2 AND abs(dc + dc1) + abs(dv + dv1) <= tope, false)
                      AND NOT coalesce(abs(dc2) + abs(dv2) > tope / 2 AND abs(dc + dc2) + abs(dv + dv2) <= tope, false) END AS de_of
    FROM {pre}_vecinos
),
{pre}_dos AS (
  SELECT ts, sum(CASE WHEN de_of THEN of_compra ELSE compra END) AS compra, sum(CASE WHEN de_of THEN of_venta ELSE venta END) AS venta,
         min(CASE WHEN de_of THEN of_seg ELSE seg END) AS seg, bool_or(de_of) AS de_of
    FROM {pre}_cual WHERE de_of OR seg IS NOT NULL GROUP BY ts HAVING count(*) = 2
),
{pre}_minutos AS (
  SELECT ts, CASE WHEN q.dos THEN d.compra ELSE c.compra END AS compra, CASE WHEN q.dos THEN d.venta ELSE c.venta END AS venta,
         CASE WHEN q.dos THEN d.seg ELSE c.seg END AS seg, q.dos AND d.de_of AS de_orderflow
    FROM {pre}_dos d FULL JOIN (SELECT * FROM {pre}_filas WHERE exchange = 'combined') c USING (ts)
   CROSS JOIN LATERAL (SELECT d.compra IS NOT NULL AND (c.seg IS NULL OR (d.seg >= c.seg AND (c.seg < 60 OR d.de_of))) AS dos) q
)"""


async def _tramos(conn: asyncpg.Connection, r: asyncpg.Record, umbral: float) -> asyncpg.Record | None:
    """Los tres tramos por tamano de la cinta de ese minuto, o None si no trae todas sus operaciones."""
    t = await conn.fetchrow(
        """
        SELECT count(*) AS n,
               coalesce(sum(usd) FILTER (WHERE compra AND usd::float8 >= $4), 0)::float8 AS grande_compra,
               coalesce(sum(usd) FILTER (WHERE NOT compra AND usd::float8 >= $4), 0)::float8 AS grande_venta,
               coalesce(sum(usd) FILTER (WHERE compra AND usd::float8 >= $5 AND usd::float8 < $4), 0)::float8 AS media_compra,
               coalesce(sum(usd) FILTER (WHERE NOT compra AND usd::float8 >= $5 AND usd::float8 < $4), 0)::float8 AS media_venta,
               coalesce(sum(usd) FILTER (WHERE compra AND usd::float8 < least($4, $5)), 0)::float8 AS menor_compra,
               coalesce(sum(usd) FILTER (WHERE NOT compra AND usd::float8 < least($4, $5)), 0)::float8 AS menor_venta
          FROM orderflow_cinta
         WHERE symbol = $1 AND venue = $2 AND ts >= $3 AND ts < $3::timestamptz + interval '1 minute'
        """,
        r["activo"], r["venue"], r["ts"], umbral, MEDIANA_USD,
    )
    return t if t["n"] == r["operaciones"] else None


async def _oido_en_futuros(conn: asyncpg.Connection, r: asyncpg.Record) -> tuple[Any, ...]:
    """(operaciones, compra, venta, grandes de compra, grandes de venta) que oimos ese minuto: lo mayor entre su fila y la suma de las
    de 5 s, que tras un reinicio guardan lo que oyeron los dos procesos."""
    return tuple(await conn.fetchrow(
        """
        SELECT greatest(a.n, r.n)::integer, greatest(a.compra, r.compra), greatest(a.venta, r.venta), greatest(a.gc, r.gc),
               greatest(a.gv, r.gv)
          FROM (SELECT coalesce(sum(trade_count), 0) AS n, coalesce(sum(buy_vol_usd), 0) AS compra, coalesce(sum(sell_vol_usd), 0) AS venta,
                       coalesce(sum(large_buy_usd), 0) AS gc, coalesce(sum(large_sell_usd), 0) AS gv
                  FROM futures_trades_agg WHERE symbol = $1 AND exchange = $2 AND interval = '1min' AND ts = $3) a,
               (SELECT coalesce(sum(trade_count), 0) AS n, coalesce(sum(buy_vol_usd), 0) AS compra, coalesce(sum(sell_vol_usd), 0) AS venta,
                       coalesce(sum(large_buy_usd), 0) AS gc, coalesce(sum(large_sell_usd), 0) AS gv
                  FROM futures_trades_realtime
                 WHERE symbol = $1 AND exchange = $2 AND ts >= $3 AND ts < $3::timestamptz + interval '1 minute') r
        """,
        r["symbol"], r["exchange"], r["ts"],
    ))


async def fila_de_futuros(conn: asyncpg.Connection, r: asyncpg.Record, umbral: float) -> Fila | None:
    """La fila entera de ese minuto, o None si oimos mas que orderflow."""
    oidas, compra, venta, g_compra, g_venta = await _oido_en_futuros(conn, r)
    if compra > r["of_compra"] * HOLGURA or venta > r["of_venta"] * HOLGURA:
        return None
    if (t := await _tramos(conn, r, umbral)) is not None:
        g_compra, g_venta = t["grande_compra"], t["grande_venta"]
    # `oidas` solo pasa de las de orderflow en lo escrito antes de CAP-5 (LA CUENTA)
    n = max(r["operaciones"], oidas + (r["of_compra"] + r["of_venta"] > (compra + venta) * (1 + 1e-9)))
    return r["ts"], r["symbol"], r["exchange"], r["of_compra"], r["of_venta"], g_compra, g_venta, n


async def fila_de_contado(conn: asyncpg.Connection, r: asyncpg.Record, umbral: float) -> Fila | None:
    """La fila entera de ese minuto (spot_trades_agg.REPONE_SQL), o None si oimos mas que orderflow o su cinta no trae todas."""
    if r["compra"] > r["of_compra"] * HOLGURA or r["venta"] > r["of_venta"] * HOLGURA or (t := await _tramos(conn, r, umbral)) is None:
        return None
    return (r["ts"], r["symbol"], r["exchange"], r["of_compra"], r["of_venta"], t["grande_compra"], t["grande_venta"],
            t["media_compra"], t["media_venta"], t["menor_compra"], t["menor_venta"], r["operaciones"])


async def con_los_dos_enteros(conn: asyncpg.Connection, m: Mercado, activos: dict[str, str], claves: list[Clave]) -> dict[Clave, list[str]]:
    """De esos minutos, los que tienen los dos mercados enteros: cada uno con su fila de 60, o sin fila y con orderflow probando que lo oyo
    entero y no opero nadie. Con cada minuto, los que callaron, que es lo que piden las sentencias de la fila combinada.
    Al callado se le pide la misma prueba que al que se rehace (CAP-8): aqui se le creia el 60 sin mirar el minuto de despues."""
    filas = await conn.fetch(
        f"""
        SELECT k.symbol, k.ts, coalesce(array_agg(v.exchange) FILTER (WHERE a.ts IS NULL), ARRAY[]::text[]) AS callados
          FROM unnest($1::text[], $2::text[], $3::timestamptz[]) AS k(symbol, activo, ts)
         CROSS JOIN unnest($4::text[], $5::text[]) AS v(exchange, venue)
          LEFT JOIN {m.tabla} a ON a.symbol = k.symbol AND a.exchange = v.exchange AND a.interval = '1min' AND a.ts = k.ts
          LEFT JOIN orderflow_cobertura c ON c.symbol = k.activo AND c.ts = k.ts AND c.venue = v.venue
          LEFT JOIN orderflow_cobertura d ON d.symbol = k.activo AND d.ts = k.ts + interval '1 minute' AND d.venue = v.venue
         GROUP BY k.symbol, k.ts
        HAVING bool_or(a.ts IS NOT NULL)
           AND bool_and(coalesce(CASE WHEN a.ts IS NULL THEN c.operaciones = 0 AND {entero_sql("c", "d")} AND {oida_sql("c")}
                                      ELSE a.covered_seconds = 60 END, false))
        """,
        [s for s, _ in claves], [activos[s] for s, _ in claves], [t for _, t in claves], list(m.venues), list(m.venues.values()),
    )
    return {(r["symbol"], r["ts"]): r["callados"] for r in filas}


async def filas_de(conn: asyncpg.Connection, m: Mercado, claves: list[Clave]) -> dict[tuple[str, str, str], str]:
    """(symbol, exchange, minuto en ISO) -> la fila entera, en JSON, de esos minutos: las de las dos bolsas y la combinada."""
    return {(f["symbol"], f["exchange"], f["ts"].isoformat()): f["fila"] for f in await conn.fetch(
        f"""SELECT a.symbol, a.exchange, a.ts, row_to_json(a)::text AS fila FROM {m.tabla} a
             WHERE a.interval = '1min' AND (a.symbol, a.ts) IN (SELECT * FROM unnest($1::text[], $2::timestamptz[]))""",
        [s for s, _ in claves], [t for _, t in claves])}


async def devuelve(conn: asyncpg.Connection, m: Mercado, claves: list[tuple[str, str, datetime]], filas: list[str]) -> None:
    """Solo para deshacer (scripts/sesiones_repone.py --deshace): esas claves (symbol, exchange, minuto) como estaban en la copia. Fuera
    lo que haya y dentro `filas`, enteras."""
    await conn.execute(
        f"""DELETE FROM {m.tabla} a USING unnest($1::text[], $2::text[], $3::timestamptz[]) AS k(symbol, exchange, ts)
             WHERE a.symbol = k.symbol AND a.exchange = k.exchange AND a.interval = '1min' AND a.ts = k.ts""",
        *([c[i] for c in claves] for i in range(3)))
    await conn.execute(f"INSERT INTO {m.tabla} SELECT f.* FROM json_populate_recordset(NULL::{m.tabla}, $1::json) f", f"[{','.join(filas)}]")


@dataclass
class Plan:
    filas: list[Fila] = field(default_factory=list)
    rehechos: list[asyncpg.Record] = field(default_factory=list)       # lo que habia de cada una de `filas`
    no: list[asyncpg.Record] = field(default_factory=list)             # las que orderflow tiene enteras y no se pueden rehacer
    tocados: set[Clave] = field(default_factory=set)


@dataclass
class Rehace:
    """La tarea de un colector. `umbral(symbol)`: el de su columna de grandes. `en_memoria()`: los minutos (symbol, segundos) que aun no ha
    escrito. `escribe(conn, filas)` y `combina(conn, callados)`: sus sentencias."""

    mercado: Mercado
    activos: dict[str, str]
    umbral: Callable[[str], float]
    en_memoria: Callable[[], Awaitable[set[tuple[str, int]]]]
    escribe: Callable[[asyncpg.Connection, list[Fila]], Awaitable[None]]
    combina: Callable[[asyncpg.Connection, dict[Clave, list[str]]], Awaitable[None]]
    dichos: dict[tuple[str, str, datetime], None] = field(default_factory=dict)  # los que no se pueden rehacer, dichos una vez

    async def mira(self, conn: asyncpg.Connection, desde: datetime, hasta: datetime) -> Plan:
        """Lo que se puede rehacer de los minutos [desde, hasta], los dos incluidos. No escribe."""
        plan = Plan()
        # Antes que la base: el minuto que ya no este en la memoria esta escrito, y se lee ya escrito.
        esperan = await self.en_memoria()
        for r in await busca(conn, self.mercado, self.activos, desde, hasta):
            symbol = r["symbol"]
            if (symbol, int(r["ts"].timestamp())) in esperan:
                continue
            if r["operaciones"] == 0 and r["covered_seconds"] is None:
                plan.tocados.add((symbol, r["ts"]))
                continue
            if self.mercado is FUTUROS:
                fila = await fila_de_futuros(conn, r, self.umbral(symbol))
            else:
                fila = await fila_de_contado(conn, r, self.umbral(symbol))
            if fila is not None:
                plan.filas.append(fila)
                plan.rehechos.append(r)
                plan.tocados.add((symbol, r["ts"]))
            else:
                plan.no.append(r)
        return plan

    async def pon(self, conn: asyncpg.Connection, plan: Plan) -> None:
        """Lo de `mira`, en la transaccion del llamador: las filas y, donde los dos mercados quedan enteros, la combinada."""
        if plan.filas:
            await self.escribe(conn, plan.filas)
        if plan.tocados and (enteros := await con_los_dos_enteros(conn, self.mercado, self.activos, sorted(plan.tocados))):
            await self.combina(conn, enteros)

    async def pasada(self, pool: asyncpg.Pool, ownership: ServiceOwnership | None, ahora: datetime | None = None) -> int:
        """Mira los minutos de la ultima hora y rehace los que puede, todos en una transaccion. Cuantos."""
        ultimo = ((ahora or datetime.now(UTC)) - timedelta(seconds=FIRME_S)).replace(second=0, microsecond=0)
        async with pool.acquire() as conn, fenced_transaction(conn, ownership):
            await conn.execute("SET LOCAL statement_timeout = '5s'")
            await conn.execute("SET LOCAL lock_timeout = '2s'")
            plan = await self.mira(conn, ultimo - timedelta(seconds=MIRA_S), ultimo)
            for r in plan.no:
                if (clave := (r["symbol"], r["exchange"], r["ts"])) not in self.dichos:
                    self.dichos[clave] = None
                    LOGGER.warning("minuto_sin_rehacer %s", self._dice(r))
            await self.pon(conn, plan)
        for r in plan.rehechos:
            LOGGER.info("minuto_rehecho %s", self._dice(r))
        while len(self.dichos) > 1000:
            del self.dichos[next(iter(self.dichos))]
        return len(plan.filas)

    def _dice(self, r: asyncpg.Record) -> str:
        teniamos = "sin fila" if r["covered_seconds"] is None else f"{r['covered_seconds']} s"
        return (f"tabla={self.mercado.tabla} {r['exchange']} {r['symbol']} {r['ts']:%m-%dT%H:%MZ}: {teniamos}, compra y venta "
                f"{r['compra']:.0f}/{r['venta']:.0f} USD; orderflow, entero, {r['of_compra']:.0f}/{r['of_venta']:.0f}")

    async def siempre(self, pool: asyncpg.Pool, ownership: ServiceOwnership | None) -> None:
        """Una pasada cada CADA_S. Lo que falle se dice y se reintenta en la siguiente: no puede parar la escucha."""
        while True:
            await asyncio.sleep(CADA_S)
            try:
                await self.pasada(pool, ownership)
            except ServiceOwnershipLost:
                raise
            except Exception:
                LOGGER.exception("minuto_rehecho_failed tabla=%s", self.mercado.tabla)
