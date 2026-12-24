from __future__ import annotations

import asyncio
import json
import logging
import math
import signal
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import asyncpg
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from app import conexiones, minuto_entero, relevo
from app import escucha as oido
from app.config import SPOT_PAIR_MAP, WHALE_THRESHOLD_MAP, WS_SYMBOL_MAP, Settings, get_settings
from app.datos import spot_trades_agg
from app.db import (
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat,
    heartbeat_owned,
    heartbeat_shard,
    monitor_service_lock,
    wait_for_stop_or_lock_loss,
)
from app.escucha import Callados, Escucha, Totales, mensajes
from app.guardian import Guardian
from app.logging_setup import configure_logging
from app.sharding import assigned_symbols

LOGGER = logging.getLogger(__name__)
BINANCE_STREAM_BASE = "wss://stream.binance.com:9443/stream?streams="
BYBIT_URL = "wss://stream.bybit.com/v5/public/spot"
MAX_NOTIONAL_USD = 1_000_000_000_000.0
WHALE_TRADE_THRESHOLD = WHALE_THRESHOLD_MAP
LATE_TRADE_GRACE_SECONDS = 125.0
# CAP-4. Se lee como los demas colectores (escucha.mensajes): un pong que espera en el socket detras de lo que aun no se ha leido ya no
# cuelga la conexion, y la cola, la de app/orderflow.py, le da a una rafaga donde esperar antes de que la bolsa vea parado a su lector.
COLA = 1024
CANAL_MUDO_S = 60.0  # sin un mensaje en esto se corta y se vuelve a abrir, conteste o no la conexion: lo de siempre
# K52 · el minuto que contiene el arranque se escribe CORTO y hoy pasa por completo.
# No es una perdida nueva -medida el 2026-08-26 en 0.221 del trade_count de los vecinos,
# con la linea base del dia en 0.923- pero es peor que una ausencia porque no se ve.
# Se marca con los segundos que este proceso estuvo realmente escuchando.
PROCESO_INICIADO = time.time()
# A2 · los cortes de cada venue a mitad de minuto (app/escucha.py)
ESCUCHA: dict[str, Escucha] = {"binance": Escucha("binance"), "bybit": Escucha("bybit")}


def segundos_cubiertos(
    ts: int, inicio: float | None = None, fin: float | None = None, cortes=()
) -> int:
    """Segundos del minuto que empieza en ts con el colector ya escuchando.

    `fin` es el instante en que el colector DEJO de escuchar. Sin el, esta funcion solo
    conocia el ARRANQUE y devolvia 60 para cualquier minuto que empezara despues -incluido
    el que el drenaje de apagado escribe cuando la parada cruza el borde del minuto-. Medido
    en 140: el 2026-09-04T17:16 el colector se fue en el segundo 55 y la fila decia 60.
    K92 lo cazo; el `MIN` del combinado solo lo heredaba.

    Con `fin=None` el resultado es identico al de antes: es una extension, no un cambio.

    `cortes` son los tramos en que el venue no se oia (app/escucha.py, que es quien cuenta): caer del
    segundo 20 al 56 deja 24 s, no 60. En la hora de la bolsa, y siempre por debajo (LR10-S).
    """

    return oido.segundos_cubiertos(ts, PROCESO_INICIADO if inicio is None else inicio, fin, cortes)


REALTIME_MAX_EVENT_AGE_SECONDS = 15.0


def admite_desde_ms() -> int:
    """El primer event_ms que el tiempo real admite ahora mismo.

    Es la UNICA frontera del plazo de llegada: con ella una ventana de 5 s sale -basta con que una suya llegue a tiempo- y
    `_retira_cerradas_locked` la aparta. Las demas de esa ventana entran por tarde que lleguen (`_ventana_locked`, L73T-N6).
    """
    return int((time.time() - REALTIME_MAX_EVENT_AGE_SECONDS) * 1000)


@dataclass
class Bucket:
    buy_vol_usd: float = 0.0
    sell_vol_usd: float = 0.0
    inst_buy_usd: float = 0.0
    inst_sell_usd: float = 0.0
    mid_buy_usd: float = 0.0
    mid_sell_usd: float = 0.0
    retail_buy_usd: float = 0.0
    retail_sell_usd: float = 0.0
    trade_count: int = 0
    revision: int = 0

    def add(self, usd_value: float, is_buy: bool, whale_threshold: float) -> None:
        if is_buy:
            self.buy_vol_usd += usd_value
        else:
            self.sell_vol_usd += usd_value
        if usd_value >= whale_threshold:
            field = "inst_buy_usd" if is_buy else "inst_sell_usd"
        elif usd_value >= 10_000:
            field = "mid_buy_usd" if is_buy else "mid_sell_usd"
        else:
            field = "retail_buy_usd" if is_buy else "retail_sell_usd"
        setattr(self, field, getattr(self, field) + usd_value)
        self.trade_count += 1
        self.revision += 1


@dataclass
class RtBucket:
    buy_vol_usd: float = 0.0
    sell_vol_usd: float = 0.0
    inst_buy_usd: float = 0.0
    inst_sell_usd: float = 0.0
    trade_count: int = 0
    last_px: float = 0.0
    last_event_ms: int = 0
    revision: int = 0
    confirmada: int = -1  # la ultima revision que la base confirmo; -1: ninguna

    def add(
        self, usd_value: float, is_buy: bool, price: float, event_ms: int, whale_threshold: float
    ) -> None:
        if is_buy:
            self.buy_vol_usd += usd_value
        else:
            self.sell_vol_usd += usd_value
        if usd_value >= whale_threshold:
            if is_buy:
                self.inst_buy_usd += usd_value
            else:
                self.inst_sell_usd += usd_value
        if event_ms >= self.last_event_ms:
            self.last_event_ms = event_ms
            self.last_px = price
        self.trade_count += 1
        self.revision += 1


class BucketStore:
    def __init__(self, max_bucket_minutes: int = 20, max_buckets_per_key: int = 30) -> None:
        self.minute: dict[tuple[str, str, int], Bucket] = {}
        self.realtime: dict[tuple[str, str, int], RtBucket] = {}
        # Ventanas de 5 s que no se escriben ahora: las ya escritas, por si les llega algo tarde, y las que solo tienen tardias (CAP-1).
        self._aparte: dict[tuple[str, str, int], RtBucket] = {}
        self._mas_vieja = math.inf  # el inicio mas antiguo de las dos memorias en la ultima `_prune_locked`
        self.totales = {"realtime": Totales(5), "minute": Totales(60)}  # que ventanas entran en el total de los dos (COMB1)
        self.lock = asyncio.Lock()
        self.max_bucket_minutes = max_bucket_minutes
        self.max_buckets_per_key = max_buckets_per_key
        self.dropped_buckets = 0
        self.dropped_trades = 0

    async def add(
        self, symbol: str, exchange: str, event_ms: int, price: float, qty: float, is_buy: bool
    ) -> None:
        usd_value = price * qty
        minute_ts = (event_ms // 60_000) * 60
        rt_ts = (event_ms // 5_000) * 5
        async with self.lock:
            abre = False
            minuto = self.minute.get((symbol, exchange, minute_ts))
            if minuto is None:
                abre = True
                minuto = self.minute[(symbol, exchange, minute_ts)] = Bucket()
            minuto.add(usd_value, is_buy, WHALE_TRADE_THRESHOLD[symbol])
            ventana = self.realtime.get((symbol, exchange, rt_ts))
            if ventana is None:
                ventana, sale = self._ventana_locked((symbol, exchange, rt_ts), event_ms)
                abre = abre or sale
            ventana.add(usd_value, is_buy, price, event_ms, WHALE_TRADE_THRESHOLD[symbol])
            if abre or self._mas_vieja < int(time.time()) - self.max_bucket_minutes * 60:
                self._prune_locked()

    def _ventana_locked(self, clave: tuple[str, str, int], event_ms: int) -> tuple[RtBucket, bool]:
        """La ventana de 5 s de una operacion cuando no esta entre las que se escriben, y si desde ahora lo esta.

        Sale si la operacion llega en su plazo. Y si no, tambien cuando la ventana ya tiene fila, o su mercado entro en el total como
        cero: lo escrito era corto, y el volcado siguiente lo rehace entero (L73T-N6). Si no, lo suyo se guarda aparte: con que una
        llegue a tiempo, la fila sale con todas."""
        aparte = self._aparte.pop(clave, None)
        if event_ms >= admite_desde_ms() or (aparte is not None and aparte.confirmada >= 0) or self.totales["realtime"].fue_cero(clave):
            self._retira_cerradas_locked()
            ventana = self.realtime[clave] = RtBucket() if aparte is None else aparte
            return ventana, True
        self.totales["realtime"].fuera(clave)
        ventana = self._aparte[clave] = RtBucket() if aparte is None else aparte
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
        """Olvida lo que pasa de los dos topes: la edad (max_bucket_minutes) y las ventanas por clave.

        Recorre las ventanas abiertas, asi que `add` no la llama en cada operacion (L31): solo cuando puede quitar algo.
        El tope por clave no se pasa sin abrir una ventana, y la edad no se cumple antes que la de la mas vieja, que se
        apunta aqui. Entre dos llamadas las ventanas solo se van: `_mas_vieja` puede quedarse corta (una llamada de mas,
        que no quita nada) y nunca larga. Lo que se olvida, y cuando, es lo mismo que recorriendolas en cada operacion.
        """
        cutoff = int(time.time()) - (self.max_bucket_minutes * 60)
        for store_name, store in (("minute", self.minute), ("realtime", self.realtime)):
            stale_keys = [key for key in store if key[2] < cutoff]
            for key in stale_keys:
                bucket = store.pop(key)
                self.totales[store_name].fuera(key)
                self.dropped_buckets += 1
                self.dropped_trades += bucket.trade_count
            grouped: dict[tuple[str, str], list[tuple[int, tuple[str, str, int]]]] = {}
            for key in store:
                grouped.setdefault((key[0], key[1]), []).append((key[2], key))
            for items in grouped.values():
                overflow = len(items) - self.max_buckets_per_key
                for _, key in sorted(items)[:max(0, overflow)]:
                    bucket = store.pop(key)
                    self.totales[store_name].fuera(key)
                    self.dropped_buckets += 1
                    self.dropped_trades += bucket.trade_count
        self._mas_vieja = min((key[2] for store in (self.minute, self.realtime) for key in store), default=math.inf)

    async def prune(self) -> None:
        async with self.lock:
            self._prune_locked()

    async def minute_snapshot(
        self,
        *,
        grace: float = LATE_TRADE_GRACE_SECONDS,
    ) -> list[tuple[tuple[str, str, int], Bucket]]:
        cutoff = time.time() - grace
        async with self.lock:
            return [
                (key, replace(bucket))
                for key, bucket in self.minute.items()
                if key[2] + 60 <= cutoff
            ]

    async def realtime_snapshot(self) -> list[tuple[tuple[str, str, int], RtBucket]]:
        """Las ventanas de 5 s cerradas que cambiaron desde la ultima revision confirmada, cada una con su total."""
        cutoff = time.time() - 3.0
        async with self.lock:
            self._retira_cerradas_locked()
            return [
                (key, replace(bucket))
                for key, bucket in self.realtime.items()
                if key[2] + 5 <= cutoff and bucket.revision != bucket.confirmada
            ]

    async def callados(self, tabla: str, snapshots) -> Callados:
        """Que mercados cuentan como cero en los totales de este volcado (escucha.Totales). Con el cerrojo: lo que dice la Escucha ya
        esta en la memoria, porque `oye` va detras de `add`."""
        async with self.lock:
            return self.totales[tabla].callados(snapshots, self.realtime if tabla == "realtime" else self.minute, ESCUCHA)

    async def ack_minute(self, snapshots: list[tuple[tuple[str, str, int], Bucket]]) -> None:
        async with self.lock:
            for key, snapshot in snapshots:
                current = self.minute.get(key)
                if current and current.revision == snapshot.revision:
                    self.minute.pop(key, None)

    async def ack_realtime(self, snapshots: list[tuple[tuple[str, str, int], RtBucket]]) -> None:
        """Confirma la revision ENVIADA, no la que haya en memoria al volver: lo que entro mientras la base escribia
        deja la ventana pendiente y sale entera en el volcado siguiente."""
        async with self.lock:
            for key, snapshot in snapshots:
                current = self.realtime.get(key)
                if current:
                    current.confirmada = max(current.confirmada, snapshot.revision)
            self._retira_cerradas_locked()


STORE = BucketStore()
LAST_EVENT_MONOTONIC = {"binance": 0.0, "bybit": 0.0}  # de cuando es la ultima que se leyo, y no cuando se leyo (L73T-N7)


def spot_pairs(symbols: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(SPOT_PAIR_MAP[WS_SYMBOL_MAP[symbol]] for symbol in symbols)


def binance_url(symbols: tuple[str, ...]) -> str:
    streams = "/".join(f"{pair.lower()}@aggTrade" for pair in spot_pairs(symbols))
    return BINANCE_STREAM_BASE + streams


def valid_trade(price_raw: object, qty_raw: object, ts_raw: object) -> tuple[float, float, int] | None:
    try:
        price = float(price_raw)  # type: ignore[arg-type]
        qty = float(qty_raw)  # type: ignore[arg-type]
        ts_ms = int(ts_raw)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    # Ni nan ni infinito cumplen esto: isfinite sobra (es el camino de cada operacion; CIN-2).
    if not (0 < price <= 10_000_000 and 0 < qty <= 100_000_000 and price * qty <= MAX_NOTIONAL_USD):
        return None
    now_ms = int(time.time() * 1000)
    if not oido.a_tiempo(ts_ms, now_ms):
        return None
    return price, qty, ts_ms


def _cortes(exchange: str, symbol: str | None = None):
    escucha = ESCUCHA.get(exchange)
    return escucha.cortes(symbol) if escucha is not None else ()


async def _write_minute(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None,
    snapshots: list[tuple[tuple[str, str, int], Bucket]],
    fin: float | None = None,
) -> bool:
        records = []
        callados = await STORE.callados("minute", snapshots)
        touched = {(symbol, ts) for (symbol, _, ts), _ in snapshots} | callados.keys()
        for (symbol, exchange, ts), bucket in snapshots:
            records.append(
                (
                    datetime.fromtimestamp(ts, UTC), symbol, exchange, 1, "1min",
                    bucket.buy_vol_usd, bucket.sell_vol_usd,
                    bucket.inst_buy_usd, bucket.inst_sell_usd,
                    bucket.mid_buy_usd, bucket.mid_sell_usd,
                    bucket.retail_buy_usd, bucket.retail_sell_usd, bucket.trade_count,
                    segundos_cubiertos(ts, fin=fin, cortes=_cortes(exchange, symbol)),
                )
            )
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    await spot_trades_agg.escribe_minuto(
                        conn, records, [(symbol, datetime.fromtimestamp(ts, UTC)) for symbol, ts in touched],
                        {(symbol, datetime.fromtimestamp(ts, UTC)): quienes for (symbol, ts), quienes in callados.items()},
                    )
            STORE.totales["minute"].sumadas(callados)
            await STORE.ack_minute(snapshots)
            return True
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("minute_flush_failed retained_buckets=%d", len(snapshots))
            return False


async def _minutos_sin_escribir() -> set[tuple[str, int]]:
    async with STORE.lock:
        return {(symbol, ts) for symbol, _, ts in STORE.minute}


async def _pone_enteros(conn: asyncpg.Connection, filas: list[tuple[object, ...]]) -> None:
    await spot_trades_agg.repone(conn, filas, [])


async def _combina_enteros(conn: asyncpg.Connection, callados: spot_trades_agg.Callados) -> None:
    await spot_trades_agg.repone(conn, [], list(callados), callados)


def minutos_enteros(symbols: tuple[str, ...]) -> minuto_entero.Rehace:
    """CAP-4 · los minutos de spot_trades_agg que se dejaron cortos y orderflow oyo enteros (app/minuto_entero.py)."""
    activos = [WS_SYMBOL_MAP[symbol] for symbol in symbols]
    return minuto_entero.Rehace(minuto_entero.CONTADO, dict(zip(activos, activos, strict=True)), WHALE_TRADE_THRESHOLD.__getitem__,
                                _minutos_sin_escribir, _pone_enteros, _combina_enteros)


async def _base_contesta(pool: asyncpg.Pool) -> bool:
    try:
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return True
    except Exception:
        LOGGER.exception("minute_flush_probe_failed")
        return False


async def flush_minute(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
    guardia: Guardian | None = None,
) -> None:
    while True:
        await asyncio.sleep(5)
        snapshots = await STORE.minute_snapshot()
        # El progreso del guardian (T4 B): un ciclo confirmado con la base, con minutos o sin ellos. Sin nada que
        # escribir (un exchange callado) basta un SELECT 1: eso no se cura reiniciando (P15). Un minuto que no entra
        # (tabla bloqueada: lock_timeout) se retiene y se reintenta, y mientras tanto no hay progreso; el intento
        # dice al guardian si la base contesta y si hay algo retenido (remate R1, R1-2).
        # Un total que espera la prueba de un mercado callado (COMB1) tambien pasa por la transaccion, vacia si aun no la hay.
        if snapshots or STORE.totales["minute"].espera:
            escrito = await _write_minute(pool, ownership, snapshots)
            contesta = escrito or await _base_contesta(pool)
        else:
            escrito = contesta = await _base_contesta(pool)
        if guardia is not None:
            if escrito:
                guardia.progreso()
            guardia.intento(contesta, bool(snapshots) and not escrito)


async def drain_closed_minutes(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
    fin: float | None = None,
) -> int:
    """Vaciado final al apagar. Devuelve cuantos minutos se salvaron.

    Los minutos viven en memoria y flush_minute solo escribe los que cerraron hace mas
    de LATE_TRADE_GRACE_SECONDS, que es lo que tarda en no poder llegar un trade tardio.
    Al recibir SIGTERM se cancelaban las tareas y se cerraba el pool sin escribirlos, asi
    que cada reinicio se llevaba el minuto en curso MAS los dos que esperaban la gracia.
    Medido en 140: 25 reinicios en 24 h -uno por despliegue- y ~60 minutos perdidos por
    simbolo, todos con vela de perp con volumen, o sea dato real y no mercado quieto.

    CAP-7: tambien el minuto EN CURSO (grace=-60: todo el que ya ha empezado), con los segundos que se oyeron. Antes se
    tiraba porque una fila con menos segundos pasaba por entera; hoy dice los suyos y es una de tantas cortas: quien los mira
    (app/flujo_ventana.py) perdona unos pocos, y un minuto sin fila no se perdona nunca. El 2026-12-24 a las 20:03Z el proceso
    que se fue habia oido 53 s, el que vino arranco ya en las 20:04, y ese minuto se quedo sin fila para siempre. Si el que
    arranca oye mas de ese minuto que este, su fila es la que queda (spot_trades_agg.MINUTO_SQL). Las dos mitades no se suman:
    juntas tampoco son 60, y el minuto entero lo pone orderflow (app/minuto_entero.py).
    """

    snapshots = await STORE.minute_snapshot(grace=-60.0)
    if not snapshots:
        return 0
    # `fin` ES LA MITAD QUE FALTABA. El minuto en curso, o el que cierra mientras la parada
    # cruza el borde, estaba ABIERTO cuando llego el SIGTERM: el colector cubrio sus primeros
    # segundos y ninguno mas. Sin `fin` salia con 60 -una fila que miente que esta completa,
    # que es peor que un hueco porque no la ve nadie-.
    await _write_minute(pool, ownership, snapshots, fin=fin)
    return len(snapshots)


async def flush_realtime(
    pool: asyncpg.Pool,
    ownership: ServiceOwnership | None = None,
) -> None:
    # El WHERE del conflicto: una fila guardada no encoge. Una revision nueva del mismo proceso siempre trae mas
    # operaciones y entra; el trozo que ve un proceso arrancado a mitad de la ventana es menor y no la pisa.
    # La combinada exige los dos venues: cada uno, con su fila o entre los callados ($3, escucha.Totales), que cuentan cero.
    while True:
        await asyncio.sleep(2)
        snapshots = await STORE.realtime_snapshot()
        callados = await STORE.callados("realtime", snapshots)
        if not snapshots and not callados:
            continue
        touched = {(symbol, ts) for (symbol, _, ts), _ in snapshots} | callados.keys()
        records = []
        for (symbol, exchange, ts), bucket in snapshots:
            records.append(
                (
                    datetime.fromtimestamp(ts, UTC), symbol, exchange, 1,
                    bucket.buy_vol_usd, bucket.sell_vol_usd,
                    bucket.inst_buy_usd, bucket.inst_sell_usd,
                    bucket.trade_count, bucket.last_px, bucket.last_event_ms,
                )
            )
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, ownership):
                    await conn.executemany(
                        """
                        INSERT INTO spot_trades_realtime(
                          ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,
                          inst_buy_usd,inst_sell_usd,trade_count,last_px,last_event_ms
                        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                        ON CONFLICT(symbol,exchange,ts) DO UPDATE SET
                          buy_vol_usd=EXCLUDED.buy_vol_usd,
                          sell_vol_usd=EXCLUDED.sell_vol_usd,
                          inst_buy_usd=EXCLUDED.inst_buy_usd,
                          inst_sell_usd=EXCLUDED.inst_sell_usd,
                          trade_count=EXCLUDED.trade_count,
                          last_px=EXCLUDED.last_px,
                          last_event_ms=EXCLUDED.last_event_ms
                        WHERE spot_trades_realtime.trade_count < EXCLUDED.trade_count
                          AND spot_trades_realtime.buy_vol_usd <= EXCLUDED.buy_vol_usd
                          AND spot_trades_realtime.sell_vol_usd <= EXCLUDED.sell_vol_usd
                        """,
                        records,
                    )
                    await conn.executemany(
                        """
                        INSERT INTO spot_trades_realtime(
                          ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,
                          inst_buy_usd,inst_sell_usd,trade_count,last_px,last_event_ms
                        )
                        SELECT ts,symbol,'combined',2,SUM(buy_vol_usd),SUM(sell_vol_usd),
                          SUM(inst_buy_usd),SUM(inst_sell_usd),SUM(trade_count)::integer,
                          (array_agg(last_px ORDER BY last_event_ms DESC, exchange))[1],
                          MAX(last_event_ms)
                        FROM spot_trades_realtime
                        WHERE symbol=$1 AND ts=$2 AND exchange IN ('binance','bybit')
                        GROUP BY ts,symbol
                        HAVING COUNT(DISTINCT exchange)=2 OR array_agg(exchange) || $3::text[] @> ARRAY['binance','bybit']
                        ON CONFLICT(symbol,exchange,ts) DO UPDATE SET
                          venue_count=EXCLUDED.venue_count,
                          buy_vol_usd=EXCLUDED.buy_vol_usd,
                          sell_vol_usd=EXCLUDED.sell_vol_usd,
                          inst_buy_usd=EXCLUDED.inst_buy_usd,
                          inst_sell_usd=EXCLUDED.inst_sell_usd,
                          trade_count=EXCLUDED.trade_count,
                          last_px=EXCLUDED.last_px,
                          last_event_ms=EXCLUDED.last_event_ms
                        """,
                        [(symbol, datetime.fromtimestamp(ts, UTC), callados.get((symbol, ts), [])) for symbol, ts in touched],
                    )
            STORE.totales["realtime"].sumadas(callados)
            await STORE.ack_realtime(snapshots)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("realtime_flush_failed retained_buckets=%d", len(snapshots))


async def binance_consumer(symbols: tuple[str, ...]) -> None:
    pairs = spot_pairs(symbols)
    pair_symbol_map = {SPOT_PAIR_MAP[WS_SYMBOL_MAP[symbol]]: WS_SYMBOL_MAP[symbol] for symbol in symbols}
    url = binance_url(symbols)
    escucha = ESCUCHA["binance"]
    escucha.corte()  # hasta la primera operacion no se ha oido nada
    LOGGER.info("binance_disconnected arranque")
    backoff = 1.0
    while True:
        try:
            async with connect(
                url, open_timeout=10, close_timeout=5, ping_interval=20,
                ping_timeout=None, max_size=1_048_576, max_queue=COLA,
            ) as websocket:
                LOGGER.info("binance_socket_abierto")
                backoff = 1.0
                async for raw in mensajes(websocket, CANAL_MUDO_S):
                    escucha.mensaje()
                    message = json.loads(raw)
                    if not isinstance(message, dict):
                        continue
                    data = message.get("data")
                    if not isinstance(data, dict):
                        data = {}
                    pair = str(data.get("s", ""))
                    symbol = pair_symbol_map.get(pair)
                    if symbol is None or pair not in pairs:
                        # Vino por el canal de una moneda nuestra y no se entiende: no es silencio suyo (COMB1). Lo que no
                        # es de un canal -la respuesta a una peticion- no trae `stream`.
                        del_canal = pair_symbol_map.get(str(message.get("stream", "")).partition("@")[0].upper())
                        if del_canal is not None:
                            escucha.tira(del_canal, data.get("p"), data.get("q"), data.get("T"))
                        continue
                    trade = valid_trade(data.get("p"), data.get("q"), data.get("T"))
                    if trade is None:
                        escucha.numera(symbol, data.get("a"), data.get("T"), False)
                        escucha.tira(symbol, data.get("p"), data.get("q"), data.get("T"))
                        continue
                    price, qty, ts_ms = trade
                    is_buy = not data.get("m")  # buyer-is-maker => aggressive sell
                    await STORE.add(symbol, "binance", ts_ms, price, qty, is_buy)
                    if escucha.oye(symbol, ts_ms, data.get("a", "")):
                        LOGGER.info("binance_connected")  # K52 cierra aqui la caida: es cuando vuelve el dato
                    LAST_EVENT_MONOTONIC["binance"] = oido.reloj_de(ts_ms, LAST_EVENT_MONOTONIC["binance"])
                LOGGER.warning("binance_disconnected error=- code=%s retry=%.1fs", escucha.cierre(ws=websocket), backoff)
        except asyncio.CancelledError:
            escucha.corte()
            raise
        except (ConnectionClosed, TimeoutError, OSError, json.JSONDecodeError) as exc:
            LOGGER.warning("binance_disconnected error=%s code=%s retry=%.1fs", type(exc).__name__, escucha.cierre(exc), backoff)
        except Exception as exc:
            LOGGER.exception("binance_consumer_failed code=%s retry=%.1fs", escucha.cierre(exc), backoff)
        escucha.corte()
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 60.0)


async def bybit_consumer(symbols: tuple[str, ...]) -> None:
    backoff = 1.0
    pairs = spot_pairs(symbols)
    pair_symbol_map = {SPOT_PAIR_MAP[WS_SYMBOL_MAP[symbol]]: WS_SYMBOL_MAP[symbol] for symbol in symbols}
    args = [f"publicTrade.{pair}" for pair in pairs]
    escucha = ESCUCHA["bybit"]
    escucha.corte()  # hasta la primera operacion no se ha oido nada
    LOGGER.info("bybit_disconnected arranque")
    while True:
        try:
            async with connect(
                BYBIT_URL, open_timeout=10, close_timeout=5, ping_interval=20,
                ping_timeout=None, max_size=1_048_576, max_queue=COLA,
            ) as websocket:
                await websocket.send(json.dumps({"op": "subscribe", "args": args}))
                LOGGER.info("bybit_socket_abierto")
                backoff = 1.0
                async for raw in mensajes(websocket, CANAL_MUDO_S):
                    escucha.mensaje()
                    message = json.loads(raw)
                    if not isinstance(message, dict):
                        continue
                    if not str(message.get("topic", "")).startswith("publicTrade."):
                        continue
                    trades = message.get("data")
                    default_ts = message.get("ts")
                    del_tema = pair_symbol_map.get(str(message["topic"]).removeprefix("publicTrade."))
                    # Sin tope de operaciones por mensaje (LR10-S): el del 2026-12-15 06:27Z traia 1.005 y se tiro entero. La
                    # memoria la acotan max_size y max_queue de la conexion, y un cubo no crece con sus operaciones.
                    if not isinstance(trades, list):
                        escucha.tira(del_tema, None, None, default_ts)
                        continue
                    for data in trades:
                        if not isinstance(data, dict):
                            escucha.tira(del_tema, None, None, default_ts)
                            continue
                        pair = str(data.get("s", ""))
                        symbol = pair_symbol_map.get(pair)
                        if symbol is None:
                            if del_tema is not None:  # no dice de quien es, y su tema si (COMB1)
                                escucha.tira(del_tema, data.get("p"), data.get("v"), data.get("T", default_ts))
                            continue
                        trade = valid_trade(data.get("p"), data.get("v"), data.get("T", default_ts))
                        numero: object = None
                        if symbol == "BTC":  # las otras comparten la cuenta con mas mercados: un salto no dice nada (CIN-2)
                            try:
                                numero = int(data["i"])
                            except (KeyError, TypeError, ValueError):
                                numero = ""
                        if trade is None:
                            if numero is not None:
                                escucha.numera(symbol, numero, data.get("T", default_ts), False)
                            escucha.tira(symbol, data.get("p"), data.get("v"), data.get("T", default_ts))
                            continue
                        price, qty, ts_ms = trade
                        is_buy = str(data.get("S", "")).lower() == "buy"
                        await STORE.add(symbol, "bybit", ts_ms, price, qty, is_buy)
                        if escucha.oye(symbol, ts_ms, numero):
                            LOGGER.info("bybit_connected")  # K52 cierra aqui la caida: es cuando vuelve el dato
                        LAST_EVENT_MONOTONIC["bybit"] = oido.reloj_de(ts_ms, LAST_EVENT_MONOTONIC["bybit"])
                LOGGER.warning("bybit_disconnected error=- code=%s retry=%.1fs", escucha.cierre(ws=websocket), backoff)
        except asyncio.CancelledError:
            escucha.corte()
            raise
        except (ConnectionClosed, TimeoutError, OSError, json.JSONDecodeError) as exc:
            LOGGER.warning("bybit_disconnected error=%s code=%s retry=%.1fs", type(exc).__name__, escucha.cierre(exc), backoff)
        except Exception as exc:
            LOGGER.exception("bybit_consumer_failed code=%s retry=%.1fs", escucha.cierre(exc), backoff)
        escucha.corte()
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 60.0)


async def heartbeat_loop(
    pool: asyncpg.Pool,
    symbols: tuple[str, ...],
    shard_index: int,
    shard_count: int,
    ownership: ServiceOwnership | None = None,
) -> None:
    while True:
        await asyncio.sleep(20)
        try:
            now = time.monotonic()
            ages = {
                name: (now - last if last > 0 else float("inf"))
                for name, last in LAST_EVENT_MONOTONIC.items()
            }
            status = "ok" if not symbols or all(age <= 90.0 for age in ages.values()) else "degraded"
            age_text = ",".join(
                f"{name}={age:.0f}s" if math.isfinite(age) else f"{name}=never"
                for name, age in ages.items()
            )
            async with pool.acquire() as conn:
                await heartbeat_shard(
                    conn,
                    "ws",
                    shard_index,
                    shard_count,
                    status=status,
                    detail=(
                        f"symbols={','.join(symbols) or 'none'} "
                        f"minute={len(STORE.minute)} realtime={len(STORE.realtime)} "
                        f"dropped_buckets={STORE.dropped_buckets} "
                        f"dropped_trades={STORE.dropped_trades} "
                        f"last_event:{age_text}"
                    ),
                    ownership=ownership,
                )
                for exchange, age in ages.items() if symbols else ():
                    venue_status = "ok" if age <= 90.0 else "degraded"
                    venue_age = f"{age:.0f}s" if math.isfinite(age) else "never"
                    if ownership is None:
                        await heartbeat(
                            conn,
                            f"ws-{exchange}:{shard_index}/{shard_count}",
                            status=venue_status,
                            detail=f"last_event={venue_age}",
                        )
                    else:
                        await heartbeat_owned(
                            conn,
                            ownership,
                            f"ws-{exchange}:{shard_index}/{shard_count}",
                            status=venue_status,
                            detail=f"last_event={venue_age}",
                        )
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("ws_heartbeat_failed")


async def run() -> None:
    global STORE
    settings = get_settings()
    STORE = BucketStore(
        max_bucket_minutes=settings.TRADESTORE_MAX_BUCKET_MINUTES,
        max_buckets_per_key=settings.TRADESTORE_MAX_BUCKETS_PER_KEY,
    )
    configure_logging(settings.LOG_LEVEL)
    # T4 B: el guardian comun (app/guardian.py), ANTES del cerrojo y del pool: un arranque colgado tambien se ve.
    # Remate R1 (R1-2): lo retenido se guarda hasta TRADESTORE_MAX_BUCKET_MINUTES; mientras el escritor lo intente
    # con la base contestando, el guardian espera hasta ese tope antes de reiniciar (y tirarlo).
    guardia = Guardian("ws", topes={"ws": settings.TRADESTORE_MAX_BUCKET_MINUTES * 60.0}).arranca()
    try:
        await _corre(settings, guardia)
    finally:
        guardia.cierra()


async def _corre(settings: Settings, guardia: Guardian) -> None:
    symbols = assigned_symbols(
        tuple(settings.SYMBOLS),
        settings.COLLECTOR_SHARD_INDEX,
        settings.COLLECTOR_SHARD_COUNT,
    )
    service_lock = await acquire_service_lock(
        settings,
        "ws",
        settings.COLLECTOR_SHARD_INDEX,
        settings.COLLECTOR_SHARD_COUNT,
    )
    pool = await create_pool(
        settings,
        application_name=(
            f"coinalyze-ws-{settings.COLLECTOR_SHARD_INDEX}-"
            f"{settings.COLLECTOR_SHARD_COUNT}"
        ),
        ownership=service_lock,
    )
    # Z2-11: si estos simbolos los tenia otro reparto, lo que nadie escucho se declara antes de abrir ningun websocket.
    pendientes = await relevo.declara(
        pool, service_lock, relevo.SPOT, {symbol: WS_SYMBOL_MAP[symbol] for symbol in symbols}
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    lock_monitor = asyncio.create_task(
        monitor_service_lock(
            service_lock,
            "ws",
            settings.COLLECTOR_SHARD_INDEX,
            settings.COLLECTOR_SHARD_COUNT,
        ),
        name="service-lock",
    )

    tasks = [
        asyncio.create_task(flush_minute(pool, service_lock, guardia), name="flush-minute"),
        asyncio.create_task(flush_realtime(pool, service_lock), name="flush-realtime"),
        asyncio.create_task(
            heartbeat_loop(
                pool,
                symbols,
                settings.COLLECTOR_SHARD_INDEX,
                settings.COLLECTOR_SHARD_COUNT,
                service_lock,
            ),
            name="heartbeat",
        ),
    ]
    if symbols:
        tasks.extend(
            (
                asyncio.create_task(binance_consumer(symbols), name="binance"),
                asyncio.create_task(bybit_consumer(symbols), name="bybit"),
                asyncio.create_task(minutos_enteros(symbols).siempre(pool, service_lock), name="minutos-enteros"),
            )
        )
    # Aparte de las criticas: termina sola en cuanto los dos venues se oyen, y sin relevo ni se crea.
    cierre = [
        asyncio.create_task(
            relevo.cierra(
                pool, service_lock, relevo.SPOT, pendientes, lambda venue: LAST_EVENT_MONOTONIC[venue] > 0
            ),
            name="relevo",
        )
    ] if pendientes else []
    try:
        await wait_for_stop_or_lock_loss(
            stop,
            lock_monitor,
            critical_tasks=tuple(tasks),
        )
    finally:
        # EL INSTANTE EN QUE SE DEJA DE ESCUCHAR se toma AQUI, antes de cancelar nada: es el
        # ultimo momento en que los sockets seguian entregando. Tomarlo despues del gather
        # -o dentro del drenaje- regalaria al minuto los segundos del desmontaje, que es
        # justo la cobertura que no hubo.
        parando = time.time()
        conexiones.empieza_la_parada(pool)
        for task in (*tasks, *cierre):
            task.cancel()
        lock_monitor.cancel()
        await asyncio.gather(*tasks, *cierre, lock_monitor, return_exceptions=True)
        # ANTES de cerrar el pool: lo que quede en memoria muere con el proceso.
        try:
            salvados = await drain_closed_minutes(pool, service_lock, fin=parando)
            if salvados:
                LOGGER.info("minute_drain_on_shutdown saved_buckets=%d", salvados)
        except Exception:
            LOGGER.exception("minute_drain_on_shutdown_failed")
        await pool.close()
        await service_lock.close()


if __name__ == "__main__":
    asyncio.run(run())
