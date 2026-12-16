"""Las escrituras de liquidations, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# app/ingest.py upsert_liquidations
UPSERT_SQL = """
        INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq)
        VALUES($1,$2,$3,$4,$5)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          long_liq=EXCLUDED.long_liq, short_liq=EXCLUDED.short_liq
        """

# app/daily_agg.py apply_retention
RETENCION_SQL = "DELETE FROM liquidations WHERE ts < now() - make_interval(days => $1)"


async def upsert(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    return await conn.executemany(UPSERT_SQL, records)


async def retencion(conn: asyncpg.Connection, hard_days: int) -> str:
    return await conn.execute(RETENCION_SQL, hard_days)
