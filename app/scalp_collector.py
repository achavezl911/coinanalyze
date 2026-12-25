from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import websockets
from websockets.exceptions import ConnectionClosed

from app import conexiones, minuto_entero, relevo
from app import escucha as oido
from app.config import (
    FUTURES_PAIR_MAP,
    LARGE_TRADE_THRESHOLD_MAP,
    PAIR_SYMBOL_MAP,
    WS_SYMBOL_MAP,
    get_settings,
)
from app.data_gaps import record_event_stream_loss
from app.datos import data_gap as DG
from app.datos import liquidations_realtime as LR
from app.datos import market_feed_health as MFH
from app.db import (
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat,
    heartbeat_shard,
    mark_feed_shard_connected,
    mark_feed_shard_degraded,
    mark_feed_shard_error,
    monitor_service_lock,
    piezas_enteras,
)
from app.escucha import (
    APERTURAS_OPERACIONES,
    APERTURAS_OTRAS,
    Callados,
    Escucha,
    Reintento,
    Totales,
    mensajes,
)
from app.guardian import Guardian, base_contesta
from app.libro_local import BookStats, BookStore, LibrosTarde, now_ms
from app.logging_setup import configure_logging
from app.partitioning import apply_temporal_retention
from app.scalp_logic import compute_scalp_summary, scalp_context
from app.sharding import assigned_symbols, symbol_shard
from app.signal_ledger import persist_signal_observations
from app.signal_outcomes import materialize_due_signal_outcomes
from app.signal_visibility import CertificationCursor, aviso_de_atraso, run_certification_cycle

LOGGER = logging.getLogger(__name__)
SETTINGS = get_settings()
configure_logging(SETTINGS.LOG_LEVEL)
ACTIVE_SYMBOLS = assigned_symbols(
    tuple(SETTINGS.SYMBOLS),
    SETTINGS.COLLECTOR_SHARD_INDEX,
    SETTINGS.COLLECTOR_SHARD_COUNT,
)
ACTIVE_SYMBOL_SET = frozenset(ACTIVE_SYMBOLS)
LIQUIDATION_HEALTH_SHARDS = tuple(
    shard_index
    for shard_index in range(SETTINGS.COLLECTOR_SHARD_COUNT)
    if assigned_symbols(
        tuple(SETTINGS.SYMBOLS),
        shard_index,
        SETTINGS.COLLECTOR_SHARD_COUNT,
    )
)

BINANCE_STREAM_BASE = "wss://fstream.binance.com/stream?streams="
BINANCE_MARKET_STREAM_BASE = "wss://fstream.binance.com/market/stream?streams="
BYBIT_LINEAR_WS = "wss://stream.bybit.com/v5/public/linear"
MAX_NOTIONAL_USD = 10_000_000_000.0
LARGE_TRADE_THRESHOLD = LARGE_TRADE_THRESHOLD_MAP
REALTIME_MAX_EVENT_AGE_SECONDS = 15.0
LATE_TRADE_GRACE_SECONDS = 125.0
TRADESTORE_DROPPED_BUCKETS = 0
TRADESTORE_DROPPED_TRADES = 0
BINANCE_BOOK_STALE_TOTAL = 0
BINANCE_BOOK_RECONNECT_TOTAL = 0
WS_RECONNECT_INITIAL_SECONDS = 5.0
WS_RECONNECT_MAX_SECONDS = 60.0
# CAP-5 · la conexion de las operaciones de Binance sin un solo mensaje en esto se corta. Medido en la muestra del 2026-12-14: lo mas que
# callan las tres monedas a la vez en una hora de cinta es 1,1 s, y en 12 h no hay 5 s sin ninguna operacion. Una que conecta y no
# entrega nada -la trampa del 10-17: aggTrade por /stream- se ve asi en medio minuto, y no pasa por silencio del mercado. Solo cuenta mientras
# el libro, que va por la otra conexion, siga llegando (_libro_quieto).
BINANCE_CALLADA_S = 30.0

class BookResyncRequired(RuntimeError):
    pass


def floor_ts_seconds(event_ms: int, bucket_seconds: int) -> int:
    return (event_ms // (bucket_seconds * 1000)) * bucket_seconds


def precio_ejecutado(valor: object) -> float | None:
    """La `ap` del forceOrder de binance como precio de ejecucion: None si falta, no es un numero finito o no es > 0
    (una orden sin llenar trae "0")."""
    try:
        precio = float(valor)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return precio if math.isfinite(precio) and 0 < precio <= 10_000_000 else None


def valid_trade(price_raw: object, qty_raw: object, ts_raw: object) -> tuple[float, float, int] | None:
    try:
        price = float(price_raw)  # type: ignore[arg-type]
        qty = float(qty_raw)  # type: ignore[arg-type]
        ts_ms = int(ts_raw)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(price) or not math.isfinite(qty) or price <= 0 or qty <= 0:
        return None
    if price > 10_000_000 or qty > 100_000_000 or price * qty > MAX_NOTIONAL_USD:
        return None
    current = now_ms()
    if not oido.a_tiempo(ts_ms, current):
        return None
    return price, qty, ts_ms


def admite_desde_ms() -> int:
    """El primer event_ms que el tiempo real admite ahora mismo.

    Es la UNICA frontera del plazo de llegada: con ella una ventana de 5 s sale -basta con que una suya llegue a tiempo- y
    `_retira_cerradas_locked` la aparta. Las demas de esa ventana entran por tarde que lleguen (`_ventana_locked`, L73T-N6).
    """
    return int((time.time() - REALTIME_MAX_EVENT_AGE_SECONDS) * 1000)


@dataclass
class TradeBucket:
    buy_vol_usd: float = 0.0
    sell_vol_usd: float = 0.0
    large_buy_usd: float = 0.0
    large_sell_usd: float = 0.0
    trade_count: int = 0
    last_px: float = 0.0
    last_event_ms: int = 0
    revision: int = 0
    confirmada: int = -1  # la ultima revision que la base confirmo; -1: ninguna

    def add(self, usd_value: float, is_buy: bool, price: float, event_ms: int, large_threshold: float) -> None:
        if is_buy:
            self.buy_vol_usd += usd_value
            if usd_value >= large_threshold:
                self.large_buy_usd += usd_value
        else:
            self.sell_vol_usd += usd_value
            if usd_value >= large_threshold:
                self.large_sell_usd += usd_value
        if event_ms >= self.last_event_ms:
            self.last_event_ms = event_ms
            self.last_px = price
        self.trade_count += 1
        self.revision += 1


class TradeStore:
    def __init__(self) -> None:
        self.realtime: dict[tuple[str, str, int], TradeBucket] = {}
        self.minute: dict[tuple[str, str, int], TradeBucket] = {}
        # Ventanas de 5 s que no se escriben ahora: las ya escritas, por si les llega algo tarde, y las que solo tienen tardias (CAP-1).
        self._aparte: dict[tuple[str, str, int], TradeBucket] = {}
        self._mas_vieja = math.inf  # el inicio mas antiguo de las dos memorias en la ultima `_prune_locked`
        self.totales = {"realtime": Totales(5), "minute": Totales(60)}  # que ventanas entran en el total de los dos (COMB1)
        self.lock = asyncio.Lock()

    async def add(self, symbol: str, exchange: str, event_ms: int, price: float, qty: float, is_buy: bool) -> None:
        usd_value = price * qty
        rt_ts = floor_ts_seconds(event_ms, 5)
        minute_ts = floor_ts_seconds(event_ms, 60)
        async with self.lock:
            abre = False
            minuto = self.minute.get((symbol, exchange, minute_ts))
            if minuto is None:
                abre = True
                minuto = self.minute[(symbol, exchange, minute_ts)] = TradeBucket()
            minuto.add(usd_value, is_buy, price, event_ms, LARGE_TRADE_THRESHOLD[symbol])
            ventana = self.realtime.get((symbol, exchange, rt_ts))
            if ventana is None:
                ventana, sale = self._ventana_locked((symbol, exchange, rt_ts), event_ms)
                abre = abre or sale
            ventana.add(usd_value, is_buy, price, event_ms, LARGE_TRADE_THRESHOLD[symbol])
            if abre or self._mas_vieja < int(time.time()) - SETTINGS.TRADESTORE_MAX_BUCKET_MINUTES * 60:
                self._prune_locked()

    def _ventana_locked(self, clave: tuple[str, str, int], event_ms: int) -> tuple[TradeBucket, bool]:
        """La ventana de 5 s de una operacion cuando no esta entre las que se escriben, y si desde ahora lo esta.

        Sale si la operacion llega en su plazo. Y si no, tambien cuando la ventana ya tiene fila, o su mercado entro en el total como
        cero: lo escrito era corto, y el volcado siguiente lo rehace entero (L73T-N6). Si no, lo suyo se guarda aparte: con que una
        llegue a tiempo, la fila sale con todas."""
        aparte = self._aparte.pop(clave, None)
        if event_ms >= admite_desde_ms() or (aparte is not None and aparte.confirmada >= 0) or self.totales["realtime"].fue_cero(clave):
            self._retira_cerradas_locked()
            ventana = self.realtime[clave] = TradeBucket() if aparte is None else aparte
            return ventana, True
        self.totales["realtime"].fuera(clave)
        ventana = self._aparte[clave] = TradeBucket() if aparte is None else aparte
        return ventana, False

    def _retira_cerradas_locked(self) -> None:
        """Aparta las ventanas de 5 s cerradas hace mas del plazo y cuya ultima revision esta confirmada, y olvida las apartadas a las que
        ya no puede llegarles nada (escucha.ATRASO_MAX_MS, con la gracia de los minutos).

        Mientras una operacion suya siga siendo admisible, el acumulador se queda aunque ya este escrito: la siguiente
        se suma al total y no a un acumulador vacio (Z2-07). Por (simbolo, venue) hay a lo sumo 4 ventanas dentro del
        plazo, las que empiezan en (ahora-20 s, ahora], y las cerradas que esperan su ultimo volcado; si la base no
        contesta, estas llegan al tope de siempre (TRADESTORE_MAX_BUCKET_MINUTES y TRADESTORE_MAX_BUCKETS_PER_KEY).
        Se llama al abrir una ventana, que es cuando la memoria crece, y en cada volcado; no en cada operacion. Las apartadas
        no las recorre nadie: son unas 30 por (simbolo, venue), en el orden en que se apartaron.
        """
        admite = admite_desde_ms()
        for key in [
            k for k, b in self.realtime.items() if (k[2] + 5) * 1000 <= admite and b.revision == b.confirmada
        ]:
            self._aparte[key] = self.realtime.pop(key)
        while self._aparte and (key := next(iter(self._aparte)))[2] + 5 <= admite / 1000 - LATE_TRADE_GRACE_SECONDS:
            del self._aparte[key]

    def _prune_locked(self) -> None:
        """Olvida lo que pasa de los dos topes: la edad (TRADESTORE_MAX_BUCKET_MINUTES) y las ventanas por clave.

        Recorre las ventanas abiertas, asi que `add` no la llama en cada operacion (L31): solo cuando puede quitar algo.
        El tope por clave no se pasa sin abrir una ventana, y la edad no se cumple antes que la de la mas vieja, que se
        apunta aqui. Entre dos llamadas las ventanas solo se van: `_mas_vieja` puede quedarse corta (una llamada de mas,
        que no quita nada) y nunca larga. Lo que se olvida, y cuando, es lo mismo que recorriendolas en cada operacion.
        """
        global TRADESTORE_DROPPED_BUCKETS, TRADESTORE_DROPPED_TRADES
        now_sec = int(time.time())
        ttl_cutoff = now_sec - (SETTINGS.TRADESTORE_MAX_BUCKET_MINUTES * 60)
        for store_name, store in (("realtime", self.realtime), ("minute", self.minute)):
            stale_keys = [key for key in store if key[2] < ttl_cutoff]
            for key in stale_keys:
                bucket = store.pop(key)
                self.totales[store_name].fuera(key)
                TRADESTORE_DROPPED_BUCKETS += 1
                TRADESTORE_DROPPED_TRADES += bucket.trade_count
            grouped: dict[tuple[str, str], list[tuple[int, tuple[str, str, int]]]] = {}
            for key in store:
                grouped.setdefault((key[0], key[1]), []).append((key[2], key))
            for _, entries in grouped.items():
                if len(entries) <= SETTINGS.TRADESTORE_MAX_BUCKETS_PER_KEY:
                    continue
                overflow = sorted(entries)[: len(entries) - SETTINGS.TRADESTORE_MAX_BUCKETS_PER_KEY]
                for _, key in overflow:
                    bucket = store.pop(key)
                    self.totales[store_name].fuera(key)
                    TRADESTORE_DROPPED_BUCKETS += 1
                    TRADESTORE_DROPPED_TRADES += bucket.trade_count
            if stale_keys:
                LOGGER.warning(
                    "tradestore_pruned_stale store=%s buckets=%d dropped_buckets_total=%d dropped_trades_total=%d",
                    store_name, len(stale_keys), TRADESTORE_DROPPED_BUCKETS, TRADESTORE_DROPPED_TRADES,
                )
        self._mas_vieja = min((key[2] for store in (self.minute, self.realtime) for key in store), default=math.inf)

    async def prune(self) -> None:
        async with self.lock:
            self._prune_locked()

    async def realtime_snapshot(self) -> list[tuple[tuple[str, str, int], TradeBucket]]:
        """Las ventanas de 5 s cerradas que cambiaron desde la ultima revision confirmada, cada una con su total."""
        cutoff = time.time() - 3.0
        async with self.lock:
            self._prune_locked()
            self._retira_cerradas_locked()
            return [
                (k, replace(v))
                for k, v in self.realtime.items()
                if k[2] + 5 <= cutoff and v.revision != v.confirmada
            ]

    async def minute_snapshot(
        self, grace: float = LATE_TRADE_GRACE_SECONDS
    ) -> list[tuple[tuple[str, str, int], TradeBucket]]:
        """Los buckets de minuto listos para escribir.

        ``grace`` es el colchon que se le da a un minuto ya cerrado para que lleguen sus
        operaciones tardias; con el valor por defecto un bucket no sale de aqui hasta
        M+185 s. Al apagar se llama con grace=0 para llevarse los minutos CERRADOS que
        aun estan en RAM, que estan completos y solo les faltaba esperar; con grace=-60, tambien
        el que esta en curso (CAP-7).
        """
        cutoff = time.time() - grace
        async with self.lock:
            self._prune_locked()
            return [(k, replace(v)) for k, v in self.minute.items() if k[2] + 60 <= cutoff]

    async def callados(self, tabla: str, snapshots) -> Callados:
        """Que mercados cuentan como cero en los totales de este volcado (escucha.Totales). Con el cerrojo: lo que dice la Escucha ya
        esta en la memoria, porque `oye` va detras de `add`."""
        async with self.lock:
            return self.totales[tabla].callados(snapshots, self.realtime if tabla == "realtime" else self.minute, ESCUCHA)

    async def ack_realtime(self, snapshots: list[tuple[tuple[str, str, int], TradeBucket]]) -> None:
        """Confirma la revision ENVIADA, no la que haya en memoria al volver: lo que entro mientras la base escribia
        deja la ventana pendiente y sale entera en el volcado siguiente."""
        async with self.lock:
            for key, snap in snapshots:
                current = self.realtime.get(key)
                if current:
                    current.confirmada = max(current.confirmada, snap.revision)
            self._retira_cerradas_locked()

    async def ack_minute(self, snapshots: list[tuple[tuple[str, str, int], TradeBucket]]) -> None:
        async with self.lock:
            for key, snap in snapshots:
                current = self.minute.get(key)
                if current and current.revision == snap.revision:
                    self.minute.pop(key, None)

    async def size(self) -> tuple[int, int]:
        async with self.lock:
            return len(self.realtime), len(self.minute)


TRADE_STORE = TradeStore()
BOOK_STORE = BookStore()
LIQ_QUEUE: asyncio.Queue[tuple[datetime, str, str, str, float, float, float, str, float | None]] = asyncio.Queue(maxsize=5000)
LAST_TRADE_EVENT = {  # de cuando es la ultima que se leyo, y no cuando se leyo (L73T-N7)
    (symbol, exchange): 0.0
    for symbol in ACTIVE_SYMBOLS
    for exchange in ("binance", "bybit")
}
LAST_FLUSH = {"trades": 0.0, "books": 0.0, "liquidations": 0.0, "signals": 0.0, "ledger": 0.0, "outcomes": 0.0}
LIQ_BUFFER: list[tuple[datetime, str, str, str, float, float, float, str, float | None]] = []  # lo que flush_liquidations tiene a medias
LIQ_DROPPED = 0
LIQ_FEED_CONNECTED = {"binance": False, "bybit": False}
LIQ_LOSS_PENDING: dict[str, datetime] = {}
LIQ_GAP_PENDING: set[tuple[str, str, datetime]] = set()
LIQ_ILEGIBLES: set[tuple[str, str, datetime]] = set()  # CAP-9: de los pendientes, los que no fueron por la cola: al segundo, uno por moneda
LIQ_PARADA_S, LIQ_LOTE = 10.0, 1000  # CAP-9: lo que la parada intenta escribir las liquidaciones antes de declararlas, y cuantas por transaccion
# H-03/P12. El latido de liquidaciones es market_feed_health_shard.updated_at y significa «hasta aqui el
# feed estaba sano, o su silencio ya esta declarado»: lo pisan la conexion buena (y cada vuelta de monitor()
# mientras siga conectada), el cierre de una conexion que estaba buena y, tras declarar [latido, ahora),
# el arranque y la reconexion. Un intento fallido tras otro NO lo pisa: en 140 el colector estuvo vivo 21 h
# (11-16 18:41Z .. 11-17 15:32Z) con todas sus conexiones en TimeoutError, y cada intento lo refrescaba.
# V-08 (HUELIQ R1b): el silencio se juzga ENTERO, del ultimo latido sano al primer `ok`. El arranque que no
# declara nada NO pisa el latido (80 s parado + 85 s reconectando eran dos tramos bajo el TOPE y 0 huecos);
# y si el arranque ya declaro una parte, el `ok` alarga esa fila en vez de abrir otra.
# TOPE: monitor() refresca el latido cada 30 s; 90 s son tres vueltas, una perdida (scalp_heartbeat_failed)
# y la latencia de la base. Un latido de hace 20 s no es una parada.
LIQ_OUTAGE_TOPE = timedelta(seconds=90)
LIQ_HEARTBEAT_BROKEN = {"binance": False, "bybit": False}
LIQ_HEALTH_LOCK = asyncio.Lock()
# Fase 2 PR 1 (C2): el websocket que trae las liquidaciones de cada venue, para cerrarlo si el canal esta mudo (el
# bucle reconecta solo). Cada 10 min: la hora recien cerrada se juzga en cuanto la ingesta certifica su agregado.
LIQ_WS: dict[str, Any] = {}
# Las dos conexiones de futuros de Binance, «operaciones» y «libro» (CAP-5), y, por moneda y conexion, cuando trajo algo por ultima vez
# (corta_binance_mudo).
BINANCE_WS: dict[str, Any] = {}
BINANCE_OIDO: dict[tuple[str, str], float] = {}
LIBROS_TARDE = LibrosTarde()  # L73-T: las fotos de Binance fuera de plazo
BINANCE_MUDO_S = 300
CANAL_MUDO_CADA_S = 600.0
CANAL_MUDO = {"ultima": 0.0}


async def declare_liquidation_silence(
    conn: asyncpg.Connection,
    exchange: str,
    source: str,
) -> int:
    """H-03/P12: write [heartbeat, now) as collector_outage per symbol when it passes the TOPE.

    A silence already declared up to the heartbeat (its row ends there and the feed is not ok) is the
    same silence: its row is extended to now, whatever the length of the rest (V-08).
    Run it in the transaction that then refreshes the heartbeat: the next one starts where this ends.

    Z2-11: the heartbeat of a symbol is the latest one among the shards that ever owned it, whatever their
    count. When that is another layout, the whole silence is declared, under the TOPE too, and all of this
    shard's symbols at once: its single heartbeat moves to now and must not hide a symbol left out.
    """
    propio = (SETTINGS.COLLECTOR_SHARD_INDEX, SETTINGS.COLLECTOR_SHARD_COUNT)
    latidos = {
        (row["shard_index"], row["shard_count"]): row
        for row in await conn.fetch(
            "SELECT shard_index, shard_count, updated_at, status, now() AS now FROM market_feed_health_shard "
            "WHERE feed='liquidations' AND exchange=$1",
            exchange,
        )
    }
    grupos: dict[tuple[int, int], list[str]] = {}
    for symbol in ACTIVE_SYMBOLS:
        suyos = [clave for clave in latidos if symbol_shard(symbol, clave[1]) == clave[0]]
        # sin latido previo no hay nada que declarar: no se inventa un inicio
        if suyos:
            grupos.setdefault(max(suyos, key=lambda c: (latidos[c]["updated_at"], c == propio)), []).append(symbol)
    relevado = any(clave != propio for clave in grupos)
    declared = 0
    for clave, symbols in grupos.items():
        row = latidos[clave]
        if row["status"] != "ok":
            extended = await DG.alarga_silencio_liquidaciones(
                conn,
                exchange,
                row["updated_at"],
                row["now"],
                symbols,
            )
            if extended:
                declared += int(extended)
                continue
        if row["now"] - row["updated_at"] <= (timedelta(0) if relevado else LIQ_OUTAGE_TOPE):
            continue
        for symbol in symbols:
            await record_event_stream_loss(
                conn,
                feed="liquidations",
                exchange=exchange,
                market="perpetual",
                symbol=symbol,
                start=row["updated_at"],
                end=row["now"],
                evidence_type="collector_outage",
                detection_reason=relevo.MOTIVO if relevado else (
                    "no healthy liquidation heartbeat for more than "
                    f"{LIQ_OUTAGE_TOPE.total_seconds():.0f}s (collector stopped or every connection failing)"
                ),
                detection_source=source,
            )
        declared += len(symbols)
    return declared


async def _write_liquidation_health(
    conn: asyncpg.Connection,
    exchange: str,
    status: str,
    detail: str | None,
    *,
    data_loss: bool = False,
    ownership: ServiceOwnership | None = None,
) -> None:
    """The only writer of the liquidations heartbeat besides the startup reset."""
    fence = {"ownership": ownership} if ownership is not None else {}
    shard = (
        conn,
        "liquidations",
        exchange,
        SETTINGS.COLLECTOR_SHARD_INDEX,
        SETTINGS.COLLECTOR_SHARD_COUNT,
        LIQUIDATION_HEALTH_SHARDS,
        detail,
    )
    async with LIQ_HEALTH_LOCK:
        if status == "ok":
            if LIQ_HEARTBEAT_BROKEN.get(exchange):
                async with fenced_transaction(conn, ownership):
                    await declare_liquidation_silence(conn, exchange, "scalp_collector.reconnect")
                    await mark_feed_shard_connected(*shard, **fence)
            else:
                await mark_feed_shard_connected(*shard, **fence)
            LIQ_HEARTBEAT_BROKEN[exchange] = False
            return
        mark = mark_feed_shard_error if status == "error" else mark_feed_shard_degraded
        if data_loss:
            await mark(*shard, data_loss=True, **fence)
            return
        # sigue caido: otro intento fallido no pisa el latido (el status ya dice que no esta sano)
        if LIQ_HEARTBEAT_BROKEN.get(exchange):
            return
        await mark(*shard, **fence)
        LIQ_HEARTBEAT_BROKEN[exchange] = True


async def persist_liquidation_feed_state(
    pool: asyncpg.Pool | None,
    exchange: str,
    status: str,
    detail: str | None = None,
    *,
    data_loss: bool = False,
    ownership: ServiceOwnership | None = None,
) -> bool:
    """Persist low-frequency feed state; event handlers only mutate in-memory flags."""
    if pool is None:
        return False
    try:
        async with pool.acquire() as conn:
            await _write_liquidation_health(
                conn, exchange, status, detail, data_loss=data_loss, ownership=ownership,
            )
        return True
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception(
            "liquidation_feed_health_persist_failed exchange=%s status=%s",
            exchange,
            status,
        )
        return False


async def persist_liquidation_health_snapshot(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership | None = None,
) -> None:
    """Flush connection and loss flags from memory without doing DB I/O per event."""
    for exchange, connected in LIQ_FEED_CONNECTED.items():
        loss_at = LIQ_LOSS_PENDING.get(exchange)
        if loss_at is not None:
            await _write_liquidation_health(
                conn,
                exchange,
                "degraded",
                f"queue overflow detected at {loss_at.isoformat()}",
                data_loss=True,
                ownership=ownership,
            )
        await _declara_perdidas(conn, exchange, ownership)
        if connected:
            await _write_liquidation_health(
                conn, exchange, "ok", "subscription active", ownership=ownership,
            )
        else:
            await _write_liquidation_health(
                conn, exchange, "degraded", "stream disconnected", ownership=ownership,
            )
        if loss_at is not None and LIQ_LOSS_PENDING.get(exchange) == loss_at:
            LIQ_LOSS_PENDING.pop(exchange, None)


async def _declara_perdidas(conn: asyncpg.Connection, exchange: str, ownership: ServiceOwnership | None) -> None:
    for item in sorted((x for x in LIQ_GAP_PENDING if x[1] == exchange), key=lambda x: (x[2], x[0])):
        ilegible = ("source_failure", "liquidation heard and not stored: unreadable, or read too late to be admitted", timedelta(seconds=1))
        await persist_liquidation_event_loss(conn, *item, *(ilegible if item in LIQ_ILEGIBLES else ()), ownership=ownership)
        LIQ_GAP_PENDING.discard(item)
        LIQ_ILEGIBLES.discard(item)


async def persist_liquidation_event_loss(
    conn: asyncpg.Connection, symbol: str, exchange: str, event_at: datetime, evidencia: str = "queue_full",
    motivo: str = "liquidation event dropped because the persistence queue was full", dura: timedelta = timedelta(microseconds=1), *,
    ownership: ServiceOwnership | None = None,
) -> int:
    """Fence the collector generation in the transaction that records event loss."""
    async with fenced_transaction(conn, ownership):
        return await record_event_stream_loss(
            conn, feed="liquidations", exchange=exchange, market="perpetual", symbol=symbol, start=event_at, end=event_at + dura,
            evidence_type=evidencia, detection_reason=motivo, detection_source="scalp_collector.safe_liq_put")


async def reset_liquidation_feed_health(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership | None = None,
) -> None:
    """Break persisted continuity before any stream can reconnect after process start.

    A stop longer than the TOPE is declared and the heartbeat moves to its end (H-03). A shorter one
    keeps the old heartbeat: the first `ok` judges the whole silence, stop plus reconnection (V-08).
    """
    fence = {"ownership": ownership} if ownership is not None else {}
    for exchange in LIQ_FEED_CONNECTED:
        LIQ_FEED_CONNECTED[exchange] = False
        async with fenced_transaction(conn, ownership):
            declared = await declare_liquidation_silence(conn, exchange, "scalp_collector.startup")
            healthy = None if declared else await conn.fetchval(
                "SELECT updated_at FROM market_feed_health_shard "
                "WHERE feed='liquidations' AND exchange=$1 AND shard_index=$2 AND shard_count=$3",
                exchange,
                SETTINGS.COLLECTOR_SHARD_INDEX,
                SETTINGS.COLLECTOR_SHARD_COUNT,
            )
            await mark_feed_shard_degraded(
                conn,
                "liquidations",
                exchange,
                SETTINGS.COLLECTOR_SHARD_INDEX,
                SETTINGS.COLLECTOR_SHARD_COUNT,
                LIQUIDATION_HEALTH_SHARDS,
                "scalp collector starting; awaiting stream confirmation",
                **fence,
            )
            if healthy is not None:
                await _restore_liquidation_heartbeat(conn, exchange, healthy)
        LIQ_HEARTBEAT_BROKEN[exchange] = True


async def _restore_liquidation_heartbeat(conn: asyncpg.Connection, exchange: str, healthy: datetime) -> None:
    """Put back the last healthy heartbeat that mark_feed_shard_degraded just overwrote (V-08)."""
    await MFH.latido_shard(conn, exchange, SETTINGS.COLLECTOR_SHARD_INDEX, SETTINGS.COLLECTOR_SHARD_COUNT, healthy)
    # el agregado es MIN(updated_at) de los shards esperados, como en _mark_feed_shard_health
    await MFH.latido_agregado(conn, exchange, SETTINGS.COLLECTOR_SHARD_COUNT, list(LIQUIDATION_HEALTH_SHARDS))


def mark_exchange_disconnected(exchange: str) -> None:
    for symbol in ACTIVE_SYMBOLS:
        LAST_TRADE_EVENT[(symbol, exchange)] = 0.0


def all_expected_fresh(
    lags: dict[tuple[str, str], int],
    expected: set[tuple[str, str]],
    max_lag: int,
) -> bool:
    return bool(expected) and all(0 <= lags.get(key, -1) < max_lag for key in expected)


async def flush_trades(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
    guardia: Guardian | None = None,
) -> None:
    while True:
        await asyncio.sleep(SETTINGS.SCALP_FLUSH_SECONDS)
        snapshots = await TRADE_STORE.realtime_snapshot()
        minute_snapshots = await TRADE_STORE.minute_snapshot()
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    if snapshots:
                        await _write_trade_rows(conn, "futures_trades_realtime", snapshots, realtime=True)
                    callados = await TRADE_STORE.callados("realtime", snapshots)
                    if snapshots or callados:
                        await _write_combined_realtime(conn, snapshots, callados)
                    if minute_snapshots:
                        await _write_trade_rows(conn, "futures_trades_agg", minute_snapshots, realtime=False)
                    callados_minuto = await TRADE_STORE.callados("minute", minute_snapshots)
                    if minute_snapshots or callados_minuto:
                        await _write_combined_minute(conn, minute_snapshots, callados_minuto)
                    if snapshots or minute_snapshots:
                        LAST_FLUSH["trades"] = time.monotonic()
            TRADE_STORE.totales["realtime"].sumadas(callados)
            TRADE_STORE.totales["minute"].sumadas(callados_minuto)
            if snapshots:
                await TRADE_STORE.ack_realtime(snapshots)
            if minute_snapshots:
                await TRADE_STORE.ack_minute(minute_snapshots)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("scalp_trade_flush_failed")
            await TRADE_STORE.prune()
            # Remate R1 (R1-2): el escritor sigue vivo; lo que no entro queda retenido hasta el tope.
            if guardia is not None:
                guardia.intento(await base_contesta(pool, "scalp_trade_flush"), bool(snapshots or minute_snapshots))
            continue
        # El progreso del guardian (T4 B): la transaccion se abre y confirma con filas o sin ellas (P15: un exchange
        # callado no reinicia). Una tabla bloqueada la hace fallar (lock_timeout) y no llega aqui.
        if guardia is not None:
            guardia.progreso()
            guardia.intento(True, False)


# K52 · el minuto que contiene el arranque se escribe CORTO. Lo pagan LOS DOS
# colectores: futures, que drena desde el 08-26T00:24Z, da los mismos ratios que spot en
# los mismos arranques. Se marca con los segundos realmente escuchados.
PROCESO_INICIADO = time.time()
# A2 · los cortes de cada venue a mitad de minuto (app/escucha.py)
ESCUCHA: dict[str, Escucha] = {"binance": Escucha("binance"), "bybit": Escucha("bybit")}


def segundos_cubiertos(
    ts: int, inicio: float | None = None, fin: float | None = None, cortes=()
) -> int:
    """Segundos del minuto que empieza en ts con el colector ya escuchando.

    `fin` es el instante en que el colector DEJO de escuchar. Sin el, esta funcion solo
    conocia el ARRANQUE y devolvia 60 para cualquier minuto que empezara despues -incluido
    el que `drenar_minutos` escribe cuando la parada cruza el borde del minuto-. Es el mismo
    defecto que K92 midio en `spot_trades_agg` el 2026-09-04T17:16 (cubrio 55 s, dijo 60);
    esta pata escribe `futures_trades_agg` y lo cometia igual.

    Con `fin=None` el resultado es identico al de antes: es una extension, no un cambio.

    `cortes` son los tramos en que el venue no se oia (app/escucha.py, que es quien cuenta): caer del
    segundo 20 al 56 deja 24 s, no 60. En la hora de la bolsa, y siempre por debajo (LR10-S).
    """

    return oido.segundos_cubiertos(ts, PROCESO_INICIADO if inicio is None else inicio, fin, cortes)


async def drenar_minutos(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
    fin: float | None = None,
) -> int:
    """Vacia a la base los minutos que quedan en memoria antes de que muera el proceso.

    Sin esto, apagar el colector cuesta TRES minutos de futures_trades_agg en todos los
    simbolos y todos los exchanges a la vez: un bucket no es elegible hasta M+185 s
    (60 s de minuto + LATE_TRADE_GRACE_SECONDS), vive solo en RAM hasta entonces, y
    systemd manda SIGTERM. Medido el 2026-08-25 en 140: 19 despliegues, 33 minutos
    ausentes en 14 rachas, una por despliegue.

    CAP-7: tambien el que estaba en curso al recibir la senal, con los segundos que se oyeron, que la fila dice.
    Sin fila solo quedaba si nadie arrancaba dentro de ese minuto; como en ws_collector.drain_closed_minutes.
    """
    pendientes = await TRADE_STORE.minute_snapshot(grace=-60.0)
    callados = await TRADE_STORE.callados("minute", pendientes)
    if not pendientes:
        return 0
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, ownership):
            await _write_trade_rows(conn, "futures_trades_agg", pendientes, realtime=False, fin=fin)
            await _write_combined_minute(conn, pendientes, callados)
    await TRADE_STORE.ack_minute(pendientes)
    LOGGER.info("scalp_drain_minutes buckets=%d", len(pendientes))
    return len(pendientes)


async def _write_trade_rows(
    conn: asyncpg.Connection,
    table: str,
    snapshots: list[tuple[tuple[str, str, int], TradeBucket]],
    *,
    realtime: bool,
    fin: float | None = None,
) -> None:
    """Las filas por venue, cada una con el total de su ventana.

    El WHERE del conflicto es la regla «una fila guardada no encoge». Dentro de un proceso cada revision suma, asi que
    una nueva siempre es mayor y entra. Tras un reinicio la memoria vuelve vacia: si llega una operacion de una ventana
    que escribio el proceso anterior, el trozo es menor y la fila se queda como estaba, con SU covered_seconds. En los
    minutos cuenta tambien covered_seconds: el proceso que no escucho el minuto trae 0 y no pisa al que lo escucho, y entre dos que
    oyeron cada uno un trozo queda el que oyo mas segundos (CAP-7, como spot_trades_agg.MINUTO_SQL).
    """
    if realtime:
        records = [
            (
                datetime.fromtimestamp(ts, UTC), symbol, exchange, 1,
                b.buy_vol_usd, b.sell_vol_usd, b.large_buy_usd, b.large_sell_usd,
                b.trade_count, b.last_px, b.last_event_ms,
            )
            for (symbol, exchange, ts), b in snapshots
        ]
        await conn.executemany(
            f"""
            INSERT INTO {table}(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,last_px,last_event_ms)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
            ON CONFLICT(symbol,exchange,ts) DO UPDATE SET
              buy_vol_usd=EXCLUDED.buy_vol_usd,
              sell_vol_usd=EXCLUDED.sell_vol_usd,
              large_buy_usd=EXCLUDED.large_buy_usd,
              large_sell_usd=EXCLUDED.large_sell_usd,
              trade_count=EXCLUDED.trade_count,
              last_px=EXCLUDED.last_px,
              last_event_ms=EXCLUDED.last_event_ms
            WHERE {table}.trade_count < EXCLUDED.trade_count
              AND {table}.buy_vol_usd <= EXCLUDED.buy_vol_usd
              AND {table}.sell_vol_usd <= EXCLUDED.sell_vol_usd
            """,
            records,
        )
    else:
        records = [
            (
                datetime.fromtimestamp(ts, UTC), symbol, exchange, 1, "1min",
                b.buy_vol_usd, b.sell_vol_usd, b.large_buy_usd, b.large_sell_usd, b.trade_count,
                segundos_cubiertos(ts, fin=fin, cortes=ESCUCHA[exchange].cortes(symbol) if exchange in ESCUCHA else ()),
            )
            for (symbol, exchange, ts), b in snapshots
        ]
        await conn.executemany(
            f"""
            INSERT INTO {table}(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,covered_seconds)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
            ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET
              buy_vol_usd=EXCLUDED.buy_vol_usd,
              sell_vol_usd=EXCLUDED.sell_vol_usd,
              large_buy_usd=EXCLUDED.large_buy_usd,
              large_sell_usd=EXCLUDED.large_sell_usd,
              trade_count=EXCLUDED.trade_count,
              covered_seconds=EXCLUDED.covered_seconds
            WHERE COALESCE({table}.covered_seconds,0) <= COALESCE(EXCLUDED.covered_seconds,0)
              AND ({table}.covered_seconds < EXCLUDED.covered_seconds
                OR ({table}.trade_count <= EXCLUDED.trade_count
                  AND {table}.buy_vol_usd <= EXCLUDED.buy_vol_usd
                  AND {table}.sell_vol_usd <= EXCLUDED.sell_vol_usd))
            """,
            records,
        )


async def _write_combined_realtime(
    conn: asyncpg.Connection,
    snapshots: list[tuple[tuple[str, str, int], TradeBucket]],
    callados: Callados | None = None,
) -> None:
    """La fila combinada exige los dos venues: cada uno, con su fila o entre los callados ($3, escucha.Totales), que cuentan cero."""
    callados = callados or {}
    touched = sorted({(symbol, ts) for (symbol, _, ts), _ in snapshots} | callados.keys())
    await conn.executemany(
        """
        INSERT INTO futures_trades_realtime(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,last_px,last_event_ms)
        SELECT ts,symbol,'combined',2,SUM(buy_vol_usd),SUM(sell_vol_usd),SUM(large_buy_usd),SUM(large_sell_usd),SUM(trade_count)::integer,
               (array_agg(last_px ORDER BY last_event_ms DESC, exchange))[1],
               MAX(last_event_ms)
        FROM futures_trades_realtime
        WHERE symbol=$1 AND ts=$2 AND exchange IN ('binance','bybit')
        GROUP BY ts,symbol
        HAVING COUNT(DISTINCT exchange)=2 OR array_agg(exchange) || $3::text[] @> ARRAY['binance','bybit']
        ON CONFLICT(symbol,exchange,ts) DO UPDATE SET
          venue_count=EXCLUDED.venue_count,
          buy_vol_usd=EXCLUDED.buy_vol_usd,
          sell_vol_usd=EXCLUDED.sell_vol_usd,
          large_buy_usd=EXCLUDED.large_buy_usd,
          large_sell_usd=EXCLUDED.large_sell_usd,
          trade_count=EXCLUDED.trade_count,
          last_px=EXCLUDED.last_px,
          last_event_ms=EXCLUDED.last_event_ms
        """,
        [(symbol, datetime.fromtimestamp(ts, UTC), callados.get((symbol, ts), [])) for symbol, ts in touched],
    )


async def _write_combined_minute(
    conn: asyncpg.Connection,
    snapshots: list[tuple[tuple[str, str, int], TradeBucket]],
    callados: Callados | None = None,
) -> None:
    """La fila combinada exige los dos venues, como la de 5 s, y su covered_seconds es el menor de los dos, NULL si alguno no lo sabe.
    El callado entra solo si se le oyo el minuto entero, o sea con 60: el menor es el del que opero."""
    callados = callados or {}
    touched = sorted({(symbol, ts) for (symbol, _, ts), _ in snapshots} | callados.keys())
    await conn.executemany(
        """
        INSERT INTO futures_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,covered_seconds)
        SELECT ts,symbol,'combined',2,'1min',SUM(buy_vol_usd),SUM(sell_vol_usd),SUM(large_buy_usd),SUM(large_sell_usd),SUM(trade_count)::integer,
               CASE WHEN COUNT(covered_seconds)=COUNT(*) THEN MIN(covered_seconds) END
        FROM futures_trades_agg
        WHERE symbol=$1 AND ts=$2 AND exchange IN ('binance','bybit')
        GROUP BY ts,symbol
        HAVING COUNT(DISTINCT exchange)=2 OR array_agg(exchange) || $3::text[] @> ARRAY['binance','bybit']
        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET
          venue_count=EXCLUDED.venue_count,
          buy_vol_usd=EXCLUDED.buy_vol_usd,
          sell_vol_usd=EXCLUDED.sell_vol_usd,
          large_buy_usd=EXCLUDED.large_buy_usd,
          large_sell_usd=EXCLUDED.large_sell_usd,
          trade_count=EXCLUDED.trade_count,
          covered_seconds=EXCLUDED.covered_seconds
        """,
        [(symbol, datetime.fromtimestamp(ts, UTC), callados.get((symbol, ts), [])) for symbol, ts in touched],
    )


async def _minutos_sin_escribir() -> set[tuple[str, int]]:
    async with TRADE_STORE.lock:
        return {(symbol, ts) for symbol, _, ts in TRADE_STORE.minute}


async def _write_enteros(conn: asyncpg.Connection, filas: list[minuto_entero.Fila]) -> None:
    """CAP-4 · los minutos rehechos. Solo entran donde habia menos de 60 s o nada: un 60 no se toca, y uno que no dice cuantos tampoco."""
    await conn.execute(
        """
        INSERT INTO futures_trades_agg(
          ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,covered_seconds)
        SELECT f.ts, f.symbol, f.exchange, 1, '1min', f.compra, f.venta, f.grande_compra, f.grande_venta, f.n, 60
          FROM unnest($1::timestamptz[], $2::text[], $3::text[], $4::float8[], $5::float8[], $6::float8[], $7::float8[], $8::integer[])
               AS f(ts, symbol, exchange, compra, venta, grande_compra, grande_venta, n)
        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET
          buy_vol_usd=EXCLUDED.buy_vol_usd, sell_vol_usd=EXCLUDED.sell_vol_usd,
          large_buy_usd=EXCLUDED.large_buy_usd, large_sell_usd=EXCLUDED.large_sell_usd,
          trade_count=EXCLUDED.trade_count, covered_seconds=EXCLUDED.covered_seconds
        WHERE futures_trades_agg.covered_seconds < 60
        """,
        *map(list, zip(*filas, strict=True)),
    )


async def _combina_enteros(conn: asyncpg.Connection, callados: dict[tuple[str, datetime], list[str]]) -> None:
    await _write_combined_minute(conn, [], {(symbol, int(ts.timestamp())): quienes for (symbol, ts), quienes in callados.items()})


def minutos_enteros() -> minuto_entero.Rehace:
    """CAP-4 · los minutos de futures_trades_agg que se dejaron cortos y orderflow oyo enteros (app/minuto_entero.py)."""
    return minuto_entero.Rehace(
        minuto_entero.FUTUROS, {symbol: WS_SYMBOL_MAP[symbol] for symbol in ACTIVE_SYMBOLS}, LARGE_TRADE_THRESHOLD.__getitem__,
        _minutos_sin_escribir, _write_enteros, _combina_enteros,
    )


async def flush_books(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> None:
    while True:
        await asyncio.sleep(SETTINGS.SCALP_ORDERBOOK_FLUSH_SECONDS)
        rows = await BOOK_STORE.snapshot()
        if not rows:
            continue
        records = [
            (
                datetime.fromtimestamp(item.ts_ms / 1000, UTC), item.symbol, item.exchange, 1,
                item.bid_px, item.ask_px, item.mid_px, item.spread_bps,
                item.bid_notional_l1, item.ask_notional_l1, item.bid_notional_l5, item.ask_notional_l5,
                item.bid_notional_l10, item.ask_notional_l10, item.imbalance_l1, item.imbalance_l5,
                item.imbalance_l10, item.wall_up_pct, item.wall_down_pct,
            )
            for item in rows
        ]
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    await conn.executemany(
                        """
                        INSERT INTO orderbook_snapshot(
                          ts,symbol,exchange,venue_count,bid_px,ask_px,mid_px,spread_bps,
                          bid_notional_l1,ask_notional_l1,bid_notional_l5,ask_notional_l5,
                          bid_notional_l10,ask_notional_l10,imbalance_l1,imbalance_l5,imbalance_l10,
                          wall_up_pct,wall_down_pct
                        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19)
                        ON CONFLICT(symbol,exchange,ts) DO NOTHING
                        """,
                        records,
                    )
                    await _write_combined_books(conn, rows)
                    await _write_ladders(conn)
                    LAST_FLUSH["books"] = time.monotonic()
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("orderbook_flush_failed")


async def _write_ladders(conn: asyncpg.Connection) -> None:
    """Estado ACTUAL del libro por venue: una fila por (symbol,exchange), sobrescrita.

    Sin historial a proposito. `orderbook_snapshot` ya guarda la serie de agregados y pesa
    61 MB por 6 h; guardar 50 niveles cada 2 s multiplicaria eso para responder una pregunta
    que solo se hace sobre el ahora ("cuanto me cuesta ejecutar este tamanio"). La
    persistencia de paredes es P3 y necesitaria su propio diseno de muestreo.
    """
    ladders = await BOOK_STORE.ladders()
    if not ladders:
        return
    await conn.executemany(
        """
        INSERT INTO orderbook_depth(symbol,exchange,ts,bids,asks,levels)
        VALUES($1,$2,$3,$4,$5,$6)
        ON CONFLICT(symbol,exchange) DO UPDATE SET
          ts=EXCLUDED.ts,bids=EXCLUDED.bids,asks=EXCLUDED.asks,levels=EXCLUDED.levels
        """,
        [
            (
                symbol,
                exchange,
                datetime.fromtimestamp(ts_ms / 1000, UTC),
                json.dumps(bids),
                json.dumps(asks),
                min(len(bids), len(asks)),
            )
            for symbol, exchange, ts_ms, bids, asks in ladders
        ],
    )


async def _write_combined_books(conn: asyncpg.Connection, rows: list[BookStats]) -> None:
    """El libro de los dos venues, con sus dos horas (Z2-08): `ts` es cuando se conocio el conjunto (el reloj de la base al
    hacer la fila) y `oldest_source_ts` el ts de su fuente mas lenta. Se corta por la primera; la edad sale de la segunda.

    Una fila publicada no se toca: leer «lo ultimo hasta T» da lo mismo antes y despues de cualquier volcado posterior.
    Por eso la fila nueva va siempre DETRAS de la ultima (si el reloj retrocede, espera a que la pase), y solo se escribe
    si dice algo distinto: con los dos venues callados no nace una fila en cada volcado. Se compara con lo guardado y no
    con memoria del proceso: un volcado deshecho o un reinicio no pierden ni repiten un cambio.
    """
    touched = sorted({item.symbol for item in rows})
    for symbol in touched:
        await conn.execute(
            """
            WITH cutoff AS (
              SELECT clock_timestamp() AS as_of
            ), latest AS (
              SELECT DISTINCT ON (exchange) * FROM orderbook_snapshot
              CROSS JOIN cutoff
              WHERE symbol=$1 AND exchange IN ('binance','bybit')
                AND ts >= cutoff.as_of-interval '10 seconds'
                AND ts <= cutoff.as_of
              ORDER BY exchange,ts DESC
            ), totals AS (
              SELECT MIN(ts) AS oldest_source_ts,$1::text AS symbol,'combined' AS exchange,2::smallint AS venue_count,
                SUM(bid_notional_l1) AS bid_notional_l1,SUM(ask_notional_l1) AS ask_notional_l1,
                SUM(bid_notional_l5) AS bid_notional_l5,SUM(ask_notional_l5) AS ask_notional_l5,
                SUM(bid_notional_l10) AS bid_notional_l10,SUM(ask_notional_l10) AS ask_notional_l10,
                CASE WHEN SUM(bid_notional_l1+ask_notional_l1)>0 THEN SUM(bid_notional_l1)/SUM(bid_notional_l1+ask_notional_l1) END AS imbalance_l1,
                CASE WHEN SUM(bid_notional_l5+ask_notional_l5)>0 THEN SUM(bid_notional_l5)/SUM(bid_notional_l5+ask_notional_l5) END AS imbalance_l5,
                CASE WHEN SUM(bid_notional_l10+ask_notional_l10)>0 THEN SUM(bid_notional_l10)/SUM(bid_notional_l10+ask_notional_l10) END AS imbalance_l10,
                MIN(wall_up_pct) AS wall_up_pct,MIN(wall_down_pct) AS wall_down_pct
              FROM latest HAVING COUNT(DISTINCT exchange)=2
            ), best_venue AS (
              SELECT bid_px,ask_px,mid_px,spread_bps
              FROM latest
              WHERE bid_px IS NOT NULL AND ask_px IS NOT NULL AND ask_px >= bid_px
              ORDER BY spread_bps NULLS LAST, ts DESC
              LIMIT 1
            ), agg AS (
              SELECT totals.symbol,totals.exchange,totals.venue_count,
                best_venue.bid_px,best_venue.ask_px,best_venue.mid_px,best_venue.spread_bps,
                totals.bid_notional_l1,totals.ask_notional_l1,totals.bid_notional_l5,totals.ask_notional_l5,
                totals.bid_notional_l10,totals.ask_notional_l10,totals.imbalance_l1,totals.imbalance_l5,totals.imbalance_l10,
                totals.wall_up_pct,totals.wall_down_pct,totals.oldest_source_ts
              FROM totals LEFT JOIN best_venue ON true
            ), previa AS (
              SELECT * FROM orderbook_snapshot
              WHERE symbol=$1 AND exchange='combined'
              ORDER BY ts DESC LIMIT 1
            )
            INSERT INTO orderbook_snapshot(
              ts,symbol,exchange,venue_count,bid_px,ask_px,mid_px,spread_bps,bid_notional_l1,ask_notional_l1,
              bid_notional_l5,ask_notional_l5,bid_notional_l10,ask_notional_l10,imbalance_l1,
              imbalance_l5,imbalance_l10,wall_up_pct,wall_down_pct,oldest_source_ts
            )
            SELECT cutoff.as_of,nueva.* FROM cutoff CROSS JOIN (
              SELECT * FROM agg
              EXCEPT
              SELECT symbol,exchange,venue_count,bid_px,ask_px,mid_px,spread_bps,bid_notional_l1,ask_notional_l1,
              bid_notional_l5,ask_notional_l5,bid_notional_l10,ask_notional_l10,imbalance_l1,
              imbalance_l5,imbalance_l10,wall_up_pct,wall_down_pct,COALESCE(oldest_source_ts,ts)
              FROM previa
            ) nueva
            WHERE NOT EXISTS (SELECT 1 FROM previa WHERE previa.ts >= cutoff.as_of)
            ON CONFLICT(symbol,exchange,ts) DO NOTHING
            """,
            symbol,
        )


async def flush_liquidations(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> None:
    buffer = LIQ_BUFFER  # del modulo, y no de la tarea: si la parada la corta a medias, drenar_liquidaciones lo tiene (CAP-9)
    while True:
        try:
            item = await asyncio.wait_for(LIQ_QUEUE.get(), timeout=2.0)
            buffer.append(item)
            while len(buffer) < 100:
                with contextlib.suppress(asyncio.QueueEmpty):
                    buffer.append(LIQ_QUEUE.get_nowait())
                if LIQ_QUEUE.empty():
                    break
        except TimeoutError:
            pass
        if not buffer:
            continue
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    await LR.inserta(conn, buffer)
                    LAST_FLUSH["liquidations"] = time.monotonic()
            buffer.clear()
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("liquidation_flush_failed retained=%d", len(buffer))
            await asyncio.sleep(2)


async def drenar_liquidaciones(pool: asyncpg.Pool, ownership: ServiceOwnership | None = None) -> int:
    """CAP-9 · lo ultimo de la parada, junto a drenar_minutos: las liquidaciones oidas y sin escribir. Repetir una que ya entro no la dobla
    (ON CONFLICT). Lo que la base no acepte en LIQ_PARADA_S se declara, de la primera a la ultima de cada moneda; si tampoco acepta eso,
    solo queda en el log, y el arranque siguiente lo cubre si el ultimo latido tiene mas de LIQ_OUTAGE_TOPE."""
    filas = [*LIQ_BUFFER, *(LIQ_QUEUE.get_nowait() for _ in range(LIQ_QUEUE.qsize()))]
    LIQ_BUFFER.clear()
    plazo, hechas = time.monotonic() + LIQ_PARADA_S, 0
    while hechas < len(filas) and (queda := plazo - time.monotonic()) > 0:
        try:
            async with asyncio.timeout(queda), pool.acquire() as conn, fenced_transaction(conn, ownership):
                await LR.inserta(conn, filas[hechas:hechas + LIQ_LOTE])
            hechas += LIQ_LOTE
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("scalp_drain_liquidations_failed pending=%d", len(filas) - hechas)
            await asyncio.sleep(0.2)
    tramos: dict[tuple[str, str], list[datetime]] = {}
    for ts, symbol, exchange, *_ in filas[hechas:]:
        tramos.setdefault((symbol, exchange), []).append(ts)
    if tramos:
        LOGGER.error("liquidation_stop_lost n=%d de %s a %s", len(filas) - hechas, *(f(f(t) for t in tramos.values()) for f in (min, max)))
    if tramos or LIQ_GAP_PENDING:
        async with pool.acquire() as conn, fenced_transaction(conn, ownership):  # tambien las que monitor() no llego a declarar
            for (symbol, exchange), ts in tramos.items():
                await persist_liquidation_event_loss(
                    conn, symbol, exchange, min(ts), "collector_outage", "liquidations heard and not written when the collector stopped: "
                    "the database did not accept them in time", max(ts) - min(ts) + timedelta(microseconds=1), ownership=ownership)
            for exchange in LIQ_FEED_CONNECTED:
                await _declara_perdidas(conn, exchange, ownership)
    return min(hechas, len(filas))


async def binance_loop() -> None:
    """Las operaciones de los futuros de Binance, y nada mas, por su conexion (CAP-5).

    Con el libro y las ejecuciones de una en una (@trade) por la misma, la bolsa la cortaba en las rafagas (1006) y se perdian de 8 a 15 s de lo
    mas movido: 10 veces el 2026-12-24 entre las 14:50Z y las 16:08Z. Por que cortaba no esta probado (CAP5-N4): la conexion va comprimida, y
    asi en la peor rafaga eran unos 60 KB/s. aggTrade trae el mismo volumen en la tercera parte de los mensajes y es lo que cuentan orderflow y
    Bybit: una operacion es una orden que se cruza a un precio.
    SOLO por /market/stream: por /stream conecta y no entrega aggTrade (medido el 2026-10-17)."""
    def corta() -> None:
        ESCUCHA["binance"].corte()
        mark_exchange_disconnected("binance")

    corta()  # hasta la primera operacion no se ha oido nada
    await _binance_ws("operaciones", BINANCE_MARKET_STREAM_BASE, ("aggTrade",), ESCUCHA["binance"], corta, APERTURAS_OPERACIONES,
                      BINANCE_CALLADA_S, _libro_quieto)


def _libro_quieto() -> bool:
    """¿Tampoco el libro trae nada? Entonces esta parada la bolsa -un mantenimiento, un paron de su motor- y no el canal de operaciones: cortarlo
    quitaba al minuto unos segundos que si se oyeron, y a la vuelta podia no haber conexion. Queda el plazo de corta_binance_mudo. Tambien si
    el libro esta cortado: no prueba nada, y el latido ya lo dice."""
    return time.monotonic() - max((t for (_, de), t in BINANCE_OIDO.items() if de == "libro"), default=-math.inf) > BINANCE_CALLADA_S / 2


async def binance_libro_loop() -> None:
    """El libro de los futuros de Binance, por la suya: ni cortado ni tarde toca las operaciones."""
    # forceOrder queda suscrito aqui A PROPOSITO aunque binance_market_loop() ya
    # lo cubre en el endpoint /market: si el legacy vuelve a emitir no perdemos
    # liquidaciones, y si emiten los dos el INSERT deduplica por (exchange,event_id).
    # Su Escucha no cuenta segundos de nadie: es la que dice en el corte cuanto llevaba callada.
    await _binance_ws("libro", BINANCE_STREAM_BASE, ("depth10@100ms", "forceOrder"), Escucha("binance"), LIBROS_TARDE.corte, APERTURAS_OTRAS)


async def _binance_ws(
    conexion: str, base: str, canales: tuple[str, ...], escucha: Escucha, corta: Callable[[], None], aperturas: int,
    callada: float | None = None, parada: Callable[[], bool] | None = None,
) -> None:
    """Una de las dos conexiones de futuros de Binance, siempre abierta. `corta`: lo que deja de valer cuando se corta."""
    global BINANCE_BOOK_RECONNECT_TOTAL
    streams = [f"{FUTURES_PAIR_MAP[s].lower()}@{canal}" for s in ACTIVE_SYMBOLS for canal in canales]
    url = base + "/".join(streams)
    reintento = Reintento(WS_RECONNECT_INITIAL_SECONDS, WS_RECONNECT_MAX_SECONDS, aperturas)
    while True:
        started = time.monotonic()
        reintento.abre()
        try:
            # open_timeout=30 y no el default de 10 s de websockets. Desde el 2026-09-02 13Z el
            # laboratorio pierde el 35-50 % de los handshakes hacia AWS ap-northeast-1 y el
            # kernel retransmite el SYN a 1, 3, 7, 15 y 31 s: con 10 s la reconexion se rinde
            # ANTES que el kernel. Una conexion medida desde el host Proxmox entro a los 4.2 s,
            # o sea que la retransmision SI recupera. El coste es que un intento sin esperanza
            # tarda 30 s en soltar, y con el reciclado en 23 h los intentos son raros.
            async with websockets.connect(
                url, open_timeout=30, ping_interval=20, ping_timeout=None, max_size=2_000_000
            ) as ws:
                LOGGER.info("binance_futures_connected streams=%d conexion=%s", len(streams), conexion)
                BINANCE_WS[conexion] = ws
                reintento.conecta()
                BINANCE_OIDO.update({(s, conexion): time.monotonic() for s in ACTIVE_SYMBOLS})
                async for raw in mensajes(ws, callada, parada):
                    escucha.mensaje()
                    if time.monotonic() - started > SETTINGS.BINANCE_BOOK_FORCE_RECONNECT_SECONDS:
                        BINANCE_BOOK_RECONNECT_TOTAL += conexion == "libro"  # la cifra servida es la del libro
                        raise BookResyncRequired("scheduled Binance reconnect")
                    reintento.llega()
                    await handle_binance(json.loads(raw))
                LOGGER.warning("binance_futures_disconnected error=- code=%s retry=%.1fs conexion=%s",
                               escucha.cierre(ws=ws), reintento.espera(), conexion)
        except asyncio.CancelledError:
            corta()
            raise
        except BookResyncRequired as exc:
            LOGGER.warning("binance_futures_resync reason=%s code=%s retry=%.1fs conexion=%s",
                           exc, escucha.cierre(exc), reintento.espera(), conexion)
        except (ConnectionClosed, TimeoutError, OSError, json.JSONDecodeError) as exc:
            # Sin el codigo no se puede saber si nos cerro Binance -1008 policy, 1013 try
            # again- o si se cayo la red -1006 sin trama de cierre-, y una prediccion sobre
            # cinco ConnectionClosedError quedo INMEDIBLE por eso. Lo dice Escucha.cierre, con
            # quien cerro y lo que llevaba callado (LR10-S).
            LOGGER.warning(
                "binance_futures_disconnected error=%s code=%s retry=%.1fs conexion=%s",
                type(exc).__name__, escucha.cierre(exc), reintento.espera(), conexion,
            )
        except Exception:
            LOGGER.exception("binance_futures_ws_error retry=%.1fs conexion=%s", reintento.espera(), conexion)
        BINANCE_WS.pop(conexion, None)
        corta()
        if conexion == "libro":
            await BOOK_STORE.drop_exchange("binance")
        await asyncio.sleep(reintento.espera())


def hora_del_libro(ts_ms: int, reception_ms: int) -> int | None:
    """La hora con que se guarda una foto o una diferencia del libro. CAB-2 (L73T-N3): su reloj puede ir por delante del nuestro lo mismo que
    el de las operaciones (escucha.ADELANTO_MAX_MS); se guarda con la nuestra, porque nada se conocio despues de llegar. None: no vale."""
    if ts_ms <= 0 or ts_ms > reception_ms + oido.ADELANTO_MAX_MS:
        return None
    return min(ts_ms, reception_ms)


async def handle_binance(message: dict[str, Any]) -> None:
    data = message.get("data", {})
    stream = str(message.get("stream", ""))
    event_type = data.get("e")
    pair = str(data.get("s") or stream.split("@")[0]).upper()
    symbol = PAIR_SYMBOL_MAP.get(pair)
    if not symbol or symbol not in ACTIVE_SYMBOL_SET:
        return
    if event_type == "aggTrade":
        BINANCE_OIDO[(symbol, "operaciones")] = time.monotonic()
        parsed = valid_trade(data.get("p"), data.get("q"), data.get("T") or data.get("E"))
        if parsed is None:  # tambien las que no son de mercado gastan su numero, y de esas no falta nada (CIN2-N4)
            ESCUCHA["binance"].numera(symbol, data.get("a"), data.get("T") or data.get("E"), oido.sin_volumen(data.get("p"), data.get("q")))
            ESCUCHA["binance"].tira(symbol, data.get("p"), data.get("q"), data.get("T") or data.get("E"))
            return
        price, qty, event_ms = parsed
        # Binance m=True means buyer is maker, so taker aggressor is sell.
        is_buy = not bool(data.get("m"))
        await TRADE_STORE.add(symbol, "binance", event_ms, price, qty, is_buy)
        ESCUCHA["binance"].oye(symbol, event_ms, data.get("a", ""))
        LAST_TRADE_EVENT[clave] = oido.reloj_de(event_ms, LAST_TRADE_EVENT[clave := (symbol, "binance")])
    elif "depth" in stream:
        global BINANCE_BOOK_STALE_TOTAL
        BINANCE_OIDO[(symbol, "libro")] = time.monotonic()
        bids = data.get("b") or []
        asks = data.get("a") or []
        reception_ms = now_ms()
        try:
            ts_ms = int(data["E"])
        except (KeyError, TypeError, ValueError, OverflowError):
            await BOOK_STORE.drop_exchange("binance")
            raise BookResyncRequired(
                f"invalid Binance orderbook event timestamp for {symbol}"
            ) from None
        lag_s = (reception_ms - ts_ms) / 1000
        if ts_ms > 0 and lag_s > SETTINGS.BINANCE_BOOK_MAX_EVENT_LAG_SECONDS:
            # L73-T: tarde. depth10 es una foto entera y la siguiente la sustituye: no hay nada que volver a pedir. Esta moneda se queda
            # sin libro hasta su primera foto dentro del plazo, y la conexion sigue: por ella vienen tambien los de las otras.
            BINANCE_BOOK_STALE_TOTAL += LIBROS_TARDE.tarde(symbol, lag_s)
            await BOOK_STORE.drop(symbol, "binance")
            return
        if (hora := hora_del_libro(ts_ms, reception_ms)) is None:
            BINANCE_BOOK_STALE_TOTAL += 1
            LOGGER.warning(
                "binance_orderbook_invalid_event_time symbol=%s lag_seconds=%.3f",
                symbol,
                lag_s,
            )
            await BOOK_STORE.drop_exchange("binance")
            raise BookResyncRequired(
                f"invalid Binance orderbook event time for {symbol}"
            )
        await BOOK_STORE.set_snapshot(symbol, "binance", bids, asks, hora)
        if LIBROS_TARDE.ratos:
            LIBROS_TARDE.a_tiempo(symbol)
    elif event_type == "forceOrder":
        order = data.get("o") or {}
        parsed = valid_trade(order.get("p") or order.get("ap"), order.get("q"), order.get("T") or data.get("E"))
        if parsed is None:
            liq_ilegible(symbol, "binance", order.get("p") or order.get("ap"), order.get("q"), order.get("T") or data.get("E"))
            return
        price, qty, event_ms = parsed
        order_side = str(order.get("S", "")).upper()
        side = "long" if order_side == "SELL" else "short"
        event_id = f"{symbol}:{event_ms}:{order_side}:{price}:{qty}"
        # `p` es el precio de la orden forzada (limite, ~0.4 % mas alla del mercado); `ap` el precio MEDIO al que se
        # ejecuto. Mensaje de la documentacion de binance (Liquidation Order Streams):
        #   {"e":"forceOrder","E":1568014460893,"o":{"s":"BTCUSDT","S":"SELL","o":"LIMIT","f":"IOC","q":"0.014",
        #    "p":"9910","ap":"9910","X":"FILLED","l":"0.014","z":"0.014","T":1568014460893}}
        # price/notional_usd/event_id siguen saliendo de `p` (la historia no cambia de significado); `ap` va aparte.
        avg_price = precio_ejecutado(order.get("ap"))
        await safe_liq_put((datetime.fromtimestamp(event_ms / 1000, UTC), symbol, "binance", side, price * qty, price, qty, event_id,
                            avg_price))
    elif stream.endswith("@aggTrade"):  # por el canal de operaciones y sin decir que lo es: no es silencio de esa moneda (COMB1)
        ESCUCHA["binance"].tira(symbol, data.get("p"), data.get("q"), data.get("T") or data.get("E"))


async def binance_market_loop(
    pool: asyncpg.Pool | None = None,
    ownership: ServiceOwnership | None = None,
) -> None:
    """Liquidaciones Binance. Las URLs legacy se decomisaron el 2026-04-23: forceOrder
    solo emite en el endpoint /market nuevo; el libro sigue en la conexion legacy."""
    pairs = [FUTURES_PAIR_MAP[s].lower() for s in ACTIVE_SYMBOLS]
    url = BINANCE_MARKET_STREAM_BASE + "/".join(f"{p}@forceOrder" for p in pairs)
    reintento = Reintento(WS_RECONNECT_INITIAL_SECONDS, WS_RECONNECT_MAX_SECONDS, APERTURAS_OTRAS)
    while True:
        reintento.abre()
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=None, max_size=2_000_000) as ws:
                LIQ_WS["binance"] = ws
                LIQ_FEED_CONNECTED["binance"] = True
                await persist_liquidation_feed_state(
                    pool,
                    "binance",
                    "ok",
                    "forceOrder connection open",
                    ownership=ownership,
                )
                LOGGER.info("binance_market_connected streams=%d", len(pairs))
                async for raw in mensajes(ws):
                    reintento.llega()
                    await handle_binance(json.loads(raw))
        except asyncio.CancelledError:
            LIQ_FEED_CONNECTED["binance"] = False
            await persist_liquidation_feed_state(
                pool,
                "binance",
                "degraded",
                "forceOrder connection closed",
                ownership=ownership,
            )
            raise
        except ServiceOwnershipLost:
            raise
        except (ConnectionClosed, TimeoutError, OSError, json.JSONDecodeError) as exc:
            LOGGER.warning("binance_market_disconnected error=%s retry=%.1fs", type(exc).__name__, reintento.espera())
        except Exception:
            LOGGER.exception("binance_market_ws_error retry=%.1fs", reintento.espera())
        LIQ_WS.pop("binance", None)
        LIQ_FEED_CONNECTED["binance"] = False
        await persist_liquidation_feed_state(
            pool,
            "binance",
            "degraded",
            "forceOrder connection closed",
            ownership=ownership,
        )
        await asyncio.sleep(reintento.espera())


async def bybit_loop(
    pool: asyncpg.Pool | None = None,
    ownership: ServiceOwnership | None = None,
) -> None:
    pairs = [FUTURES_PAIR_MAP[s] for s in ACTIVE_SYMBOLS]
    args = []
    for pair in pairs:
        args.extend([f"publicTrade.{pair}", f"orderbook.50.{pair}", f"allLiquidation.{pair}"])
    reintento = Reintento(WS_RECONNECT_INITIAL_SECONDS, WS_RECONNECT_MAX_SECONDS)
    ESCUCHA["bybit"].corte()  # hasta la primera operacion no se ha oido nada
    while True:
        reintento.abre()
        try:
            async with websockets.connect(BYBIT_LINEAR_WS, ping_interval=20, ping_timeout=None, max_size=2_000_000) as ws:
                LIQ_WS["bybit"] = ws
                await ws.send(json.dumps({"op": "subscribe", "args": args}))
                LOGGER.info("bybit_linear_connected topics=%d", len(args))
                async for raw in mensajes(ws):
                    ESCUCHA["bybit"].mensaje()
                    reintento.llega()
                    message = json.loads(raw)
                    if message.get("op") == "subscribe":
                        if message.get("success") is True:
                            LIQ_FEED_CONNECTED["bybit"] = True
                            await persist_liquidation_feed_state(
                                pool,
                                "bybit",
                                "ok",
                                "allLiquidation subscription confirmed",
                                ownership=ownership,
                            )
                        else:
                            LIQ_FEED_CONNECTED["bybit"] = False
                            await persist_liquidation_feed_state(
                                pool,
                                "bybit",
                                "error",
                                f"subscription rejected: {message.get('ret_msg')!s}"[:500],
                                ownership=ownership,
                            )
                        continue
                    await handle_bybit(message)
                LOGGER.warning("bybit_linear_disconnected error=- code=%s retry=%.1fs", ESCUCHA["bybit"].cierre(ws=ws), reintento.espera())
        except asyncio.CancelledError:
            ESCUCHA["bybit"].corte()
            LIQ_FEED_CONNECTED["bybit"] = False
            await persist_liquidation_feed_state(
                pool,
                "bybit",
                "degraded",
                "allLiquidation connection closed",
                ownership=ownership,
            )
            raise
        except ServiceOwnershipLost:
            raise
        except BookResyncRequired as exc:
            LOGGER.warning("bybit_linear_resync reason=%s code=%s retry=%.1fs", exc, ESCUCHA["bybit"].cierre(exc), reintento.espera())
        except (ConnectionClosed, TimeoutError, OSError, json.JSONDecodeError) as exc:
            LOGGER.warning(
                "bybit_linear_disconnected error=%s code=%s retry=%.1fs", type(exc).__name__, ESCUCHA["bybit"].cierre(exc), reintento.espera()
            )
        except Exception:
            LOGGER.exception("bybit_linear_ws_error retry=%.1fs", reintento.espera())
        LIQ_WS.pop("bybit", None)
        LIQ_FEED_CONNECTED["bybit"] = False
        await persist_liquidation_feed_state(
            pool,
            "bybit",
            "degraded",
            "allLiquidation connection closed",
            ownership=ownership,
        )
        await BOOK_STORE.drop_exchange("bybit")
        ESCUCHA["bybit"].corte()
        mark_exchange_disconnected("bybit")
        await asyncio.sleep(reintento.espera())


def parse_sequence(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None


def bybit_liquidated_position_side(raw_side: object) -> str | None:
    side = str(raw_side or "").strip().upper()
    if side == "BUY":
        return "long"
    if side == "SELL":
        return "short"
    return None


async def handle_bybit(message: dict[str, Any]) -> None:
    topic = str(message.get("topic", ""))
    if not topic:
        return
    parts = topic.split(".")
    pair = parts[-1].upper()
    symbol = PAIR_SYMBOL_MAP.get(pair)
    if not symbol or symbol not in ACTIVE_SYMBOL_SET:
        return
    data = message.get("data") or []
    if topic.startswith("publicTrade"):
        trades = data if isinstance(data, list) else [data]
        if not trades and message.get("data") != []:  # nada que leer, y tampoco dice que no hubiera nada (COMB1)
            ESCUCHA["bybit"].tira(symbol, None, None, message.get("ts"))
        for trade in trades:
            parsed = valid_trade(trade.get("p"), trade.get("v"), trade.get("T") or message.get("ts"))
            if parsed is None:
                ESCUCHA["bybit"].tira(symbol, trade.get("p"), trade.get("v"), trade.get("T") or message.get("ts"))
                continue
            price, qty, event_ms = parsed
            is_buy = str(trade.get("S", "")).lower() == "buy"
            await TRADE_STORE.add(symbol, "bybit", event_ms, price, qty, is_buy)
            ESCUCHA["bybit"].oye(symbol, event_ms)
            # Sin numero: `i` es un uuid (282.825 mensajes de 2026-12-22 y 184.311 de la cinta) y `seq` no cuenta operaciones: aqui no se
            # ve si falta una (CIN2-N4).
            LAST_TRADE_EVENT[clave] = oido.reloj_de(event_ms, LAST_TRADE_EVENT[clave := (symbol, "bybit")])
    elif topic.startswith("orderbook"):
        if not isinstance(data, dict):
            return
        reception_ms = now_ms()
        raw_ts = message.get("ts")
        if raw_ts is None:
            raw_ts = data.get("ts")
        try:
            ts_ms = int(raw_ts)
        except (TypeError, ValueError, OverflowError):
            await BOOK_STORE.drop_exchange("bybit")
            raise BookResyncRequired(
                f"invalid Bybit orderbook event timestamp for {symbol}"
            ) from None
        if (hora := hora_del_libro(ts_ms, reception_ms)) is None:
            await BOOK_STORE.drop_exchange("bybit")
            raise BookResyncRequired(
                f"invalid Bybit orderbook event time for {symbol}"
            )
        bids = data.get("b") or []
        asks = data.get("a") or []
        update_id = parse_sequence(data.get("u"))
        cross_seq = parse_sequence(data.get("seq"))
        if message.get("type") == "snapshot" or update_id == 1:
            if update_id is None:
                await BOOK_STORE.drop_exchange("bybit")
                raise BookResyncRequired(f"Bybit snapshot missing update ID for {symbol}")
            await BOOK_STORE.set_snapshot(
                symbol,
                "bybit",
                bids,
                asks,
                hora,
                update_id=update_id,
                cross_seq=cross_seq,
            )
        else:
            if not await BOOK_STORE.apply_delta(
                symbol,
                "bybit",
                bids,
                asks,
                hora,
                update_id=update_id,
                cross_seq=cross_seq,
            ):
                LOGGER.warning(
                    "bybit_orderbook_update_gap symbol=%s update_id=%s cross_seq=%s",
                    symbol,
                    update_id,
                    cross_seq,
                )
                raise BookResyncRequired(f"Bybit orderbook update ID gap for {symbol}")
    elif topic.startswith("allLiquidation"):
        liqs = data if isinstance(data, list) else [data]
        for liq in liqs:
            parsed = valid_trade(liq.get("p"), liq.get("v") or liq.get("qty"), liq.get("T") or message.get("ts"))
            if parsed is None:
                liq_ilegible(symbol, "bybit", liq.get("p"), liq.get("v") or liq.get("qty"), liq.get("T") or message.get("ts"))
                continue
            price, qty, event_ms = parsed
            side = bybit_liquidated_position_side(liq.get("S"))
            if side is None:
                LOGGER.warning(
                    "bybit_liquidation_invalid_side symbol=%s raw_side=%r",
                    symbol,
                    liq.get("S"),
                )
                liq_ilegible(symbol, "bybit", price, qty, event_ms)
                continue
            raw_side = str(liq.get("S", "")).upper()
            event_id = str(liq.get("id") or f"{symbol}:{event_ms}:{raw_side}:{price}:{qty}")
            # Bybit no da precio de ejecucion: `p` es el de quiebra. Mensaje de la documentacion de bybit (All
            # Liquidation): {"topic":"allLiquidation.ROSEUSDT","type":"snapshot","ts":1739502303204,
            #   "data":[{"T":1739502302929,"s":"ROSEUSDT","S":"Sell","v":"20000","p":"0.04499"}]}
            # avg_price NULL: la pagina busca la ejecucion en la cinta de bybit_linear.
            await safe_liq_put((datetime.fromtimestamp(event_ms / 1000, UTC), symbol, "bybit", side, price * qty, price, qty, event_id,
                                None))


def liq_ilegible(symbol: str, exchange: str, precio: object, cantidad: object, ts_ms: object) -> None:
    """CAP-9 · una liquidacion que llego y no se guarda. Su segundo se declara; con una fecha que no se cree (como en Escucha.tira), el de
    ahora. A precio o cantidad 0 no falta nada."""
    if oido.sin_volumen(precio, cantidad):
        return
    try:
        hora = int(ts_ms) // 1000  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        hora = 0
    item = (symbol, exchange, datetime.fromtimestamp(hora if abs(hora - time.time()) < oido.PODA_SEGUNDOS else int(time.time()), UTC))
    LIQ_GAP_PENDING.add(item)
    LIQ_ILEGIBLES.add(item)
    LOGGER.warning("liquidation_unreadable symbol=%s exchange=%s price=%r qty=%r ts=%r", symbol, exchange, precio, cantidad, ts_ms)


async def safe_liq_put(item: tuple[datetime, str, str, str, float, float, float, str, float | None]) -> None:
    global LIQ_DROPPED
    try:
        LIQ_QUEUE.put_nowait(item)
    except asyncio.QueueFull:
        LIQ_DROPPED += 1
        loss_at = datetime.now(UTC)
        LIQ_LOSS_PENDING[item[2]] = loss_at
        event_at = item[0] if isinstance(item[0], datetime) else loss_at
        if event_at.tzinfo is None or event_at.utcoffset() is None:
            event_at = event_at.replace(tzinfo=UTC)
        LIQ_GAP_PENDING.add((item[1], item[2], event_at.astimezone(UTC)))
        if LIQ_DROPPED == 1 or LIQ_DROPPED % 100 == 0:
            LOGGER.warning("liquidation_queue_overflow dropped_total=%d queue_size=%d", LIQ_DROPPED, LIQ_QUEUE.qsize())




# CERT1 · el cursor del bucle que certifica, para que monitor() diga si se atrasa. Vacio si este proceso no certifica.
CERTIFICACION: dict[str, CertificationCursor] = {}
CERTIFICACION_DICHA = {"en": 0.0}  # el log lo repite cada CERTIFICACION_REPITE_S; el latido, en cada vuelta
CERTIFICACION_REPITE_S = 900.0


def aviso_certificacion(ahora: float) -> str | None:
    """Lo que monitor() pone en el latido de scalp si la certificacion lleva demasiado sin acabar una pasada entera."""
    cursor = CERTIFICACION.get("cursor")
    aviso = aviso_de_atraso(cursor, ahora) if cursor is not None else None
    if aviso is None:
        if CERTIFICACION_DICHA["en"]:
            LOGGER.warning("certificacion_al_dia: ya acaba pasadas enteras")
        CERTIFICACION_DICHA["en"] = 0.0
    elif not CERTIFICACION_DICHA["en"] or ahora - CERTIFICACION_DICHA["en"] >= CERTIFICACION_REPITE_S:
        CERTIFICACION_DICHA["en"] = ahora
        LOGGER.error("certificacion_atrasada: %s; sin certificado una señal no cuenta como evidencia", aviso)
    return aviso


async def persist_scalp_signals(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> None:
    certification_cursor = CertificationCursor()  # PR 17: la certificacion no vuelve a leer lo ya resuelto
    if owns_global_cleanup(SETTINGS.COLLECTOR_SHARD_INDEX):
        CERTIFICACION["cursor"] = certification_cursor
    while True:
        await asyncio.sleep(SETTINGS.SCALP_SIGNAL_INTERVAL_SECONDS)
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    records: list[tuple[object, ...]] = []
                    ledger_ok = True
                    for symbol in ACTIVE_SYMBOLS:
                        ctx = await scalp_context(conn, symbol)
                        summary = compute_scalp_summary(ctx)
                        if summary["long_score"] is None or summary["short_score"] is None:
                            # L75: nada medido. Las dos tablas exigen una cifra y un 0 seria inventado: no hay fila.
                            LOGGER.warning("scalp_signal_sin_medida symbol=%s", symbol)
                            continue
                        records.append(
                            (
                                datetime.now(UTC),
                                symbol,
                                float(summary["long_score"]),
                                float(summary["short_score"]),
                                str(summary["state"]),
                                str(summary["confidence"]),
                                str(summary["reason"]),
                                summary.get("fut_delta_1m"),
                                summary.get("fut_delta_3m"),
                                summary.get("spot_delta_3m"),
                                summary.get("diff_3m"),
                                summary.get("spot_fut_divergence_norm"),
                                summary.get("book_status"),
                                summary.get("book_lag_seconds"),
                                summary.get("basis_bps"),
                                summary.get("absorption"),
                            )
                        )
                        try:
                            # Savepoint: a ledger-only defect must not roll back the
                            # operational snapshot. The outer fenced transaction still
                            # holds the ServiceOwnership generation lock.
                            async with conn.transaction():
                                await persist_signal_observations(
                                    conn,
                                    symbol,
                                    ctx,
                                    summary,
                                    collector_generation=(
                                        ownership.generation if ownership else None
                                    ),
                                    collector_shard_index=SETTINGS.COLLECTOR_SHARD_INDEX,
                                    collector_shard_count=SETTINGS.COLLECTOR_SHARD_COUNT,
                                )
                        except ServiceOwnershipLost:
                            raise
                        except Exception:
                            ledger_ok = False
                            LOGGER.exception(
                                "signal_ledger_persist_failed symbol=%s", symbol
                            )
                    await conn.executemany(
                        """
                        INSERT INTO scalp_signal_snapshot(
                          ts,symbol,long_score,short_score,state,confidence,reason,
                          fut_delta_1m,fut_delta_3m,spot_delta_3m,diff_3m,
                          spot_fut_divergence_norm,book_status,book_lag_seconds,basis_bps,absorption
                        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
                        ON CONFLICT(symbol,ts) DO NOTHING
                        """,
                        records,
                    )
                    if ledger_ok:
                        LAST_FLUSH["ledger"] = time.monotonic()
                    if owns_global_cleanup(SETTINGS.COLLECTOR_SHARD_INDEX):
                        try:
                            async with conn.transaction():
                                await materialize_due_signal_outcomes(conn)
                        except ServiceOwnershipLost:
                            raise
                        except Exception:
                            LOGGER.exception("signal_outcome_materialization_failed")
                        else:
                            LAST_FLUSH["outcomes"] = time.monotonic()
                    LAST_FLUSH["signals"] = time.monotonic()

                # PR25 (A3-01): certify research knowledge-time visibility only
                # AFTER the source-writing outer fenced transaction above has
                # exited/committed. This is a deliberately DISTINCT, later
                # transaction -- never a nested savepoint inside the block
                # above -- because a savepoint does not become durable until
                # the outer transaction commits, and certification must only
                # ever read already-committed source state. A certification
                # failure must not roll back or otherwise affect the already
                # committed source evidence; it is logged and retried on the
                # next tick.
                if owns_global_cleanup(SETTINGS.COLLECTOR_SHARD_INDEX):
                    try:
                        await run_certification_cycle(
                            conn, ownership=ownership, cursor=certification_cursor
                        )
                    except ServiceOwnershipLost:
                        raise
                    except Exception:
                        LOGGER.exception("research_visibility_certification_failed")
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("scalp_signal_snapshot_failed")


async def monitor(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> None:
    while True:
        await asyncio.sleep(30)
        await corta_binance_mudo()
        now = time.monotonic()
        feed_lags = {key: (int(now - value) if value else -1) for key, value in LAST_TRADE_EVENT.items()}
        flush_lags = {k: (int(now - v) if v else -1) for k, v in LAST_FLUSH.items()}
        book_lags = await BOOK_STORE.symbol_exchange_lags()
        expected = set(LAST_TRADE_EVENT)
        rt_buckets, minute_buckets = await TRADE_STORE.size()
        # Los contadores que publica /metrics, delante de los retrasos: con las tres monedas no cabe todo (FIN1-N5).
        piezas = [
            f"symbols={','.join(ACTIVE_SYMBOLS) or 'none'}",
            f"liq_dropped:{LIQ_DROPPED}",
            f"trade_dropped_buckets:{TRADESTORE_DROPPED_BUCKETS}",
            f"trade_dropped_trades:{TRADESTORE_DROPPED_TRADES}",
            f"binance_book_stale:{BINANCE_BOOK_STALE_TOTAL}",
            f"binance_reconnects:{BINANCE_BOOK_RECONNECT_TOTAL}",
            f"trade_buckets_rt:{rt_buckets}",
            f"trade_buckets_minute:{minute_buckets}",
            f"liq_queue:{LIQ_QUEUE.qsize()}",
            *(f"flush_{k}:{v}s" for k, v in flush_lags.items()),
            *(f"trade_{exchange}_{symbol.split('USDT')[0]}:{lag}s" for (symbol, exchange), lag in sorted(feed_lags.items())),
            *(f"book_{exchange}_{symbol.split('USDT')[0]}:{lag}s" for (symbol, exchange), lag in sorted(book_lags.items())),
        ]
        feed_ok = all_expected_fresh(feed_lags, expected, 90)
        outcomes_ok = (
            not owns_global_cleanup(SETTINGS.COLLECTOR_SHARD_INDEX)
            or 0
            <= flush_lags.get("outcomes", -1)
            < max(90, SETTINGS.SCALP_SIGNAL_INTERVAL_SECONDS * 4)
        )
        flush_ok = (
            0 <= flush_lags.get("trades", -1) < 30
            and 0 <= flush_lags.get("books", -1) < 30
            and 0 <= flush_lags.get("ledger", -1) < max(90, SETTINGS.SCALP_SIGNAL_INTERVAL_SECONDS * 4)
            and 0 <= flush_lags.get("signals", -1) < max(90, SETTINGS.SCALP_SIGNAL_INTERVAL_SECONDS * 4)
            and outcomes_ok
        )
        queue_ok = LIQ_QUEUE.qsize() < int(LIQ_QUEUE.maxsize * 0.8)
        book_ok = all_expected_fresh(book_lags, expected, SETTINGS.BINANCE_BOOK_STALE_SECONDS)
        store_ok = rt_buckets <= SETTINGS.TRADESTORE_MAX_BUCKETS_PER_KEY * len(ACTIVE_SYMBOLS) * 3
        atrasada = aviso_certificacion(now)  # va lo primero del detalle: los lectores lo cortan (K05, a 110)
        status = (
            "ok"
            if not ACTIVE_SYMBOLS
            or (feed_ok and flush_ok and queue_ok and book_ok and store_ok)
            else "degraded"
        )
        detalle = piezas_enteras([atrasada, *piezas] if atrasada else piezas)
        try:
            async with pool.acquire() as conn:
                # Certificacion atrasada: «degraded» solo la fila de ESTE proceso (scalp:0/1), que ven healthz, el vigia y K05. La
                # de «scalp» la leen data_confidence y los feeds: con ella, DECIDE decia NO EVALUABLE con las capturas buenas.
                async with conn.transaction() if atrasada else contextlib.nullcontext():
                    await heartbeat_shard(
                        conn,
                        "scalp",
                        SETTINGS.COLLECTOR_SHARD_INDEX,
                        SETTINGS.COLLECTOR_SHARD_COUNT,
                        status=status,
                        detail=detalle,
                        ownership=ownership,
                    )
                    if atrasada:
                        fila = f"scalp:{SETTINGS.COLLECTOR_SHARD_INDEX}/{SETTINGS.COLLECTOR_SHARD_COUNT}"
                        await heartbeat(conn, fila, status="degraded", detail=detalle)
                if ACTIVE_SYMBOLS:
                    await persist_liquidation_health_snapshot(conn, ownership)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("scalp_heartbeat_failed")
        if ACTIVE_SYMBOLS and time.monotonic() - CANAL_MUDO["ultima"] >= CANAL_MUDO_CADA_S:
            CANAL_MUDO["ultima"] = time.monotonic()
            await vigila_canal_mudo(pool, ownership)


async def corta_binance_mudo() -> bool:
    """Cierra la conexion de futuros de Binance en la que una moneda lleva BINANCE_MUDO_S callada; su bucle reconecta solo. La otra sigue.

    El plazo del pong solo ve una conexion muerta. Con ella viva, las operaciones o el libro de una moneda podian callar, y lo curaba de
    paso el corte de cada hora. Lo normal son cientos de mensajes por minuto en cada uno."""
    cortada = False
    for conexion, ws in list(BINANCE_WS.items()):
        callados = sorted(f"{s}:{de}" for (s, de), t in BINANCE_OIDO.items() if de == conexion and time.monotonic() - t > BINANCE_MUDO_S)
        if not callados:
            continue
        LOGGER.warning("binance_futures_canal_mudo canales=%s", ",".join(callados))
        cortada = True
        try:
            await asyncio.wait_for(ws.close(), timeout=15)
        except Exception:
            LOGGER.exception("binance_futures_canal_mudo_no_cierra")
    return cortada


async def vigila_canal_mudo(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> set[str]:
    """C2: escribe las horas de canal mudo (app/liq_canal_mudo.py) y reconecta el venue de la hora recien cerrada.

    Si falla, se dice y monitor() sigue: la hora no se marca como juzgada y la vuelta siguiente la vuelve a mirar."""
    # import local: uno en la cabecera bajaria la linea de LIQUIDATION_INSERT_SQL, que el grafo de impacto fija
    from app import liq_canal_mudo

    try:
        async with pool.acquire() as conn:
            venues = await liq_canal_mudo.vuelta(
                conn, ahora=datetime.now(UTC), symbols=ACTIVE_SYMBOLS,
                transaccion=lambda: fenced_transaction(conn, ownership),
            )
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("liq_canal_mudo_failed")
        return set()
    for venue in sorted(venues):
        await reconecta_liquidaciones(venue)
    return venues


async def reconecta_liquidaciones(exchange: str) -> bool:
    """Cierra el websocket de liquidaciones del venue; su bucle (binance_market_loop / bybit_loop) reconecta solo.

    En bybit es la misma conexion que publicTrade y orderbook.50: se cortan tambien, como en cualquier reconexion."""
    ws = LIQ_WS.get(exchange)
    if ws is None:
        return False
    LOGGER.warning("liq_canal_mudo_reconnect exchange=%s", exchange)
    try:
        await asyncio.wait_for(ws.close(), timeout=15)
    except Exception:
        LOGGER.exception("liq_canal_mudo_reconnect_failed exchange=%s", exchange)
    return True


def owns_global_cleanup(shard_index: int) -> bool:
    return shard_index == 0


async def cleanup_expired_rows(conn: asyncpg.Connection) -> None:
    await apply_temporal_retention(
        conn,
        "futures_trades_realtime",
        SETTINGS.SCALP_TRADE_RETENTION_HOURS,
    )
    # futures_trades_agg debe cubrir una sesion NYSE completa (24h) para que
    # daily_agg pueda calcular el CVD de futuros de Binance+Bybit; ver
    # SCALP_MINUTE_RETENTION_HOURS.
    await conn.execute(
        "DELETE FROM futures_trades_agg "
        "WHERE ts < now()-($1::int * interval '1 hour')",
        SETTINGS.SCALP_MINUTE_RETENTION_HOURS,
    )
    await apply_temporal_retention(
        conn,
        "orderbook_snapshot",
        SETTINGS.SCALP_ORDERBOOK_RETENTION_HOURS,
    )
    await apply_temporal_retention(
        conn,
        "liquidations_realtime",
        SETTINGS.LIQ_REALTIME_RETENTION_DAYS * 24,
    )
    await apply_temporal_retention(
        conn,
        "scalp_signal_snapshot",
        SETTINGS.SCALP_SIGNAL_RETENTION_HOURS,
    )


async def cleanup(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    await cleanup_expired_rows(conn)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("scalp_cleanup_failed")


async def main() -> None:
    # T4 B: el guardian comun (app/guardian.py), ANTES del cerrojo y del pool: un arranque colgado tambien se ve. Sin
    # simbolos no hay escritor y no se exige progreso: solo el pulso del bucle.
    # Remate R1 (R1-2): lo retenido vive hasta TRADESTORE_MAX_BUCKET_MINUTES (TRADE_STORE.prune); ese es su tope.
    # Fase 2 PR 1 (C1): la retencion efectiva, en el journal, para verificarla sin leer el entorno.
    LOGGER.info("liq_realtime_retention_days=%d", SETTINGS.LIQ_REALTIME_RETENTION_DAYS)
    guardia = Guardian("scalp", ["scalp"] if ACTIVE_SYMBOLS else [],
                       topes={"scalp": SETTINGS.TRADESTORE_MAX_BUCKET_MINUTES * 60.0}).arranca()
    try:
        await _corre(guardia)
    finally:
        guardia.cierra()


async def _corre(guardia: Guardian) -> None:
    service_lock = await acquire_service_lock(
        SETTINGS,
        "scalp",
        SETTINGS.COLLECTOR_SHARD_INDEX,
        SETTINGS.COLLECTOR_SHARD_COUNT,
    )
    pool = await create_pool(
        SETTINGS,
        application_name=(
            f"coinalyze-scalp-{SETTINGS.COLLECTOR_SHARD_INDEX}-"
            f"{SETTINGS.COLLECTOR_SHARD_COUNT}"
        ),
        ownership=service_lock,
    )
    tasks = [
        asyncio.create_task(
            monitor_service_lock(
                service_lock,
                "scalp",
                SETTINGS.COLLECTOR_SHARD_INDEX,
                SETTINGS.COLLECTOR_SHARD_COUNT,
            ),
            name="service-lock",
        ),
        asyncio.create_task(monitor(pool, service_lock)),
    ]
    if owns_global_cleanup(SETTINGS.COLLECTOR_SHARD_INDEX):
        tasks.append(asyncio.create_task(cleanup(pool, service_lock)))
    if ACTIVE_SYMBOLS:
        async with pool.acquire() as conn:
            await reset_liquidation_feed_health(conn, service_lock)
        # Z2-11: lo mismo para las operaciones, antes de abrir ningun websocket.
        pendientes = await relevo.declara(pool, service_lock, relevo.FUTUROS, {s: s for s in ACTIVE_SYMBOLS})
        if pendientes:
            tasks.append(asyncio.create_task(relevo.cierra(
                pool, service_lock, relevo.FUTUROS, pendientes,
                lambda venue: any(t > 0 for (_, v), t in LAST_TRADE_EVENT.items() if v == venue))))
        tasks.extend(
            (
                asyncio.create_task(binance_loop()),
                asyncio.create_task(binance_libro_loop()),
                asyncio.create_task(binance_market_loop(pool, service_lock)),
                asyncio.create_task(bybit_loop(pool, service_lock)),
                asyncio.create_task(flush_trades(pool, service_lock, guardia)),
                asyncio.create_task(minutos_enteros().siempre(pool, service_lock)),
                asyncio.create_task(flush_books(pool, service_lock)),
                asyncio.create_task(flush_liquidations(pool, service_lock)),
                asyncio.create_task(persist_scalp_signals(pool, service_lock)),
            )
        )
    # SIGTERM sin manejador mata el proceso en el acto y este `finally` no llega a
    # correr: por eso cada parada se llevaba por delante los minutos que seguian en RAM.
    # Con el Event, la senal solo despierta a main() y el apagado pasa por el drenaje.
    parada = asyncio.Event()
    bucle = asyncio.get_running_loop()
    for senal in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            bucle.add_signal_handler(senal, parada.set)
    trabajo = asyncio.gather(*tasks)
    espera = asyncio.create_task(parada.wait(), name="parada")
    try:
        await asyncio.wait({trabajo, espera}, return_when=asyncio.FIRST_COMPLETED)
        if trabajo.done():
            # Se murio solo: la excepcion tiene que salir para que systemd lo vea, pero
            # despues del drenaje del finally.
            await trabajo
    finally:
        # El instante en que se deja de escuchar, tomado antes de cancelar nada: los
        # segundos del desmontaje no son cobertura. Misma razon que en ws_collector.
        parando = time.time()
        conexiones.empieza_la_parada(pool)
        espera.cancel()
        for task in tasks:
            task.cancel()
        trabajo.cancel()
        # Se espera a TODAS las tareas, no a la primera que caiga. `trabajo` es un
        # gather sin return_exceptions: termina en cuanto una hija lanza, y si se
        # continuara ahi el pool se cerraria mientras las demas aun se desmontan. Dos de
        # los lazos escriben en la base dentro de su except CancelledError, y con el
        # gather a secas fallaban con "pool is closed" en cada parada. Con tope de 10 s
        # porque el drenaje importa mas que un desmontaje limpio.
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=10)
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await trabajo
        # A la vez, cada uno con su conexion: una tabla bloqueada no deja al otro sin tiempo (PARADA_S, 25 de los 30 s de systemd).
        for r in await asyncio.gather(drenar_minutos(pool, service_lock, fin=parando), drenar_liquidaciones(pool, service_lock),
                                      return_exceptions=True):
            if isinstance(r, BaseException):
                LOGGER.error("scalp_drain_failed", exc_info=r)
        await pool.close()
        await service_lock.close()


if __name__ == "__main__":
    asyncio.run(main())
