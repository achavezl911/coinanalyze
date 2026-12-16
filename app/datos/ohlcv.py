"""Las escrituras de ohlcv, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# ------------------------------------------------------------------------------------------------ app/ingest.py
UPSERT_SQL = """
        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,
          volume=EXCLUDED.volume, buy_volume=EXCLUDED.buy_volume,
          tx=EXCLUDED.tx, btx=EXCLUDED.btx
        """

# El unico eje que cambia entre la pasada viva y el barrido de recuperacion. Se elige de
# este diccionario y NUNCA se compone con texto de fuera: la consulta es una sola y por
# tanto la guarda de los cinco minutos es la MISMA para los dos caminos. Ese es el punto
# del diseno y no un detalle de estilo -- dos consultas serian dos guardas, y la segunda
# es la que algun dia se olvida.
_CONFLICTO_5M = {
    # Pasada viva: el bucket en curso cambia segun llegan minutos, asi que se reescribe.
    False: """ON CONFLICT(symbol,interval,ts) DO UPDATE SET
            open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,
            close=EXCLUDED.close, volume=EXCLUDED.volume,
            buy_volume=EXCLUDED.buy_volume, tx=EXCLUDED.tx, btx=EXCLUDED.btx""",
    # Barrido historico: lo cerrado ya no cambia. Reescribir 31473 filas cada hora con
    # los mismos valores solo produce tuplas muertas y WAL, y el thin pool del nodo no
    # tiene margen para eso (VFree 4.00 MiB el 2026-08-30).
    True: "ON CONFLICT(symbol,interval,ts) DO NOTHING",
}

# --------------------------------------------------------------------------------------------- app/daily_agg.py
# 'daily' no se purga a proposito: son 3 filas por dia y sostienen market_memory_2y.
RETENCION_SQL = (
    "DELETE FROM ohlcv WHERE "
    "(interval='1min' AND ts < now() - make_interval(days => $1)) OR "
    "(interval='5min' AND ts < now() - make_interval(days => $2)) OR "
    "(interval='4hour' AND ts < now() - make_interval(days => $2))"
)


async def upsert(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    return await conn.executemany(UPSERT_SQL, records)


async def rollup_5m(conn: asyncpg.Connection, symbols: list[str], start_ts: int, end_ts: int,
                    only_missing: bool) -> Any:
    """Velas de 5min a partir de las de 1min guardadas. Devuelve cuantas se insertaron o reescribieron."""
    return await conn.fetchval(
        f"""
        WITH bars AS (
          SELECT
            date_bin('5 minutes'::interval, ts, TIMESTAMPTZ '1970-01-01') AS bucket,
            symbol,
            (array_agg(open ORDER BY ts))[1] AS open,
            max(high) AS high,
            min(low) AS low,
            (array_agg(close ORDER BY ts DESC))[1] AS close,
            sum(volume) AS volume,
            sum(buy_volume) AS buy_volume,
            sum(tx)::bigint AS tx,
            sum(btx)::bigint AS btx
          FROM ohlcv
          WHERE interval = '1min'
            AND symbol = ANY($1::text[])
            AND ts >= to_timestamp($2)
            AND ts <= to_timestamp($3)
          GROUP BY bucket, symbol
          -- Una vela de 5 min exige sus 5 minutos. Sin esto se persistian velas de 2 o 3
          -- minutos (incluida la del bucket en curso) indistinguibles de una vela cerrada:
          -- menos volumen, menos rango y un delta que alimentaba ATR, estructura y perfiles.
          HAVING COUNT(*) = 5
        ), upserted AS (
          INSERT INTO ohlcv(
            ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx
          )
          SELECT bucket,symbol,'5min',open,high,low,close,volume,buy_volume,tx,btx
          FROM bars
          {_CONFLICTO_5M[only_missing]}
          RETURNING 1
        )
        SELECT count(*) FROM upserted
        """,
        symbols,
        start_ts,
        end_ts,
    )


async def retencion(conn: asyncpg.Connection, hard_days: int, htf_days: int) -> str:
    """1min a hard_days; 5min y 4hour a htf_days; daily nunca."""
    return await conn.execute(RETENCION_SQL, hard_days, htf_days)
