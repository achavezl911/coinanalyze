"""Las escrituras de bot_estado y bot_evento, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
Que hacer si la base falla sigue en los llamadores: el bot lo anota (CAUSA=BASE) y el vigia lo dice (CAUSA=VIGIA_BASE).
"""

from __future__ import annotations

from datetime import datetime

import asyncpg

# ------------------------------------------------------------------------------------------------- app/bot/servicio.py
# Bot.evento
EVENTO_SQL = (
    "INSERT INTO bot_evento (tipo, symbol, minuto, lado, clase, enviada, detalle)"
    " VALUES ($1, $2, to_timestamp($3::bigint * 60), $4, $5, $6, $7::jsonb) ON CONFLICT DO NOTHING"
)

# Bot.latido: sin cargar (o si lo guardado no es un objeto) no se escribe encima de las claves de GUARDADO
LATIDO_SQL = (
    "INSERT INTO bot_estado (clave, ts, estado) VALUES ('bot', now(), $1::jsonb)"
    " ON CONFLICT (clave) DO UPDATE SET ts = excluded.ts, estado = CASE WHEN $2 THEN excluded.estado"
    " WHEN jsonb_typeof(bot_estado.estado) <> 'object' THEN bot_estado.estado"
    " ELSE excluded.estado || (SELECT coalesce(jsonb_object_agg(k, v), '{}'::jsonb) FROM jsonb_each(bot_estado.estado) j(k, v)"
    " WHERE k = ANY($3::text[])) END"
)

# ---------------------------------------------------------------------------------------------------- app/bot/vigia.py
# pasada: cada aviso enviado
EVENTO_VIGIA_SQL = "INSERT INTO bot_evento (tipo, enviada, detalle) VALUES ('vigia', true, $1::jsonb)"

# pasada: su latido y lo que ve
ESTADO_VIGIA_SQL = (
    "INSERT INTO bot_estado (clave, ts, estado) VALUES ('vigia', $1, $2::jsonb)"
    " ON CONFLICT (clave) DO UPDATE SET ts = excluded.ts, estado = excluded.estado"
)


async def evento(
    conn: asyncpg.Connection,
    tipo: str,
    activo: str | None,
    minuto: int | None,
    lado: str | None,
    clase: str | None,
    enviada: bool,
    detalle: str,
) -> str:
    return await conn.execute(EVENTO_SQL, tipo, activo, minuto, lado, clase, enviada, detalle)


async def latido(conn: asyncpg.Connection, estado: str, cargado: bool, guardado: list[str]) -> str:
    return await conn.execute(LATIDO_SQL, estado, cargado, guardado)


async def evento_vigia(conn: asyncpg.Connection, detalle: str) -> str:
    return await conn.execute(EVENTO_VIGIA_SQL, detalle)


async def estado_vigia(conn: asyncpg.Connection, ts: datetime, estado: str) -> str:
    return await conn.execute(ESTADO_VIGIA_SQL, ts, estado)
