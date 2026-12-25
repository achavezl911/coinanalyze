from __future__ import annotations

import asyncio
import json
import logging
import re
import signal
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from app import conexiones, minuto_entero
from app.coinalyze import CoinalyzeClient, PostgresSlidingWindowRateLimiter, validate_rate_budget
from app.config import SPOT_HISTORY_MAP, WS_SYMBOL_MAP, Settings, get_settings
from app.datos import (
    funding_rate,
    liquidations,
    long_short_ratio,
    metrics_snapshot,
    ohlcv,
    oi_bybit,
    open_interest,
    predicted_funding_rate,
    spot_trades_agg,
)
from app.db import (
    CADENCIAS_S,
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat,
    heartbeat_owned,
    monitor_service_lock,
    wait_for_stop_or_lock_loss,
)
from app.guardian import ERRORES_DE_BASE, Guardian
from app.ingest import (
    barrido_cadencia_persistido,
    rollup_ohlcv_5m,
    seconds_until_aligned_run,
    upsert_ohlcv,
)
from app.interpretation import evaluate_setups
from app.logging_setup import configure_logging
from app.metrics import (
    REGIME_LOGIC_VERSION,
    liquidation_history_observation,
    segundos_cubiertos_sql,
    session_bounds,
)
from app.partitioning import apply_temporal_retention
from app.scalp_logic import swing_score

LOGGER = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")


def latest_closed_session_date(now_utc: datetime | None = None) -> date:
    now_et = (now_utc or datetime.now(UTC)).astimezone(NY)
    if now_et.timetz().replace(tzinfo=None) >= time(9, 30):
        return now_et.date()
    return now_et.date() - timedelta(days=1)


# PR20/F3: una sesion NYSE no siempre dura 1440 minutos en UTC. El cambio de DST
# produce sesiones de 23 h y 25 h. La cobertura se mide contra la duracion REAL de
# session_bounds() y por fuente; 0 sigue significando una medicion cuyo neto fue cero.
# Que se cuenta depende de la fuente: velas, OI y funding, sus filas; el flujo 2v (spot y
# futuros), los SEGUNDOS escuchados (covered_seconds), porque un minuto a medias tambien
# deja su fila. El umbral es el mismo, 95 %. CAP-6: en el flujo 2v falta solo el segundo que no oyo
# ninguna de las dos capturas; el que perdio el colector y orderflow tiene entero sale de el.
SESSION_MIN_COVERAGE_RATIO = 0.95
SESSION_COVERAGE_VERSION = 2
DAILY_VERDICT_SNAPSHOT_VERSION = 1
LIQUIDATION_COVERAGE_VERSION = 1
# UNA ETIQUETA, UNA REGLA. v5 (2026-12-22) lee distinto que v4 en scalp_logic: niveles y velas con un solo corte
# exacto; delta anulado por una perdida declarada, cubos de 5 s cerrados y absorcion neutral que no confirma ni
# contradice; fuerza relativa con k+1 cierres y juzgada sin redondear; ni un empate de pivotes ni una ausencia cuentan
# como lectura medida. v6 (2026-12-24) son tres reglas nuevas en una etiqueta, porque ninguna habia llegado a produccion. Dos de PAN-1:
# la estructura de 1d y 3d sale de barras de sesiones con su maximo y su minimo, y la que el cierre ya rompio no vota; y el funding vota
# SHORT solo por encima de la tasa base. Una de PAN-2: el montaje guardado (setup_id, setup_state, setup_confidence) juzga el cambio de
# interes abierto de 24 h en MONEDAS, sin el precio. Y de TAB-1: la racha y la pendiente se cortan en la fecha que no esta, un dato ausente
# no es una condicion que no se cumple, y una meseta es un giro. Ninguna fila anterior se recalcula ni se re-etiqueta.
# AL SUBIRLA OTRA VEZ: la lista Y la pareja con el regimen del CHECK daily_verdict_snapshot_pr24_regime_provenance_check
# (sql/schema.sql); con la lista sola la base rechaza la fila y el ciclo diario se para. v6 NO esta en ninguna de las dos
# (ni PAN-1 ni PAN-2 tocaban el esquema): la base la acepta, sin comprobar su regimen, que lo elige persist_verdicts (PAN1-N1, PAN2-N2).
DAILY_VERDICT_LOGIC_VERSION = "daily-verdict-v6"
DAILY_VERDICT_LOGIC_VERSION_ANTERIOR = "daily-verdict-v5"
DAILY_VERDICT_OUTCOME_VERSION = 1
DAILY_VERDICT_OUTCOME_HORIZONS = (7, 14)
# De que versiones se siguen escribiendo los resultados pendientes. Un veredicto v4 vence a +7 y +14 sesiones, cuando la
# version en vigor ya es otra: mirando solo la vigente, los que faltaban al subir a v5 no se escribirian nunca. El
# resultado cuelga de su snapshot_id y lleva por tanto la version de SU veredicto. Al subir la version se SUMA aqui.
DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS = (
    "daily-verdict-v4", DAILY_VERDICT_LOGIC_VERSION_ANTERIOR, DAILY_VERDICT_LOGIC_VERSION)


def versiones_de_veredicto(pedida: str | None = None) -> list[str]:
    """Que versiones sirve un lector, por orden: la pedida sola; sin pedir ninguna, la vigente y luego las anteriores.

    Las anteriores solo RELLENAN: entran mientras la vigente tenga menos sesiones que las pedidas (el LIMIT de la consulta
    va detras de este orden). Van todas las que aun reciben resultados y no solo la de antes: v5 duro dos sesiones, y con
    ella sola el panel perdia de golpe las de v4. Son reglas distintas: cada fila lleva su logic_version y ninguna tasa
    las junta.
    """
    return [pedida] if pedida is not None else list(reversed(DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS))


def sesiones_por_version(filas: list[dict[str, Any]], versiones: list[str]) -> dict[str, int]:
    """Cuantas de las filas servidas son de cada version; la que no trae ninguna sale con su 0, que es contado."""
    return {version: sum(fila["logic_version"] == version for fila in filas) for version in versiones}


def _expected_session_samples(start: datetime, end: datetime, cadence_seconds: int) -> int:
    if cadence_seconds <= 0:
        raise ValueError("cadence_seconds must be positive")
    seconds = (end - start).total_seconds()
    if seconds <= 0 or seconds % cadence_seconds:
        raise ValueError("session window must be a positive exact multiple of cadence")
    return int(seconds // cadence_seconds)


def _coverage_complete(observed: int, expected: int) -> bool:
    return expected > 0 and observed * 100 >= expected * int(SESSION_MIN_COVERAGE_RATIO * 100)


def vela_de_cierre(session_date_value: date) -> datetime:
    """Inicio de la vela de 1min que TERMINA en el limite de la sesion: la del cierre firme."""
    return session_bounds(session_date_value)[1] - timedelta(minutes=1)


def _flujo_de_futuros(podado: str | None = None) -> str:
    """Los minutos de futuros de una sesion: $1 el simbolo de la tabla, $2 el de orderflow, [$3, $4) la sesion."""
    return minuto_entero.suma_de_sesion("fut2v", """
  SELECT ts, exchange, buy_vol_usd AS compra, sell_vol_usd AS venta, LEAST(COALESCE(covered_seconds, 0), 60) AS seg
  FROM futures_trades_agg
  WHERE symbol=$1 AND interval='1min' AND ts >= $3 AND ts < $4 AND (exchange <> 'combined' OR venue_count=2)
""", "$2", minuto_entero.FUTUROS, "$3", "$4", podado)


def _institucional(activo: str, ini: str, fin: str) -> str:
    """El institucional del contado de una sesion y sobre cuantos minutos se sumo. `podado`: la retencion ya paso por su principio."""
    return f"""inst AS (
  SELECT
    SUM(inst_buy_usd - inst_sell_usd) AS inst_delta,
    COUNT(*)::int AS minutes,
    {segundos_cubiertos_sql()}::int AS seconds,
    NOT EXISTS (SELECT 1 FROM spot_trades_agg WHERE symbol={activo} AND exchange='combined' AND venue_count=2 AND interval='1min'
                   AND ts < {ini}) AS podado
  FROM spot_trades_agg
  WHERE symbol={activo} AND exchange='combined' AND venue_count=2 AND interval='1min'
    AND ts >= {ini} AND ts < {fin}
)"""


def _consulta_sesion() -> str:
    # En una funcion y no en una constante f-string: el generador de ARQUITECTURA/ solo ve
    # las lecturas de una f-string si esta dentro de una funcion.
    # CAP-6: los dos flujos de dos mercados se suman minuto a minuto con las dos capturas (minuto_entero.suma_de_sesion). El
    # institucional del contado sale solo de nuestras filas: orderflow no reparte por tamano con ese umbral.
    contado = minuto_entero.suma_de_sesion("spot", """
  SELECT ts, exchange, buy_vol_usd AS compra, sell_vol_usd AS venta, LEAST(COALESCE(covered_seconds, 0), 60) AS seg
  FROM spot_trades_agg
  WHERE symbol=$2 AND interval='1min' AND ts >= $3 AND ts < $4 AND (exchange <> 'combined' OR venue_count=2)
""", "$2", minuto_entero.CONTADO, "$3", "$4")
    return f"""
WITH fut AS (
  SELECT
    SUM(delta * close) AS cvd_fut,
    (array_agg(open ORDER BY ts ASC))[1] AS price_open,
    (array_agg(close ORDER BY ts DESC))[1] AS price_close,
    MAX(high) AS price_high,
    MIN(low) AS price_low,
    SUM(volume * close) AS volume_usd,
    SUM(tx) AS tx_count,
    COUNT(*)::int AS samples
  FROM ohlcv
  WHERE symbol=$1 AND interval='1min' AND ts >= $3 AND ts < $4
),
{_flujo_de_futuros()},
{contado},
fut2v AS (
  SELECT SUM(compra - venta ORDER BY ts) AS cvd_fut_2v, COUNT(*)::int AS minutes, COALESCE(SUM(seg), 0)::int AS seconds,
         COUNT(*) FILTER (WHERE de_orderflow)::int AS de_orderflow
  FROM fut2v_minutos
),
spot AS (
  -- Ausencia de filas = NULL. COALESCE(...,0) fabricaba una sesion spot neutral.
  SELECT SUM(compra - venta ORDER BY ts) AS cvd_spot, COUNT(*)::int AS minutes, COALESCE(SUM(seg), 0)::int AS seconds
  FROM spot_minutos
),
{_institucional("$2", "$3", "$4")},
oi AS (
  -- REV4-N5: el OI y el funding, solo con las marcas en punto de su rejilla de 5 min. Una muestra a 12:01 no es la de las 12:00 ni la de
  -- las 12:05: contada, tapaba a una que faltaba y daba por cubierta una sesion que no llegaba al 95 %.
  SELECT
    (array_agg(oi_open ORDER BY ts ASC))[1] AS oi_open,
    (array_agg(oi_close ORDER BY ts DESC))[1] AS oi_close,
    MAX(oi_high) AS oi_high,
    MIN(oi_low) AS oi_low,
    COUNT(*)::int AS samples
  FROM open_interest
  WHERE symbol=$1 AND interval='5min' AND ts >= $3 AND ts < $4 AND ts = date_bin('5 minutes', ts, 'epoch')
),
liq AS (
  -- Feed de eventos: no hay COALESCE. Cero no se deduce de ausencia de eventos persistidos.
  SELECT SUM(long_liq) AS long_liq, SUM(short_liq) AS short_liq
  FROM liquidations
  WHERE symbol=$1 AND interval='5min' AND ts >= $3 AND ts < $4
),
fr AS (
  SELECT AVG(fr_close) AS fr_avg, COUNT(*)::int AS samples
  FROM funding_rate
  WHERE symbol=$1 AND interval='5min' AND ts >= $3 AND ts < $4 AND ts = date_bin('5 minutes', ts, 'epoch')
)
SELECT fut.cvd_fut, fut.price_open, fut.price_close, fut.samples,
       fut.price_high, fut.price_low, fut.volume_usd, fut.tx_count,
       fut2v.cvd_fut_2v, fut2v.minutes AS fut_2v_minutes, fut2v.seconds AS fut_2v_seconds, fut2v.de_orderflow AS fut_2v_de_orderflow,
       spot.cvd_spot, spot.minutes AS spot_2v_minutes, spot.seconds AS spot_2v_seconds,
       inst.inst_delta, inst.minutes AS inst_minutes, inst.seconds AS inst_seconds, inst.podado AS inst_podado,
       oi.oi_open, oi.oi_close, oi.oi_high, oi.oi_low, oi.samples AS oi_5m_samples,
       liq.long_liq, liq.short_liq,
       fr.fr_avg, fr.samples AS funding_5m_samples
FROM fut CROSS JOIN fut2v CROSS JOIN spot CROSS JOIN inst CROSS JOIN oi CROSS JOIN liq CROSS JOIN fr
"""


SESSION_QUERY = _consulta_sesion()


def _consulta_flujo() -> str:
    # CAP-6: la misma suma, contada para el pasado (scripts/sesiones_repone.py --flujo). $5: hasta donde la poda se llevo ya las
    # filas de cobertura de 60 s.
    return f"""
WITH {_flujo_de_futuros("$5::timestamptz")}
SELECT SUM(compra - venta ORDER BY ts) AS cvd, COUNT(*)::int AS minutos, COALESCE(SUM(seg), 0)::int AS segundos,
       COUNT(*) FILTER (WHERE de_orderflow)::int AS de_orderflow,
       COALESCE(array_agg(ts ORDER BY ts) FILTER (WHERE seg = 60), ARRAY[]::timestamptz[]) AS enteros
  FROM fut2v_minutos
"""


FLUJO_SQL = _consulta_flujo()
# Las cifras de una sesion que salen de futures_trades_agg. cvd_diff_2v_usd es GENERATED: va sola.
FLUJO_DE_SESION = ("cvd_fut_2v_usd", "cvd_fut_2v_minutes")


async def flujo_de_sesion(conn: asyncpg.Connection, symbol: str, session_date_value: date, podado: datetime) -> dict[str, Any]:
    """El flujo de futuros de dos mercados de una sesion como lo suma compute_session, sin escribir nada: `cvd` (None si la cobertura no
    llega), `minutos`, `de_orderflow` (cuantos salen de el), y `sin`, los minutos que ninguna de las dos capturas tiene enteros."""
    start, end = session_bounds(session_date_value)
    esperados = _expected_session_samples(start, end, 60)
    f = await conn.fetchrow(FLUJO_SQL, symbol, WS_SYMBOL_MAP[symbol], start, end, podado)
    enteros = set(f["enteros"])
    return {"cvd": f["cvd"] if _coverage_complete(f["segundos"], esperados * 60) else None, "minutos": f["minutos"],
            "segundos": f["segundos"], "de_orderflow": f["de_orderflow"],
            "sin": [t for i in range(esperados) if (t := start + i * timedelta(minutes=1)) not in enteros]}


def _consulta_institucional() -> str:
    return f"""
WITH {_institucional("$1", "$2", "$3")}
SELECT inst_delta, minutes, seconds, podado FROM inst
"""


INSTITUCIONAL_SQL = _consulta_institucional()


async def institucional_de_sesion(conn: asyncpg.Connection, symbol: str, session_date_value: date) -> dict[str, Any]:
    """El institucional de una sesion como lo suma compute_session, sin escribir nada: `inst` (None si la cobertura no llega), `minutos`
    y `podado`, si la retencion ya paso por su principio."""
    start, end = session_bounds(session_date_value)
    f = await conn.fetchrow(INSTITUCIONAL_SQL, WS_SYMBOL_MAP[symbol], start, end)
    completa = _coverage_complete(f["seconds"], _expected_session_samples(start, end, 60) * 60)
    return {"inst": f["inst_delta"] if completa else None, "minutos": f["minutes"], "podado": f["podado"]}


async def futuros_podados(conn: asyncpg.Connection, symbol: str, inicio: datetime) -> bool:
    """Si la retencion ya paso por el principio de esa sesion: futures_trades_agg no guarda nada de antes de `inicio`."""
    return not await conn.fetchval("""SELECT EXISTS (SELECT 1 FROM futures_trades_agg
        WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min' AND ts < $2)""", symbol, inicio)


PRIMERA_LIQ_SQL = """
SELECT min(session_date) AS session_date FROM daily_session_agg WHERE symbol = $1 AND long_liq_usd IS NOT NULL AND short_liq_usd IS NOT NULL"""
ESPERA_LIQ = timedelta(days=9)  # despues, una sesion sin total ya no lo va a tener por si sola
SORDA_LIQ = timedelta(hours=2)  # la serie de 5 min callada mas que esto, en TODAS las monedas: la captura no oia (HUECO_MAXIMO de la reparacion)
SORDAS_LIQ_SQL = """
SELECT s.dia AS session_date FROM unnest($1::date[], $2::timestamptz[], $3::timestamptz[]) AS s(dia, desde, hasta)
 WHERE EXISTS (SELECT 1 FROM liquidations l WHERE l.interval = '5min' AND l.ts < s.desde)
   AND $4 < (SELECT max(x.sigue - x.ts) FROM (
         SELECT p.ts, lead(p.ts, 1, s.hasta) OVER (ORDER BY p.ts) AS sigue FROM (
           SELECT s.desde AS ts UNION SELECT l.ts FROM liquidations l WHERE l.interval = '5min' AND l.ts >= s.desde AND l.ts < s.hasta) p) x)
 ORDER BY 1"""


async def liquidaciones_que_faltan(conn: asyncpg.Connection, symbol: str, sesiones: Iterable[Any], ahora: datetime | None = None) -> str:
    """L1-M2: por que no tienen total de liquidaciones las sesiones servidas que no lo tienen; '' si lo tienen todas. El primer dia con
    captura de cada simbolo sale de la tabla: antes no se escuchaba, que no es ni un 0 ni un hueco. «Faltan sucesos» solo se dice de la
    sesion en que consta que la captura estuvo sorda; la que solo espera a rehacerse, o ya no se puede mirar, dice que no tiene total."""
    faltan = sorted(s["session_date"] for s in sesiones if s.get("long_liq_usd") is None or s.get("short_liq_usd") is None)
    if not faltan:
        return ""
    primera = (await conn.fetch(PRIMERA_LIQ_SQL, symbol))[0]["session_date"]
    if primera is None:
        return " Liquidaciones: sin captura en ninguna sesion guardada."
    limite = (ahora or datetime.now(UTC)) - ESPERA_LIQ
    antes = [d for d in faltan if d < primera]
    viejas = [d for d in faltan if d > primera and session_bounds(d)[1] < limite]
    tramos = [session_bounds(d) for d in viejas]
    sordas = {f["session_date"] for f in await conn.fetch(SORDAS_LIQ_SQL, viejas, [t[0] for t in tramos], [t[1] for t in tramos],
                                                 SORDA_LIQ)} if viejas else set()
    perdidas, esperan = (", ".join(str(d) for d in viejas if (d in sordas) == x) for x in (True, False))
    return (f" Liquidaciones: sin captura antes del {primera} ({len(antes)} de las sesiones servidas)." if antes else "") + (
        f" Liquidaciones: faltan sucesos en {perdidas}; sin total, porque el que habria se queda corto." if perdidas else "") + (
        f" Liquidaciones: sin total todavia en {esperan}; no consta que se perdiera ninguna." if esperan else "")


async def compute_session(
    conn: asyncpg.Connection,
    symbol: str,
    ws_symbol: str,
    session_date_value: date,
) -> bool:
    start, end = session_bounds(session_date_value)
    expected_minutes = _expected_session_samples(start, end, 60)
    expected_5m = _expected_session_samples(start, end, 300)
    liquidation_observation = await liquidation_history_observation(
        conn,
        symbol=symbol,
        required_start=start,
        required_end=end,
    )
    row = await conn.fetchrow(SESSION_QUERY, symbol, ws_symbol, start, end)
    if not row:
        return False

    futures_minutes = int(row["samples"] or 0)
    spot_minutes = int(row["spot_2v_minutes"] or 0)
    futures_2v_minutes = int(row["fut_2v_minutes"] or 0)
    oi_samples = int(row["oi_5m_samples"] or 0)
    funding_samples = int(row["funding_5m_samples"] or 0)

    complete_futures = _coverage_complete(futures_minutes, expected_minutes)
    # El flujo 2v se acredita por los segundos que oyo alguna de las dos capturas; sus minutos se guardan aparte, como cuenta.
    complete_spot = _coverage_complete(int(row["spot_2v_seconds"] or 0), expected_minutes * 60)
    complete_inst = _coverage_complete(int(row["inst_seconds"] or 0), expected_minutes * 60)
    complete_futures_2v = _coverage_complete(int(row["fut_2v_seconds"] or 0), expected_minutes * 60)
    complete_oi = _coverage_complete(oi_samples, expected_5m)
    complete_funding = _coverage_complete(funding_samples, expected_5m)
    complete_liquidations = liquidation_observation is not None

    # No se persiste una fila totalmente vacia. Una sesion parcial SI puede existir: cada
    # grupo de metricas viaja NULL si su propia fuente no alcanza cobertura.
    if (
        not any((futures_minutes, spot_minutes, futures_2v_minutes, oi_samples, funding_samples))
        and not complete_liquidations
    ):
        return False

    cvd_fut = row["cvd_fut"] if complete_futures else None
    price_open = row["price_open"] if complete_futures else None
    price_close = row["price_close"] if complete_futures else None
    price_high = row["price_high"] if complete_futures else None
    price_low = row["price_low"] if complete_futures else None
    volume_usd = row["volume_usd"] if complete_futures else None
    tx_count = int(row["tx_count"]) if complete_futures and row["tx_count"] is not None else None

    cvd_spot = row["cvd_spot"] if complete_spot else None
    inst_delta = row["inst_delta"] if complete_inst else None
    cvd_fut_2v = row["cvd_fut_2v"] if complete_futures_2v else None
    # CAP-6: con sus filas ya podadas la suma sale de orderflow, y puede acertar menos que la que se hizo con las dos capturas. Una sesion
    # que aun se rehace por otro dato se queda con la suya; la cambia, si la vela dice que mejora, coin-op repone-sesiones --flujo.
    if row["fut_2v_de_orderflow"] and await futuros_podados(conn, symbol, start) and (suya := await conn.fetchrow(
            "SELECT cvd_fut_2v_usd, cvd_fut_2v_minutes FROM daily_session_agg WHERE symbol=$1 AND session_date=$2 "
            "AND session_coverage_version IN (1,2) AND cvd_fut_2v_usd IS NOT NULL", symbol, session_date_value)):
        cvd_fut_2v, futures_2v_minutes = suya

    oi_open = row["oi_open"] if complete_oi else None
    oi_close = row["oi_close"] if complete_oi else None
    oi_high = row["oi_high"] if complete_oi else None
    oi_low = row["oi_low"] if complete_oi else None
    fr_avg = row["fr_avg"] if complete_funding else None
    long_liq = (row["long_liq"] or 0.0) if complete_liquidations else None
    short_liq = (row["short_liq"] or 0.0) if complete_liquidations else None
    liquidation_coverage_version = (
        LIQUIDATION_COVERAGE_VERSION if complete_liquidations else None
    )

    await conn.execute(
        """
        INSERT INTO daily_session_agg(
          session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,
          price_open,price_close,oi_open,oi_close,fr_avg,
          cvd_fut_2v_usd,cvd_fut_2v_minutes,
          volume_usd,price_high,price_low,long_liq_usd,short_liq_usd,
          oi_high,oi_low,tx_count,
          session_coverage_version,session_expected_minutes,futures_ohlcv_minutes,
          spot_2v_minutes,session_expected_5m_samples,oi_5m_samples,funding_5m_samples,
          liquidation_coverage_version,liquidation_observed_at,
          liquidation_source_start_at,liquidation_source_cutoff_at,inst_2v_minutes,created_at,updated_at
        ) VALUES(
          $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,
          $21,$22,$23,$24,$25,$26,$27,$28,$29,$30,$31,$32,clock_timestamp(),clock_timestamp()
        )
        ON CONFLICT(symbol,session_date) DO UPDATE SET
          -- Si la fila previa es legacy/unverified, EXCLUDED (incluso NULL) manda. Solo una
          -- medicion PR20 ya verificada puede sobrevivir a una recarga posterior sin retencion.
          -- L15-R1: y una cifra completa no se cambia por una parcial. Mientras la purga se come
          -- los minutos de la sesion el recalculo ve menos filas y sigue pasando del 95 %: con
          -- MENOS filas que las guardadas manda lo guardado; con las mismas (un minuto corregido)
          -- o mas, lo nuevo. Una cuenta guardada NULL (solo cabe en legacy) vale 0.
          -- Los dos cierres (price_close, oi_close) quedan fuera: la purga borra por el principio
          -- y su fila es la ultima; ademas price_close tiene que seguir a la vela del cierre firme. REV4-N2: si el cierre
          -- que entra con menos filas es otro, el maximo y el minimo guardados se ensanchan con los de ahora: sin eso el
          -- cierre podia quedar fuera del recorrido de su propia sesion. GREATEST y LEAST no cuentan los NULL.
          cvd_spot_usd=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.spot_2v_minutes<daily_session_agg.spot_2v_minutes
            THEN COALESCE(daily_session_agg.cvd_spot_usd,EXCLUDED.cvd_spot_usd)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.cvd_spot_usd,daily_session_agg.cvd_spot_usd)
            ELSE EXCLUDED.cvd_spot_usd END,
          cvd_fut_usd=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.futures_ohlcv_minutes<daily_session_agg.futures_ohlcv_minutes
            THEN COALESCE(daily_session_agg.cvd_fut_usd,EXCLUDED.cvd_fut_usd)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.cvd_fut_usd,daily_session_agg.cvd_fut_usd)
            ELSE EXCLUDED.cvd_fut_usd END,
          -- CAP-6: los minutos del institucional son los de nuestras filas, que pueden ser menos que los del CVD. REV4-N1: por eso
          -- lleva su cuenta, y se compara con ella. NULL es una fila de antes de guardarla: si la retencion no paso aun por el
          -- principio de la sesion ($33), lo de ahora no puede tener menos minutos que entonces y manda; si paso, no se sabe
          -- cuantos eran, y la cifra guardada solo la cambia quien llegue a los del CVD, que nunca son menos.
          inst_delta_usd=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.inst_2v_minutes<COALESCE(daily_session_agg.inst_2v_minutes,
                CASE WHEN $33::boolean THEN daily_session_agg.spot_2v_minutes END)
            THEN COALESCE(daily_session_agg.inst_delta_usd,EXCLUDED.inst_delta_usd)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.inst_delta_usd,daily_session_agg.inst_delta_usd)
            ELSE EXCLUDED.inst_delta_usd END,
          price_open=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.futures_ohlcv_minutes<daily_session_agg.futures_ohlcv_minutes
            THEN COALESCE(daily_session_agg.price_open,EXCLUDED.price_open)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.price_open,daily_session_agg.price_open)
            ELSE EXCLUDED.price_open END,
          price_close=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.price_close,daily_session_agg.price_close)
            ELSE EXCLUDED.price_close END,
          oi_open=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.oi_5m_samples<daily_session_agg.oi_5m_samples
            THEN COALESCE(daily_session_agg.oi_open,EXCLUDED.oi_open)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.oi_open,daily_session_agg.oi_open)
            ELSE EXCLUDED.oi_open END,
          oi_close=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.oi_close,daily_session_agg.oi_close) ELSE EXCLUDED.oi_close END,
          fr_avg=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.funding_5m_samples<daily_session_agg.funding_5m_samples
            THEN COALESCE(daily_session_agg.fr_avg,EXCLUDED.fr_avg)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.fr_avg,daily_session_agg.fr_avg)
            ELSE EXCLUDED.fr_avg END,
          cvd_fut_2v_usd=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.cvd_fut_2v_minutes<daily_session_agg.cvd_fut_2v_minutes
            THEN COALESCE(daily_session_agg.cvd_fut_2v_usd,EXCLUDED.cvd_fut_2v_usd)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.cvd_fut_2v_usd,daily_session_agg.cvd_fut_2v_usd)
            ELSE EXCLUDED.cvd_fut_2v_usd END,
          volume_usd=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.futures_ohlcv_minutes<daily_session_agg.futures_ohlcv_minutes
            THEN COALESCE(daily_session_agg.volume_usd,EXCLUDED.volume_usd)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.volume_usd,daily_session_agg.volume_usd)
            ELSE EXCLUDED.volume_usd END,
          price_high=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.futures_ohlcv_minutes<daily_session_agg.futures_ohlcv_minutes
            THEN GREATEST(COALESCE(daily_session_agg.price_high,EXCLUDED.price_high),
              CASE WHEN EXCLUDED.price_close IS DISTINCT FROM daily_session_agg.price_close THEN EXCLUDED.price_high END)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.price_high,daily_session_agg.price_high)
            ELSE EXCLUDED.price_high END,
          price_low=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.futures_ohlcv_minutes<daily_session_agg.futures_ohlcv_minutes
            THEN LEAST(COALESCE(daily_session_agg.price_low,EXCLUDED.price_low),
              CASE WHEN EXCLUDED.price_close IS DISTINCT FROM daily_session_agg.price_close THEN EXCLUDED.price_low END)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.price_low,daily_session_agg.price_low)
            ELSE EXCLUDED.price_low END,
          -- v2 never carries a legacy or stale event total without the current proof.
          -- Los dos importes y los cuatro campos del certificado viajan juntos: una
          -- observacion sin certificado no borra una fila que ya lo tiene; con el, sustituye.
          long_liq_usd=CASE WHEN EXCLUDED.liquidation_coverage_version IS NULL
              AND daily_session_agg.liquidation_coverage_version IS NOT NULL
            THEN daily_session_agg.long_liq_usd ELSE EXCLUDED.long_liq_usd END,
          short_liq_usd=CASE WHEN EXCLUDED.liquidation_coverage_version IS NULL
              AND daily_session_agg.liquidation_coverage_version IS NOT NULL
            THEN daily_session_agg.short_liq_usd ELSE EXCLUDED.short_liq_usd END,
          oi_high=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.oi_5m_samples<daily_session_agg.oi_5m_samples
            THEN GREATEST(COALESCE(daily_session_agg.oi_high,EXCLUDED.oi_high),
              CASE WHEN EXCLUDED.oi_close IS DISTINCT FROM daily_session_agg.oi_close THEN EXCLUDED.oi_high END)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.oi_high,daily_session_agg.oi_high)
            ELSE EXCLUDED.oi_high END,
          oi_low=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.oi_5m_samples<daily_session_agg.oi_5m_samples
            THEN LEAST(COALESCE(daily_session_agg.oi_low,EXCLUDED.oi_low),
              CASE WHEN EXCLUDED.oi_close IS DISTINCT FROM daily_session_agg.oi_close THEN EXCLUDED.oi_low END)
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.oi_low,daily_session_agg.oi_low)
            ELSE EXCLUDED.oi_low END,
          tx_count=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND EXCLUDED.futures_ohlcv_minutes<daily_session_agg.futures_ohlcv_minutes
            -- REV4-N1: sin COALESCE. repone-sesiones la deja en NULL con los minutos del fichero publico: una suma de menos no es la suya.
            THEN daily_session_agg.tx_count
            WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN COALESCE(EXCLUDED.tx_count,daily_session_agg.tx_count)
            ELSE EXCLUDED.tx_count END,
          -- La cuenta es la de la cifra que queda, no el maximo visto. Sin cifra en ninguno de los
          -- dos lados si es el maximo: dice cuantas filas llego a haber.
          cvd_fut_2v_minutes=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND daily_session_agg.cvd_fut_2v_usd IS NOT NULL
              AND (EXCLUDED.cvd_fut_2v_usd IS NULL
                OR EXCLUDED.cvd_fut_2v_minutes<daily_session_agg.cvd_fut_2v_minutes)
            THEN daily_session_agg.cvd_fut_2v_minutes
            WHEN daily_session_agg.session_coverage_version IN (1,2) AND EXCLUDED.cvd_fut_2v_usd IS NULL
            THEN GREATEST(COALESCE(daily_session_agg.cvd_fut_2v_minutes,0),EXCLUDED.cvd_fut_2v_minutes)
            ELSE EXCLUDED.cvd_fut_2v_minutes END,
          session_coverage_version=EXCLUDED.session_coverage_version,
          session_expected_minutes=EXCLUDED.session_expected_minutes,
          futures_ohlcv_minutes=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN GREATEST(COALESCE(daily_session_agg.futures_ohlcv_minutes,0),EXCLUDED.futures_ohlcv_minutes)
            ELSE EXCLUDED.futures_ohlcv_minutes END,
          spot_2v_minutes=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND daily_session_agg.cvd_spot_usd IS NOT NULL
              AND (EXCLUDED.cvd_spot_usd IS NULL
                OR EXCLUDED.spot_2v_minutes<daily_session_agg.spot_2v_minutes)
            THEN daily_session_agg.spot_2v_minutes
            WHEN daily_session_agg.session_coverage_version IN (1,2) AND EXCLUDED.cvd_spot_usd IS NULL
            THEN GREATEST(COALESCE(daily_session_agg.spot_2v_minutes,0),EXCLUDED.spot_2v_minutes)
            ELSE EXCLUDED.spot_2v_minutes END,
          inst_2v_minutes=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
              AND daily_session_agg.inst_delta_usd IS NOT NULL
              AND (EXCLUDED.inst_delta_usd IS NULL
                OR EXCLUDED.inst_2v_minutes<COALESCE(daily_session_agg.inst_2v_minutes,
                  CASE WHEN $33::boolean THEN daily_session_agg.spot_2v_minutes END))
            THEN daily_session_agg.inst_2v_minutes
            WHEN daily_session_agg.session_coverage_version IN (1,2) AND EXCLUDED.inst_delta_usd IS NULL
            THEN GREATEST(daily_session_agg.inst_2v_minutes,EXCLUDED.inst_2v_minutes)
            ELSE EXCLUDED.inst_2v_minutes END,
          session_expected_5m_samples=EXCLUDED.session_expected_5m_samples,
          oi_5m_samples=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN GREATEST(COALESCE(daily_session_agg.oi_5m_samples,0),EXCLUDED.oi_5m_samples)
            ELSE EXCLUDED.oi_5m_samples END,
          funding_5m_samples=CASE WHEN daily_session_agg.session_coverage_version IN (1,2)
            THEN GREATEST(COALESCE(daily_session_agg.funding_5m_samples,0),EXCLUDED.funding_5m_samples)
            ELSE EXCLUDED.funding_5m_samples END,
          liquidation_coverage_version=COALESCE(EXCLUDED.liquidation_coverage_version,
            daily_session_agg.liquidation_coverage_version),
          liquidation_observed_at=CASE WHEN EXCLUDED.liquidation_coverage_version IS NULL
              AND daily_session_agg.liquidation_coverage_version IS NOT NULL
            THEN daily_session_agg.liquidation_observed_at ELSE EXCLUDED.liquidation_observed_at END,
          liquidation_source_start_at=CASE WHEN EXCLUDED.liquidation_coverage_version IS NULL
              AND daily_session_agg.liquidation_coverage_version IS NOT NULL
            THEN daily_session_agg.liquidation_source_start_at
            ELSE EXCLUDED.liquidation_source_start_at END,
          liquidation_source_cutoff_at=CASE WHEN EXCLUDED.liquidation_coverage_version IS NULL
              AND daily_session_agg.liquidation_coverage_version IS NOT NULL
            THEN daily_session_agg.liquidation_source_cutoff_at
            ELSE EXCLUDED.liquidation_source_cutoff_at END,
          updated_at=clock_timestamp()
        """,
        session_date_value, symbol, cvd_spot, cvd_fut, inst_delta,
        price_open, price_close, oi_open, oi_close, fr_avg,
        cvd_fut_2v, futures_2v_minutes, volume_usd, price_high, price_low,
        long_liq, short_liq, oi_high, oi_low, tx_count,
        SESSION_COVERAGE_VERSION, expected_minutes, futures_minutes, spot_minutes,
        expected_5m, oi_samples, funding_samples, liquidation_coverage_version,
        liquidation_observation.observed_at if liquidation_observation else None,
        liquidation_observation.source_start_at if liquidation_observation else None,
        liquidation_observation.source_cutoff_at if liquidation_observation else None,
        int(row["inst_minutes"] or 0), row["inst_podado"],
    )
    return True


# Las cifras de una sesion que salen de spot_trades_agg, cada una con su cuenta. cvd_diff_usd y cvd_diff_2v_usd son GENERATED: van solas.
SPOT_DE_SESION = ("cvd_spot_usd", "inst_delta_usd", "spot_2v_minutes", "inst_2v_minutes")


async def pon_spot_de_sesion(conn: asyncpg.Connection, symbol: str, session_date_value: date, cvd: float | None,
                             inst: float | None, minutos: int | None, inst_minutos: int | None, en: datetime) -> str:
    return await conn.execute(
        """
        UPDATE daily_session_agg SET cvd_spot_usd=$3, inst_delta_usd=$4, spot_2v_minutes=$5, inst_2v_minutes=$6, updated_at=$7
        WHERE symbol=$1 AND session_date=$2
        """,
        symbol, session_date_value, cvd, inst, minutos, inst_minutos, en,
    )


async def rehace_spot_de_sesion(conn: asyncpg.Connection, symbol: str, session_date_value: date) -> bool:
    """Las cifras de contado de una sesion YA guardada, con los minutos que hay ahora (scripts/spot_repone.py).

    Las calcula compute_session, con sus reglas de cobertura y de no perder una cifra completa, en un punto de retorno que
    se deshace: de la fila solo cambian las de contado (SPOT_DE_SESION), y las demas (velas, OI, funding, liquidaciones) se quedan como
    estaban aunque su fuente haya cambiado. False, sin tocar nada, si la sesion no tiene fila o la fila es anterior a la
    cuenta de cobertura."""
    leida = "SELECT cvd_spot_usd,inst_delta_usd,spot_2v_minutes,inst_2v_minutes FROM daily_session_agg WHERE symbol=$1 AND session_date=$2"
    if not await conn.fetchval(
        "SELECT session_coverage_version IN (1,2) FROM daily_session_agg WHERE symbol=$1 AND session_date=$2",
        symbol, session_date_value,
    ):
        return False
    antes = await conn.fetchrow(leida, symbol, session_date_value)
    vuelta = conn.transaction()
    await vuelta.start()
    try:
        await compute_session(conn, symbol, WS_SYMBOL_MAP[symbol], session_date_value)
        nueva = await conn.fetchrow(leida, symbol, session_date_value)
    finally:
        await vuelta.rollback()
    if nueva == antes:
        return False
    await pon_spot_de_sesion(conn, symbol, session_date_value, *nueva, await conn.fetchval("SELECT clock_timestamp()"))
    return True


async def pon_sesion(conn: asyncpg.Connection, symbol: str, session_date_value: date, fila: str) -> str:
    """La fila entera de una sesion YA guardada, desde su row_to_json (scripts/sesiones_repone.py: lo rehecho, y la copia al
    deshacer). Las GENERATED van solas y created_at no cambia. No calcula ni decide nada: eso es de quien llama."""
    return await conn.execute(
        """
        UPDATE daily_session_agg AS d SET
          cvd_spot_usd=n.cvd_spot_usd, cvd_fut_usd=n.cvd_fut_usd, inst_delta_usd=n.inst_delta_usd,
          price_open=n.price_open, price_close=n.price_close, price_high=n.price_high, price_low=n.price_low,
          volume_usd=n.volume_usd, tx_count=n.tx_count,
          oi_open=n.oi_open, oi_close=n.oi_close, oi_high=n.oi_high, oi_low=n.oi_low, fr_avg=n.fr_avg,
          cvd_fut_2v_usd=n.cvd_fut_2v_usd, cvd_fut_2v_minutes=n.cvd_fut_2v_minutes,
          long_liq_usd=n.long_liq_usd, short_liq_usd=n.short_liq_usd,
          session_coverage_version=n.session_coverage_version, session_expected_minutes=n.session_expected_minutes,
          futures_ohlcv_minutes=n.futures_ohlcv_minutes, spot_2v_minutes=n.spot_2v_minutes,
          session_expected_5m_samples=n.session_expected_5m_samples, oi_5m_samples=n.oi_5m_samples,
          funding_5m_samples=n.funding_5m_samples, liquidation_coverage_version=n.liquidation_coverage_version,
          liquidation_observed_at=n.liquidation_observed_at, liquidation_source_start_at=n.liquidation_source_start_at,
          liquidation_source_cutoff_at=n.liquidation_source_cutoff_at, inst_2v_minutes=n.inst_2v_minutes, updated_at=n.updated_at
        FROM jsonb_populate_record(NULL::daily_session_agg, $3::jsonb) AS n
        WHERE d.symbol=$1 AND d.session_date=$2
        """,
        symbol, session_date_value, fila,
    )


async def _cierre_por_corregir(
    conn: asyncpg.Connection, symbol: str, session_date_value: date
) -> bool:
    """La vela del cierre firme esta guardada y el price_close de la fila no es el suyo."""
    return bool(
        await conn.fetchval(
            """
            SELECT EXISTS (
              SELECT 1 FROM daily_session_agg AS sesion
              JOIN ohlcv AS firme
                ON firme.symbol=sesion.symbol AND firme.interval='1min' AND firme.ts=$3
              WHERE sesion.symbol=$1 AND sesion.session_date=$2
                AND firme.close IS DISTINCT FROM sesion.price_close
            )
            """,
            symbol,
            session_date_value,
            vela_de_cierre(session_date_value),
        )
    )


async def _por_rehacer(conn: asyncpg.Connection, symbol: str, session_date_value: date, offset: int) -> bool:
    """Si la pasada de cada hora vuelve a calcular esa sesion, a `offset` de la ultima cerrada (dentro de las que mira)."""
    # NO BASTA CON SABER SI LA FILA EXISTE: hace falta saber si esta COMPLETA.
    # Antes se preguntaba `SELECT 1` y se saltaba toda fila existente de mas de dos
    # dias, asi que una sesion calculada mientras su fuente iba a medias quedaba
    # congelada para siempre. Las tres del 2026-08-28 decian «219 de 288» con la fuente
    # ya completa a una consulta de distancia, y el panel lo repetia.
    fila = await conn.fetchrow(
        """
        SELECT (cvd_spot_usd IS NULL OR cvd_fut_usd IS NULL OR price_open IS NULL
                OR oi_open IS NULL OR fr_avg IS NULL OR cvd_fut_2v_usd IS NULL
                OR long_liq_usd IS NULL) AS incompleta
        FROM daily_session_agg WHERE symbol=$1 AND session_date=$2
        """,
        symbol,
        session_date_value,
    )
    return fila is None or offset < 2 or fila["incompleta"] or await _cierre_por_corregir(conn, symbol, session_date_value)


async def backfill(conn: asyncpg.Connection, symbols: tuple[str, ...], lookback: int) -> int:
    latest = latest_closed_session_date()
    inserted = 0
    for offset in range(lookback):
        session_date_value = latest - timedelta(days=offset)
        for symbol in symbols:
            # Pasadas sus dos oportunidades solo se revisa lo que quedo incompleto. Una fila
            # completa no se toca: recalcularla no puede mejorarla.
            #
            # Y NO PUEDE PERDER UN DATO BUENO: el upsert usa COALESCE(nuevo, viejo) para
            # `session_coverage_version IN (1,2)`, que es la version que se escribe hoy (2), y con
            # menos filas que las guardadas (fuente a medio purgar) se queda con lo guardado.
            # El dia que suba a 3 mandara EXCLUDED y una revision tardia SI podria convertir en
            # NULL lo que una fuente ya podada no puede recalcular; eso tiene que entrar en la
            # decision de subirla.
            #
            # LA EXCEPCION ES EL CIERRE: con el 95 % de las velas la fila sale completa aunque
            # falte la ultima, y su price_close es provisional. Si la vela firme llega despues
            # de esas dos pasadas la fila se rehace una vez: el resultado del veredicto la
            # espera (materialize_daily_verdict_outcomes).
            if not await _por_rehacer(conn, symbol, session_date_value, offset):
                continue
            if await compute_session(conn, symbol, WS_SYMBOL_MAP[symbol], session_date_value):
                inserted += 1
    return inserted


DAILY_ROWS_QUERY = """
WITH selected AS (
  SELECT * FROM daily_session_agg WHERE symbol=$1
  ORDER BY session_date DESC LIMIT 60
), ordered AS (
  SELECT *,
         SUM(CASE WHEN cvd_spot_usd IS NULL THEN 1 ELSE 0 END)
           OVER (ORDER BY session_date) AS spot_gap_group
  FROM selected
)
SELECT session_date, cvd_spot_usd,
       CASE WHEN cvd_spot_usd IS NULL THEN NULL
            ELSE SUM(cvd_spot_usd) OVER (PARTITION BY spot_gap_group ORDER BY session_date)
       END AS cumulative_spot
FROM ordered ORDER BY session_date
"""


async def persist_verdicts(conn: asyncpg.Connection, symbols: tuple[str, ...]) -> int:
    """Persist the latest verdict and the first forward-only observed snapshot.

    ``daily_verdict`` remains the mutable operational projection. PR21 additionally records
    one immutable ``daily_verdict_snapshot`` per session, without reconstructing legacy rows.
    """
    session_date_value = latest_closed_session_date()
    stored = 0
    for symbol in symbols:
        session = await conn.fetchrow(
            """
            SELECT price_close,session_coverage_version
            FROM daily_session_agg
            WHERE symbol=$1 AND session_date=$2
            """,
            symbol,
            session_date_value,
        )
        if session is None or session["price_close"] is None:
            continue  # sin cierre medido no existe un veredicto diario evaluable
        swing = await swing_score(conn, symbol)
        snapshot = await conn.fetchrow(
            """
            SELECT * FROM metrics_snapshot
            WHERE symbol=$1 AND regime_logic_version=$2
            ORDER BY ts DESC
            LIMIT 1
            """,
            symbol,
            REGIME_LOGIC_VERSION,
        )
        primary: dict[str, object] = {}
        streak = None
        if snapshot is not None:
            daily_rows = [dict(r) for r in await conn.fetch(DAILY_ROWS_QUERY, symbol)]
            setups = evaluate_setups(dict(snapshot), daily_rows)
            primary = setups.get("primary") or {}
            streak = setups.get("daily_streak")

        swing_bias = (
            swing.get("bias")
            if swing.get("bias") in ("LONG", "SHORT", "NEUTRAL")
            else None
        )
        swing_conviction = (
            swing.get("conviction")
            if swing.get("conviction") in ("baja", "media", "alta")
            else None
        )
        swing_components = json.dumps(
            swing.get("components") or [], ensure_ascii=False
        )
        regime_score = snapshot["regime_score"] if snapshot is not None else None
        regime_label = snapshot["regime_label"] if snapshot is not None else None
        metrics_snapshot_ts = snapshot["ts"] if snapshot is not None else None
        regime_logic_version = (
            snapshot["regime_logic_version"] if snapshot is not None else None
        )

        observed_at = await conn.fetchval("SELECT clock_timestamp()")
        _, session_end_at = session_bounds(session_date_value)
        reference = await conn.fetchrow(
            """
            SELECT
                ts + interval '1 minute' AS reference_price_at,
                close AS reference_price
            FROM ohlcv
            WHERE symbol=$1
              AND interval='1min'
              AND ts + interval '1 minute' <= $2
            ORDER BY ts DESC
            LIMIT 1
            """,
            symbol,
            observed_at,
        )
        reference_price = reference["reference_price"] if reference is not None else None
        reference_price_at = (
            reference["reference_price_at"] if reference is not None else None
        )

        await conn.execute(
            """
            INSERT INTO daily_verdict_snapshot(
              session_date,symbol,snapshot_version,logic_version,
              observed_at,session_end_at,metrics_snapshot_ts,regime_logic_version,
              session_coverage_version,
              swing_bias,swing_score,swing_conviction,long_share_pct,swing_components,
              regime_score,regime_label,setup_id,setup_name,setup_state,setup_confidence,
              daily_streak,session_price_close,reference_price,reference_price_at
            ) VALUES(
              $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::jsonb,$15,$16,$17,$18,
              $19,$20,$21,$22,$23,$24
            )
            ON CONFLICT(symbol,session_date) DO NOTHING
            """,
            session_date_value,
            symbol,
            DAILY_VERDICT_SNAPSHOT_VERSION,
            DAILY_VERDICT_LOGIC_VERSION,
            observed_at,
            session_end_at,
            metrics_snapshot_ts,
            regime_logic_version,
            session["session_coverage_version"],
            swing_bias,
            swing.get("score"),
            swing_conviction,
            swing.get("long_share_pct"),
            swing_components,
            regime_score,
            regime_label,
            primary.get("id"),
            primary.get("name"),
            primary.get("state"),
            primary.get("confidence"),
            streak,
            session["price_close"],
            reference_price,
            reference_price_at,
        )

        await conn.execute(
            """
            INSERT INTO daily_verdict(
              session_date,symbol,swing_bias,swing_score,swing_conviction,long_share_pct,
              swing_components,regime_score,regime_label,setup_id,setup_name,setup_state,
              setup_confidence,daily_streak,price_close,created_at,updated_at
            ) VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,$12,$13,$14,$15,now(),now())
            ON CONFLICT(symbol,session_date) DO UPDATE SET
              swing_bias=EXCLUDED.swing_bias,
              swing_score=EXCLUDED.swing_score,
              swing_conviction=EXCLUDED.swing_conviction,
              long_share_pct=EXCLUDED.long_share_pct,
              swing_components=EXCLUDED.swing_components,
              regime_score=EXCLUDED.regime_score,
              regime_label=EXCLUDED.regime_label,
              setup_id=EXCLUDED.setup_id,
              setup_name=EXCLUDED.setup_name,
              setup_state=EXCLUDED.setup_state,
              setup_confidence=EXCLUDED.setup_confidence,
              daily_streak=EXCLUDED.daily_streak,
              price_close=EXCLUDED.price_close,
              updated_at=now()
            """,
            session_date_value,
            symbol,
            # swing_score puede devolver SIN_DATOS/"sin datos" cuando ningun componente pudo
            # medirse. La columna solo admite LONG/SHORT/NEUTRAL y baja/media/alta, y NULL ya
            # significa exactamente "no hubo veredicto": se guarda NULL en vez de inventar uno.
            swing_bias,
            swing.get("score"),
            swing_conviction,
            swing.get("long_share_pct"),
            swing_components,
            regime_score,
            regime_label,
            primary.get("id"),
            primary.get("name"),
            primary.get("state"),
            primary.get("confidence"),
            streak,
            session["price_close"],
        )
        stored += 1
    return stored


async def fotos_distintas_del_cierre(
    conn: asyncpg.Connection, symbols: tuple[str, ...], lookback: int
) -> int | None:
    """Cuantas fotos de las sesiones que backfill aun revisa no llevan el cierre que quedo en la sesion.

    La foto es inmutable y guarda el price_close que habia al emitirla. Si aquel cierre era provisional y la vela firme
    trajo otro, la foto se queda con el viejo para siempre: no se corrige, se DICE en el log. Solo mira y nunca para el
    ciclo: va en un SAVEPOINT, y si la lectura falla devuelve None y tambien lo dice.
    """
    try:
        async with conn.transaction():
            filas = await conn.fetch(
                """
                SELECT foto.symbol,foto.session_date,foto.session_price_close,sesion.price_close
                FROM daily_verdict_snapshot AS foto
                JOIN daily_session_agg AS sesion
                  ON sesion.symbol=foto.symbol AND sesion.session_date=foto.session_date
                WHERE foto.symbol=ANY($1::text[]) AND foto.session_date > $2::date
                  AND foto.session_price_close IS DISTINCT FROM sesion.price_close
                ORDER BY foto.session_date,foto.symbol
                """,
                list(symbols),
                latest_closed_session_date() - timedelta(days=lookback),
            )
    except asyncpg.PostgresError as exc:
        LOGGER.error("daily_verdict_foto_sin_comprobar %r", exc)
        return None
    if filas:
        LOGGER.error(
            "daily_verdict_foto_distinta_del_cierre n=%d %s", len(filas),
            " ".join(f"{f['symbol']}/{f['session_date']}:foto={f['session_price_close']},cierre={f['price_close']}"
                     for f in filas),
        )
    return len(filas)


async def materialize_daily_verdict_outcomes(conn: asyncpg.Connection) -> int:
    """Record due forward outcomes (v4 and v5) from one exact measured calendar target.

    La fila es inmutable (disparadores de sql/schema.sql), asi que solo se escribe con el
    cierre FIRME: la vela de 1min que termina en el limite de la sesion objetivo existe y
    price_close es su cierre. Sin ella el resultado queda pendiente y lo registra una pasada
    posterior; si no llega nunca, no hay resultado: no se usa el ultimo cierre disponible.
    """
    pendientes = await conn.fetch(
        """
        SELECT verdict.snapshot_id,horizon.horizon_sessions,target.session_date
        FROM daily_verdict_snapshot AS verdict
        CROSS JOIN unnest($3::integer[]) AS horizon(horizon_sessions)
        JOIN daily_session_agg AS target
          ON target.symbol=verdict.symbol
         AND target.session_date=verdict.session_date+horizon.horizon_sessions
        WHERE verdict.logic_version=ANY($1::text[])
          AND verdict.reference_price IS NOT NULL
          AND target.session_coverage_version=2
          AND target.price_close IS NOT NULL
          AND target.updated_at IS NOT NULL
          AND NOT EXISTS (
            SELECT 1 FROM daily_verdict_outcome AS outcome
            WHERE outcome.snapshot_id=verdict.snapshot_id
              AND outcome.outcome_version=$2
              AND outcome.horizon_sessions=horizon.horizon_sessions
          )
        """,
        list(DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS),
        DAILY_VERDICT_OUTCOME_VERSION,
        list(DAILY_VERDICT_OUTCOME_HORIZONS),
    )
    if not pendientes:
        return 0
    inserted = await conn.fetchval(
        """
        WITH stored AS (
          INSERT INTO daily_verdict_outcome(
            snapshot_id,outcome_version,horizon_sessions,target_session_date,
            target_price_close,target_session_coverage_version,
            source_projection_updated_at,return_pct,recorded_at
          )
          SELECT
            verdict.snapshot_id,$1,pendiente.horizon_sessions,target.session_date,
            target.price_close,target.session_coverage_version,target.updated_at,
            (target.price_close / verdict.reference_price - 1) * 100,clock_timestamp()
          FROM unnest($2::bigint[],$3::integer[],$4::timestamptz[])
            AS pendiente(snapshot_id,horizon_sessions,vela_de_cierre)
          JOIN daily_verdict_snapshot AS verdict ON verdict.snapshot_id=pendiente.snapshot_id
          JOIN daily_session_agg AS target
            ON target.symbol=verdict.symbol
           AND target.session_date=verdict.session_date+pendiente.horizon_sessions
          JOIN ohlcv AS firme
            ON firme.symbol=target.symbol
           AND firme.interval='1min'
           AND firme.ts=pendiente.vela_de_cierre
           AND firme.close=target.price_close
          ON CONFLICT(snapshot_id,outcome_version,horizon_sessions) DO NOTHING
          RETURNING 1
        )
        SELECT count(*)::int FROM stored
        """,
        DAILY_VERDICT_OUTCOME_VERSION,
        [fila["snapshot_id"] for fila in pendientes],
        [fila["horizon_sessions"] for fila in pendientes],
        [vela_de_cierre(fila["session_date"]) for fila in pendientes],
    )
    return int(inserted or 0)


# El dia de OI es UTC y no la sesion NYSE: el interes abierto no cierra a las 16:00 de
# Nueva York. 288 buckets de 5 min es el dia entero.
OI_DAILY_SOURCES: tuple[tuple[str, str], ...] = (
    ("open_interest", "coinalyze"),
    ("oi_bybit", "bybit"),
)
OI_DAILY_EXPECTED_SAMPLES = 288


async def rollup_open_interest_daily(conn: asyncpg.Connection, dias: tuple[date, date] | None = None) -> int:
    """Consolida en open_interest_daily cada dia UTC YA CERRADO que siga en los 5min.

    RECALCULA TODOS los dias vivos en cada pasada, y eso es deliberado por tres motivos
    que se pagan con una sola sentencia:
      · RELLENA HACIA ATRAS sin codigo aparte. El dia que esto se despliegue consolida de
        golpe todo lo que haya desde el 2026-07-23, que es justo lo que hay que salvar
        antes del 2026-10-21.
      · SE CURA SOLA. Si el rebarrido recupera 5min de un dia viejo, su resumen se rehace
        en la siguiente pasada en vez de quedarse con la version pobre. Y NO ENCOGE: una
        pasada con menos muestras que la fila (dia a medio purgar) no la sustituye.
      · ES IDEMPOTENTE por construccion, no por cuidado del llamante.
    El coste es un GROUP BY sobre lo que quepa en la retencion: con 90 dias son ~78 k filas
    y 540 de salida. Es mas barato que ohlcv 'daily', que ya se guarda para siempre.

    SOLO CUENTAN LAS MARCAS EN PUNTO de la rejilla de 5 min (REV4-N4). Una muestra a las 23:56 ni cuenta ni cierra: contada,
    tapaba la que faltaba a mediodia, el dia decia 288 de 288 y la reposicion no lo tocaba por estar entero.

    EL DIA EN CURSO NO SE ESCRIBE. Un dia abierto tiene un oi_close que todavia va a
    cambiar, y una fila que se reescribe sola no es un resumen: es una copia con retraso.

    ``dias`` = (primero, ultimo) deja la pasada en esos dias UTC: es de tools/archivo/repone_oi.py repone-historia, que va
    por lotes. El job horario no lo pasa, y su sentencia es la de siempre.
    """
    solo, tramo = "", ()
    if dias is not None:
        solo = "\n              AND ts >= $3 AND ts < $4"
        tramo = (datetime.combine(dias[0], time(), UTC), datetime.combine(dias[1] + timedelta(days=1), time(), UTC))

    total = 0
    for tabla, fuente in OI_DAILY_SOURCES:
        # array_agg ORDER BY para open/close porque son el PRIMER y el ULTIMO bucket del
        # dia, no su minimo ni su maximo: min(oi_open) daria un numero que nunca existio.
        filas = await conn.execute(
            f"""
            INSERT INTO open_interest_daily(
              day,symbol,source,oi_open,oi_high,oi_low,oi_close,samples,expected_samples,built_at
            )
            SELECT
              (ts AT TIME ZONE 'UTC')::date,
              symbol,
              $1,
              (array_agg(oi_open ORDER BY ts ASC))[1],
              max(oi_high),
              min(oi_low),
              (array_agg(oi_close ORDER BY ts DESC))[1],
              count(*)::int,
              $2,
              now()
            FROM {tabla}
            WHERE interval='5min' AND ts = date_bin('5 minutes', ts, 'epoch')
              AND (ts AT TIME ZONE 'UTC')::date < (now() AT TIME ZONE 'UTC')::date{solo}
            GROUP BY 1,2
            ON CONFLICT (symbol,source,day) DO UPDATE SET
              oi_open=EXCLUDED.oi_open, oi_high=EXCLUDED.oi_high,
              oi_low=EXCLUDED.oi_low, oi_close=EXCLUDED.oi_close,
              samples=EXCLUDED.samples, expected_samples=EXCLUDED.expected_samples,
              built_at=EXCLUDED.built_at
            -- La purga horaria borra el 5min por ts: un dia a medio purgar tiene menos
            -- muestras que su resumen y no lo sustituye. Mas o las mismas, si.
            WHERE EXCLUDED.samples >= open_interest_daily.samples
            """,  # noqa: S608 - {tabla} sale de OI_DAILY_SOURCES y {solo} es fijo, nunca del exterior
            fuente,
            OI_DAILY_EXPECTED_SAMPLES,
            *tramo,
        )
        total += int(filas.split()[-1])
    return total


async def quita_open_interest_daily(conn: asyncpg.Connection, claves: list[str]) -> None:
    """Las filas de esos dias (symbol/source/AAAA-MM-DD): las que solo existen porque se repusieron sus barras."""
    await conn.execute(
        "DELETE FROM open_interest_daily WHERE symbol || '/' || source || '/' || to_char(day, 'YYYY-MM-DD') = ANY($1::text[])",
        claves)


async def rehace_open_interest_daily(conn: asyncpg.Connection, claves: list[str]) -> None:
    """Esos dias (symbol/source/AAAA-MM-DD), otra vez y solo con las barras que hay ahora, aunque sean menos (L63-OI).

    El resumen no encoge por si solo: al quitar barras que se habian repuesto (tools/archivo/repone_oi.py --deshace) seguiria
    contandolas. El dia que se queda sin ninguna se queda sin fila."""
    await quita_open_interest_daily(conn, claves)
    await rollup_open_interest_daily(conn)


def ventana_barrido_5m(ahora: datetime, hard_days: int) -> tuple[int, int]:
    """Ventana del barrido de 5min, en epoch. DEBE CONTENER lo que la purga va a borrar.

    Esta fuera de cycle() para que se pueda fijar en una prueba, porque el dia de mas es
    justo la clase de detalle que alguien simplifica de vuelta a hard_days sin ver que
    con eso el orden respecto a apply_retention deja de significar nada: lo que se va a
    borrar caeria fuera del barrido y colocarlo antes seria decorativo.
    """
    return (
        int((ahora - timedelta(days=hard_days + 1)).timestamp()),
        int(ahora.timestamp()),
    )


TABLAS_SENALES = {
    "signal_observation", "signal_outcome", "signal_outcome_final_visibility",
    "signal_research_bundle_visibility", "signal_execution_snapshot",
    "signal_replay_frame", "signal_walk_forward_manifest",
}


def meses_archivados(path: Path) -> dict[str, str]:
    meses: dict[str, dict[str, str]] = {}
    try:
        with path.open() as archivo:
            for linea in archivo:
                if not linea.startswith("signal_"):
                    continue
                campos = linea.rstrip("\n").split("\t")
                if len(campos) != 6 or not linea.endswith("\n"):
                    continue
                tabla, hora, filas, tam, sha, escrito = campos
                if (hora[7:] == "-01T00:00:00Z" and filas.isdecimal() and tam.isdecimal()
                        and int(tam) > 0 and re.fullmatch("[0-9a-f]{64}", sha)
                        and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", escrito)):
                    meses.setdefault(hora[:7], {})[tabla] = escrito
    except (OSError, UnicodeError) as exc:
        LOGGER.warning("signal_retencion manifiesto ilegible %s", exc)
        return {}
    return {mes: min(tablas.values()) for mes, tablas in meses.items() if tablas.keys() >= TABLAS_SENALES}


async def retencion_senales(
    conn: asyncpg.Connection, ownership: ServiceOwnership | None, corte: datetime,
    path: Path = Path("/var/lib/coinalyze/archivo/MANIFIESTO.tsv"),
    *, lote: int = 5000, segundos: float = 300,
) -> None:
    filas = lotes = 0
    borrados = set()
    try:
        async with asyncio.timeout(segundos):
            meses = await conn.fetch("""
                SELECT DISTINCT to_char(observed_at AT TIME ZONE 'UTC','YYYY-MM') AS mes
                FROM signal_observation WHERE observed_at < $1
                UNION
                SELECT DISTINCT to_char(created_at AT TIME ZONE 'UTC','YYYY-MM')
                FROM signal_walk_forward_manifest WHERE created_at < $1 ORDER BY mes
            """, corte)
            if not meses:
                return
            archivo = await asyncio.to_thread(meses_archivados, path)
            for (mes,) in meses:
                if mes not in archivo:
                    LOGGER.warning("signal_retencion sin_archivar=%s", mes)
                    continue
                try:
                    while True:
                        async with fenced_transaction(conn, ownership):
                            await conn.execute("""
                                SELECT set_config('app.signal_mes_archivado',$1,true),
                                       set_config('app.signal_archivado_hasta',$2,true)
                            """, mes + "-01", archivo[mes])
                            n = await conn.fetchval("SELECT signal_retencion($1,$2)", corte, lote)
                        lotes += 1
                        if n:
                            filas += n
                            borrados.add(mes)
                        if n < lote:
                            break
                except (asyncpg.ObjectNotInPrerequisiteStateError, asyncpg.DeadlockDetectedError) as exc:
                    # 55000 exacto: un guarda reject_* rechazo una fila escrita despues de la ultima version archivada
                    # del mes. Sus subclases (55P03 lock_timeout...) y el interbloqueo son un cerrojo: otra noche.
                    if exc.sqlstate == "55000":
                        LOGGER.warning("signal_retencion mes %s cambiado tras el archivo: re-archivar", mes)
                    else:
                        LOGGER.warning("signal_retencion mes %s aplazado: cerrojo %s", mes, exc.sqlstate)
    except (TimeoutError, asyncpg.PostgresError) as exc:
        LOGGER.warning("signal_retencion aplazada %r", exc)
    finally:
        LOGGER.info("signal_retencion meses=%s filas=%d lotes=%d", sorted(borrados), filas, lotes)


# OPE1-N1 · Una pasada no se lleva de golpe mas dias de los que explica un dia corriente. La pasada es horaria: lo normal son una
# o dos fechas por tabla (la hora que cruza el corte, y la medianoche). Con la maquina parada cinco dias se juntan siete (cinco
# dias y las dos horas que tarda la primera pasada con poda tocan siete fechas). Mas de siete no lo hace el tiempo: lo hace una
# retencion acortada, por una mano o por un guion, y los minimos de la configuracion (365 -> 14, 90 -> 30, 1500 -> 400) quitan
# decenas. Se cuentan FECHAS CON FILAS y no filas ni la distancia a la mas vieja: vale igual para una tabla rala, y una fila suelta
# de hace anos no para la poda.
PODA_MAX_FECHAS = 7

# Que retencion corta cada una, y la primera fila que se iria desde un instante. La MISMA condicion que su DELETE.
PODA_PRIMERA = {
    "ohlcv 1min": ("hard", "SELECT ts FROM ohlcv WHERE interval='1min' AND ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "ohlcv 5min": ("htf", "SELECT ts FROM ohlcv WHERE interval='5min' AND ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "ohlcv 4hour": ("htf", "SELECT ts FROM ohlcv WHERE interval='4hour' AND ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "open_interest": ("hard", "SELECT ts FROM open_interest WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "oi_bybit": ("hard", "SELECT ts FROM oi_bybit WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "funding_rate": ("hard", "SELECT ts FROM funding_rate WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "predicted_funding_rate": ("hard", "SELECT ts FROM predicted_funding_rate WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "liquidations": ("hard", "SELECT ts FROM liquidations WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "long_short_ratio": ("hard", "SELECT ts FROM long_short_ratio WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "spot_trades_agg": ("hard", "SELECT ts FROM spot_trades_agg WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "metrics_snapshot": ("snapshot", "SELECT ts FROM metrics_snapshot WHERE ts >= $1 AND ts < now() - make_interval(days => $2) ORDER BY ts LIMIT 1"),
    "daily_session_agg": ("daily", "SELECT session_date::timestamp AT TIME ZONE 'UTC' FROM daily_session_agg WHERE session_date >= ($1::timestamptz AT TIME ZONE 'UTC')::date AND session_date < (current_date - $2::int) ORDER BY session_date LIMIT 1"),
    "daily_verdict": ("daily", "SELECT session_date::timestamp AT TIME ZONE 'UTC' FROM daily_verdict WHERE session_date >= ($1::timestamptz AT TIME ZONE 'UTC')::date AND session_date < (current_date - $2::int) ORDER BY session_date LIMIT 1"),
}
AJUSTE_DE = {"hard": "HARD_DATA_RETENTION_DAYS", "htf": "HTF_DATA_RETENTION_DAYS", "snapshot": "SNAPSHOT_RETENTION_DAYS",
             "daily": "DAILY_SESSION_RETENTION_DAYS"}


class PodaDesmedida(RuntimeError):
    """La poda se llevaria de golpe mas de lo que explica el paso del tiempo. No se ha borrado nada."""


async def poda_pendiente(conn: asyncpg.Connection, dias: dict[str, int], tope: int | None = None) -> dict[str, tuple[datetime, int]]:
    """Por tabla con algo que podar, la fecha de su fila mas vieja y cuantas fechas con filas se irian; con `tope`, sin contar mas
    alla de una de sobra. Lee: una sonda por fecha."""
    salen: dict[str, tuple[datetime, int]] = {}
    for tabla, (cual, sql) in PODA_PRIMERA.items():
        if cual == "daily" and dias[cual] <= 0:
            continue
        desde, primera, fechas = datetime(1970, 1, 1, tzinfo=UTC), None, 0
        while (tope is None or fechas <= tope) and (ts := await conn.fetchval(sql, desde, dias[cual])) is not None:
            primera, fechas = primera or ts, fechas + 1
            desde = ts.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        if primera is not None:
            salen[tabla] = (primera, fechas)
    return salen


async def apply_retention(
    conn: asyncpg.Connection,
    hard_days: int,
    htf_days: int,
    snapshot_days: int,
    rt_hours: int,
    daily_days: int,
    *,
    max_fechas: int | None = PODA_MAX_FECHAS,
) -> None:
    """Con `max_fechas`, si a UNA tabla le tocaria perder mas fechas de golpe no borra nada de ninguna y lanza PodaDesmedida. Sin
    el solo la llama la orden de acortar (`acorta_retencion`), que corre una persona."""
    if max_fechas is not None:
        dias = {"hard": hard_days, "htf": htf_days, "snapshot": snapshot_days, "daily": daily_days}
        fuera = {t: x for t, x in (await poda_pendiente(conn, dias, max_fechas)).items() if x[1] > max_fechas}
        if fuera:
            ajustes = sorted({f"{AJUSTE_DE[PODA_PRIMERA[t][0]]}:{dias[PODA_PRIMERA[t][0]]}" for t in fuera})
            raise PodaDesmedida(f"mas de {max_fechas} fechas de golpe en {len(fuera)} tablas ({' '.join(ajustes)}) la mas vieja "
                                f"{min(x[0] for x in fuera.values()):%F}")
    # 'daily' no se purga a proposito: son 3 filas por dia y sostienen market_memory_2y.
    await ohlcv.retencion(conn, hard_days, htf_days)
    await open_interest.retencion(conn, hard_days)
    await oi_bybit.retencion(conn, hard_days)
    await funding_rate.retencion(conn, hard_days)
    await predicted_funding_rate.retencion(conn, hard_days)
    await liquidations.retencion(conn, hard_days)
    await long_short_ratio.retencion(conn, hard_days)
    await spot_trades_agg.retencion(conn, hard_days)
    await metrics_snapshot.retencion(conn, snapshot_days)
    if daily_days > 0:
        await conn.execute(
            "DELETE FROM daily_session_agg WHERE session_date < (current_date - $1::int)",
            daily_days,
        )
        await conn.execute(
            "DELETE FROM daily_verdict WHERE session_date < (current_date - $1::int)",
            daily_days,
        )
    await apply_temporal_retention(conn, "spot_trades_realtime", rt_hours)


PODA_PARADA = "parada:"


async def retencion_o_aplazar(
    conn: asyncpg.Connection,
    hard_days: int,
    htf_days: int,
    snapshot_days: int,
    rt_hours: int,
    daily_days: int,
) -> str:
    """apply_retention en un SAVEPOINT: un bloqueo momentaneo la aplaza al ciclo siguiente.

    apply_temporal_retention tira particiones con DDL, que pide ACCESS EXCLUSIVE sobre la madre;
    basta una consulta con la tabla abierta para que salte el lock_timeout de 3 s (app/db.py).
    Sin SAVEPOINT el error aborta la transaccion entera del ciclo y el diario queda en 'error'
    (el despliegue 45129996802 revirtio por eso). Solo LockNotAvailableError se aplaza: borrar
    tarde una hora no rompe nada; cualquier otro fallo sigue siendo un error del ciclo. No se
    toca el lock_timeout: esperar mas bloquearia tras de si a todos los que leen la tabla.
    """
    try:
        async with conn.transaction():
            await apply_retention(conn, hard_days, htf_days, snapshot_days, rt_hours, daily_days)
    except asyncpg.exceptions.LockNotAvailableError as exc:
        LOGGER.warning("daily_retention_deferred reason=lock_timeout detail=%s", exc)
        return "aplazada_bloqueo"
    except PodaDesmedida as exc:
        LOGGER.error("daily_retention_stopped nada_borrado %s; si la retencion se acorto a proposito: python -m app.daily_agg "
                     "--acorta-retencion (docs/OPERATIONS.md)", exc)
        return f"{PODA_PARADA} {exc}"
    return "aplicada"


async def acorta_retencion(escribe: bool) -> int:
    """La orden de quien acorta una retencion a proposito: dice que se iria con la configuracion de ahora y, con `escribe`, lo borra
    de una vez, sin el tope. Con el cerrojo de `daily`: el servicio tiene que estar parado."""
    settings = get_settings()
    ajustes = (settings.HARD_DATA_RETENTION_DAYS, settings.HTF_DATA_RETENTION_DAYS, settings.SNAPSHOT_RETENTION_DAYS,
               settings.REALTIME_RETENTION_HOURS, settings.DAILY_SESSION_RETENTION_DAYS)
    dias = dict(zip(("hard", "htf", "snapshot", "daily"), (*ajustes[:3], ajustes[4]), strict=True))
    try:
        lock = await acquire_service_lock(settings, "daily") if escribe else None
    except RuntimeError as exc:
        print(f"coinalyze-daily esta en marcha ({exc}): paralo antes. No se ha borrado nada")
        return 1
    # Aparte del pool: borrar meses no cabe en su statement_timeout de 20 s.
    conn = await asyncpg.connect(settings.pg_dsn, server_settings={"timezone": "UTC", "lock_timeout": "3s", "application_name": "coinalyze-daily-acorta"})
    try:
        pendiente = await poda_pendiente(conn, dias)
        for tabla, (primera, fechas) in pendiente.items():
            cual = PODA_PRIMERA[tabla][0]
            print(f"{tabla}: {fechas} fechas con filas, desde {primera:%F %H:%MZ}, fuera de {AJUSTE_DE[cual]}={dias[cual]}")
        if not pendiente:
            print("nada que podar con la configuracion de ahora")
        elif lock is None:
            print("no se ha borrado nada: con --escribe, y coinalyze-daily parado, se borra para siempre")
        if lock is not None:
            async with fenced_transaction(conn, lock):
                await apply_retention(conn, *ajustes, max_fechas=None)
            print(f"borrado lo anterior de {len(pendiente)} tablas")
    except asyncpg.exceptions.LockNotAvailableError:
        print("otra sesion tiene cogida una de las tablas: no se ha borrado nada, repite la orden")
        return 1
    finally:
        await conn.close()
        if lock is not None:
            await lock.close()
    return 0


# Ventanas con baseline y de que intervalo se construyen. 1min cubre hasta 1 h; por encima el
# muestreo se queda corto (a 4 h saldrian ~80 observaciones sobre 14 dias) y se usa el 4hour,
# que tiene 300 dias. Son las mismas etiquetas que publica delta_matrix.
BASELINE_WINDOWS = (
    ("1m", 60, "1min"),
    ("3m", 180, "1min"),
    ("5m", 300, "1min"),
    ("15m", 900, "1min"),
    ("18m", 1080, "1min"),
    ("30m", 1800, "1min"),
    ("1h", 3600, "1min"),
    ("4h", 14400, "4hour"),
    ("8h", 28800, "4hour"),
    ("1d", 86400, "4hour"),
)


# Metrica -> expresion sobre el bucket agregado. Cada una se mide igual (percentiles + MAD)
# y se guarda como una fila de metric_baseline.
BASELINE_METRICS = {
    # Concentracion del flujo agresivo: |delta|/volumen.
    "delta_ratio": "abs(delta)/volume",
    # Impacto REALIZADO: bps que se movio el precio por cada 1M USD de delta neto. Medido,
    # no modelado. A 15 m la mediana es 0.93 en BTC, 1.67 en ETH y 10.25 en SOL: el mismo
    # flujo mueve SOL once veces mas. Se descarta el bucket con delta despreciable porque
    # dividir por casi cero da un impacto enorme que no significa nada (afecta al 0-1%).
    "impact_bps_per_musd": (
        "CASE WHEN abs(delta)*px_close/1e6 > 0.01 AND px_open > 0 "
        "THEN (abs(px_close-px_open)/px_open*10000)/(abs(delta)*px_close/1e6) END"
    ),
}


async def refresh_baselines(conn: asyncpg.Connection, symbols: tuple[str, ...]) -> int:
    """Mide distribuciones usando exclusivamente buckets historicos ya cerrados."""
    total = 0
    as_of = datetime.now(UTC)
    for label, seconds, source in BASELINE_WINDOWS:
        source_seconds = 60 if source == "1min" else 14400
        expected = max(seconds // source_seconds, 1)
        for metric, expression in BASELINE_METRICS.items():
            total += await _store_baseline(
                conn, symbols, label, seconds, source, expected, metric, expression, as_of
            )
    return total


def _basal_1min(expression: str) -> str:
    """La medida de _store_baseline sobre velas de 1 min, sin temporales en disco (NV-1): mismos parametros y mismas filas.

    De dia en dia: ninguna ventana pasa de 24 h ni cruza el borde (mismo origen), asi que salen los mismos cubos. Agrupar
    el historico de golpe escribia hasta 339 MB por llamada con un ano de velas. Y activo a activo, con las desviaciones
    sacadas de una lista de numeros: la tabla de cocientes, leida dos veces, tambien se guardaba en disco.
    """
    return f"""
        SELECT s.activo AS symbol, agg.n, agg.p50, agg.p75, agg.p90, agg.p95, agg.lo, agg.hi,
               (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(x.ratio-agg.p50))
                FROM (SELECT unnest(agg.ratios) AS ratio) x) AS mad
        FROM (SELECT DISTINCT unnest($1::text[]) AS activo) s
        CROSS JOIN LATERAL (
          SELECT count(*)::int AS n,
                 percentile_cont(0.50) WITHIN GROUP (ORDER BY ratio) AS p50,
                 percentile_cont(0.75) WITHIN GROUP (ORDER BY ratio) AS p75,
                 percentile_cont(0.90) WITHIN GROUP (ORDER BY ratio) AS p90,
                 percentile_cont(0.95) WITHIN GROUP (ORDER BY ratio) AS p95,
                 min(bucket) AS lo, max(bucket) AS hi, array_agg(ratio) AS ratios
          FROM (
            SELECT ({expression}) AS ratio, bucket
            FROM (SELECT min(ts) AS ts FROM ohlcv WHERE symbol=s.activo AND interval=$3) primera
            CROSS JOIN LATERAL generate_series(date_bin('24 hours', primera.ts, '1970-01-01'::timestamptz), $5,
                                               interval '24 hours') d(dia)
            CROSS JOIN LATERAL (
              SELECT date_bin(make_interval(secs => $2::int), ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(delta) AS delta, SUM(volume) AS volume, COUNT(*) AS parts,
                     (array_agg(open ORDER BY ts))[1] AS px_open,
                     (array_agg(close ORDER BY ts DESC))[1] AS px_close
              FROM ohlcv
              WHERE symbol=s.activo AND interval=$3 AND ts >= d.dia AND ts < d.dia + interval '24 hours'
                AND ts + CASE WHEN $3='4hour' THEN interval '4 hours' ELSE interval '1 minute' END <= $5
              GROUP BY 1
            ) b
            WHERE volume > 0 AND parts = $4::int
              AND bucket + make_interval(secs => $2::int) <= $5
          ) r
          WHERE ratio IS NOT NULL
          HAVING count(*) > 0
        ) agg
        """


async def _store_baseline(
    conn: asyncpg.Connection,
    symbols: tuple[str, ...],
    label: str,
    seconds: int,
    source: str,
    expected: int,
    metric: str,
    expression: str,
    as_of: datetime,
) -> int:
    total = 0
    # L39-P: en 4hour, la vela cerrada que aun no tiene su ultima hora (la pasada en que el proveedor fallo) se rehace o falta.
    origen = f"unnest($1::text[]) s(activo) CROSS JOIN LATERAL (SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv {ohlcv.finales('s.activo', '4hour', '$5')}) ohlcv"
    sql = f"""
        WITH b AS (
          SELECT symbol,
                 date_bin(make_interval(secs => $2::int), ts, '1970-01-01'::timestamptz) AS bucket,
                 SUM(delta) AS delta, SUM(volume) AS volume, COUNT(*) AS parts,
                 (array_agg(open ORDER BY ts))[1] AS px_open,
                 (array_agg(close ORDER BY ts DESC))[1] AS px_close
          FROM {origen}
          WHERE interval=$3 AND symbol = ANY($1::text[])
            -- Filtra la vela fuente abierta. Es decisivo para 4h, donde parts=1 podia hacer
            -- pasar la vela en curso como una muestra historica completa.
            AND ts + CASE WHEN $3='4hour' THEN interval '4 hours' ELSE interval '1 minute' END <= $5
          GROUP BY 1,2
        ), r AS (
          SELECT symbol, ({expression}) AS ratio, bucket
          FROM b
          WHERE volume > 0 AND parts = $4::int
            -- Para 8h/1d construidos con 4h, tambien exige que el TARGET haya cerrado.
            AND bucket + make_interval(secs => $2::int) <= $5
        ), agg AS (
          SELECT symbol, count(*)::int AS n,
                 percentile_cont(0.50) WITHIN GROUP (ORDER BY ratio) AS p50,
                 percentile_cont(0.75) WITHIN GROUP (ORDER BY ratio) AS p75,
                 percentile_cont(0.90) WITHIN GROUP (ORDER BY ratio) AS p90,
                 percentile_cont(0.95) WITHIN GROUP (ORDER BY ratio) AS p95,
                 min(bucket) AS lo, max(bucket) AS hi
          FROM r WHERE ratio IS NOT NULL GROUP BY symbol
        )
        SELECT agg.*,
               (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(r.ratio-agg.p50))
                FROM r WHERE r.symbol=agg.symbol AND r.ratio IS NOT NULL) AS mad
        FROM agg
        """ if source == "4hour" else _basal_1min(expression)
    rows = await conn.fetch(sql, list(symbols), seconds, source, expected, as_of)
    for row in rows:
        if not row["n"] or row["n"] < 30:
            continue
        await conn.execute(
            """
            INSERT INTO metric_baseline(
              symbol,metric,window_label,window_seconds,source_interval,sample_count,
              p50,p75,p90,p95,mad,sample_start,sample_end,updated_at)
            VALUES($1,$13,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,now())
            ON CONFLICT(symbol,metric,window_label) DO UPDATE SET
              window_seconds=EXCLUDED.window_seconds,source_interval=EXCLUDED.source_interval,
              sample_count=EXCLUDED.sample_count,p50=EXCLUDED.p50,p75=EXCLUDED.p75,
              p90=EXCLUDED.p90,p95=EXCLUDED.p95,mad=EXCLUDED.mad,
              sample_start=EXCLUDED.sample_start,sample_end=EXCLUDED.sample_end,
              updated_at=now()
            """,
            row["symbol"], label, seconds, source, row["n"],
            row["p50"], row["p75"], row["p90"], row["p95"], row["mad"] or 0.0,
            row["lo"], row["hi"], metric,
        )
        total += 1
    return total


async def asienta(conn: asyncpg.Connection, intervalo: str, corte: datetime,
                  propias: dict[str, tuple[datetime | None, list[Any]]], recibidas: dict[str, set[datetime]]) -> int:
    """L39P-N3: ninguna vela cerrada se queda a medias detras de otra. `propias` se leyo ANTES de escribir lo del proveedor y
    `recibidas` es lo que el dio bien en esta pasada, que empezo despues de esos cierres: su vela manda. Las demas cerradas
    -la dio mal, no la dio, la dio con menos volumen y la tabla no la quiso, o `daily` estuvo parado mas que su ventana- se guardan
    rehechas con nuestros minutos; y la que era la ultima, si tampoco los tenemos todos, se quita, porque con otra detras pasaria
    por definitiva. Salvo que este entera: la que dio cierra igual y cabe en ella, o lo prueban los minutos que si tenemos. Devuelve las que entraron: la que la tabla rechaza ni se cuenta ni se dice (REV4-N3)."""
    puestas = 0
    for symbol, (ultima, filas) in propias.items():
        if ultima is None:
            continue
        dadas = recibidas.get(symbol, set())
        nueva = max(dadas, default=ultima)
        pon = [f for f in filas if f[0] not in dadas and (f[0] < ultima or f[0] < nueva)]
        entran = await ohlcv.pon_rehechas(conn, pon)
        puestas += len(entran)
        for f in entran:
            LOGGER.warning("vela_rehecha_con_nuestros_minutos interval=%s symbol=%s ts=%s", intervalo, symbol, f[0].isoformat())
        cerrada = ultima + ohlcv.DURACION[intervalo] <= corte
        if cerrada and ultima < nueva and ultima not in dadas and all(f[0] != ultima for f in pon) and not await ohlcv.terminada(
                conn, symbol, intervalo, ultima):
            if await ohlcv.quita(conn, symbol, intervalo, ultima) != "DELETE 1":
                continue  # la repuesta desde el fichero de la bolsa se queda
            LOGGER.warning("vela_a_medias_quitada_sin_nuestros_minutos interval=%s symbol=%s ts=%s", intervalo, symbol,
                           ultima.isoformat())
    return puestas


async def cycle(
    pool: asyncpg.Pool,
    client: CoinalyzeClient,
    ownership: ServiceOwnership | None = None,
    *,
    aplicar_retencion: bool = True,
) -> None:
    settings = get_settings()
    end_ts = int(datetime.now(UTC).timestamp())
    start_ts = end_ts - 3 * 86400
    # Las velas 4h se refrescan con una ventana mas ancha que la diaria: el backfill las trae
    # una vez, pero el borde necesita reescribirse mientras el bucket en curso se cierra.
    start_4h = end_ts - 7 * 86400
    daily_payload: dict[str, list[dict]] = {}
    h4_payload: dict[str, list[dict]] = {}
    spot_daily_payload: dict[str, list[dict]] = {}
    spot_h4_payload: dict[str, list[dict]] = {}
    spot_symbols = tuple(SPOT_HISTORY_MAP[s] for s in settings.SYMBOLS if s in SPOT_HISTORY_MAP)
    try:
        daily_payload = await client.history(
            "ohlcv-history", settings.SYMBOLS, interval="daily", start_ts=start_ts,
            end_ts=end_ts,
        )
        await asyncio.sleep(1)
        h4_payload = await client.history(
            "ohlcv-history", settings.SYMBOLS, interval="4hour", start_ts=start_4h,
            end_ts=end_ts,
        )
        # El spot va en la MISMA rejilla temporal que el perp para que las dos patas se
        # puedan restar bucket a bucket sin realinear nada.
        if spot_symbols:
            await asyncio.sleep(1)
            spot_daily_payload = await client.history(
                "ohlcv-history", spot_symbols, interval="daily", start_ts=start_ts,
                end_ts=end_ts,
            )
            await asyncio.sleep(1)
            spot_h4_payload = await client.history(
                "ohlcv-history", spot_symbols, interval="4hour", start_ts=start_4h,
                end_ts=end_ts,
            )
    except Exception:
        LOGGER.exception("daily_ohlcv_refresh_failed")
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, ownership):
            corte = datetime.fromtimestamp(end_ts, UTC)
            simbolos = (*settings.SYMBOLS, *spot_symbols)
            propias = {iv: {s: await ohlcv.rehechas(conn, s, iv, corte) for s in simbolos} for iv in ohlcv.DURACION}
            recibidas: dict[str, dict[str, set[datetime]]] = {iv: {} for iv in ohlcv.DURACION}
            identity = {symbol: symbol for symbol in settings.SYMBOLS}
            spot_identity = {symbol: symbol for symbol in spot_symbols}
            daily_candles = await upsert_ohlcv(
                conn, daily_payload, identity, start_ts, end_ts, "daily", guardadas=recibidas["daily"]
            )
            h4_candles = await upsert_ohlcv(
                conn, h4_payload, identity, start_4h, end_ts, "4hour", guardadas=recibidas["4hour"]
            )
            spot_candles = await upsert_ohlcv(
                conn, spot_daily_payload, spot_identity, start_ts, end_ts, "daily", guardadas=recibidas["daily"]
            ) + await upsert_ohlcv(
                conn, spot_h4_payload, spot_identity, start_4h, end_ts, "4hour", guardadas=recibidas["4hour"]
            )
            for iv in ohlcv.DURACION:
                await asienta(conn, iv, corte, propias[iv], recibidas[iv])
            inserted = await backfill(conn, settings.SYMBOLS, settings.DAILY_LOOKBACK_DAYS)
            verdicts = await persist_verdicts(conn, settings.SYMBOLS)
            await fotos_distintas_del_cierre(conn, settings.SYMBOLS, settings.DAILY_LOOKBACK_DAYS)
            outcomes = await materialize_daily_verdict_outcomes(conn)
            baselines = await refresh_baselines(conn, settings.SYMBOLS)
            # ANTES DE apply_retention Y NO DESPUES, y el orden es el arreglo entero: el dia
            # que acaba de cruzar HARD_DATA_RETENTION_DAYS se borra en esta misma pasada. Si
            # el resumen fuera despues, ese dia se perderia sin haberse consolidado jamas --
            # y en silencio, porque la serie solo empezaria un dia mas tarde.
            oi_daily = await rollup_open_interest_daily(conn)
            # EL 5min NO SE CURA SOLO, y esto se midio: el ciclo del ingest solo resume
            # su propia ventana de peticion -40 minutos-, asi que un 1min que llegue mas
            # tarde por recuperacion nunca produce su vela de 5. La noche del 2026-08-29
            # se recuperaron 4464 buckets de 1min del apagon y el 5min siguio con 1440
            # huecos, 894 de ellos con sus CINCO minutos ya guardados. El barrido mira
            # todo lo que el 1min alcanza y no lo que trajo una respuesta: es la leccion
            # de K66, y reusar la funcion viva en vez de escribir otra es la de K67.
            # VA ANTES DE apply_retention Y LA VENTANA LLEVA UN DIA DE MAS, y las dos
            # cosas son la misma decision: el 1min se borra a los
            # HARD_DATA_RETENTION_DAYS (90) y el 5min aguanta HTF_DATA_RETENTION_DAYS.
            # Tras el DELETE ya no queda con que construir la vela y el hueco se fija
            # en la serie de 5min hasta que caduque.
            # EL +1 ES LO QUE HACE QUE EL ORDEN IMPORTE. Con la ventana clavada en 90 lo
            # que la purga esta a punto de borrar ya cae FUERA del barrido, y colocarlo
            # antes no protegeria de nada: seria una precaucion decorativa. Con un dia de
            # margen, los minutos que cruzaron los 90 se consolidan en esta misma pasada
            # y se borran despues. Importa cuando el servicio ha estado parado y vuelve
            # con dias acumulados, que es justo cuando nadie esta mirando.
            # only_missing: lo cerrado no cambia, y reescribirlo cada hora solo produce
            # tuplas muertas contra un thin pool que no tiene margen.
            inicio_5m, fin_5m = ventana_barrido_5m(
                datetime.now(UTC), settings.HARD_DATA_RETENTION_DAYS
            )
            rolled_5m = await rollup_ohlcv_5m(
                conn, settings.SYMBOLS, inicio_5m, fin_5m, only_missing=True
            )
            # EL BARRIDO ANCHO DE CADENCIA, y va JUSTO DESPUES DEL ROLLUP a proposito:
            # al reves apuntaria como hueco de 5min lo que el rollup estaba a punto de
            # construir con minutos que ya tenemos, o sea filas de data_gap que nacen
            # resueltas. El orden respecto a apply_retention, en cambio, NO es
            # load-bearing: la ventana se topa explicitamente en
            # HARD_DATA_RETENTION_DAYS, luego lo que la purga va a borrar cae fuera de
            # todos modos. Se dice porque las dos vecindades se leen igual y solo una
            # importa.
            barrido = await barrido_cadencia_persistido(
                conn,
                settings.SYMBOLS,
                hard_days=settings.HARD_DATA_RETENTION_DAYS,
                ahora=datetime.now(UTC),
            )
            if aplicar_retencion:
                retencion = await retencion_o_aplazar(
                    conn,
                    settings.HARD_DATA_RETENTION_DAYS,
                    settings.HTF_DATA_RETENTION_DAYS,
                    settings.SNAPSHOT_RETENTION_DAYS,
                    settings.REALTIME_RETENTION_HOURS,
                    settings.DAILY_SESSION_RETENTION_DAYS,
                )
            else:
                retencion = "primer_ciclo"
                LOGGER.info("daily_retention_deferred reason=first_cycle_after_start")
        ahora = datetime.now(UTC)
        if aplicar_retencion and ahora.hour == 2:
            await retencion_senales(conn, ownership, ahora - timedelta(days=settings.SIGNAL_RETENTION_DAYS))
        heartbeat_detail = (
            f"daily_candles={daily_candles},h4_candles={h4_candles},"
            f"spot_candles={spot_candles},baselines={baselines},"
            f"daily_rows={inserted},verdicts={verdicts},outcomes={outcomes},"
            f"oi_daily={oi_daily},rolled_5m={rolled_5m},"
            f"cadencia_declarada={barrido['ventanas']},"
            f"cadencia_omitida={barrido['omitidas']},"
            f"cadencia_recuperada={barrido['recuperadas']},"
            f"retencion={retencion}"
        )
        # La poda parada pone el latido, y con el /api/healthz, en degraded hasta que alguien decida: en el detalle solo no lo ve nadie.
        estado = "degraded" if retencion.startswith(PODA_PARADA) else "ok"
        if ownership is None:
            await heartbeat(conn, "daily", status=estado, detail=heartbeat_detail[:500])
        else:
            await heartbeat_owned(conn, ownership, "daily", status=estado, detail=heartbeat_detail[:500])
    LOGGER.info(
        "daily_cycle_complete daily_candles=%d h4_candles=%d inserted=%d "
        "verdicts=%d outcomes=%d",
        daily_candles,
        h4_candles,
        inserted,
        verdicts,
        outcomes,
    )


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    LOGGER.info("htf_data_retention_days=%d", settings.HTF_DATA_RETENTION_DAYS)
    # T4 B: el guardian arranca ANTES del cerrojo y del pool. vivo_s = 3900 + 60 = 3960 s (app/db.py).
    guardia = Guardian("daily").arranca()
    try:
        await _corre(settings, guardia)
    finally:
        guardia.cierra()


async def _corre(settings: Settings, guardia: Guardian) -> None:
    budget = validate_rate_budget(len(settings.SYMBOLS), settings.COINALYZE_RATE_LIMIT_UNITS)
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
    service_lock = await acquire_service_lock(settings, "daily")
    pool = await create_pool(
        settings,
        application_name="coinalyze-daily",
        ownership=service_lock,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    def para() -> None:
        """El ciclo en curso se deja acabar, pero con la base muda no vuelve: el plazo cuenta desde la senal."""
        stop.set()
        conexiones.empieza_la_parada(pool)

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, para)
    lock_monitor = asyncio.create_task(
        monitor_service_lock(service_lock, "daily"),
        name="service-lock",
    )
    try:
        limiter = PostgresSlidingWindowRateLimiter(
            pool, settings.COINALYZE_RATE_LIMIT_UNITS, ownership=service_lock
        )
        async with CoinalyzeClient(
            settings.COINALYZE_BASE_URL,
            settings.API_KEY,
            limiter,
        ) as client:
            first_run = True
            while not stop.is_set():
                timeout = (
                    45.0
                    if first_run
                    else seconds_until_aligned_run(datetime.now(UTC).timestamp(), CADENCIAS_S["daily"], 45)
                )
                # El primer ciclo va a los 45 s del arranque: en un despliegue, con los demas
                # servicios reiniciando y la prueba de humo leyendo. La retencion (DDL) espera al
                # ciclo alineado siguiente, como mucho una hora: borrar tarde no rompe nada.
                primer_ciclo = first_run
                first_run = False
                if await wait_for_stop_or_lock_loss(
                    stop,
                    lock_monitor,
                    timeout=timeout,
                ):
                    continue
                cycle_task = asyncio.create_task(
                    cycle(pool, client, service_lock, aplicar_retencion=not primer_ciclo)
                )
                done, _ = await asyncio.wait(
                    (cycle_task, lock_monitor),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if lock_monitor in done:
                    conexiones.empieza_la_parada(pool)
                    cycle_task.cancel()
                    await asyncio.gather(cycle_task, return_exceptions=True)
                    await lock_monitor
                try:
                    await cycle_task
                    # T4 B · C2: cycle() salio de su fenced_transaction, latido incluido: la base confirmo.
                    guardia.progreso()
                except ServiceOwnershipLost:
                    raise
                except Exception as exc:
                    LOGGER.exception("daily_cycle_failed")
                    try:
                        async with pool.acquire() as conn:
                            await heartbeat_owned(
                                conn,
                                service_lock,
                                "daily",
                                status="error",
                                detail=str(exc)[:500],
                            )
                        # P15: fallo la fuente y el latido lo anota -progresa-; si fallo la base, no.
                        if not isinstance(exc, ERRORES_DE_BASE):
                            guardia.progreso()
                    except ServiceOwnershipLost:
                        raise
                    except Exception:
                        LOGGER.exception("daily_heartbeat_failed")
    finally:
        conexiones.empieza_la_parada(pool)
        lock_monitor.cancel()
        await asyncio.gather(lock_monitor, return_exceptions=True)
        await pool.close()
        await service_lock.close()


if __name__ == "__main__":
    import argparse

    ordenes = argparse.ArgumentParser(description="Sin argumentos, el servicio coinalyze-daily.")
    ordenes.add_argument("--acorta-retencion", action="store_true", help="que se iria al acortar una retencion a proposito")
    ordenes.add_argument("--escribe", action="store_true", help="con --acorta-retencion: borrarlo, con coinalyze-daily parado")
    pedido = ordenes.parse_args()
    if pedido.escribe and not pedido.acorta_retencion:
        ordenes.error("--escribe va con --acorta-retencion")
    if pedido.acorta_retencion:
        raise SystemExit(asyncio.run(acorta_retencion(pedido.escribe)))
    asyncio.run(run())
