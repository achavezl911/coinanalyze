"""Las escrituras de market_feed_health y market_feed_health_shard, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
fenced_transaction, el cerrojo y el orden shard -> agregado siguen en app/db.py; la lectura previa, en el colector.
"""

from __future__ import annotations

from datetime import datetime

import asyncpg

# ------------------------------------------------------------------------------------------------------- app/db.py
# mark_feed_connected
CONECTADO_SQL = """
        INSERT INTO market_feed_health(
          feed, exchange, status, healthy_since, updated_at, detail
        ) VALUES($1, $2, 'ok', now(), now(), $3)
        ON CONFLICT (feed, exchange) DO UPDATE
          SET status = 'ok',
              healthy_since = CASE
                WHEN market_feed_health.status = 'ok'
                  THEN market_feed_health.healthy_since
                ELSE now()
              END,
              updated_at = now(),
              detail = EXCLUDED.detail
        """

# _mark_feed_unhealthy
NO_SANO_SQL = """
        INSERT INTO market_feed_health(
          feed, exchange, status, last_loss_at, updated_at, detail
        ) VALUES($1, $2, $3, CASE WHEN $5 THEN now() END, now(), $4)
        ON CONFLICT (feed, exchange) DO UPDATE
          SET status = EXCLUDED.status,
              last_loss_at = CASE
                WHEN $5 THEN now()
                ELSE market_feed_health.last_loss_at
              END,
              updated_at = now(),
              detail = EXCLUDED.detail
        """

# _mark_feed_shard_health, primero el shard
SHARD_SQL = """
            INSERT INTO market_feed_health_shard(
              feed, exchange, shard_index, shard_count, status,
              healthy_since, last_loss_at, updated_at, detail
            ) VALUES(
              $1, $2, $3, $4, $5,
              CASE WHEN $5='ok' THEN now() END,
              CASE WHEN $7 THEN now() END,
              now(), $6
            )
            ON CONFLICT(feed, exchange, shard_index, shard_count) DO UPDATE SET
              status=EXCLUDED.status,
              healthy_since=CASE
                WHEN EXCLUDED.status='ok' AND market_feed_health_shard.status='ok'
                  THEN market_feed_health_shard.healthy_since
                WHEN EXCLUDED.status='ok' THEN now()
                ELSE market_feed_health_shard.healthy_since
              END,
              last_loss_at=CASE
                WHEN $7 THEN now()
                ELSE market_feed_health_shard.last_loss_at
              END,
              updated_at=now(),
              detail=EXCLUDED.detail
            """

# _mark_feed_shard_health, despues el agregado de los shards esperados
AGREGADO_SQL = """
            WITH aggregate AS (
              SELECT
                COUNT(*)::int AS observed_shards,
                bool_or(status='error') AS has_error,
                bool_or(status='degraded') AS has_degraded,
                bool_and(status='ok') AS all_ok,
                MAX(healthy_since) AS healthy_since,
                MAX(last_loss_at) AS last_loss_at,
                MIN(updated_at) AS updated_at,
                left(
                  string_agg(
                    'shard_' || shard_index || '=' || status || ':' || COALESCE(detail,''),
                    ';' ORDER BY shard_index
                  ),
                  500
                ) AS detail
              FROM market_feed_health_shard
              WHERE feed=$1 AND exchange=$2 AND shard_count=$3
                AND shard_index=ANY($4::integer[])
            )
            INSERT INTO market_feed_health(
              feed, exchange, status, healthy_since, last_loss_at, updated_at, detail
            )
            SELECT
              $1,
              $2,
              CASE
                WHEN has_error THEN 'error'
                WHEN observed_shards <> cardinality($4::integer[]) THEN 'degraded'
                WHEN has_degraded THEN 'degraded'
                ELSE 'ok'
              END,
              CASE
                WHEN observed_shards = cardinality($4::integer[]) AND all_ok
                  THEN healthy_since
              END,
              last_loss_at,
              COALESCE(updated_at, now()),
              CASE
                WHEN observed_shards <> cardinality($4::integer[])
                  THEN left(
                    'missing shard health: expected=' || cardinality($4::integer[]) ||
                    ',observed=' || observed_shards,
                    500
                  )
                ELSE detail
              END
            FROM aggregate
            ON CONFLICT(feed, exchange) DO UPDATE SET
              status=EXCLUDED.status,
              healthy_since=EXCLUDED.healthy_since,
              last_loss_at=EXCLUDED.last_loss_at,
              updated_at=EXCLUDED.updated_at,
              detail=EXCLUDED.detail
            """

# --------------------------------------------------------------- app/scalp_collector.py _restore_liquidation_heartbeat
LATIDO_SHARD_SQL = (
    "UPDATE market_feed_health_shard SET updated_at=$4 "
    "WHERE feed='liquidations' AND exchange=$1 AND shard_index=$2 AND shard_count=$3"
)

# el agregado es MIN(updated_at) de los shards esperados, como en _mark_feed_shard_health
LATIDO_AGREGADO_SQL = (
    "UPDATE market_feed_health SET updated_at=COALESCE(("
    "  SELECT MIN(updated_at) FROM market_feed_health_shard"
    "   WHERE feed='liquidations' AND exchange=$1 AND shard_count=$2 AND shard_index=ANY($3::integer[])"
    "), updated_at) WHERE feed='liquidations' AND exchange=$1"
)


async def conectado(conn: asyncpg.Connection, feed: str, exchange: str, detail: str | None) -> str:
    return await conn.execute(CONECTADO_SQL, feed, exchange, detail)


async def no_sano(
    conn: asyncpg.Connection, feed: str, exchange: str, status: str, detail: str | None, data_loss: bool
) -> str:
    return await conn.execute(NO_SANO_SQL, feed, exchange, status, detail, data_loss)


async def shard(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    shard_index: int,
    shard_count: int,
    status: str,
    detail: str | None,
    data_loss: bool,
) -> str:
    return await conn.execute(SHARD_SQL, feed, exchange, shard_index, shard_count, status, detail, data_loss)


async def agregado(
    conn: asyncpg.Connection, feed: str, exchange: str, shard_count: int, expected_shards: list[int]
) -> str:
    return await conn.execute(AGREGADO_SQL, feed, exchange, shard_count, expected_shards)


async def latido_shard(
    conn: asyncpg.Connection, exchange: str, shard_index: int, shard_count: int, healthy: datetime
) -> str:
    return await conn.execute(LATIDO_SHARD_SQL, exchange, shard_index, shard_count, healthy)


async def latido_agregado(conn: asyncpg.Connection, exchange: str, shard_count: int, shards: list[int]) -> str:
    return await conn.execute(LATIDO_AGREGADO_SQL, exchange, shard_count, shards)
