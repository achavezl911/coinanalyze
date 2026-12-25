from __future__ import annotations

import asyncio
import json
import logging
import math
import signal
import time
from collections import Counter
from collections.abc import Awaitable, Collection, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

import asyncpg

from app import conexiones, libro_minuto, opciones_oi, ratio_posiciones, vela_contraste
from app.coinalyze import (
    CoinalyzeClient,
    CoinalyzeError,
    Historial,
    PostgresSlidingWindowRateLimiter,
    validate_rate_budget,
)
from app.config import (
    BYBIT_SYMBOL_MAP,
    LATIDO_AUSENTES_DENSA,
    LATIDO_AUSENTES_LONG_SHORT,
    LATIDO_COBERTURA_MIN,
    LATIDO_VACIOS_LIQUIDACIONES,
    WS_SYMBOL_MAP,
    Settings,
    get_settings,
)
from app.cutoffs import ENTREGA_TARDIA, OHLCV_1M_REFRESH_LOOKBACK_SECONDS, ClosedCutoff
from app.data_gaps import (
    SOURCE_ABSENCE_REASON,
    CadenceCoverage,
    concilia_contra_tabla,
    reconcile_cadence_coverage,
    record_data_gap,
    sin_pisar_captura,
)
from app.datos import data_gap as datos_data_gap
from app.datos import funding_rate as datos_funding_rate
from app.datos import liquidations as datos_liquidations
from app.datos import long_short_ratio as datos_long_short_ratio
from app.datos import ohlcv as datos_ohlcv
from app.datos import oi_bybit as datos_oi_bybit
from app.datos import open_interest as datos_open_interest
from app.datos import predicted_funding_rate as datos_predicted_funding_rate
from app.db import (
    CADENCIAS_S,
    INGEST_COMPONENT_MAX_AGES,
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat,
    heartbeat_component,
    monitor_service_lock,
    wait_for_stop_or_lock_loss,
)
from app.entradas import servicio as entradas_servicio
from app.external_macro import con_fin_del_calendario, refresh_external_macro
from app.guardian import ERRORES_DE_BASE, Guardian
from app.logging_setup import configure_logging
from app.metrics import certified_metrics_cutoff, compute_and_store_all

LOGGER = logging.getLogger(__name__)

# Shared by both the OHLCV and metrics cycles so snapshot publication is serialized
# process-wide, not just per-cycle. See publish_snapshot() for why this is required.
SNAPSHOT_PUBLISH_LOCK_KEY = "coinanalyze:metrics-snapshot-publish"


def finite(value: object) -> float:
    number = float(value)  # type: ignore[arg-type]
    if not math.isfinite(number):
        raise ValueError("non-finite number")
    return number


# Una vela se etiqueta con el inicio de su bucket, asi que la primera que devuelve la API
# puede empezar antes del start_ts pedido si este no cae en un limite. Con la tolerancia fija
# de 300 s, un bucket de 4 h o diario quedaba fuera de rango y se descartaba en silencio.
OHLCV_INTERVAL_SECONDS = {"1min": 60, "5min": 300, "4hour": 14400, "daily": 86400}
# La rejilla de las series de 5 min: OI, financiacion, prevista, long/short y liquidaciones.
PASO_METRICAS = 300
CUBO_5M = timedelta(seconds=PASO_METRICAS)
# El ciclo de metricas hace sus seis peticiones de dos en dos, cada una con cinco intentos de hasta 25 s. Pasado esto desde la
# primera ya no se piden mas: un ciclo entero con la fuente colgada pisaria el siguiente (300 s).
PIDE_HASTA_S = 150.0


def valid_ts(value: object, start_ts: int, end_ts: int, tolerance: int = 300) -> datetime:
    ts = int(value)  # type: ignore[arg-type]
    if ts < start_ts - tolerance or ts > end_ts:
        raise ValueError("timestamp outside requested window")
    return datetime.fromtimestamp(ts, tz=UTC)


class Devueltos(set[datetime]):
    """Los buckets que devolvio la fuente de un simbolo. `ilegibles`: cuantas filas llegaron en esa respuesta sin que se
    pueda saber de que bucket eran (L5-R). Con alguna, un bucket que falta puede ser justo el de esa fila."""

    ilegibles: int = 0


def source_response_buckets(
    payload: dict[str, list[dict[str, Any]]],
    symbol_map: dict[str, str],
    start_ts: int,
    end_ts: int,
    paso: int | None = None,
) -> dict[str, Devueltos]:
    """Los buckets que la FUENTE devolvio, antes de que validemos nada.

    No es lo mismo que el `observed` de los upsert_*, que son los que ACEPTAMOS: los
    upsert descartan la fila incoherente y no la apuntan. La diferencia entre los dos
    conjuntos es exactamente la fila que tiramos nosotros, y esa nunca es culpa de la
    fuente. Sin esta distincion, un descarte nuestro se archivaria como "la fuente no
    lo publica", que es la mentira contraria a la que arreglamos.

    Una fila nula o sin marca legible (L5-R) tambien llego, pero no dice de que bucket es: se
    cuenta en `ilegibles` y con ella la respuesta no prueba ninguna ausencia. Las nulas las
    quita el cliente y solo da su total (Historial.descartadas), asi que cuentan para todos
    los simbolos de esa respuesta. Con ``paso`` (los segundos de la serie) tampoco lo dice una marca que no cae en su
    rejilla (OJO3-04): los upsert la rechazan, y puede ser la del bucket que falta al lado.
    """
    devueltos: dict[str, Devueltos] = {}
    ilegibles: dict[str, int] = {}
    for symbol, row in rows_for(payload, symbol_map):
        try:
            int(row["t"])
            ilegible = paso is not None and float(row["t"]) % paso != 0
        except (KeyError, TypeError, ValueError, OverflowError):
            ilegible = True
        if ilegible:
            ilegibles[symbol] = ilegibles.get(symbol, 0) + 1
            continue
        try:
            devueltos.setdefault(symbol, Devueltos()).add(valid_ts(row["t"], start_ts, end_ts))
        except (ValueError, OverflowError):  # una marca legible fuera de lo pedido no es de ningun bucket nuestro
            continue
    nulas = getattr(payload, "descartadas", 0)
    for symbol in {symbol_map[s] for s in payload if symbol_map.get(s)}:
        if nulas or ilegibles.get(symbol):
            devueltos.setdefault(symbol, Devueltos()).ilegibles = nulas + ilegibles.get(symbol, 0)
    return devueltos


def rows_for(
    payload: dict[str, list[dict[str, Any]]],
    symbol_map: dict[str, str],
) -> Iterable[tuple[str, dict[str, Any]]]:
    for source_symbol, history in payload.items():
        target = symbol_map.get(source_symbol)
        if not target:
            continue
        for row in history:
            yield target, row


def _cuenta_desalineadas(que: str, rechazadas: dict[str, int], desalineadas: dict[str, int] | None) -> None:
    """Las filas rechazadas porque su marca no cae en la rejilla (L54, OJO3-04): en el registro y en el total de quien llama."""
    for symbol, filas in rechazadas.items():
        LOGGER.warning("%s symbol=%s filas=%d", que, symbol, filas)
    if desalineadas is not None:
        desalineadas.update(rechazadas)  # en un Counter, suma: el ciclo de metricas junta en uno sus cinco tablas


async def upsert_ohlcv(
    conn: asyncpg.Connection,
    payload: dict[str, list[dict[str, Any]]],
    symbol_map: dict[str, str],
    start_ts: int,
    end_ts: int,
    interval: str = "1min",
    observed: dict[str, set[datetime]] | None = None,
    desalineadas: dict[str, int] | None = None,
    guardadas: dict[str, set[datetime]] | None = None,
) -> int:
    """Guarda las velas validas. Una vela lleva la marca del inicio de su intervalo: la que no cae en el (12:03:30 en
    1min) se rechaza y se cuenta, en el registro y en `desalineadas` por simbolo (L54, Z2-19). Guardada, pasaria por
    un minuto mas de su ranura. `observed` son las validas; `guardadas`, las que ademas entraron: la tabla no cambia una vela por
    otra con menos volumen (REV4-N3)."""
    if interval not in OHLCV_INTERVAL_SECONDS:
        raise ValueError("unsupported OHLCV interval")
    paso = OHLCV_INTERVAL_SECONDS[interval]
    tolerance = max(300, paso)
    rechazadas: dict[str, int] = {}
    records: list[tuple[object, ...]] = []
    for symbol, row in rows_for(payload, symbol_map):
        try:
            volume = finite(row["v"])
            buy_volume = finite(row["bv"])
            tx = int(row.get("tx", 0))
            btx = int(row.get("btx", 0))
            open_px, high_px, low_px, close_px = (finite(row[key]) for key in ("o", "h", "l", "c"))
            if (
                min(open_px, high_px, low_px, close_px) <= 0
                or high_px < max(open_px, close_px, low_px)
                or low_px > min(open_px, close_px, high_px)
                or volume < 0
                or not 0 <= buy_volume <= volume
                or tx < 0
                or not 0 <= btx <= tx
            ):
                continue
            row_ts = valid_ts(row["t"], start_ts, end_ts, tolerance)
            if float(row["t"]) % paso:
                rechazadas[symbol] = rechazadas.get(symbol, 0) + 1
                continue
            record = (
                row_ts,
                symbol,
                interval,
                open_px,
                high_px,
                low_px,
                close_px,
                volume,
                buy_volume,
                tx,
                btx,
            )
            records.append(record)
            if observed is not None:
                observed.setdefault(symbol, set()).add(row_ts)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    _cuenta_desalineadas(f"ohlcv_marca_desalineada interval={interval}", rechazadas, desalineadas)
    if not records:
        return 0
    aceptadas = len(records)
    records = await sin_pisar_captura(conn, "ohlcv", records)
    if records:
        await datos_ohlcv.upsert(conn, records)
        if guardadas is not None:
            for symbol, ts in await datos_ohlcv.entraron(conn, records):
                guardadas.setdefault(symbol, set()).add(ts)
    return aceptadas


async def rollup_ohlcv_5m(
    conn: asyncpg.Connection,
    symbols: tuple[str, ...],
    start_ts: int,
    end_ts: int,
    *,
    only_missing: bool = False,
) -> int:
    """Build 5-minute candles locally from stored 1-minute rows, without API quota.

    ``only_missing`` no relaja NADA de la validacion: solo cambia si un bucket que ya
    existe se reescribe o se deja en paz. La exigencia de los cinco minutos (sus cinco
    instantes, no cinco filas) vive en app/datos/ohlcv.py rollup_5m y la comparten los dos
    caminos.
    """
    count = await datos_ohlcv.rollup_5m(conn, list(symbols), start_ts, end_ts, only_missing)
    return int(count or 0)


async def upsert_ohlc_metric(
    conn: asyncpg.Connection,
    table: str,
    prefix: str,
    payload: dict[str, list[dict[str, Any]]],
    symbol_map: dict[str, str],
    start_ts: int,
    end_ts: int,
    observed: dict[str, set[datetime]] | None = None,
    desalineadas: dict[str, int] | None = None,
) -> int:
    """Guarda las filas validas de una serie de 5 min. La que no cae en su rejilla se rechaza y se cuenta, como en
    upsert_ohlcv (OJO3-04): guardada, seria la muestra 289 de un dia de 288 y pararia la pasada diaria."""
    allowed = {
        ("open_interest", "oi"),
        ("oi_bybit", "oi"),
        ("funding_rate", "fr"),
        ("predicted_funding_rate", "pfr"),
    }
    if (table, prefix) not in allowed:
        raise ValueError("invalid metric table")
    rechazadas: Counter[str] = Counter()
    records: list[tuple[object, ...]] = []
    for symbol, row in rows_for(payload, symbol_map):
        try:
            values = [finite(row[key]) for key in ("o", "h", "l", "c")]
            open_value, high_value, low_value, close_value = values
            if (
                (prefix == "oi" and any(value < 0 for value in values))
                or high_value < max(open_value, close_value, low_value)
                or low_value > min(open_value, close_value, high_value)
            ):
                continue
            row_ts = valid_ts(row["t"], start_ts, end_ts)
            if float(row["t"]) % PASO_METRICAS:
                rechazadas[symbol] += 1
                continue
            records.append((row_ts, symbol, "5min", *values))
            if observed is not None:
                observed.setdefault(symbol, set()).add(row_ts)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    _cuenta_desalineadas(f"metrica_marca_desalineada table={table}", rechazadas, desalineadas)
    if not records:
        return 0
    aceptadas = len(records)
    records = await sin_pisar_captura(conn, table, records)
    if not records:
        return aceptadas
    if table == "open_interest":
        await datos_open_interest.upsert(conn, records)
    elif table == "oi_bybit":
        await datos_oi_bybit.upsert(conn, records)
    elif table == "funding_rate":
        await datos_funding_rate.upsert(conn, records)
    elif table == "predicted_funding_rate":
        await datos_predicted_funding_rate.upsert(conn, records)
    return aceptadas


async def upsert_liquidations(
    conn: asyncpg.Connection,
    payload: dict[str, list[dict[str, Any]]],
    symbol_map: dict[str, str],
    start_ts: int,
    end_ts: int,
    observed: dict[str, set[datetime]] | None = None,
    desalineadas: dict[str, int] | None = None,
) -> int:
    """Guarda las liquidaciones validas. Una fila fuera de la rejilla de 5 min se rechaza y se cuenta (OJO3-04): guardada
    al lado de la suya, la misma liquidacion se sumaria dos veces."""
    rechazadas: Counter[str] = Counter()
    records: list[tuple[object, ...]] = []
    for symbol, row in rows_for(payload, symbol_map):
        try:
            long_liq = finite(row["l"])
            short_liq = finite(row["s"])
            if long_liq < 0 or short_liq < 0:
                continue
            row_ts = valid_ts(row["t"], start_ts, end_ts)
            if float(row["t"]) % PASO_METRICAS:
                rechazadas[symbol] += 1
                continue
            records.append((row_ts, symbol, "5min", long_liq, short_liq))
            if observed is not None:
                observed.setdefault(symbol, set()).add(row_ts)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    _cuenta_desalineadas("metrica_marca_desalineada table=liquidations", rechazadas, desalineadas)
    if not records:
        return 0
    await datos_liquidations.upsert(conn, records)
    return len(records)


async def upsert_long_short(
    conn: asyncpg.Connection,
    payload: dict[str, list[dict[str, Any]]],
    symbol_map: dict[str, str],
    start_ts: int,
    end_ts: int,
    observed: dict[str, set[datetime]] | None = None,
    desalineadas: dict[str, int] | None = None,
) -> int:
    """Posicionamiento: l/s son porcentajes que suman 100 y r es su cociente. Fuera de la rejilla, como los demas (OJO3-04)."""
    rechazadas: Counter[str] = Counter()
    records: list[tuple[object, ...]] = []
    for symbol, row in rows_for(payload, symbol_map):
        try:
            long_pct = finite(row["l"])
            short_pct = finite(row["s"])
            ratio = finite(row["r"])
            # Se descarta la fila incoherente en vez de normalizarla: si la fuente no cuadra,
            # inventar el reparto seria peor que no tener el dato.
            if not (0 <= long_pct <= 100 and 0 <= short_pct <= 100) or ratio < 0:
                continue
            if abs(long_pct + short_pct - 100) > 1.0:
                continue
            row_ts = valid_ts(row["t"], start_ts, end_ts)
            if float(row["t"]) % PASO_METRICAS:
                rechazadas[symbol] += 1
                continue
            records.append((row_ts, symbol, "5min", long_pct, short_pct, ratio))
            if observed is not None:
                observed.setdefault(symbol, set()).add(row_ts)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    _cuenta_desalineadas("metrica_marca_desalineada table=long_short_ratio", rechazadas, desalineadas)
    if not records:
        return 0
    aceptadas = len(records)
    records = await sin_pisar_captura(conn, "long_short_ratio", records)
    if records:
        await datos_long_short_ratio.upsert(conn, records)
    return aceptadas


async def publish_snapshot(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership | None,
    symbols: tuple[str, ...],
    *,
    now_utc: datetime | None,
    price_cutoff: datetime | None,
    metrics_cutoff: datetime | None,
) -> None:
    """Serialize metrics_snapshot publication across the OHLCV and metrics cycles.

    Must be called AFTER the caller's own feed-write transaction already committed.
    Without this, two concurrent cycles (A=OHLCV, B=metrics) can interleave so that: A
    starts writing a new closed price but has not committed yet; B starts later, cannot
    see A's uncommitted price under READ COMMITTED, computes a snapshot from the older
    price, and commits first; A then commits its own (correct, newer) snapshot, but if
    that snapshot were written with `now()` its `ts` is fixed at A's transaction BEGIN,
    which was earlier than B's, so ORDER BY ts DESC would surface B's stale snapshot as
    "latest" even though A committed the correct one afterwards.

    This function opens a fresh transaction, takes one exclusive advisory lock shared by
    both cycles (serializing publication process-wide), re-reads already-committed
    market data, and inserts with clock_timestamp() (evaluated at execution, not BEGIN).
    Serialization + a real-time clock together guarantee `ts` ordering matches actual
    publication order. Changing only now() to clock_timestamp() without the lock and the
    fresh transaction would not be enough: a still-open feed-write transaction would
    keep hiding committed data from re-reads until it committed.
    """
    async with fenced_transaction(conn, ownership):
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            SNAPSHOT_PUBLISH_LOCK_KEY,
        )
        if metrics_cutoff is not None:
            # Bajo el cerrojo: el certificado que se lee es el que ya confirmo el otro ciclo.
            metrics_cutoff = await certified_metrics_cutoff(conn, metrics_cutoff)
        await compute_and_store_all(
            conn,
            symbols,
            now_utc=now_utc,
            price_cutoff=price_cutoff,
            metrics_cutoff=metrics_cutoff,
        )


_CADENCE_TABLES = frozenset({
    "ohlcv", "open_interest", "oi_bybit", "funding_rate",
    "predicted_funding_rate", "long_short_ratio",
})
PERSISTED_CADENCE_DETECTION_SOURCE = "historical_ingest_persisted_cadence_v2"
RESPONSE_CADENCE_DETECTION_SOURCE = "historical_ingest_response_cadence_v2"
LIQUIDATION_HISTORY_HEARTBEAT = "ingest:liquidations_history"

# EL HISTORICO DE LIQUIDACIONES MIRA MAS ATRAS QUE LOS DEMAS, y el numero sale de una
# aritmetica, no de un pulgar. daily_agg publica el bloque de liquidaciones de una sesion
# solo si el latido de este barrido CUBRE la sesion entera (metrics.py: source_start <=
# required_start y source_cutoff >= required_end), y una sesion va de 09:30 Nueva York a
# 09:30 NY -24 h que en verano son [D-1 13:30Z, D 13:30Z]-, NO de medianoche a medianoche.
# OJO, que es lo que hace que ensanchar esto sea barato: el gate NO decide de donde salen las
# sumas. Las sumas salen de la tabla persistida liquidations (daily_agg.py:119-123), que
# acumula ~40 dias. Esta ventana solo decide si el CERTIFICADO del ultimo barrido alcanza el
# arco que se va a sumar. Ensancharla no puede falsear una cifra: solo puede permitir
# publicar una que ya estaba calculada bien.
#
# CON 26 h el gate era IMPOSIBLE, no intermitente: solo se cumplia si el barrido cerraba
# dentro de [D 13:30Z, D 15:30Z], y por eso el bloque llevaba sin escribirse desde el
# 2026-08-10 -commit 4e61265, que introdujo el gate-.
# CON 50 h se escribia Y SE BORRABA AL DIA SIGUIENTE, que es el fallo que el 50 no vio.
# daily_agg reescribe las DOS sesiones mas recientes en cada pasada -daily_agg.py:307,
# "if exists and offset >= 2: continue"- y su pasada es HORARIA y alineada a HH:00:45
# -daily_agg.py:975-978, seconds_until_aligned_run(now, 3600, 45); NO hacia las 00:06Z, que
# es lo que decia la version anterior de este comentario y esta medido que no-. La sesion D,
# ya escrita con bloque, vuelve a pasar por el mismo ON CONFLICT DO UPDATE mientras es
# offset 1, y ahi el gate ya no se cumple: se reescribe a NULL. Cuando a las (D+2) 13:30Z
# cae a offset 2 se CONGELA en NULL y nadie la vuelve a calcular. Medido el 2026-09-01: el
# corpus no crecia -33 filas y 11 sesiones a las 03:00Z y a las 17:00Z, misma cardinalidad y
# distinta pertenencia-. Era una ventana deslizante de anchura uno.
#
# EL NUMERO, ENTONCES, SALE DE LA ULTIMA REESCRITURA Y NO DE LA PRIMERA:
#   W >= (D+2) 13:00:45 - (D-1) 13:30:00 = 71 h 30 min 45 s
# y en la sesion de 25 h del cambio de hora de otono -2026-11-01, empieza en EDT y acaba en
# EST- el mismo calculo da 72 h 30 min 45 s, que es el peor caso del ano. 74 es el primer
# numero redondo por encima, con 1 h 29 min de margen para que un desplazamiento del
# planificador no devuelva el fallo: la misma razon por la que el 50 no se dejo en 34.6.
# EL COSTE SIGUE SIENDO UNA SOLA PETICION: 600 -> 888 buckets de 5min por simbolo, este feed
# y ninguno mas. El presupuesto de rate limit cuenta peticiones, no payload.
LIQUIDATION_HISTORY_LOOKBACK_HOURS = 74


async def _reconcile_persisted_cadence(
    conn: asyncpg.Connection,
    *,
    table: str,
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    interval: str,
    start: datetime,
    end: datetime,
    cadence: timedelta,
    omitir_ya_declarados: bool = False,
) -> CadenceCoverage:
    if table not in _CADENCE_TABLES:
        raise ValueError("unsupported cadence source table")
    rows = await conn.fetch(
        f"SELECT ts FROM {table} WHERE symbol=$1 AND interval=$2 "
        "AND ts >= $3 AND ts < $4 ORDER BY ts",
        symbol, interval, start, end,
    )
    return await reconcile_cadence_coverage(
        conn,
        observations=(row["ts"] for row in rows),
        feed=feed,
        exchange=exchange,
        market=market,
        symbol=symbol,
        granularity=interval,
        start=start,
        end=end,
        cadence=cadence,
        detection_source=PERSISTED_CADENCE_DETECTION_SOURCE,
        omitir_ya_declarados=omitir_ya_declarados,
    )


# EL BARRIDO ANCHO · tabla, feed, exchange, interval, cadencia, margen de autocuracion.
#
# POR QUE EXISTE. El detector vivo mira 24 h atras. Un corte mas largo que eso deja todo
# lo anterior a las ultimas 24 h SIN NI UNA FILA: no es un hueco sin resolver, es un
# hueco que para el sistema nunca existio. Medido el 2026-08-30 en 140 tras el apagon
# de 37.4 h del 28: 2099 buckets de metricas y 636 de ohlcv sin una sola fila que los
# cubriera. La ventana del detector no puede ser mas corta que el corte mas largo, y
# como no se sabe cuanto durara el proximo, la unica ventana que no se queda corta es
# LA VIDA ENTERA DE LA SERIE RETENIDA.
#
# Y POR QUE SOBRE NUESTRAS FILAS Y NO SOBRE LA RESPUESTA. Son dos detectores distintos:
# el de respuesta solo ve lo que la fuente se salto DENTRO de un tramo que contesto, asi
# que un bucket que nunca le pedimos -porque estabamos caidos y al volver pedimos 26 h-
# no esta en la respuesta, no esta en la ventana y no existe. El persistido compara
# contra la TABLA, y ahi un bucket que no tenemos falta se le pregunte a quien se
# pregunte. La funcion persistida ya aceptaba las SEIS tablas y se la llamaba con UNA.
#
# EL MARGEN NO ES UNO SOLO, porque la ventana que se cura sola es distinta por familia:
# el ciclo de ohlcv pide 40 min y el de metricas 26 h -ingest.py, start_ohlcv y
# start_history-. Apuntar dentro de ese margen seria apuntar algo que el proximo ciclo
# va a rellenar. El de 5min de ohlcv hereda el de 1min porque su vela se construye de
# esos cinco minutos, y por eso ESTE BARRIDO VA DESPUES DEL ROLLUP ANCHO: al reves
# apuntaria como hueco lo que el rollup estaba a punto de construir.
BARRIDO_CADENCIA: tuple[tuple[str, str, str, str, timedelta, timedelta], ...] = (
    ("ohlcv", "ohlcv_1min", "binance", "1min", timedelta(minutes=1), timedelta(minutes=45)),
    ("ohlcv", "ohlcv_5min", "binance", "5min", timedelta(minutes=5), timedelta(minutes=45)),
    ("open_interest", "open_interest_5min", "binance", "5min",
     timedelta(minutes=5), timedelta(hours=27)),
    ("oi_bybit", "open_interest_5min", "bybit", "5min",
     timedelta(minutes=5), timedelta(hours=27)),
    ("funding_rate", "funding_rate", "binance", "5min",
     timedelta(minutes=5), timedelta(hours=27)),
    ("predicted_funding_rate", "predicted_funding_rate", "binance", "5min",
     timedelta(minutes=5), timedelta(hours=27)),
    ("long_short_ratio", "long_short_ratio", "binance", "5min",
     timedelta(minutes=5), timedelta(hours=27)),
)


def _piso(momento: datetime, cadencia: timedelta) -> datetime:
    """Baja el instante al bucket cerrado de esa cadencia. Sin esto la ventana no
    empieza ni acaba en frontera y generate_series interno apuntaria huecos falsos de
    un bucket en cada extremo."""
    segundos = int(cadencia.total_seconds())
    marca = int(momento.timestamp()) // segundos * segundos
    return datetime.fromtimestamp(marca, tz=UTC)


def ventana_barrido_cadencia(
    ahora: datetime, primera: datetime | None, hard_days: int,
    cadencia: timedelta, margen: timedelta,
) -> tuple[datetime, datetime] | None:
    """La ventana del barrido ancho, o None si no hay nada que barrer.

    EL LIMITE POR DETRAS SALE DE LA PROPIA SERIE y se topa en la retencion, por dos
    motivos que no son el mismo: antes de que la serie exista no hay ausencia que
    reprochar -contarlo daria un ROJO gigante y falso-, y lo que apply_retention borra
    por politica no es un hueco. Con el tope explicito, el ORDEN respecto a la purga
    deja de importar: la ventana es la misma se ejecute antes o despues.

    PUNTO CIEGO DECLARADO, porque descubrirlo dentro de tres meses seria peor: hard_days
    es el tope CORRECTO para las cinco series de metricas y para ohlcv 1min, pero NO para
    ohlcv 5min ni 4hour, que apply_retention borra a HTF_DATA_RETENTION_DAYS. Si ese
    plazo supera HARD_DATA_RETENTION_DAYS, este barrido no mira la parte mas antigua
    de la serie retenida. K68 usa el mismo tope. Hay que subir los dos a la vez o el
    check pedira declaraciones que el barrido no puede hacer.
    """
    if primera is None:
        return None
    fin = _piso(ahora - margen, cadencia)
    inicio = _piso(max(primera, ahora - timedelta(days=hard_days)), cadencia)
    if inicio >= fin:
        return None
    return inicio, fin


async def barrido_cadencia_persistido(
    conn: asyncpg.Connection,
    symbols: Iterable[str],
    *,
    hard_days: int,
    ahora: datetime,
) -> dict[str, int]:
    """Declara TODA discontinuidad de las siete series de cadencia que nadie haya visto.

    CORRE CADA HORA, no una vez al dia pese al nombre del servicio: el bucle de
    daily_agg usa timeout 45 s en la primera vuelta y luego alinea a 3600 s
    (daily_agg.py, bucle de servicio), asi que ademas se ejecuta 45 s despues de cada
    arranque. Lo escribo porque la primera version de este docstring decia "una vez al
    dia" y era falso: cambia a <=1 h la latencia con que se declara un tramo mudo, y
    hace que un despliegue dispare un barrido.
    No pide nada al proveedor: solo mira lo que tenemos y apunta lo que falta, que es
    justo lo que ningun detector hacia mas alla de 24 h.
    """
    resumen = {"ventanas": 0, "omitidas": 0, "recuperadas": 0, "series": 0}
    # Los simbolos se fijan UNA vez: se recorren dentro de siete bucles y un iterador se
    # habria vaciado en el primero, barriendo seis series con cero simbolos y saliendo
    # con todo a cero. Un barrido que no barre nada imprime lo mismo que uno limpio.
    simbolos = tuple(symbols)
    for tabla, feed, exchange, interval, cadencia, margen in BARRIDO_CADENCIA:
        # La tabla entra en un f-string, asi que la lista blanca se comprueba AQUI y no
        # solo dentro de _reconcile_persisted_cadence.
        if tabla not in _CADENCE_TABLES:
            raise ValueError("unsupported cadence source table")
        primera = await conn.fetchval(
            f"SELECT min(ts) FROM {tabla} WHERE interval=$1", interval
        )
        ventana = ventana_barrido_cadencia(ahora, primera, hard_days, cadencia, margen)
        if ventana is None:
            continue
        inicio, fin = ventana
        for symbol in simbolos:
            cobertura = await _reconcile_persisted_cadence(
                conn, table=tabla, feed=feed, exchange=exchange, market="perpetual",
                symbol=symbol, interval=interval, start=inicio, end=fin,
                cadence=cadencia,
                # Sin esto, long_short_ratio -que ya tiene 371 filas de otro detector-
                # se llevaria 371 duplicadas en la primera pasada.
                omitir_ya_declarados=True,
            )
            resumen["series"] += 1
            resumen["ventanas"] += len(cobertura.missing_windows) - cobertura.omitted_gaps
            resumen["omitidas"] += cobertura.omitted_gaps
            resumen["recuperadas"] += cobertura.recovered_gaps
    return resumen


async def _reconcile_response_cadence(
    conn: asyncpg.Connection,
    *,
    observations: dict[str, set[datetime]],
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    interval: str,
    start: datetime,
    end: datetime,
    cadence: timedelta,
    devueltos: dict[str, set[datetime]] | None = None,
    guardados: Iterable[datetime] = (),
) -> CadenceCoverage:
    return await reconcile_cadence_coverage(
        conn,
        observations=observations.get(symbol, set()),
        feed=feed,
        exchange=exchange,
        market=market,
        symbol=symbol,
        granularity=interval,
        start=start,
        end=end,
        cadence=cadence,
        detection_source=RESPONSE_CADENCE_DETECTION_SOURCE,
        source_response_buckets=None if devueltos is None else devueltos.get(symbol),
        guardados=guardados,
    )


# OJO3-02 · CUANDO UN CUBO DE LIQUIDACIONES SIN FILA NO ES SILENCIO. El proveedor no publica el cubo sin liquidaciones, asi que uno vacio
# no prueba nada. Medido en la MUESTRA de 140 (12-07 a 12-14, 2.014 cubos por moneda, 2.189 de ellos sin fila entre las tres): en
# ninguno de los vacios trajo nuestro directo de binance una sola liquidacion, y los tres activos a la vez no pasaron de 5 cubos vacios
# seguidos (un activo solo, de 17). Por eso lo que falta, falta de verdad si nuestro directo oyo ahi OIDO_MINIMO_USD, o si a los tres a la
# vez les faltan CUBOS_A_LA_VEZ seguidos. Al final de la ventana vale ademas, para un activo solo, el limite que ya tenia el latido
# (LATIDO_VACIOS_LIQUIDACIONES).
# Los dos limites, medidos en 140 (auditoria, 12-25). El dinero, en 45 dias: el proveedor se deja sucesos sueltos, 5 cubos de 24.000 (del
# 12-15 al 12-21), de 72 a 3.919 USD; declararlos callaba un dia entero las sumas de las tres monedas por 91 USD. 10.000 deja 2,5x y no
# llega al 1 % de las 24 h de SOL en un dia flojo (1,2 M). Los tres a la vez, en 130 dias: callaron 14 cubos seguidos dos fines de
# semana; 24, dos horas, deja 1,7x.
OIDO_MINIMO_USD = 10_000.0
CUBOS_A_LA_VEZ = 24
FEED_LIQUIDACIONES = "liquidations_history"  # el que ya mira /api/liquidations; «liquidations» son los huecos del canal en directo
FUENTE_LIQUIDACIONES = "ingest.liquidations_history"
A_LA_VEZ = "all symbols at once"  # va en el motivo: con que hay que cerrar la fila


class SinLiquidaciones(NamedTuple):
    """Lo que a la tabla le falta y el silencio no explica, por activo, en la ventana del barrido."""

    tramos: dict[str, list[tuple[datetime, datetime]]]  # todos
    con_sucesos: dict[tuple[str, datetime], float]  # los cubos sin fila en que nuestro directo si oyo algo, y cuantos USD
    calla: bool  # a alguno le faltan al final los del limite del latido (LATIDO_VACIOS_LIQUIDACIONES): el certificado no esta sano


def _rachas(cubos: Iterable[datetime]) -> list[tuple[datetime, datetime]]:
    """Los cubos de 5 min, en tramos seguidos [desde, hasta)."""
    tramos: list[tuple[datetime, datetime]] = []
    for cubo in sorted(cubos):
        if tramos and tramos[-1][1] == cubo:
            tramos[-1] = (tramos[-1][0], cubo + CUBO_5M)
        else:
            tramos.append((cubo, cubo + CUBO_5M))
    return tramos


def _oido(con_sucesos: dict[tuple[str, datetime], float], symbol: str, desde: datetime, hasta: datetime) -> float:
    """Los USD que nuestro directo oyo de ``symbol`` en los cubos sin fila de [desde, hasta)."""
    return sum(usd for (quien, cubo), usd in con_sucesos.items() if quien == symbol and desde <= cubo < hasta)


async def _liquidaciones_que_faltan(
    conn: asyncpg.Connection,
    symbols: Sequence[str],
    presentes: dict[str, set[datetime]],
    start: datetime,
    end: datetime,
) -> SinLiquidaciones:
    """Los tramos sin fila que el silencio no explica (CUBOS_A_LA_VEZ). ``presentes``: los cubos que la tabla tiene ya, con lo de esta
    pasada dentro. El ultimo cubo no se mira por el directo: puede no haber llegado aun, y el certificado ya no cuenta con el."""
    rejilla = [start + CUBO_5M * i for i in range(int((end - start) / CUBO_5M))]
    vacios = {s: {c for c in rejilla if c not in presentes[s]} for s in symbols}
    oidos = {(f["symbol"], f["cubo"]): float(f["usd"]) for f in await conn.fetch(
        "SELECT symbol, date_bin('5 minutes', ts, '1970-01-01'::timestamptz) AS cubo, sum(notional_usd) AS usd"
        " FROM liquidations_realtime WHERE symbol = ANY($1::text[]) AND exchange = 'binance' AND ts >= $2 AND ts < $3 GROUP BY 1, 2",
        list(symbols), start, end - ENTREGA_TARDIA)}
    con_sucesos = {(s, c): usd for (s, c), usd in oidos.items() if c in vacios.get(s, ())}
    a_la_vez = set.intersection(*vacios.values()) if len(symbols) > 1 else set()
    de_todos = {c for a, b in _rachas(a_la_vez) if (b - a) / CUBO_5M >= CUBOS_A_LA_VEZ for c in rejilla if a <= c < b}
    calla = False
    tramos = {}
    for s in symbols:
        suyos = set(de_todos)
        for a, b in _rachas(vacios[s]):
            largo_al_final = b == end and (b - a) / CUBO_5M >= LATIDO_VACIOS_LIQUIDACIONES
            if largo_al_final or _oido(con_sucesos, s, a, b) >= OIDO_MINIMO_USD:
                suyos |= {c for c in vacios[s] if a <= c < b}
            calla |= largo_al_final  # antes de ese limite el certificado se corta, pero healthz, que mira su estado, sigue como estaba
        tramos[s] = _rachas(suyos)
    return SinLiquidaciones(tramos, con_sucesos, calla)


async def _declara_liquidaciones(
    conn: asyncpg.Connection,
    sin: SinLiquidaciones,
    presentes: dict[str, set[datetime]],
    devueltos: dict[str, Devueltos],
    start: datetime,
    end: datetime,
) -> tuple[list[tuple[datetime, datetime]], list[tuple[str, datetime, datetime]]]:
    """Declara lo que falta EN MEDIO y cierra lo que ya llego. Devuelve los tramos abiertos de la ventana y los que son nuevos.

    El del final no se declara: lo dice el corte del certificado, y lo normal es que llegue. El que empieza donde la ventana tampoco:
    es lo que queda a la vista de uno que ya se declaro entero, o de antes de lo que se pide. Una fila se archiva con la prueba de
    siempre (la respuesta trajo filas antes y despues del tramo y ninguna dentro) y se cierra cuando ya no le falta nada que el
    silencio no explique y dentro hay filas: las del activo, o las de cualquiera si lo que se vio fue a los tres callados a la vez."""
    filas = await conn.fetch(
        "SELECT id, symbol, start_ts, end_ts, status, detection_reason, recovery_metadata->>'method' AS method FROM data_gap"
        " WHERE feed=$1 AND exchange='binance' AND market='perpetual' AND symbol = ANY($2::text[]) AND detection_source=$3"
        " AND status IN ('unresolved', 'unrecoverable') AND start_ts < $5 AND end_ts > $4 ORDER BY id",
        FEED_LIQUIDACIONES, list(sin.tramos), FUENTE_LIQUIDACIONES, start, end)
    llegadas, abiertas = [], []
    for f in filas:
        falta = any(a < f["end_ts"] and b > f["start_ts"] for a, b in sin.tramos[f["symbol"]])
        quienes = presentes.values() if A_LA_VEZ in f["detection_reason"] else [presentes[f["symbol"]]]
        if falta or f["start_ts"] < start or not any(f["start_ts"] <= c < f["end_ts"] for suyos in quienes for c in suyos):
            abiertas.append(f)
        else:
            llegadas.append((int(f["id"]), f["status"], f["method"]))
    if llegadas:
        await datos_data_gap.recupera_en_tabla(conn, llegadas, FUENTE_LIQUIDACIONES, "liquidations")
    por_archivar = [(int(f["id"]), f["symbol"], f["start_ts"], f["end_ts"]) for f in abiertas if f["status"] == "unresolved"]
    nuevos = []
    for s, tramos in sin.tramos.items():
        for a, b in tramos:
            if a == start or b == end or any(f["symbol"] == s and f["start_ts"] <= a and b <= f["end_ts"] for f in abiertas):
                continue
            oido = _oido(sin.con_sucesos, s, a, b)
            motivo = (f"our own realtime channel heard {oido:.0f} USD" if oido >= OIDO_MINIMO_USD
                      else f"{A_LA_VEZ}, {CUBOS_A_LA_VEZ} or more buckets")
            gap_id = await record_data_gap(
                conn, feed=FEED_LIQUIDACIONES, feed_class="event_stream", exchange="binance", market="perpetual", symbol=s,
                granularity="5min", start=a, end=b, evidence_type="source_failure",
                detection_reason=f"liquidation history has no rows: {motivo}", detection_source=FUENTE_LIQUIDACIONES)
            await datos_data_gap.reabre(conn, gap_id)
            por_archivar.append((gap_id, s, a, b))
            nuevos.append((s, a, b))
    for gap_id, s, a, b in por_archivar:
        vueltos = devueltos.get(s, Devueltos())
        if vueltos and not vueltos.ilegibles and min(vueltos) < a and max(vueltos) >= b and not any(a <= c < b for c in vueltos):
            await datos_data_gap.archiva_ausencia_por_id(
                conn, gap_id, SOURCE_ABSENCE_REASON, FUENTE_LIQUIDACIONES, min(vueltos), max(vueltos), 0, len(vueltos))
    return [(f["start_ts"], f["end_ts"]) for f in abiertas] + [(a, b) for _, a, b in nuevos], nuevos


def _lo_certificable(
    tramos: Sequence[tuple[datetime, datetime]], start: datetime, end: datetime
) -> tuple[datetime, datetime]:
    """[desde, hasta) del certificado: la ventana hasta el ultimo tramo que no llega al final y, si uno llega, hasta donde empieza. Lo de
    antes de un tramo que falta en medio tampoco se certifica: el certificado es UNA ventana, y ahi un cubo sin fila no es un cero."""
    hasta = min((a for a, b in tramos if b >= end), default=end)
    desde = max((min(b, hasta) for a, b in tramos if a < hasta), default=start)
    return max(desde, start), max(hasta, start)


def _liquidation_history_observation(
    payload: dict[str, list[dict[str, Any]]],
    requested_symbols: tuple[str, ...],
    *,
    accepted_rows: int,
    source_start: datetime,
    source_cutoff: datetime,
    calla: bool = False,
) -> tuple[str, str]:
    """Validate event-history observation without inventing cadence from silence.

    ``calla`` (OJO3-02): a la respuesta le falta el final, mas de lo que el silencio explica; ``source_cutoff`` ya viene cortado donde
    acaba lo que trajo."""
    requested = set(requested_symbols)
    observed_symbols = requested & set(payload)
    missing_symbols = sorted(requested - observed_symbols)
    returned_rows = sum(len(payload[symbol]) for symbol in requested_symbols if symbol in payload)
    # L5 (Z2-12): las filas que el cliente conto como no-objeto llegaron y no se aceptaron: no se certifica la ventana.
    returned_rows += getattr(payload, "descartadas", 0)
    reasons: list[str] = []
    if missing_symbols:
        reasons.append("missing_symbols")
    if accepted_rows != returned_rows:
        reasons.append("rejected_rows")
    if calla:
        reasons.append("missing_tail")
    status = "degraded" if reasons else "ok"
    detail = json.dumps(
        {
            "source_start_ts": int(source_start.timestamp()),
            "source_cutoff_ts": int(source_cutoff.timestamp()),
            "requested_symbols": len(requested_symbols),
            "observed_symbols": len(observed_symbols),
            "requested_symbol_names": sorted(requested),
            "observed_symbol_names": sorted(observed_symbols),
            "missing_symbols": missing_symbols,
            "returned_rows": returned_rows,
            "accepted_rows": accepted_rows,
            "reason": "+".join(reasons) if reasons else "complete_observation",
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    return status, detail[:500]


# Series que el detalle nombra una a una; de las demas, solo cuantas: caben tres dentro del corte de 500 caracteres.
ALARMAS_EN_DETALLE = 3
# Lo mas que admite pipeline_heartbeat.detail (CHECK de sql/schema.sql).
DETALLE_MAX = 500
# Lo que separa los campos de un detalle y las partes de su resumen (app/db.py, heartbeat_component).
_SEPARADORES = str.maketrans(dict.fromkeys(",;=|\n", "_"))


class SerieDelLatido(NamedTuple):
    """Una serie y un activo, como los juzga el latido. Vale tambien el par (etiqueta, cobertura) a secas."""

    etiqueta: str
    cobertura: CadenceCoverage
    activo: str = ""
    # De los cubos que YA teniamos en la ventana, cuantos volvieron. None: no se comparo con lo guardado.
    guardado: CadenceCoverage | None = None
    # Lo que hay, venga de esta respuesta o de antes. None: no se leyo, y vale la respuesta sola.
    llegado: CadenceCoverage | None = None


def _cobertura_de(
    esperados: Iterable[datetime],
    vueltos: Collection[datetime],
    start: datetime,
    end: datetime,
    cadence: timedelta,
) -> CadenceCoverage:
    """Cuantos de ``esperados`` estan en ``vueltos``, en cubos DISTINTOS. Pura: no apunta ningun hueco, y por eso vale
    para las liquidaciones, donde un cubo vacio no es un dato que falte. Los tramos son rachas de esperados ausentes."""
    orden = sorted(set(esperados))
    tramos: list[tuple[datetime, datetime]] = []
    seguido, ausentes = False, 0
    for cubo in orden:
        falta = cubo not in vueltos
        ausentes += falta
        if falta and seguido:
            tramos[-1] = (tramos[-1][0], cubo + cadence)
        elif falta:
            tramos.append((cubo, cubo + cadence))
        seguido = falta
    return CadenceCoverage(start, end, cadence, len(orden), len(orden) - ausentes, ausentes, tuple(tramos), 0)


# Cada serie del ciclo de metricas y la tabla donde se guarda; las liquidaciones van aparte, con su ventana de 74 h.
TABLA_DE_LA_SERIE = {
    "oi": "open_interest",
    "oi_bybit": "oi_bybit",
    "funding": "funding_rate",
    "predicted": "predicted_funding_rate",
    "long_short": "long_short_ratio",
}


async def _guardados_en_ventana(
    conn: asyncpg.Connection,
    symbols: Sequence[str],
    *,
    desde: datetime,
    desde_liquidaciones: datetime,
    hasta: datetime,
) -> dict[tuple[str, str], set[datetime]]:
    """Los cubos de 5 min que ya estan en cada tabla del ciclo de metricas, por (tabla, simbolo). UNA consulta, y ANTES
    de escribir la respuesta de esta pasada: despues, lo que acaba de llegar contaria como ya guardado.

    Una busqueda por simbolo en la clave primaria. Con UNION ALL y GROUP BY el plan se repartia entre procesos
    paralelos, y arrancarlos costaba mas que leer los cubos (180 dias de historia: 122 ms contra 3)."""
    tablas = {**dict.fromkeys(TABLA_DE_LA_SERIE.values(), "$2"), "liquidations": "$3"}
    columnas = ", ".join(
        f"ARRAY(SELECT ts FROM {tabla} WHERE symbol = s.symbol AND interval = '5min' AND ts >= {inicio} AND ts < $4) AS {tabla}"
        for tabla, inicio in tablas.items()
    )
    filas = await conn.fetch(
        f"SELECT s.symbol, {columnas} FROM unnest($1::text[]) AS s(symbol)",
        list(symbols), desde, desde_liquidaciones, hasta,
    )
    return {(tabla, fila["symbol"]): set(fila[tabla]) for fila in filas for tabla in tablas}


def _series_de_liquidaciones(
    symbols: Sequence[str],
    devueltos: dict[str, set[datetime]],
    guardados: dict[tuple[str, str], set[datetime]],
    start: datetime,
    end: datetime,
) -> list[SerieDelLatido]:
    """Las liquidaciones para el latido, en la ventana de su peticion. Aparte de las series de cadencia y sin apuntar
    huecos: lo que falta en medio y el silencio no explica lo declara _declara_liquidaciones, y lo del final lo dice el
    certificado (OJO3-02)."""
    paso = timedelta(minutes=5)
    rejilla = [start + paso * i for i in range(int((end - start) / paso))]
    etiqueta = f"liquidations@binance:response{LIQUIDATION_HISTORY_LOOKBACK_HOURS}h"
    series = []
    for s in symbols:
        vueltos, ya = devueltos.get(s, set()), guardados.get(("liquidations", s), set())
        respuesta = _cobertura_de(rejilla, vueltos, start, end, paso)
        series.append(SerieDelLatido(
            etiqueta, respuesta, WS_SYMBOL_MAP.get(s, s), _cobertura_de(ya, vueltos, start, end, paso),
            _lo_que_hay(respuesta, ya=ya),
        ))
    return series


def _tope_de_ausentes(serie: SerieDelLatido) -> int | None:
    """Cuantos cubos seguidos, los mas nuevos, pueden faltar antes de decir que no llega; None en ohlcv, que va por fraccion."""
    if serie.etiqueta.startswith("ohlcv"):
        return None
    if serie.etiqueta.startswith("long_short_ratio"):
        return LATIDO_AUSENTES_LONG_SHORT
    return LATIDO_VACIOS_LIQUIDACIONES if serie.etiqueta.startswith("liquidations") else LATIDO_AUSENTES_DENSA


def _dice(serie: SerieDelLatido, cuantos: str, tramos: Sequence[tuple[datetime, datetime]]) -> str:
    """Que serie, cuantos de cuantos y desde cuando (UTC): donde empieza el mas largo de los tramos."""
    desde = max(tramos, key=lambda t: t[1] - t[0], default=(None,))[0]
    nombre = serie.etiqueta.rsplit(":", 1)[0] + (f" {serie.activo}" if serie.activo else "")
    # Un nombre con un separador dentro no puede hacerse pasar por otro campo del detalle.
    return f"{nombre.translate(_SEPARADORES)} {cuantos}" + (f" desde {desde.astimezone(UTC):%m-%d %H:%MZ}" if desde else "")


def _no_llega(serie: SerieDelLatido) -> str | None:
    """L5b-R2 · el estado de `ingest`: ¿esta llegando el dato AHORA? Ausente es que no vino en esta respuesta NI estaba
    guardado. Densa: faltan los 3 cubos mas nuevos; long/short, los 6; liquidaciones, los 36 (un cubo vacio es normal).
    ohlcv: menos del 90 % de los ultimos 40 min, o una respuesta sin ningun minuto. Lo que falta de atras no cuenta aqui:
    esta en data_gap y cada lector lo enmascara; persisted24h se publica y no decide."""
    if serie.etiqueta.endswith(":persisted24h"):
        return None
    llegado = serie.llegado or serie.cobertura
    tope = _tope_de_ausentes(serie)
    if tope is None:
        mira = llegado if serie.cobertura.observed_buckets else serie.cobertura
        if mira.observed_buckets >= LATIDO_COBERTURA_MIN * mira.expected_buckets:
            return None
        return _dice(serie, f"{mira.observed_buckets}/{mira.expected_buckets}", mira.missing_windows)
    ausentes = _ausentes_al_final(llegado)
    if ausentes < tope:
        return None
    total = llegado.expected_buckets
    cuantos = f"0/{total}" if ausentes == total else f"faltan los {ausentes} ultimos de {total}"
    return _dice(serie, cuantos, llegado.missing_windows[-1:])


def _respuesta_corta(serie: SerieDelLatido) -> str | None:
    """L5b · corta= en el detalle: la respuesta de ESTA pasada trae menos del 90 % de una serie y un activo, aunque lo que
    falte ya este guardado. Nunca se juzga la suma de los tres.

    - densa (OI de los dos mercados, financiacion y prevista) y ohlcv: de los cubos de la ventana pedida;
    - long/short y liquidaciones: de los cubos que YA teniamos en la ventana. Su fuente salta cubos a diario, asi que los
      288 del dia no sirven de denominador. Sin nada guardado (primer arranque) no hay con que comparar y no juzga.
    """
    if serie.etiqueta.endswith(":persisted24h"):
        return None
    por_lo_guardado = serie.etiqueta.startswith(("long_short_ratio", "liquidations"))
    contra = serie.guardado if por_lo_guardado else serie.cobertura
    if contra is None or contra.observed_buckets >= LATIDO_COBERTURA_MIN * contra.expected_buckets:
        return None
    # Si la respuesta sigue callada al final, desde que se callo; si no, el tramo mas largo de los que no volvieron.
    tope = _tope_de_ausentes(serie)
    calla = tope is not None and _ausentes_al_final(serie.cobertura) >= tope
    cuantos = f"{contra.observed_buckets}/{contra.expected_buckets}" + (" de lo guardado" if por_lo_guardado else "")
    return _dice(serie, cuantos, serie.cobertura.missing_windows[-1:] if calla else contra.missing_windows)


def _nombra(textos: Sequence[str], nombres: int = ALARMAS_EN_DETALLE) -> str:
    """Los primeros ``nombres`` por su nombre y de los demas solo cuantos."""
    if not nombres:
        return f"{len(textos)} series"
    resto = [f"y {len(textos) - nombres} mas"] if len(textos) > nombres else []
    return "|".join([*textos[:nombres], *resto])


def _respuestas_cortas(series: Iterable[SerieDelLatido]) -> list[str]:
    """Las series que no vinieron enteras. Informa y no toca el estado de `ingest`: va en su detalle como corta=, no en una
    fila propia de pipeline_heartbeat. Un release anterior vigila TODA fila que late: al volver atras, la que ya nadie
    escribe lo dejaria en degraded para siempre y el humo de la vuelta fallaria. El detalle lo reescribe el que corra."""
    return [texto for serie in series if (texto := _respuesta_corta(serie))]


def _junta_el_detalle(
    antes: list[str], alarmas: list[str], sumas: list[str], cortas: list[str], fuentes: list[str], filas: str, despues: list[str]
) -> str:
    """Los campos del detalle en DETALLE_MAX. Si caben, los de siempre en su orden.

    Con corta=, o con alarma= sola (L5B3-N2), no caben (el de metrics_5m mide 482 un dia normal) y se elige que se pierde,
    siempre campos o nombres enteros: primero rows=; luego las fuentes de sources=, desde la ultima («y 2 mas»); luego los
    nombres de corta=, de tres a ninguno («18 series»); y en un apagon, con muda= llena, los de alarma=. Quedan corta=, que
    lee el vigia; missing=, que lee el humo; y rejected= y lo que le sigue, que dicen por que esta en degraded."""
    def junta(de_alarma: int, de_corta: int, medio: list[str]) -> str:
        alarma = [f"alarma={_nombra(alarmas, de_alarma)}"] if alarmas else []
        corta = [f"corta={_nombra(cortas, de_corta)}"] if cortas else []
        return ",".join([*antes, *alarma, *sumas, *corta, *medio, *despues])

    todos = ALARMAS_EN_DETALLE
    detalle = junta(todos, todos, [f"sources={'|'.join(fuentes)}", filas])
    if len(detalle) <= DETALLE_MAX:
        return detalle
    for de_alarma, de_corta in [*((todos, n) for n in range(todos, -1, -1)), *((n, 0) for n in range(todos - 1, -1, -1))]:
        for n in range(len(fuentes), -1, -1):
            detalle = junta(de_alarma, de_corta, [f"sources={_nombra(fuentes, n)}"] if n else [])
            if len(detalle) <= DETALLE_MAX:
                return detalle
    return detalle[:DETALLE_MAX]


def _lo_que_hay(
    cobertura: CadenceCoverage, *, ya: Collection[datetime] = (), desde: datetime | None = None
) -> CadenceCoverage:
    """La misma cobertura contando tambien como presentes los cubos de ``ya`` (lo guardado) y, si se da, solo desde
    ``desde``. Pura: sale de los tramos ausentes, sin otra consulta y sin recorrer los presentes, que son casi todos."""
    desde, fin, paso = desde or cobertura.start, cobertura.end, cobertura.cadence
    tramos: list[tuple[datetime, datetime]] = []
    ausentes = 0
    for a, b in cobertura.missing_windows:
        for i in range(int((b - a) / paso)):
            cubo = a + paso * i
            if cubo < desde or cubo in ya:
                continue
            ausentes += 1
            if tramos and tramos[-1][1] == cubo:
                tramos[-1] = (tramos[-1][0], cubo + paso)
            else:
                tramos.append((cubo, cubo + paso))
    total = int((fin - desde) / paso)
    return CadenceCoverage(desde, fin, paso, total, total - ausentes, ausentes, tuple(tramos), 0)


def _presentes(cobertura: CadenceCoverage, desde: datetime) -> list[datetime]:
    """Los cubos que SI estan desde ``desde``: los que no caen en ningun tramo ausente de la cobertura."""
    cubos = (desde + cobertura.cadence * i for i in range(int((cobertura.end - desde) / cobertura.cadence)))
    return [cubo for cubo in cubos if not any(a <= cubo < b for a, b in cobertura.missing_windows)]


def _ausentes_al_final(cobertura: CadenceCoverage) -> int:
    """Cuantos cubos seguidos faltan justo antes del corte; 0 si el mas nuevo esta."""
    if not cobertura.missing_windows or cobertura.missing_windows[-1][1] < cobertura.end:
        return 0
    inicio, fin = cobertura.missing_windows[-1]
    return int((fin - inicio) / cobertura.cadence)


def _coverage_heartbeat_detail(
    *,
    feed: str,
    cutoff: datetime,
    rows: int | dict[str, int],
    coverages: Sequence[tuple[str, CadenceCoverage] | SerieDelLatido],
    extra: str | None = None,
    rejected: int | None = None,
    eventos: Sequence[SerieDelLatido] = (),
    huecos: Sequence[str] = (),
) -> tuple[str, str]:
    """El estado y el detalle del latido. ``eventos`` (las liquidaciones) se juzga pero no entra en las sumas de
    coverage= y missing=: alli un cubo vacio no es un dato que falte. ``huecos``: los tramos de liquidaciones que esta pasada
    ha declarado (OJO3-02). Es alarma solo en esa pasada: despues estan en data_gap y cada lector los calla."""
    series = [SerieDelLatido(*item) for item in coverages]
    coverages = [(serie.etiqueta, serie.cobertura) for serie in series]
    expected = sum(item.expected_buckets for _, item in coverages)
    observed = sum(item.observed_buckets for _, item in coverages)
    missing = sum(item.missing_buckets for _, item in coverages)
    grouped: dict[str, list[int]] = {}
    for label, item in coverages:
        total = grouped.setdefault(label, [0, 0, 0])
        total[0] += item.observed_buckets
        total[1] += item.expected_buckets
        total[2] += item.missing_buckets
    fuentes = [f"{label}:{v[0]}/{v[1]}:m{v[2]}" for label, v in sorted(grouped.items())]
    # L5 (Z2-05): el silencio se mide por serie (cada entrada: una fuente y un simbolo) ANTES de sumar; una fuente
    # muda no se tapa con otra llena. Va tras feed= porque el detalle ya roza el corte de 500.
    mudas = sorted({label for label, item in coverages
                    if item.expected_buckets > 0 and item.observed_buckets == 0})
    muda = [f"muda={'|'.join(mudas)}"] if rejected is not None and mudas else []
    # L5b: tras source_cutoff= y antes de las sumas, para que ni el corte de 500 ni el resumen de `ingest` se la lleven.
    alarmas = [*(texto for serie in (*series, *eventos) if (texto := _no_llega(serie))), *huecos]
    detail = _junta_el_detalle(
        [f"feed={feed}", *muda, f"source_cutoff={cutoff.isoformat()}"], alarmas,
        [f"coverage={observed}/{expected}", f"missing={missing}"], _respuestas_cortas((*series, *eventos)), fuentes, f"rows={rows}",
        [*([f"rejected={rejected}"] if rejected is not None else []), *([extra] if extra else [])],
    )
    # Un bucket que el proveedor no publica NO es un fallo nuestro; una fila que el
    # proveedor SI mando y nosotros tiramos, si. Es la misma distincion que ya hace
    # _liquidation_history_observation con returned_rows/accepted_rows.
    #
    # Medido el 2026-08-25: en 24 h la fuente devolvio 261 de 289 buckets de
    # long_short_ratio para SOL y 285 de 289 para BTC, y nuestra base tenia
    # EXACTAMENTE 261 y 285. O sea que el 'missing=29' que mantenia a
    # ingest:metrics_5m -y con el a healthz entero- en degraded desde hace semanas
    # estaba midiendo la completitud del PROVEEDOR como si fuera un defecto nuestro,
    # y por algo que nadie puede arreglar. Un indicador que no se puede apagar deja
    # de ser un indicador.
    #
    # Sigue degradando lo que si importa: filas rechazadas por nosotros, una serie que
    # se calla del todo (muda) y, desde L5b, un dato que no esta llegando (_no_llega). La
    # respuesta corta de lo que ya teniamos (12-18: de 1 a 18 de 288 cubos, siete horas) no
    # es un dato que falte: la dice corta= en el detalle (_respuestas_cortas), sin tocar el estado.
    # muda solo cuenta en metrics_5m: en ohlcv una respuesta vacia ya es alarma y persisted24h no decide ni a cero.
    malo = bool(rejected) or bool(alarmas) or (rejected is not None and bool(mudas))
    return ("degraded" if malo else "ok"), detail


def _es_de_la_fuente(exc: BaseException) -> bool:
    """Un fallo del proveedor: se guarda lo demas y se dice al final. Perder el cerrojo o la base corta el ciclo en el acto."""
    return isinstance(exc, Exception) and not isinstance(exc, (ServiceOwnershipLost, *ERRORES_DE_BASE))


async def _lo_que_vino(
    fallos: dict[str, Exception], **peticiones: Awaitable[dict[str, list[dict[str, Any]]]]
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Las respuestas de unas peticiones a la vez, por su nombre. La que falla queda en ``fallos`` y su respuesta, vacia."""
    vueltas = await asyncio.gather(*peticiones.values(), return_exceptions=True)
    otro = next((v for v in vueltas if isinstance(v, BaseException) and not _es_de_la_fuente(v)), None)
    if otro is not None:
        raise otro
    respuestas: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for clave, vuelta in zip(peticiones, vueltas, strict=True):
        if isinstance(vuelta, Exception):
            LOGGER.warning("ingest_endpoint_failed serie=%s error=%s: %s", clave, type(vuelta).__name__, str(vuelta)[:200])
            fallos[clave] = vuelta
        else:
            respuestas[clave] = vuelta
    return {clave: respuestas.get(clave, Historial()) for clave in peticiones}


def _el_fallo(fallos: dict[str, Exception]) -> Exception:
    """El error con que acaba el ciclo, y que va al latido: el suyo si fallo una serie; si fueron varias, uno que las nombra."""
    primero = next(iter(fallos.values()))
    if len(fallos) == 1:
        return primero
    junto = CoinalyzeError(f"{len(fallos)} de 6 series sin respuesta: " + "; ".join(f"{k}: {str(e)[:60]}" for k, e in fallos.items()))
    junto.__cause__ = primero
    return junto


async def ingest_cycle(
    pool: asyncpg.Pool,
    client: CoinalyzeClient,
    settings: Settings,
    ownership: ServiceOwnership | None = None,
) -> None:
    await ingest_ohlcv_cycle(pool, client, settings, ownership=ownership)
    await ingest_metrics_cycle(pool, client, settings, ownership=ownership)


async def ingest_ohlcv_cycle(
    pool: asyncpg.Pool,
    client: CoinalyzeClient,
    settings: Settings,
    ownership: ServiceOwnership | None = None,
    now_utc: datetime | None = None,
    guardia: Guardian | None = None,
) -> None:
    now_utc = now_utc or datetime.now(UTC)
    cutoff = ClosedCutoff.at(now_utc, 60)
    metrics_cutoff = ClosedCutoff.at(now_utc, 300)
    end_ts = cutoff.api_end_ts
    start_ohlcv = cutoff.boundary_ts - OHLCV_1M_REFRESH_LOOKBACK_SECONDS
    symbols = tuple(settings.SYMBOLS)
    identity = {symbol: symbol for symbol in symbols}
    coverage_start = cutoff.exclusive_boundary - timedelta(hours=24)

    async def cadencia_guardada(conn: asyncpg.Connection, symbol: str) -> CadenceCoverage:
        return await _reconcile_persisted_cadence(
            conn, table="ohlcv", feed="ohlcv_1min", exchange="binance",
            market="perpetual", symbol=symbol, interval="1min",
            start=coverage_start, end=cutoff.exclusive_boundary,
            cadence=timedelta(minutes=1),
        )

    try:
        ohlcv = await client.history(
            "ohlcv-history", symbols, interval="1min", start_ts=start_ohlcv, end_ts=end_ts
        )
    except Exception as exc:
        # OJO3-01: sin respuesta, lo que falta en la tabla se declara igual. Sin esa fila la foto del ciclo de metricas daba por
        # actual la ultima vela que hubiera, de la edad que fuese.
        if _es_de_la_fuente(exc):
            async with pool.acquire() as conn, fenced_transaction(conn, ownership):
                for symbol in symbols:
                    await cadencia_guardada(conn, symbol)
        raise
    ohlcv_observed: dict[str, set[datetime]] = {}
    desalineadas: dict[str, int] = {}
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, ownership):
            count = await upsert_ohlcv(
                conn, ohlcv, identity, start_ohlcv, end_ts, "1min", observed=ohlcv_observed,
                desalineadas=desalineadas,
            )
            rolled_up = await rollup_ohlcv_5m(conn, symbols, start_ohlcv, end_ts)
            response_start = datetime.fromtimestamp(start_ohlcv, tz=UTC)
            ohlcv_coverages: list[SerieDelLatido] = []
            for symbol in symbols:
                persisted = await cadencia_guardada(conn, symbol)
                current = await _reconcile_response_cadence(
                    conn, observations=ohlcv_observed, feed="ohlcv_1min",
                    exchange="binance", market="perpetual", symbol=symbol, interval="1min",
                    start=response_start, end=cutoff.exclusive_boundary,
                    cadence=timedelta(minutes=1),
                    guardados=_presentes(persisted, response_start),
                )
                activo = WS_SYMBOL_MAP.get(symbol, symbol)
                ohlcv_coverages.append(SerieDelLatido("ohlcv_1min@binance:persisted24h", persisted, activo))
                ohlcv_coverages.append(SerieDelLatido(
                    "ohlcv_1min@binance:response40m", current, activo, llegado=_lo_que_hay(persisted, desde=response_start)))
            ohlcv_status, ohlcv_detail = _coverage_heartbeat_detail(
                feed="ohlcv_1m", cutoff=cutoff.exclusive_boundary, rows=count,
                coverages=ohlcv_coverages,
                extra=f"rollup_5m={rolled_up}"
                + (f",desalineadas={sum(desalineadas.values())}" if desalineadas else ""),
            )
        # Feed data and cadence truth are committed above; publish_snapshot opens its own
        # re-reads committed state, serialized against the metrics cycle.
        # T4 B · C2 (remate R1, F-4): la base acaba de confirmar los DATOS del ciclo; eso es el progreso. Lo que viene
        # (publish_snapshot, el latido) son tablas secundarias: su cerrojo no reinicia el colector. Con la fuente
        # vacia la transaccion confirma igual: progresa (P15).
        if guardia is not None:
            guardia.progreso("ingest:ohlcv_1m")
        await publish_snapshot(
            conn,
            ownership,
            symbols,
            now_utc=now_utc,
            price_cutoff=cutoff.exclusive_boundary,
            metrics_cutoff=metrics_cutoff.exclusive_boundary,
        )
        await heartbeat_component(
            conn,
            "ingest",
            "ohlcv_1m",
            INGEST_COMPONENT_MAX_AGES,
            status=ohlcv_status,
            detail=ohlcv_detail,
            ownership=ownership,
        )
    LOGGER.info("ingest_ohlcv_cycle_complete rows=%d rollup_5m=%d", count, rolled_up)


async def ingest_metrics_cycle(
    pool: asyncpg.Pool,
    client: CoinalyzeClient,
    settings: Settings,
    ownership: ServiceOwnership | None = None,
    now_utc: datetime | None = None,
    guardia: Guardian | None = None,
) -> None:
    now_utc = now_utc or datetime.now(UTC)
    cutoff = ClosedCutoff.at(now_utc, 300)
    price_cutoff = ClosedCutoff.at(now_utc, 60)
    end_ts = cutoff.api_end_ts
    start_history = cutoff.boundary_ts - 26 * 60 * 60
    # Ventana propia y mas ancha SOLO para el historico de liquidaciones (ver la constante).
    liq_start_history = cutoff.boundary_ts - LIQUIDATION_HISTORY_LOOKBACK_HOURS * 60 * 60
    symbols = tuple(settings.SYMBOLS)
    identity = {symbol: symbol for symbol in symbols}
    bybit_symbols = tuple(BYBIT_SYMBOL_MAP[symbol] for symbol in symbols)
    bybit_inverse = {value: key for key, value in BYBIT_SYMBOL_MAP.items()}

    # OJO3-01: una serie que falla no tira las otras cinco. Se guarda y se reconcilia lo que vino, lo de la que falta se declara
    # contra la tabla, y el ciclo acaba en error como siempre.
    fallos: dict[str, Exception] = {}
    empieza = time.monotonic()
    respuestas = await _lo_que_vino(
        fallos,
        oi=client.history(
            "open-interest-history", symbols, interval="5min", start_ts=start_history,
            end_ts=end_ts, convert_to_usd=True,
        ),
        oi_bybit=client.history(
            "open-interest-history", bybit_symbols, interval="5min", start_ts=start_history,
            end_ts=end_ts, convert_to_usd=True,
        ),
    )
    await asyncio.sleep(1)
    if time.monotonic() - empieza <= PIDE_HASTA_S:
        respuestas |= await _lo_que_vino(
            fallos,
            funding=client.history(
                "funding-rate-history", symbols, interval="5min", start_ts=start_history,
                end_ts=end_ts,
            ),
            predicted=client.history(
                "predicted-funding-rate-history", symbols, interval="5min", start_ts=start_history,
                end_ts=end_ts,
            ),
        )
        await asyncio.sleep(1)
    if time.monotonic() - empieza <= PIDE_HASTA_S:
        respuestas |= await _lo_que_vino(
            fallos,
            liquidations=client.history(
                "liquidation-history", symbols, interval="5min", start_ts=liq_start_history,
                end_ts=end_ts, convert_to_usd=True,
            ),
            long_short=client.history(
                "long-short-ratio-history", symbols, interval="5min", start_ts=start_history,
                end_ts=end_ts,
            ),
        )
    for clave in (*TABLA_DE_LA_SERIE, "liquidations"):
        if clave not in respuestas:
            respuestas[clave] = Historial()
            fallos[clave] = CoinalyzeError(f"no se pidio: las anteriores tardaron mas de {PIDE_HASTA_S:.0f} s")
    oi, oi_bybit, funding, predicted, liquidations, long_short = (
        respuestas[clave] for clave in ("oi", "oi_bybit", "funding", "predicted", "liquidations", "long_short"))

    counts: dict[str, int] = {}
    desalineadas: Counter[str] = Counter()
    liq_observados: dict[str, set[datetime]] = {}
    metric_observations: dict[str, dict[str, set[datetime]]] = {
        "oi": {}, "oi_bybit": {}, "funding": {}, "predicted": {}, "long_short": {},
    }
    source_start = datetime.fromtimestamp(liq_start_history, tz=UTC)
    coverage_start = cutoff.exclusive_boundary - timedelta(hours=24)
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, ownership):
            guardados = await _guardados_en_ventana(
                conn, symbols, desde=coverage_start, desde_liquidaciones=source_start,
                hasta=cutoff.exclusive_boundary,
            )
            counts["oi"] = await upsert_ohlc_metric(
                conn, "open_interest", "oi", oi, identity, start_history, end_ts,
                observed=metric_observations["oi"], desalineadas=desalineadas,
            )
            counts["oi_bybit"] = await upsert_ohlc_metric(
                conn, "oi_bybit", "oi", oi_bybit, bybit_inverse, start_history, end_ts,
                observed=metric_observations["oi_bybit"], desalineadas=desalineadas,
            )
            counts["funding"] = await upsert_ohlc_metric(
                conn, "funding_rate", "fr", funding, identity, start_history, end_ts,
                observed=metric_observations["funding"], desalineadas=desalineadas,
            )
            counts["predicted"] = await upsert_ohlc_metric(
                conn, "predicted_funding_rate", "pfr", predicted, identity, start_history, end_ts,
                observed=metric_observations["predicted"], desalineadas=desalineadas,
            )
            counts["liquidations"] = await upsert_liquidations(
                conn, liquidations, identity, liq_start_history, end_ts, observed=liq_observados, desalineadas=desalineadas,
            )
            counts["long_short"] = await upsert_long_short(
                conn, long_short, identity, start_history, end_ts,
                observed=metric_observations["long_short"], desalineadas=desalineadas,
            )

            # Sin respuesta no hay barrido que certificar: se queda el certificado anterior, con su hora, y caduca solo.
            liq_status = "error"
            liq_devueltos = source_response_buckets(liquidations, identity, liq_start_history, end_ts, PASO_METRICAS)
            liq_nuevos: list[tuple[str, datetime, datetime]] = []
            if "liquidations" not in fallos:
                presentes = {s: guardados.get(("liquidations", s), set()) | liq_observados.get(s, set()) for s in symbols}
                sin_filas = await _liquidaciones_que_faltan(conn, symbols, presentes, source_start, cutoff.exclusive_boundary)
                abiertos, liq_nuevos = await _declara_liquidaciones(
                    conn, sin_filas, presentes, liq_devueltos, source_start, cutoff.exclusive_boundary)
                liq_desde, liq_hasta = _lo_certificable(
                    [t for suyos in sin_filas.tramos.values() for t in suyos] + abiertos, source_start, cutoff.exclusive_boundary)
                liq_status, liq_detail = _liquidation_history_observation(
                    liquidations, symbols, accepted_rows=counts["liquidations"],
                    source_start=liq_desde, source_cutoff=liq_hasta, calla=sin_filas.calla,
                )
                # Event observation truth and accepted rows commit atomically before publication.
                await heartbeat(
                    conn, LIQUIDATION_HISTORY_HEARTBEAT, status=liq_status, detail=liq_detail
                )

            metrics_coverages: list[SerieDelLatido] = []
            cadence_sources = (
                ("oi", "open_interest_5min", "binance"),
                ("oi_bybit", "open_interest_5min", "bybit"),
                ("funding", "funding_rate", "binance"),
                ("predicted", "predicted_funding_rate", "binance"),
                ("long_short", "long_short_ratio", "binance"),
            )
            # Lo que la fuente DEVOLVIO, por fuente y por simbolo. Es la prueba con la que
            # se puede afirmar que un bucket no lo publica ella: si contesto antes y
            # despues del hueco y no lo mando, la ausencia es suya y el hueco se archiva
            # diciendo eso. Si se calla, si trunca, o si el bucket vino y lo descartamos
            # nosotros, no hay prueba y el hueco se queda pendiente.
            devueltos_por_fuente = {
                "oi": source_response_buckets(oi, identity, start_history, end_ts, PASO_METRICAS),
                "oi_bybit": source_response_buckets(
                    oi_bybit, bybit_inverse, start_history, end_ts, PASO_METRICAS
                ),
                "funding": source_response_buckets(funding, identity, start_history, end_ts, PASO_METRICAS),
                "predicted": source_response_buckets(
                    predicted, identity, start_history, end_ts, PASO_METRICAS
                ),
                "long_short": source_response_buckets(
                    long_short, identity, start_history, end_ts, PASO_METRICAS
                ),
            }
            for observation_key, feed, exchange in cadence_sources:
                for symbol in symbols:
                    ya = guardados.get((TABLA_DE_LA_SERIE[observation_key], symbol), set())
                    proof = await _reconcile_response_cadence(
                        conn, observations=metric_observations[observation_key],
                        feed=feed, exchange=exchange, market="perpetual", symbol=symbol,
                        interval="5min", start=coverage_start, end=cutoff.exclusive_boundary,
                        cadence=timedelta(minutes=5),
                        devueltos=devueltos_por_fuente[observation_key],
                        guardados=ya,
                    )
                    contra = _cobertura_de(
                        ya, devueltos_por_fuente[observation_key].get(symbol, ()), coverage_start,
                        cutoff.exclusive_boundary, timedelta(minutes=5),
                    ) if observation_key == "long_short" else None
                    metrics_coverages.append(SerieDelLatido(
                        f"{feed}@{exchange}:response24h", proof, WS_SYMBOL_MAP.get(symbol, symbol), contra,
                        _lo_que_hay(proof, ya=ya)))
            # OJO3-07: un cubo que la fuente se salto ayer y hoy trae ya no falta, pero su fila quedo archivada y reconciliar solo
            # cierra las pendientes. La cierra la misma regla de cada media hora (L4), sin esperarla: hasta entonces callaba la foto.
            await concilia_contra_tabla(
                conn, series=[(TABLA_DE_LA_SERIE[k], feed, exchange, "5min") for k, feed, exchange in cadence_sources],
                desde=coverage_start, hasta=cutoff.exclusive_boundary, proof_source=RESPONSE_CADENCE_DETECTION_SOURCE,
            )
            # Cuantas filas mando la fuente frente a cuantas aceptamos. Si sobran,
            # las tiramos nosotros y eso SI es nuestro. Se cuenta aqui y no dentro de
            # cada upsert_* para no cambiarles la firma.
            cadence_payloads = (
                ("oi", oi, symbols),
                ("oi_bybit", oi_bybit, bybit_symbols),
                ("funding", funding, symbols),
                ("predicted", predicted, symbols),
                ("long_short", long_short, symbols),
            )
            rechazadas = 0
            for clave, payload, simbolos in cadence_payloads:
                devueltas = sum(len(payload[s]) for s in simbolos if s in payload)
                rechazadas += max(0, devueltas - counts.get(clave, 0)) + getattr(payload, "descartadas", 0)
            liquidaciones = _series_de_liquidaciones(
                symbols, liq_devueltos, guardados, source_start, cutoff.exclusive_boundary,
            )
            dense_status, metrics_detail = _coverage_heartbeat_detail(
                feed="metrics_5m", cutoff=cutoff.exclusive_boundary,
                rows=counts, coverages=metrics_coverages,
                extra=(f"desalineadas={desalineadas.total()}," if desalineadas else "") + f"liquidations_history={liq_status}",
                rejected=rechazadas,
                eventos=liquidaciones,
                huecos=[
                    f"liquidations@binance {WS_SYMBOL_MAP.get(s, s)} sin {int((b - a) / CUBO_5M)} cubos desde {a:%m-%d %H:%MZ}"
                    for s, a, b in liq_nuevos
                ],
            )
            metrics_status = (
                "ok" if dense_status == "ok" and liq_status == "ok" else "degraded"
            )
        # Feed data, event observation health and cadence truth are committed above;
        # publish_snapshot opens its own transaction and
        # re-reads committed state, serialized against the OHLCV cycle.
        # T4 B · C2 (remate R1, F-4): igual que en ohlcv, tras el commit de los datos; el macro externo NO cuenta.
        if guardia is not None:
            guardia.progreso("ingest:metrics_5m")
        if fallos:
            LOGGER.warning("ingest_metrics_cycle_parcial guardado=%s sin_respuesta=%s", counts, ",".join(fallos))
            raise _el_fallo(fallos)
        await publish_snapshot(
            conn,
            ownership,
            symbols,
            now_utc=now_utc,
            price_cutoff=price_cutoff.exclusive_boundary,
            metrics_cutoff=cutoff.exclusive_boundary,
        )
        if settings.EXTERNAL_MACRO_ENABLED:
            metrics_detail = await con_fin_del_calendario(conn, metrics_detail, now_utc)
        await heartbeat_component(
            conn,
            "ingest",
            "metrics_5m",
            INGEST_COMPONENT_MAX_AGES,
            status=metrics_status,
            detail=metrics_detail,
            ownership=ownership,
        )
    LOGGER.info("ingest_metrics_cycle_complete counts=%s", counts)
    # Este contexto cambia despacio y no consume cuota de Coinalyze. Cada fuente se degrada
    # por separado: un calendario externo caído nunca invalida la ingestión de mercado.
    try:
        await refresh_external_macro(pool, settings, ownership=ownership)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("external_macro_refresh_failed")


def seconds_until_aligned_run(
    now: float,
    cadence_seconds: int,
    offset_seconds: int,
) -> float:
    boundary = (int(now) // cadence_seconds + 1) * cadence_seconds
    return max(boundary + offset_seconds - now, 0.0)


async def run_aligned_feed(
    stop: asyncio.Event,
    callback,
    *,
    cadence_seconds: int,
    offset_seconds: int,
    name: str,
    on_error=None,
) -> None:
    while not stop.is_set():
        timeout = seconds_until_aligned_run(time.time(), cadence_seconds, offset_seconds)
        try:
            await asyncio.wait_for(stop.wait(), timeout=timeout)
            continue
        except TimeoutError:
            pass
        try:
            await callback()
        except ServiceOwnershipLost:
            raise
        except Exception as exc:
            LOGGER.exception("ingest_feed_failed feed=%s", name)
            if on_error is not None:
                await on_error(exc)


async def opciones_por_hora(stop: asyncio.Event, pool: asyncpg.Pool, settings, ownership: ServiceOwnership | None) -> None:
    """T34 y CAP-2: la foto que le falte a la hora en que arranca el servicio y, despues, la de cada hora. Una detras de otra."""
    await opciones_oi.al_arrancar(pool, settings, ownership=ownership)
    await run_aligned_feed(
        stop,
        lambda: opciones_oi.vuelta(pool, settings, ownership=ownership),
        cadence_seconds=opciones_oi.CADENCIA_S,
        offset_seconds=opciones_oi.MINUTO_FOTO * 60,
        name="opciones_oi",
    )


async def marca_error(
    pool: asyncpg.Pool,
    guardia: Guardian,
    ownership: ServiceOwnership | None,
    feed: str,
    exc: Exception,
) -> None:
    """La rama de error de un ciclo: el latido 'error' y, si toca, el progreso del guardian."""
    async with pool.acquire() as conn:
        await heartbeat_component(
            conn,
            "ingest",
            feed,
            INGEST_COMPONENT_MAX_AGES,
            status="error",
            detail=f"{type(exc).__name__}: {exc}"[:500],
            ownership=ownership,
        )
    # P15: la fuente fallo, o la base rechazo un DATO, y el latido lo dice -la base confirmo-: eso es
    # progreso. Si la base no esta o no deja escribir (ERRORES_DE_BASE) el reloj del guardian corre.
    if not isinstance(exc, ERRORES_DE_BASE):
        guardia.progreso(f"ingest:{feed}")


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    # T4 B: el guardian arranca ANTES del cerrojo y del pool, con un canal por componente de latido.
    guardia = Guardian("ingest", ["ingest:ohlcv_1m", "ingest:metrics_5m"]).arranca()
    try:
        await _corre(settings, guardia)
    finally:
        guardia.cierra()


async def _corre(settings: Settings, guardia: Guardian) -> None:
    budget = validate_rate_budget(
        len(settings.SYMBOLS),
        settings.COINALYZE_RATE_LIMIT_UNITS,
        ohlcv_cadence_seconds=settings.INGEST_INTERVAL_SECONDS,
    )
    LOGGER.info(
        "coinalyze_rate_budget symbols=%d ohlcv_units_per_cycle=%d "
        "metrics_units_per_cycle=%d daily_units_per_cycle=%d projected_units_per_minute=%.2f "
        "configured_limit=%d",
        budget.symbol_count,
        budget.ohlcv_units_per_cycle,
        budget.metrics_units_per_cycle,
        budget.daily_units_per_cycle,
        budget.projected_units_per_minute,
        settings.COINALYZE_RATE_LIMIT_UNITS,
    )
    service_lock = await acquire_service_lock(settings, "ingest")
    pool = await create_pool(
        settings,
        application_name="coinalyze-ingest",
        ownership=service_lock,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    lock_monitor = asyncio.create_task(
        monitor_service_lock(service_lock, "ingest"),
        name="service-lock",
    )
    tasks: tuple[asyncio.Task[None], ...] = ()
    extras: tuple[asyncio.Task[None], ...] = ()  # campana 135: fuera de critical_tasks

    try:
        async with pool.acquire() as conn:
            for feed in INGEST_COMPONENT_MAX_AGES:
                await heartbeat_component(
                    conn,
                    "ingest",
                    feed,
                    INGEST_COMPONENT_MAX_AGES,
                    status="degraded",
                    detail="collector starting; awaiting successful cycle",
                    ownership=service_lock,
                )
        limiter = PostgresSlidingWindowRateLimiter(
            pool,
            settings.COINALYZE_RATE_LIMIT_UNITS,
            ownership=service_lock,
        )
        async with CoinalyzeClient(
            settings.COINALYZE_BASE_URL,
            settings.API_KEY,
            limiter,
        ) as client:
            async def mark_error(feed: str, exc: Exception) -> None:
                await marca_error(pool, guardia, service_lock, feed, exc)

            tasks = (
                asyncio.create_task(
                    run_aligned_feed(
                        stop,
                        lambda: ingest_ohlcv_cycle(
                            pool, client, settings, ownership=service_lock, guardia=guardia
                        ),
                        cadence_seconds=settings.INGEST_INTERVAL_SECONDS,
                        offset_seconds=5,
                        name="ohlcv_1m",
                        on_error=lambda exc: mark_error("ohlcv_1m", exc),
                    )
                ),
                asyncio.create_task(
                    run_aligned_feed(
                        stop,
                        lambda: ingest_metrics_cycle(
                            pool, client, settings, ownership=service_lock, guardia=guardia
                        ),
                        cadence_seconds=CADENCIAS_S["ingest:metrics_5m"],
                        offset_seconds=15,
                        name="metrics_5m",
                        on_error=lambda exc: mark_error("metrics_5m", exc),
                    )
                ),
            )
            # Campana 135 · el generador de entradas vive aqui (P7: no cabe una unidad nueva).
            # NO va en critical_tasks: si muriera, ingest sigue recogiendo y el fallo queda en
            # entrada_latido. Corre en su propio hilo y con su propia conexion (servicio.py).
            marcha = entradas_servicio.plan_de_marcha()
            entradas = asyncio.create_task(
                run_aligned_feed(
                    stop,
                    lambda: entradas_servicio.pasada(settings),
                    cadence_seconds=marcha["cadencia_s"],
                    offset_seconds=marcha["desfase_s"],
                    name="entradas",
                )
            )
            # T35 · una hora cada 10 s durante el relleno. Al dia, una vez por minuto
            # en el segundo 7, despues del volcado (+2 s) y fuera de los ciclos criticos.
            copia = libro_minuto.Copiador()

            async def copia_libro() -> None:
                ahora = datetime.now(UTC)
                if copia.siguiente == ahora.replace(second=0, microsecond=0) and copia.podado == ahora.date():
                    return
                async with pool.acquire() as conn:
                    await copia.vuelta(conn, ahora, settings.LIBRO_MINUTO_RETENTION_DAYS, service_lock)

            extras = (entradas, asyncio.create_task(run_aligned_feed(
                stop, copia_libro, cadence_seconds=10, offset_seconds=7, name="libro_minuto",
            )))
            # T34 · el OI de opciones, una foto por hora al minuto 5. Tampoco en critical_tasks ni en el ciclo de
            # metricas: si la fuente falla queda en opciones_oi_foto y la ingesta de mercado no se entera.
            if settings.OPCIONES_OI_ENABLED:
                extras += (asyncio.create_task(opciones_por_hora(stop, pool, settings, service_lock)),)
            # T41 PR-4 · el ratio de posiciones de las cuentas grandes, cada 15 min fuera del minuto 5. Igual que T34:
            # fuera de critical_tasks y de pipeline_heartbeat; la vuelta rellena lo que falte de los ultimos 29 dias.
            if settings.RATIO_POSICIONES_ENABLED:
                extras += (
                    asyncio.create_task(
                        run_aligned_feed(
                            stop,
                            lambda: ratio_posiciones.vuelta_segura(pool, settings, ownership=service_lock),
                            cadence_seconds=ratio_posiciones.CADENCIA_S,
                            offset_seconds=ratio_posiciones.OFFSET_S,
                            name="ratio_posiciones",
                        )
                    ),
                )
            # VEL-3 · la vela que el proveedor dio corta, corregida con las ordenes de la bolsa. Fuera de critical_tasks: lenta, caida o
            # frenada, las velas y sus latidos siguen. El latido va aparte: una pasada puede esperar minutos a su cuota.
            contraste = vela_contraste.Contraste(pool, settings.SYMBOLS, service_lock)
            extras += tuple(
                asyncio.create_task(run_aligned_feed(stop, hace, cadence_seconds=cada, offset_seconds=desfase, name=nombre))
                for hace, cada, desfase, nombre in (
                    (contraste.pasada_segura, vela_contraste.CADA_S, vela_contraste.DESFASE_S, "vela_contraste"),
                    (contraste.late, vela_contraste.LATIDO_CADA_S, vela_contraste.LATIDO_DESFASE_S, "vela_contraste_latido"),
                )
            )
            await wait_for_stop_or_lock_loss(
                stop,
                lock_monitor,
                critical_tasks=tasks,
            )
    finally:
        conexiones.empieza_la_parada(pool)
        for task in (*tasks, *extras):
            task.cancel()
        lock_monitor.cancel()
        await asyncio.gather(*tasks, *extras, lock_monitor, return_exceptions=True)
        await vela_contraste.despide(pool, service_lock)
        await pool.close()
        await service_lock.close()


if __name__ == "__main__":
    asyncio.run(run())
