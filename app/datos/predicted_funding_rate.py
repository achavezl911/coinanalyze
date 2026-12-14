"""Las escrituras de predicted_funding_rate, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# app/ingest.py upsert_ohlc_metric: el texto que su f-string daba con table='predicted_funding_rate', prefix='pfr'.
UPSERT_SQL = """
        INSERT INTO predicted_funding_rate(ts,symbol,interval,pfr_open,pfr_high,pfr_low,pfr_close)
        VALUES($1,$2,$3,$4,$5,$6,$7)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          pfr_open=EXCLUDED.pfr_open,
          pfr_high=EXCLUDED.pfr_high,
          pfr_low=EXCLUDED.pfr_low,
          pfr_close=EXCLUDED.pfr_close
        """

# app/daily_agg.py apply_retention
RETENCION_SQL = "DELETE FROM predicted_funding_rate WHERE ts < now() - make_interval(days => $1)"


async def upsert(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    return await conn.executemany(UPSERT_SQL, records)


async def retencion(conn: asyncpg.Connection, hard_days: int) -> str:
    return await conn.execute(RETENCION_SQL, hard_days)
