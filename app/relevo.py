"""El relevo entre repartos (Z2-11): lo que nadie escucho al pasar de N colectores a M queda declarado en data_gap.

app/db.py acquire_service_lock impide que dos repartos escriban a la vez; entre que el viejo suelta y el nuevo oye hay un
tramo sin nadie. Las liquidaciones lo declaran en su latido (app/scalp_collector.py declare_liquidation_silence). Aqui van
las operaciones, spot (ws) y futuros (scalp), en dos trozos seguidos: del ultimo dato guardado al arranque, antes de abrir
ningun websocket, y del arranque a la primera operacion oida de cada venue.

Solo con un relevo de verdad. Un arranque del MISMO reparto no declara nada, igual que antes de esta regla: su minuto a
medias lo dice covered_seconds. Los instantes son los de la base: un proceso con el reloj corrido no mueve el hueco.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import asyncpg

from app.data_gaps import record_event_stream_loss
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction
from app.sharding import symbol_shard

LOGGER = logging.getLogger(__name__)
VENUES = ("binance", "bybit")
MIRA_CADA_S = 1.0
MOTIVO = "relevo de reparto: nadie escucho este flujo entre el reparto anterior y el nuevo"

# Hasta donde llego lo guardado. Primero los cubos de 5 s, que se escriben al vuelo; si la retencion ya se los llevo, el
# ultimo minuto cerrado. Sin ninguno de los dos no hay inicio y no se inventa.
ULTIMO_SPOT_SQL = """
SELECT coalesce(
  (SELECT max(ts) + interval '5 seconds' FROM spot_trades_realtime WHERE symbol=$1 AND exchange=$2 AND ts <= now()),
  (SELECT max(ts) + interval '1 minute' FROM spot_trades_agg
    WHERE symbol=$1 AND exchange=$2 AND interval='1min' AND ts <= now()))"""
ULTIMO_FUTUROS_SQL = """
SELECT coalesce(
  (SELECT max(ts) + interval '5 seconds' FROM futures_trades_realtime WHERE symbol=$1 AND exchange=$2 AND ts <= now()),
  (SELECT max(ts) + interval '1 minute' FROM futures_trades_agg
    WHERE symbol=$1 AND exchange=$2 AND interval='1min' AND ts <= now()))"""


@dataclass(frozen=True)
class Flujo:
    servicio: str
    feed: str
    mercado: str
    ultimo_sql: str


SPOT = Flujo("ws", "spot_trades", "spot", ULTIMO_SPOT_SQL)
FUTUROS = Flujo("scalp", "futures_trades", "perpetual", ULTIMO_FUTUROS_SQL)


async def relevados(
    conn: asyncpg.Connection, servicio: str, symbols: Sequence[str], shard_index: int, shard_count: int
) -> tuple[str, ...]:
    """Los simbolos que tuvo otro reparto DESPUES del ultimo latido de este shard.

    El latido propio y no su adquisicion: si el proceso cae antes de latir, el arranque siguiente vuelve a verlo."""
    otros = await conn.fetch(
        "SELECT shard_index, shard_count, acquired_at FROM service_ownership WHERE service=$1 AND shard_count<>$2",
        servicio, shard_count)
    if not otros:
        return ()
    propio = await conn.fetchval(
        "SELECT updated_at FROM pipeline_heartbeat WHERE service=$1", f"{servicio}:{shard_index}/{shard_count}")
    return tuple(
        s for s in symbols
        if any(symbol_shard(s, f["shard_count"]) == f["shard_index"]
               and (propio is None or f["acquired_at"] > propio) for f in otros))


async def _declara(conn: asyncpg.Connection, flujo: Flujo, symbol: str, venue: str, desde: datetime,
                   hasta: datetime) -> None:
    await record_event_stream_loss(
        conn, feed=flujo.feed, exchange=venue, market=flujo.mercado, symbol=symbol, start=desde, end=hasta,
        evidence_type="collector_outage", detection_reason=MOTIVO, detection_source=f"{flujo.servicio}_collector.relevo")


async def declara(pool: asyncpg.Pool, own: ServiceOwnership, flujo: Flujo,
                  guardado_como: Mapping[str, str]) -> dict[tuple[str, str], datetime]:
    """Al arrancar, antes de escuchar. `guardado_como`: simbolo del reparto -> simbolo en su tabla.

    Devuelve hasta donde esta declarado cada (simbolo de la tabla, venue); vacio si no hay relevo."""
    pendientes: dict[tuple[str, str], datetime] = {}
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            for s in await relevados(conn, flujo.servicio, tuple(guardado_como), own.shard_index, own.shard_count):
                for venue in VENUES:
                    symbol = guardado_como[s]
                    desde = await conn.fetchval(flujo.ultimo_sql, symbol, venue)
                    if desde is None:
                        continue
                    ahora = await conn.fetchval("SELECT now()")
                    if desde < ahora:
                        await _declara(conn, flujo, symbol, venue, desde, ahora)
                    pendientes[(symbol, venue)] = max(desde, ahora)
    if pendientes:
        LOGGER.warning("relevo_declarado servicio=%s flujos=%d", flujo.servicio, len(pendientes))
    return pendientes


async def cierra(pool: asyncpg.Pool, own: ServiceOwnership, flujo: Flujo,
                 pendientes: dict[tuple[str, str], datetime], oido: Callable[[str], bool]) -> None:
    """Del arranque a la primera operacion oida de cada venue. Lo que no entra en la base se reintenta."""
    while pendientes:
        await asyncio.sleep(MIRA_CADA_S)
        listos = {k: desde for k, desde in pendientes.items() if oido(k[1])}
        if not listos:
            continue
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, own):
                    ahora = await conn.fetchval("SELECT now()")
                    for (symbol, venue), desde in listos.items():
                        if desde < ahora:
                            await _declara(conn, flujo, symbol, venue, desde, ahora)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("relevo_cierre_fallido servicio=%s", flujo.servicio)
            continue
        for k in listos:
            del pendientes[k]
