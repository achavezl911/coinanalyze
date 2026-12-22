"""Las escrituras de open_interest, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# app/ingest.py upsert_ohlc_metric: el texto que su f-string daba con table='open_interest', prefix='oi'.
UPSERT_SQL = """
        INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)
        VALUES($1,$2,$3,$4,$5,$6,$7)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          oi_open=EXCLUDED.oi_open,
          oi_high=EXCLUDED.oi_high,
          oi_low=EXCLUDED.oi_low,
          oi_close=EXCLUDED.oi_close
        """

# tools/archivo/repone_oi.py (L63-OI): solo lo que falta; lo que ya esta no se toca. Devuelve lo que inserto
REPONE_SQL = """
        INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)
        SELECT v.ts, v.symbol, '5min', v.o, v.h, v.l, v.c
          FROM unnest($1::timestamptz[],$2::text[],$3::float8[],$4::float8[],$5::float8[],$6::float8[]) AS v(ts,symbol,o,h,l,c)
        ON CONFLICT(symbol,interval,ts) DO NOTHING
        RETURNING symbol, ts
        """
# y su vuelta atras: solo la fila que sigue valiendo lo que se puso
QUITA_SQL = """
        DELETE FROM open_interest t
         USING unnest($1::timestamptz[],$2::text[],$3::float8[],$4::float8[],$5::float8[],$6::float8[]) AS v(ts,symbol,o,h,l,c)
         WHERE t.symbol=v.symbol AND t.interval='5min' AND t.ts=v.ts
           AND t.oi_open=v.o AND t.oi_high=v.h AND t.oi_low=v.l AND t.oi_close=v.c
        RETURNING t.symbol, t.ts
        """

# app/daily_agg.py apply_retention
RETENCION_SQL = "DELETE FROM open_interest WHERE ts < now() - make_interval(days => $1)"


async def upsert(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    return await conn.executemany(UPSERT_SQL, records)


async def repone(conn: asyncpg.Connection, filas: list[tuple[Any, ...]]) -> list[asyncpg.Record]:
    """(ts, symbol, oi_open, oi_high, oi_low, oi_close)."""
    return await conn.fetch(REPONE_SQL, *([f[i] for f in filas] for i in range(6)))


async def quita(conn: asyncpg.Connection, filas: list[tuple[Any, ...]]) -> list[asyncpg.Record]:
    return await conn.fetch(QUITA_SQL, *([f[i] for f in filas] for i in range(6)))


async def retencion(conn: asyncpg.Connection, hard_days: int) -> str:
    return await conn.execute(RETENCION_SQL, hard_days)
