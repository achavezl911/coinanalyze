"""L67 · LA REPOSICION DEL LIBRO, POR MINUTO: lo que se anade y lo que se quita a menos de 10 pb del precio.

La cuenta la lleva app/libro.py (LadoContado, Reposicion) con cada cambio que aplica; aqui solo se escribe, en su propia
tarea y en su propia transaccion: si esta tabla no acepta, las fotos, la cobertura y el latido siguen igual, y las filas
esperan en memoria (Almacen.reposicion, MINUTOS_TOPE minutos; pasados, se pierden las mas viejas).

Un minuto se escribe UNA vez, cerrado. En un relevo de procesos dentro del mismo minuto queda la fila del primero que lo
escribio, con sus segundos: las dos mitades no se suman, porque lo que paso entre ellas no lo vio nadie."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

import asyncpg

from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

if TYPE_CHECKING:
    from app.libro import Almacen

LOGGER = logging.getLogger(__name__)
PAUSA_S = 1.0
REINTENTO_S = 30.0

REPOSICION_SQL = """
INSERT INTO libro_reposicion(ts,venue,symbol,segundos,banda_entera,compra_cambios,venta_cambios,
                             compra_inicio,compra_fin,compra_anadido,compra_retirado,compra_entra,compra_sale,
                             venta_inicio,venta_fin,venta_anadido,venta_retirado,venta_entra,venta_sale)
SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::smallint[],$5::boolean[],$6::integer[],$7::integer[],
                     $8::numeric[],$9::numeric[],$10::numeric[],$11::numeric[],$12::numeric[],$13::numeric[],
                     $14::numeric[],$15::numeric[],$16::numeric[],$17::numeric[],$18::numeric[],$19::numeric[])
ON CONFLICT (ts,venue,symbol) DO NOTHING"""


async def escribe(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen) -> int:
    """Lo que haya en la cola, en una transaccion: entra entero o vuelve a la cola."""
    filas = alm.reposicion
    if not filas:
        return 0
    alm.reposicion = deque(maxlen=filas.maxlen)
    try:
        async with pool.acquire() as conn, fenced_transaction(conn, own):
            await conn.execute(REPOSICION_SQL, *map(list, zip(*sorted(filas, key=lambda f: f[:3]), strict=True)))
    except BaseException:
        alm.reposicion = deque([*filas, *alm.reposicion], maxlen=filas.maxlen)
        raise
    return len(filas)


async def poda(pool: asyncpg.Pool, own: ServiceOwnership | None, ahora: datetime, dias: int) -> None:
    """Tira las particiones diarias caducadas enteras, como app/libro_minuto.py."""
    async with pool.acquire() as conn, fenced_transaction(conn, own):
        await conn.fetchval("SELECT drop_expired_temporal_partitions('libro_reposicion', $1)", ahora - timedelta(days=dias))


async def escritor(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen, dias: int) -> None:
    podado: date | None = None
    while True:
        await asyncio.sleep(PAUSA_S)
        try:
            await escribe(pool, own, alm)
            ahora = datetime.now(UTC)
            if podado != ahora.date():
                await poda(pool, own, ahora, dias)
                podado = ahora.date()
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("libro_reposicion_fallo pendientes=%d", len(alm.reposicion))
            await asyncio.sleep(REINTENTO_S)
