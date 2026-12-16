"""Las escrituras de liquidations_realtime, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La transaccion, la lectura de lo que ya esta y las cuentas siguen en los llamadores. Solo stdlib y asyncpg: lo importa
tambien tools/archivo/restaura_liq.py.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# app/scalp_collector.py liquidation_writer (antes LIQUIDATION_INSERT_SQL)
INSERTA_SQL = """
INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price)
VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)
ON CONFLICT(exchange,event_id,ts) DO NOTHING
"""

# tools/archivo/restaura_liq.py restaura_dia (antes INSERTA_SQL, armado con COLUMNAS y TIPOS). Lo que ya esta se
# filtra ANTES con el NOT EXISTS: el disparador lo descartaria igual (RETURN NULL), pero la cuenta de insertadas tiene
# que salir de lo que se pidio insertar, no de lo que el disparador dejo pasar.
RESTAURA_SQL = (
    "WITH ins AS (INSERT INTO liquidations_realtime("
    "ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price) SELECT f.* FROM unnest("
    "$1::timestamptz[],$2::text[],$3::text[],$4::text[],$5::float8[],$6::float8[],$7::float8[],$8::text[],$9::float8[]"
    ") AS f(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price) WHERE NOT EXISTS (SELECT 1 FROM"
    " liquidations_realtime l WHERE l.exchange = f.exchange AND l.event_id = f.event_id) RETURNING 1)"
    " SELECT count(*) FROM ins"
)


async def inserta(conn: asyncpg.Connection, filas: list[tuple[Any, ...]]) -> Any:
    return await conn.executemany(INSERTA_SQL, filas)


async def restaura(conn: asyncpg.Connection, *columnas: list[Any]) -> int:
    """Una lista por columna, en el orden de la tabla. Devuelve las insertadas."""
    return await conn.fetchval(RESTAURA_SQL, *columnas)
