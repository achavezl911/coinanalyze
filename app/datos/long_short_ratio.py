"""Las escrituras de long_short_ratio, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# app/ingest.py upsert_long_short
UPSERT_SQL = """
        INSERT INTO long_short_ratio(ts,symbol,interval,long_pct,short_pct,ratio)
        VALUES($1,$2,$3,$4,$5,$6)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          long_pct=EXCLUDED.long_pct, short_pct=EXCLUDED.short_pct, ratio=EXCLUDED.ratio
        """

# app/daily_agg.py apply_retention
RETENCION_SQL = "DELETE FROM long_short_ratio WHERE ts < now() - make_interval(days => $1)"


async def upsert(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    return await conn.executemany(UPSERT_SQL, records)


async def quita(conn: asyncpg.Connection, claves: list[tuple[str, Any]]) -> Any:
    """tools/archivo/repone_velas.py --deshace: los que puso la reposicion, (symbol, ts)."""
    return await conn.executemany("DELETE FROM long_short_ratio WHERE symbol=$1 AND interval='5min' AND ts=$2", claves)


async def cerrojo(conn: asyncpg.Connection) -> None:
    """Como el de ohlcv."""
    await conn.execute("LOCK TABLE long_short_ratio IN SHARE ROW EXCLUSIVE MODE")


async def retencion(conn: asyncpg.Connection, hard_days: int) -> str:
    return await conn.execute(RETENCION_SQL, hard_days)
