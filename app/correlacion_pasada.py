"""T56-B · quién escribe correlacion_dia: una tarea que lanza cada pasada de coinalyze-daily (app/daily_agg.py, _corre).

Va AL LADO del ciclo diario y no dentro: ni lo espera, ni comparte su transacción, ni su fallo lo toca. Escribe los días UTC cerrados que
falten o estén cortos, de tramo en tramo, y poda lo que pasa de la retención. La ruta no la espera: hoy y ayer los saca de las velas."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

import asyncpg

from app.config import WS_SYMBOL_MAP
from app.datos import correlacion_dia as datos
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)
TRAMO = 31  # días por sentencia: la primera vez son 400


def tramos(dias: Sequence[date]) -> list[tuple[date, date]]:
    """Los días seguidos, juntos y de TRAMO en TRAMO: [(primero, último)]."""
    fuera: list[tuple[date, date]] = []
    for d in dias:
        if fuera and d - fuera[-1][1] == timedelta(days=1) and (d - fuera[-1][0]).days < TRAMO:
            fuera[-1] = (fuera[-1][0], d)
        else:
            fuera.append((d, d))
    return fuera


async def pasada(conn: asyncpg.Connection, ownership: ServiceOwnership | None = None, hoy: date | None = None) -> int:
    """Una vuelta; sin `hoy`, el día del reloj de la base. Cuántas filas se mandaron a guardar."""
    if hoy is None:
        ahora: datetime = await conn.fetchval("SELECT clock_timestamp()")
        hoy = ahora.astimezone(UTC).date()
    simbolos = {activo: s for s, activo in WS_SYMBOL_MAP.items()}
    n = 0
    for a, b in tramos(await datos.pendientes(conn, simbolos["BTC"], hoy)):
        filas = await datos.de_las_velas(conn, [simbolos[x] for x in ("BTC", "ETH", "SOL")], datetime.combine(a, time(), UTC),
                                          datetime.combine(b + timedelta(days=1), time(), UTC))
        async with fenced_transaction(conn, ownership):
            await datos.guarda(conn, [tuple(f[k] for k in ("dia", "a", "b", "corr", "beta", "n")) for f in filas])
        n += len(filas)
    async with fenced_transaction(conn, ownership):
        await datos.poda(conn, hoy)
    return n


async def vigila(pool: asyncpg.Pool, ownership: ServiceOwnership | None = None) -> None:
    """No lanza nunca, salvo su cancelación: un fallo se apunta y la pasada de la hora siguiente lo recoge."""
    try:
        async with pool.acquire() as conn:
            n = await pasada(conn, ownership)
        LOGGER.info("correlacion_pasada filas=%d", n)
    except ServiceOwnershipLost:
        LOGGER.warning("correlacion_parada reason=ownership_lost")
    except Exception:  # noqa: BLE001 - se apunta: el ciclo diario no paga por esta
        LOGGER.exception("correlacion_failed")


def lanza(anterior: asyncio.Task[None] | None, pool: asyncpg.Pool, ownership: ServiceOwnership | None) -> asyncio.Task[None]:
    """La tarea de esta pasada, o la anterior si aún no ha acabado: nunca dos."""
    if anterior is not None and not anterior.done():
        return anterior
    return asyncio.create_task(vigila(pool, ownership), name="correlacion")
