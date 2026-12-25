from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from app.config import WHALE_THRESHOLD_MAP, WS_SYMBOL_MAP
from app.cutoffs import ClosedCutoff, tramo_certificado
from app.data_gaps import (
    FUENTES_DIARIO,
    HUECOS_DIARIO,
    GapRequirement,
    align_down,
    blocking_requirement_keys,
    enmascara_diario,
)
from app.datos import metrics_snapshot
from app.db import INGEST_COMPONENT_MAX_AGES
from app.oi_monedas import cambio_pct, monedas, precio_de_barra_sql

LOGGER = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
WHALE_ACTIVITY_MIN = WHALE_THRESHOLD_MAP

# LA COBERTURA DEL FLUJO SE CUENTA, NO SE PREGUNTA (M-01, M-02, R2b A2). Cada fila de
# 1 min de *_trades_agg certifica cuantos segundos del minuto escucho el colector
# (covered_seconds); la cobertura de una ventana es la suma de esos segundos -un minuto
# ausente cuenta 0, uno con covered_seconds NULL (legado, app/api.py:1253) tambien- entre
# los segundos que la ventana pide. Ni los extremos de la tabla ni un feed de data_gap que
# nadie escribe («spot_trades»: 0 filas en 140) ven un hueco de dentro.
# UMBRAL 0.98, DECISION DEL OPERADOR (COBERTURA R2, V-12) medida en 140 sobre spot_trades_agg
# combined venue_count=2, por dia y simbolo: dias normales 0.997-0.9995 (11-08..11-21, medido
# el 11-22); dias con caida 0.643 (11-16), 0.892 (11-18), 0.915 (11-13); y el dia de ~12
# despliegues del 11-24/25, 0.985 (cada reinicio del colector pierde su minuto). Con el 0.99
# anterior ese dia bloqueo spot_24h y apago el regimen en toda foto. 0.98 son ~29 min de 1440:
# tolera un dia de despliegues, y un corte real de 29 min o mas sigue bloqueando (y apaga el
# regimen, que es la intencion de la regla fail-closed de compute_snapshot).
COBERTURA_MINIMA = 0.98


def segundos_cubiertos_sql(columna: str = "covered_seconds", filtro: str = "") -> str:
    """SUM(LEAST(covered_seconds, 60)) con el NULL contado como 0.

    El COALESCE no sobra: en PostgreSQL LEAST ignora los NULL, y LEAST(NULL, 60) vale 60.
    """
    donde = f" FILTER (WHERE {filtro})" if filtro else ""
    return f"COALESCE(SUM(LEAST(COALESCE({columna}, 0), 60)){donde}, 0)"


def cobertura_suficiente(cubiertos: object, esperados: float) -> bool:
    """Segundos cubiertos contra segundos pedidos, con COBERTURA_MINIMA. Nada pedido, nada falta."""
    if esperados <= 0:
        return True
    valor = optional_finite(cubiertos)
    return valor is not None and valor >= COBERTURA_MINIMA * esperados


def current_nyse_start(now_utc: datetime | None = None) -> datetime:
    now_utc = now_utc or datetime.now(UTC)
    now_et = now_utc.astimezone(NY)
    candidate = datetime.combine(now_et.date(), time(9, 30), tzinfo=NY)
    if candidate > now_et:
        candidate -= timedelta(days=1)
    # Crypto opera 24/7 y daily_session_agg conserva una fila por dia natural. Saltar
    # sabado/domingo hacia el viernes convertia la "sesion" del fin de semana en 48-72 h.
    return candidate.astimezone(UTC)


def session_bounds(session_date: date) -> tuple[datetime, datetime]:
    end_et = datetime.combine(session_date, time(9, 30), tzinfo=NY)
    start_et = datetime.combine(session_date - timedelta(days=1), time(9, 30), tzinfo=NY)
    return start_et.astimezone(UTC), end_et.astimezone(UTC)


# SES-1 · QUE FILAS DE daily_session_agg SON UNA SOLA SERIE. Hasta la sesion del 2026-06-28 una fila sin session_coverage_version
# es del DIA UTC y la escribio otra cuenta (fr_avg es una tasa suelta, oi_open lleva el precio del cierre). Desde la siguiente todas son
# de session_bounds, lleven version o no. Las viejas que rehace scripts/sesiones_repone.py llevan la version 1. Un lector que
# compara o acumula sesiones se queda solo con estas; de las otras no lee nada.
ULTIMA_SESION_DIA_UTC = date(2026, 6, 28)
SESION_COMPARABLE_SQL = "(session_coverage_version IS NOT NULL OR session_date > DATE '2026-06-28')"


def _safe(value: object, default: float = 0.0) -> float:
    """Convierte a float con un default. SOLO donde ese default es legitimo.

    No usar para publicar una metrica: `default=0.0` sobre un dato ausente fabrica un cero
    medido. Para publicar esta `optional_finite()`, que conserva la ausencia.
    """
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def optional_finite(value: object) -> float | None:
    """float finito o None. La ausencia se propaga; nunca se convierte en cero.

    Un 0.0 inventado se lee como "medimos y salio cero", que es una afirmacion distinta de
    "no hay dato". Afectaba a CVD, funding, liquidaciones, flujo institucional y al regimen,
    que se publicaba como "Lateral / Indecision" sin una sola observacion detras.
    """
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def whale_classification(
    inst_buy: float, inst_sell: float, asset: str
) -> tuple[float | None, str]:
    total = inst_buy + inst_sell
    if total < WHALE_ACTIVITY_MIN[asset]:
        # El tamano de una orden NO identifica a quien la manda: se habla de operaciones
        # grandes, que es lo unico que el feed permite afirmar.
        #
        # K59: None, NO 0.0. Sin operaciones por encima del umbral no hay desequilibrio
        # que medir, y 0.0 significaria "medido y equilibrado". El componente pesa 30 de
        # 100 -el mayor de los cinco- asi que servir el cero lo hacia votar SIEMPRE
        # contra la regla que compute_regime documenta en su propio cuerpo, y dejaba el
        # score en 0.7 exacto del que manda esa regla. schema.sql:956-962 ya quito el
        # NOT NULL de la columna citando "ausencia != cero"; esta es la puerta que nadie
        # cruzaba. Un 0.0 de VERDAD -delta cero con actividad por encima del umbral-
        # sigue saliendo por el camino de abajo, que es una medicion y no una ausencia.
        return None, "Sin operaciones spot de gran tamaño relevantes"
    delta = inst_buy - inst_sell
    ratio = abs(delta) / total if total else 0.0
    intensity = math.copysign(ratio, delta) if delta else 0.0
    if ratio > 0.6:
        return intensity, "Acumulación agresiva" if delta > 0 else "Distribución agresiva"
    if ratio > 0.3:
        return intensity, "Acumulando" if delta > 0 else "Distribuyendo"
    return intensity, "Neutro"


REGIME_WEIGHTS = {"cvd": 25.0, "oi": 15.0, "funding": 15.0, "liquidations": 15.0, "whale": 30.0}
REGIME_MIN_COVERAGE = 0.5
"""Fraccion minima del peso que debe estar medida para publicar un regimen.

Por debajo de esto el score seria la opinion de uno o dos componentes presentada como si
fuese el balance completo. Antes se sumaba 0 por cada componente ausente, asi que
`compute_regime({})` devolvia (0.0, 'Lateral / Indecision'): un veredicto neutral que
parecia medido y no lo estaba.
"""

REGIME_LOGIC_VERSION = 3
"""Version de la LOGICA con la que se calculo el regimen, no del esquema.

Sube cuando cambia lo que el score SIGNIFICA, porque tres consultas filtran por esta
columna -daily_agg.py:354, signal_ledger.py:265 y el mapa congelado de
signal_regime.py:146- y lo que garantizan al filtrar es que las filas que devuelven se
calcularon con la MISMA regla. Dos reglas bajo una etiqueta convierten esa garantia en su
contraria, sin que nada falle.

  NULL -> 2  2026-08-12T03:11Z
  2 -> 3     2026-08-30, con evidencia 7 (K64)

POR QUE SUBIO A 3. El 2026-08-27T04:43:05Z el componente whale -30 de 100, el de mas
peso- dejo de votar cero y paso a abstenerse (K59), o sea que `measured` baja de 100 a 70
para BTC y ETH y el score se renormaliza sobre otro denominador. Cambio lo que el numero
significa y la etiqueta se quedo en 2: dos reglas bajo una etiqueta, que es exactamente lo
que esta columna existe para impedir. El instante esta medido al segundo: ultimo
whale_intensity cero exacto 04:42:05Z, arranque del servicio 04:42:48Z, primera fila de la
era nueva 04:43:05Z.

POR QUE NO BASTABA SUBIRLA SOLA, Y COSTO 302 s DE PRODUCCION APRENDERLO. La base tiene su
propia copia de esta regla y es mas estricta que el codigo:
signal_observation_pr25_regime_provenance_check clavaba el regimen 2 para la evidencia
3/4/5/6. Con la constante en 3 y la evidencia en 6, CADA INSERT de signal_observation
violaba ese CHECK y el colector de scalp dejaba de escribir. Desplegado el 2026-08-27 a
las 15:06:51Z y revertido a las 15:12Z, con CheckViolationError en el journal.

LA SALIDA NO FUE RELAJAR EL CHECK -eso reinterpretaria las 129252 filas de evidencia 6 ya
publicadas- sino PUBLICAR EVIDENCIA 7 y darle su propia pareja. Tres constraints admiten
ahora la pareja nueva DEJANDO INTACTO su brazo del 2, con puerta concedida el 2026-08-30 y
ensayadas antes contra el espejo:
  signal_observation_pr25_regime_provenance_check       (7 -> regimen 3)
  daily_verdict_snapshot_pr24_regime_provenance_check   (daily-verdict-v4, v5 y v6 -> regimen 3)
  signal_observation_pr25_reference_time_check          (el 7 entra en la lista)
La tercera no admite una pareja: impide que el contrato del precio de referencia CADUQUE
para todo lo nuevo, que es lo que pasa cuando una version sale de la lista de un
`NOT IN (...)`. Ninguna cifra de arriba se cita de memoria: estan en hechos.tsv.

SI ESTA CONSTANTE VUELVE A SUBIR, sube CON una evidencia nueva y con las tres parejas.
Subirla sola es el fallo del 08-27 otra vez, y el sintoma es un colector mudo.
"""


def normalized_cvd_imbalance(net: object, gross: object) -> float | None:
    """Return a bounded measured imbalance, preserving unavailable gross volume."""
    net_value = optional_finite(net)
    gross_value = optional_finite(gross)
    if net_value is None or gross_value is None or gross_value <= 0:
        return None
    return max(-1.0, min(1.0, net_value / gross_value))


def regime_cvd_component(snap: dict[str, object]) -> float | None:
    """Combine same-window normalized spot/futures legs; both are mandatory."""
    spot = optional_finite(snap.get("cvd_spot_imbalance_24h"))
    futures = optional_finite(snap.get("cvd_fut_imbalance_24h"))
    if spot is None or futures is None:
        return None
    spot = max(-1.0, min(1.0, spot))
    futures = max(-1.0, min(1.0, futures))
    return 0.5 * spot + 0.5 * futures


def compute_regime(
    snap: dict[str, float | str | int | None],
) -> tuple[float | None, str]:
    """Balance de evidencia del regimen, renormalizado sobre los componentes MEDIBLES.

    Devuelve `(None, 'Sin datos suficientes')` cuando no hay peso medido bastante. Es la
    misma regla que ya se aplicaba al swing score y a las barreras desde v1.3.8.
    """
    components: dict[str, float] = {}

    cvd_component = regime_cvd_component(snap)
    if cvd_component is not None:
        components["cvd"] = cvd_component

    oi_chg = optional_finite(snap.get("oi_chg_24h_pct"))
    if oi_chg is not None:
        components["oi"] = max(-1.0, min(1.0, oi_chg / 5.0))

    # Coinalyze entrega funding en puntos porcentuales: 0.01 equivale a 0.01%,
    # no a una fraccion 0.01. Una tasa de 0.10% satura este componente.
    fr_avg = optional_finite(snap.get("fr_avg"))
    if fr_avg is not None:
        components["funding"] = max(-1.0, min(1.0, -fr_avg * 10.0))

    long_liq = optional_finite(snap.get("long_liq_24h"))
    short_liq = optional_finite(snap.get("short_liq_24h"))
    if long_liq is not None and short_liq is not None:
        liq_total = long_liq + short_liq
        # total 0 con ambas patas MEDIDAS si es una observacion: nadie fue liquidado.
        components["liquidations"] = (
            max(-1.0, min(1.0, (short_liq - long_liq) / liq_total)) if liq_total > 0 else 0.0
        )

    whale = optional_finite(snap.get("whale_intensity"))
    if whale is not None:
        components["whale"] = max(-1.0, min(1.0, whale))

    measured = sum(REGIME_WEIGHTS[name] for name in components)
    total = sum(REGIME_WEIGHTS.values())
    if measured < total * REGIME_MIN_COVERAGE:
        return None, "Sin datos suficientes"

    # Renormalizar sobre lo medido: un componente ausente no vota cero, no vota.
    raw = sum(value * REGIME_WEIGHTS[name] for name, value in components.items())
    score = round(max(-100.0, min(100.0, raw * total / measured)), 2)
    label = str(snap.get("whale_label") or "Neutro")

    if (
        score > 60
        and "Acumulación agresiva" in label
        and cvd_component is not None
        and cvd_component > 0
    ):
        regime = "Continuación alcista orgánica"
    elif score > 40 and "Distribu" in label:
        regime = "Euforia / Sobreextensión bullish"
    elif (
        score > 20
        and cvd_component is not None
        and cvd_component <= 0
        and "Acumul" not in label
    ):
        regime = "Squeeze inminente bullish"
    elif score < -60 and "Distribución agresiva" in label:
        regime = "Capitulación (Bearish)"
    elif score < -30 and "Distribu" in label:
        regime = "Distribución (Bearish)"
    elif score < -20 and cvd_component is not None and cvd_component > 0:
        regime = "Absorción de compras (Bearish)"
    elif abs(score) < 15 and "Acumul" in label:
        regime = "Compresión / Acumulación silenciosa"
    else:
        regime = "Lateral / Indecisión"
    return score, regime


LIQUIDATION_HISTORY_HEARTBEAT = "ingest:liquidations_history"


@dataclass(frozen=True)
class LiquidationHistoryObservation:
    observed_at: datetime
    source_start_at: datetime
    source_cutoff_at: datetime


def barrido_de_liquidaciones(fila: Any) -> tuple[LiquidationHistoryObservation, frozenset[str]] | None:
    """Lo que prueba el latido del barrido (updated_at, status, detail), y de que simbolos: los que PIDIO y de los que TUVO
    respuesta. None si no acabo ok o si a su detalle le falta algo: sin listas no se sabe de quien es el silencio.

    La unica regla para los tres que lo leen (REV-2): esta foto y el diario, /api/orderflow/indicadores y /api/liquidations."""
    observed_at = fila.get("updated_at")
    if fila.get("status") != "ok" or not isinstance(observed_at, datetime):
        return None
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        return None
    observed_at = observed_at.astimezone(UTC)
    try:
        detail = json.loads(str(fila.get("detail") or ""))
        source_start = datetime.fromtimestamp(int(detail["source_start_ts"]), tz=UTC)
        source_cutoff = datetime.fromtimestamp(int(detail["source_cutoff_ts"]), tz=UTC)
        requested_symbols = detail["requested_symbol_names"]
        observed_symbols = detail["observed_symbol_names"]
        missing_symbols = detail["missing_symbols"]
        requested_count = int(detail["requested_symbols"])
        observed_count = int(detail["observed_symbols"])
        returned_rows = int(detail["returned_rows"])
        accepted_rows = int(detail["accepted_rows"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, OverflowError, OSError):
        return None
    if (
        not isinstance(requested_symbols, list)
        or not all(isinstance(item, str) for item in requested_symbols)
        or not isinstance(observed_symbols, list)
        or not all(isinstance(item, str) for item in observed_symbols)
        or not isinstance(missing_symbols, list)
        or missing_symbols
        or requested_count != len(requested_symbols)
        or observed_count != len(observed_symbols)
        or returned_rows < 0
        or accepted_rows != returned_rows
        or detail.get("reason") != "complete_observation"
        or source_start >= source_cutoff
        or source_cutoff > observed_at
    ):
        return None
    observacion = LiquidationHistoryObservation(observed_at, source_start, source_cutoff)
    return observacion, frozenset(requested_symbols) & frozenset(observed_symbols)


async def liquidation_history_observation(
    conn: asyncpg.Connection,
    *,
    symbol: str,
    required_start: datetime,
    required_end: datetime,
    now_utc: datetime | None = None,
    max_age_seconds: float | None = None,
) -> LiquidationHistoryObservation | None:
    """Read and validate the liquidation event-window truth published by ingest."""
    rows = await conn.fetch(
        "SELECT updated_at,status,detail FROM pipeline_heartbeat WHERE service=$1",
        LIQUIDATION_HISTORY_HEARTBEAT,
    )
    if len(rows) != 1:
        return None
    leido = barrido_de_liquidaciones(rows[0])
    if leido is None or symbol not in leido[1]:
        return None
    observacion = leido[0]
    if now_utc is not None and max_age_seconds is not None:
        age_seconds = (now_utc.astimezone(UTC) - observacion.observed_at).total_seconds()
        if age_seconds < -60 or age_seconds > max_age_seconds:
            return None
    if observacion.source_start_at > required_start or observacion.source_cutoff_at < required_end:
        return None
    return observacion


async def _liquidation_history_observed(
    conn: asyncpg.Connection,
    *,
    symbol: str,
    required_start: datetime,
    required_end: datetime,
    now_utc: datetime,
) -> datetime | None:
    """Hasta donde estan medidas las liquidaciones de la ventana; None si ningun barrido reciente y valido la cubre.

    El barrido tiene que llegar a ``required_end``, y sus ultimos 5 min no cuentan (tramo_certificado, la regla de
    /api/liquidations): la ventana acaba ahi, con la misma duracion. Con un barrido 5 min posterior acaba en
    ``required_end``."""
    observation = await liquidation_history_observation(
        conn,
        symbol=symbol,
        required_start=required_start,
        required_end=required_end,
        now_utc=now_utc,
        max_age_seconds=INGEST_COMPONENT_MAX_AGES["metrics_5m"],
    )
    tramo = observation and tramo_certificado(
        {"estado": "ok", "desde": observation.source_start_at, "hasta": observation.source_cutoff_at}
    )
    if not tramo:
        return None
    hasta = min(required_end, align_down(tramo[1], timedelta(minutes=5)))  # puntos de 5 min enteros
    return hasta if tramo[0] <= hasta - (required_end - required_start) else None


async def certified_metrics_cutoff(conn: asyncpg.Connection, floor: datetime) -> datetime:
    """F9 H6: el corte de la foto es el de SU certificado de liquidaciones, no el reloj.

    El ciclo de OHLCV publica a los :05:08 con el suelo de 5 min ya en :05, pero el
    certificado de liquidaciones lo escribe el ciclo de metricas unos segundos despues: hasta
    entonces dice :00, no cubre el suelo y el regimen salia nulo. Si el certificado va UNA
    cubeta detras del suelo, la foto se corta en el (con su metrics_cutoff_at). Si va mas,
    se queda el suelo y cierra en falso: un ciclo parado no se disfraza de dato.
    """
    rows = await conn.fetch(
        "SELECT detail FROM pipeline_heartbeat WHERE service=$1", LIQUIDATION_HISTORY_HEARTBEAT
    )
    if len(rows) != 1:
        return floor
    try:
        detail = json.loads(str(rows[0].get("detail") or ""))
        certificado = datetime.fromtimestamp(int(detail["source_cutoff_ts"]), tz=UTC)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, OverflowError, OSError):
        return floor
    previo = floor - timedelta(minutes=5)
    return previo if certificado == previo else floor


VENTANAS_DE_VELAS = ("delta_3min", "btr_15m", "btr_1h", "btr_24h", "vol_24h", "cvd_session", "cvd_nyse_session")


def _ventanas_sin_dato(foto: dict[str, Any]) -> str:
    """Por que una cifra de futuros de la foto es null teniendo precio (REV-3): a su ventana le falta alguna vela. Vacio si no falta."""
    nulas = [k for k in VENTANAS_DE_VELAS if k in foto and foto[k] is None]
    if foto.get("price") is None or not nulas:
        return ""
    return (f". En 'snapshot', {', '.join(nulas)} van sin dato (null, no cero): una cifra de N minutos sale solo con sus N velas "
            "de 1 min, y a su ventana le falta alguna, o aun no tiene ninguna")


def corte_de_las_liquidaciones(foto: dict[str, Any] | None) -> str:
    """Donde acaban las sumas de liquidaciones de 24 h de una foto, al lado de su metrics_cutoff_at (LR5-N1).

    La foto no guarda ese corte: sale de como se corta. El certificado del barrido es el corte de la foto o la foto se queda
    sin sumas (certified_metrics_cutoff), y sus ultimos 5 min no cuentan: el ultimo punto sumado es el anterior al del OI.
    """
    if not foto:
        return ""
    sin = _ventanas_sin_dato(foto)
    texto = (sin + ". Las liquidaciones de 24 h de 'snapshot' (long_liq_24h, short_liq_24h, liq_ratio_24h) suman 24 h que acaban 5 min "
             "antes que las de las demas cifras: el barrido no certifica sus ultimos 5 min")
    corte = foto.get("metrics_cutoff_at")
    if not isinstance(corte, datetime) or foto.get("long_liq_24h") is None or foto.get("short_liq_24h") is None:
        return texto
    return texto + (f". Su ultimo punto de 5 min es el de las {(corte - timedelta(minutes=5)).isoformat()}; "
                    f"el de metrics_cutoff_at, el de las {corte.isoformat()}")


_SPOT_CUBIERTOS_24H = segundos_cubiertos_sql(filtro="ts >= $4 - interval '24 hours'")
_SPOT_CUBIERTOS_SESION = segundos_cubiertos_sql(filtro="ts >= $3")

SNAPSHOT_QUERY = f"""
WITH
fut AS (
    SELECT
      (array_agg(close ORDER BY ts DESC))[1] AS price,
      (array_agg(ts ORDER BY ts DESC))[1] AS price_ts,
      -- Explicit cast on the first use of $4/$5: PostgreSQL's parameter-type inference
      -- resolves each parameter number once for the whole statement, but if the first
      -- usage it encounters is `$N - interval` it can infer $N itself as `interval`
      -- (interval - interval = interval), which then fails everywhere else $N is
      -- compared to a timestamptz column. The cast fixes inference without changing
      -- the value bound at execution time (still the caller's timestamptz).
      SUM(volume * close) FILTER (WHERE ts >= $4::timestamptz - interval '24 hours') AS vol_24h,
      SUM(delta * close) FILTER (WHERE ts >= $4 - interval '24 hours') AS cvd_24h,
      SUM(delta * close) FILTER (WHERE ts >= $3) AS cvd_session,
      SUM(delta * close) FILTER (WHERE ts >= $4 - interval '3 minutes') AS delta_3min,
      (SUM(btx) FILTER (WHERE ts >= $4 - interval '15 minutes'))::double precision /
        NULLIF(SUM(tx) FILTER (WHERE ts >= $4 - interval '15 minutes'), 0) AS btr_15m,
      (SUM(btx) FILTER (WHERE ts >= $4 - interval '1 hour'))::double precision /
        NULLIF(SUM(tx) FILTER (WHERE ts >= $4 - interval '1 hour'), 0) AS btr_1h,
      (SUM(btx) FILTER (WHERE ts >= $4 - interval '24 hours'))::double precision /
        NULLIF(SUM(tx) FILTER (WHERE ts >= $4 - interval '24 hours'), 0) AS btr_24h,
      -- REV-3: cuantas velas tiene cada ventana (la clave es una por minuto). La que no las tiene todas no se publica.
      COUNT(*) FILTER (WHERE ts >= $4 - interval '3 minutes') AS velas_3m,
      COUNT(*) FILTER (WHERE ts >= $4 - interval '15 minutes') AS velas_15m,
      COUNT(*) FILTER (WHERE ts >= $4 - interval '1 hour') AS velas_1h,
      COUNT(*) FILTER (WHERE ts >= $4 - interval '24 hours') AS velas_24h,
      COUNT(*) FILTER (WHERE ts >= $3) AS velas_session
    FROM ohlcv
    WHERE symbol = $1 AND interval = '1min'
      AND ts >= $4 - interval '25 hours' AND ts < $4
),
-- M-05 / F9 H3: toda «ultima fila» lleva SUELO de edad. Sin el, un apagon hacia valer
-- como «hace 1 h» la vela de hace un dia y como OI «actual» o «de hace 24 h» una fila de
-- cualquier edad. Fuera del suelo la CTE no devuelve fila y la metrica sale NULL.
-- L43: ts es el INICIO de la vela y `price` es el cierre de la que ACABA en $4. «Hace 1 h» es
-- el cierre de la que acaba en $4 - 1 h: empieza 61 minutos antes, no 60 (esa cierra un
-- minuto despues del instante pedido). Si falta, vale una de hasta 5 minutos antes.
price_1h AS (
    SELECT close AS value FROM ohlcv
    WHERE symbol = $1 AND interval = '1min' AND ts <= $4 - interval '61 minutes'
      AND ts > $4 - interval '66 minutes'
    ORDER BY ts DESC LIMIT 1
),
spot AS (
    SELECT
      SUM(buy_vol_usd - sell_vol_usd) FILTER (WHERE ts >= $4 - interval '24 hours') AS cvd_24h,
      SUM(buy_vol_usd + sell_vol_usd) FILTER (WHERE ts >= $4 - interval '24 hours') AS vol_24h,
      SUM(buy_vol_usd - sell_vol_usd) FILTER (WHERE ts >= $3) AS cvd_session,
      SUM(inst_buy_usd) FILTER (WHERE ts >= $4 - interval '24 hours') AS inst_buy,
      SUM(inst_sell_usd) FILTER (WHERE ts >= $4 - interval '24 hours') AS inst_sell,
      {_SPOT_CUBIERTOS_24H} AS covered_24h,
      {_SPOT_CUBIERTOS_SESION} AS covered_session
    FROM spot_trades_agg
    WHERE symbol = $2 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min'
      AND ts >= $4 - interval '25 hours' AND ts < $4
),
oi_now AS (
    SELECT oi.oi_close AS value, oi.ts, {precio_de_barra_sql('oi')} AS precio FROM open_interest oi
    WHERE oi.symbol = $1 AND oi.interval = '5min' AND oi.ts < $5::timestamptz ORDER BY oi.ts DESC LIMIT 1
),
oi_old AS (
    SELECT oi.oi_close AS value, {precio_de_barra_sql('oi')} AS precio FROM open_interest oi
    WHERE oi.symbol = $1 AND oi.interval = '5min' AND oi.ts < $5 - interval '24 hours'
      AND oi.ts >= $5 - interval '24 hours 10 minutes'
    ORDER BY oi.ts DESC LIMIT 1
),
oi_b AS (
    SELECT oi_close AS value, ts FROM oi_bybit
    WHERE symbol = $1 AND interval = '5min' AND ts < $5
      AND ts >= $5 - interval '10 minutes'
    ORDER BY ts DESC LIMIT 1
),
fund AS (
    SELECT AVG(fr_close) AS value, MAX(ts) AS ts FROM funding_rate
    WHERE symbol = $1 AND interval = '5min'
      AND ts >= $5 - interval '24 hours' AND ts < $5
),
pfund AS (
    SELECT AVG(pfr_close) AS value, MAX(ts) AS ts FROM predicted_funding_rate
    WHERE symbol = $1 AND interval = '5min'
      AND ts >= $5 - interval '24 hours' AND ts < $5
),
liq AS (
    SELECT SUM(long_liq) AS long_value, SUM(short_liq) AS short_value
    FROM liquidations
    -- $6 y no $5: 24 h que acaban donde el barrido certifica, 5 min antes de su hora (LR5-N1).
    WHERE symbol = $1 AND interval = '5min'
      AND ts >= $6::timestamptz - interval '24 hours' AND ts < $6
)
SELECT
  fut.price, fut.price_ts, fut.vol_24h, fut.cvd_24h, fut.cvd_session, fut.delta_3min,
  fut.btr_15m, fut.btr_1h, fut.btr_24h,
  fut.velas_3m, fut.velas_15m, fut.velas_1h, fut.velas_24h, fut.velas_session,
  price_1h.value AS price_1h,
  spot.cvd_24h AS spot_cvd_24h, spot.vol_24h AS spot_vol_24h,
  spot.cvd_session AS spot_cvd_session,
  spot.inst_buy, spot.inst_sell,
  spot.covered_24h AS spot_covered_24h, spot.covered_session AS spot_covered_session,
  oi_now.value AS oi_now, oi_now.ts AS oi_ts, oi_old.value AS oi_old, oi_now.precio AS oi_now_px, oi_old.precio AS oi_old_px,
  oi_b.value AS oi_bybit, oi_b.ts AS oi_bybit_ts,
  fund.value AS fr_avg, fund.ts AS fr_ts, pfund.value AS pfr_avg, pfund.ts AS pfr_ts,
  liq.long_value AS long_liq, liq.short_value AS short_liq
FROM fut
LEFT JOIN price_1h ON true
LEFT JOIN spot ON true
LEFT JOIN oi_now ON true
LEFT JOIN oi_old ON true
LEFT JOIN oi_b ON true
LEFT JOIN fund ON true
LEFT JOIN pfund ON true
LEFT JOIN liq ON true
"""


# La edad que admiten las demas lecturas del interes abierto (scalp_logic: OI_CADENCE + OI_HOLGURA), el borde incluido.
OI_EDAD_MAXIMA = timedelta(minutes=15)
# OJO3-01 · la edad de la ultima fila con la que una foto aun habla de ahora, el borde incluido: 3 min la vela de 1 min y 15 las series
# de 5 min. Mas vieja, su cifra no es la de ahora y a sus ventanas les falta el final, lo diga o no un hueco de data_gap: es la
# segunda puerta, para lo que nadie llego a declarar. Por serie: la hora de su ultima fila, la edad y los requisitos que calla.
VELA_EDAD_MAXIMA = timedelta(minutes=3)
CADUCAN = (
    ("price_ts", VELA_EDAD_MAXIMA, ("price", "fut_24h", "fut_session", "fut_3m", "fut_15m", "fut_1h")),
    ("oi_ts", OI_EDAD_MAXIMA, ("oi_binance_24h",)),
    ("fr_ts", OI_EDAD_MAXIMA, ("funding_24h",)),
    ("pfr_ts", OI_EDAD_MAXIMA, ("predicted_funding_24h",)),
)


async def compute_snapshot(
    conn: asyncpg.Connection,
    symbol: str,
    ws_symbol: str,
    now_utc: datetime | None = None,
    *,
    price_cutoff: datetime | None = None,
    metrics_cutoff: datetime | None = None,
) -> dict[str, float | str | int | None]:
    now_utc = now_utc or datetime.now(UTC)
    session_start = current_nyse_start(now_utc)
    price_cutoff = price_cutoff or ClosedCutoff.at(now_utc, 60).exclusive_boundary
    metrics_cutoff = metrics_cutoff or ClosedCutoff.at(now_utc, 300).exclusive_boundary
    liquidations_until = await _liquidation_history_observed(
        conn,
        symbol=symbol,
        required_start=metrics_cutoff - timedelta(hours=24),
        required_end=metrics_cutoff,
        now_utc=now_utc,
    )
    liquidations_measured = liquidations_until is not None
    row = await conn.fetchrow(
        SNAPSHOT_QUERY,
        symbol,
        ws_symbol,
        session_start,
        price_cutoff,
        metrics_cutoff,
        liquidations_until or metrics_cutoff,
    )
    data = dict(row) if row else {}

    requirements = [
        GapRequirement(
            "price", "ohlcv_1min", "binance", "perpetual", symbol,
            price_cutoff - timedelta(minutes=1), price_cutoff,
        ),
        GapRequirement(
            "fut_24h", "ohlcv_1min", "binance", "perpetual", symbol,
            price_cutoff - timedelta(hours=24), price_cutoff,
        ),
        GapRequirement(
            "fut_3m", "ohlcv_1min", "binance", "perpetual", symbol,
            price_cutoff - timedelta(minutes=3), price_cutoff,
        ),
        GapRequirement(
            "fut_15m", "ohlcv_1min", "binance", "perpetual", symbol,
            price_cutoff - timedelta(minutes=15), price_cutoff,
        ),
        GapRequirement(
            "fut_1h", "ohlcv_1min", "binance", "perpetual", symbol,
            price_cutoff - timedelta(hours=1), price_cutoff,
        ),
        GapRequirement(
            "oi_binance_24h", "open_interest_5min", "binance", "perpetual", symbol,
            metrics_cutoff - timedelta(hours=24), metrics_cutoff,
        ),
        GapRequirement(
            "oi_bybit", "open_interest_5min", "bybit", "perpetual", symbol,
            metrics_cutoff - timedelta(minutes=5), metrics_cutoff,
        ),
        GapRequirement(
            "funding_24h", "funding_rate", "binance", "perpetual", symbol,
            metrics_cutoff - timedelta(hours=24), metrics_cutoff,
        ),
        GapRequirement(
            "predicted_funding_24h", "predicted_funding_rate", "binance",
            "perpetual", symbol, metrics_cutoff - timedelta(hours=24), metrics_cutoff,
        ),
    ]
    if liquidations_until is not None:
        # OJO3-02: el historico de 5 min del proveedor, no el canal en directo (feed «liquidations»).
        requirements.append(GapRequirement(
            "liquidations_24h", "liquidations_history", "binance", "perpetual", symbol,
            liquidations_until - timedelta(hours=24), liquidations_until,
        ))
    # LA APERTURA DE SESION CAE EN UNA FRONTERA DE MINUTO EXACTA. current_nyse_start()
    # devuelve las 09:30 de Nueva York -13:30Z en EDT, 14:30Z en EST- y price_cutoff es el
    # minuto CERRADO, o sea floor(now, 60 s). Durante los 60 s de [apertura, apertura+1min)
    # los dos valen el mismo instante y la ventana de sesion es [t,t): CERO minutos
    # cerrados dentro. _validated_window rechaza [t,t) y hace bien -una ventana sin un solo
    # bucket no se puede comparar contra un hueco-, pero el ValueError subia hasta
    # run_aligned_feed (ingest.py:1023) y se llevaba por delante el snapshot ENTERO de
    # todos los simbolos Y el latido del feed, que se escribe DESPUES de publish_snapshot
    # (ingest.py:802 y :977). Medido en 140 sobre 30 dias de journal: 46 tracebacks, dos
    # por dia -uno por ciclo-, 23 dias seguidos, siempre en el minuto de la apertura.
    #
    # UNA METRICA QUE NO CONSUME NI UNA FILA NO TIENE REQUISITO QUE COMPROBAR. Se OMITE del
    # conjunto. Las otras dos salidas se descartaron a proposito: pedirla como "ventana
    # vacia declarada" obliga a relajar el validador para un solo llamante, y saltarse el
    # snapshot entero tira las otras trece metricas del minuto, que si son medibles.
    sesion_con_minuto_cerrado = session_start < price_cutoff
    if sesion_con_minuto_cerrado:
        requirements.append(
            GapRequirement(
                "fut_session", "ohlcv_1min", "binance", "perpetual", symbol,
                session_start, price_cutoff,
            )
        )
    blocked = await blocking_requirement_keys(conn, requirements)
    if "liquidations_24h" in blocked:
        liquidations_measured = False
    for campo, edad, calla in CADUCAN:
        if data.get(campo) is not None and price_cutoff - data[campo] > edad:
            blocked.update(calla)
    # REV-3: una suma de N minutos son sus N velas. El ciclo de las metricas puede publicar antes de que entre la del ultimo minuto, y
    # entonces ningun hueco lo dice: se cuentan. Una vela es el minuto entero, asi que aqui no hay segundos que perdonar (V-12).
    pedidas = {"fut_3m": 3.0, "fut_15m": 15.0, "fut_1h": 60.0, "fut_24h": 1440.0,
               "fut_session": max(0.0, (price_cutoff - session_start) / timedelta(minutes=1))}
    hay = {k: data[k.replace("fut_", "velas_")] for k in pedidas}  # un COUNT: siempre es un numero
    cortas = [k for k, n in pedidas.items() if k not in blocked and hay[k] < n]
    if cortas:
        LOGGER.warning("snapshot_ventana_incompleta symbol=%s hasta=%s %s", symbol, price_cutoff.isoformat(),
                       " ".join(f"{k}={hay[k]}/{pedidas[k]:.0f}" for k in cortas))
    blocked.update(cortas)
    # La pata spot no pregunta a data_gap: el feed «spot_trades» no lo escribe nadie (M-01).
    # Se CUENTA en la CTE `spot`, minuto a minuto, contra los segundos de la ventana.
    if not cobertura_suficiente(data.get("spot_covered_24h"), 24 * 3600):
        blocked.add("spot_24h")
    if sesion_con_minuto_cerrado and not cobertura_suficiente(
        data.get("spot_covered_session"), (price_cutoff - session_start).total_seconds()
    ):
        blocked.add("spot_session")
    if not sesion_con_minuto_cerrado:
        # F4: NULL = no medido. El SQL ya devuelve NULL aqui -SUM(...) FILTER (WHERE ts >=
        # $3) sobre cero filas, metrics.py:349 y :370-, pero el significado se fija en este
        # lado y no en un COALESCE de manana: un 0.0 seria una sesion plana MEDIDA, y esta
        # sesion no tiene todavia ni un minuto que medir.
        data["cvd_session"] = None
        data["spot_cvd_session"] = None
    if "price" in blocked:
        data["price"] = None
        data["price_ts"] = None
    if "fut_24h" in blocked:
        for key in ("vol_24h", "cvd_24h", "btr_24h"):
            data[key] = None
    if "fut_session" in blocked:
        data["cvd_session"] = None
    if "fut_3m" in blocked:
        data["delta_3min"] = None
    if "fut_15m" in blocked:
        data["btr_15m"] = None
    if "fut_1h" in blocked:
        data["btr_1h"] = None
        # La direccion de 1 h compara contra el precio de hace 1 h: con la hora bloqueada
        # no hay referencia medida, y un price_1h de antes del hueco no lo es (F9 H3). Con una vela que solo falta no: no es una
        # suma, son dos cierres, y el suelo de cada uno ya dice hasta donde vale (L43).
        if "fut_1h" not in cortas:
            data["price_1h"] = None
    if "spot_24h" in blocked:
        for key in ("spot_cvd_24h", "spot_vol_24h", "inst_buy", "inst_sell"):
            data[key] = None
    if "spot_session" in blocked:
        data["spot_cvd_session"] = None
    if "oi_binance_24h" in blocked:
        for key in ("oi_now", "oi_ts", "oi_old"):
            data[key] = None
    if "oi_bybit" in blocked:
        data["oi_bybit"] = None
        data["oi_bybit_ts"] = None
    if "funding_24h" in blocked:
        data["fr_avg"] = None
    if "predicted_funding_24h" in blocked:
        data["pfr_avg"] = None
    if not liquidations_measured:
        data["long_liq"] = None
        data["short_liq"] = None
    elif data.get("long_liq") is None and data.get("short_liq") is None:
        # The event source covered the whole required history window and canonical storage
        # contains no events: zero is measured calm, not an invented cadence bucket.
        data["long_liq"] = 0.0
        data["short_liq"] = 0.0
    elif data.get("long_liq") is None or data.get("short_liq") is None:
        # Schema should make this impossible; fail closed if aggregate integrity is lost.
        liquidations_measured = False
        data["long_liq"] = None
        data["short_liq"] = None

    price = optional_finite(data.get("price"))
    price_1h = optional_finite(data.get("price_1h"))
    # F4: NULL = no medido. Cero queda reservado a lateralidad REAL dentro de ±20 bps.
    price_dir: int | None = None
    if price is not None and price_1h is not None and price_1h > 0:
        change = (price - price_1h) / price_1h
        price_dir = 1 if change > 0.002 else -1 if change < -0.002 else 0

    oi_now = optional_finite(data.get("oi_now"))
    oi_old = optional_finite(data.get("oi_old"))
    # PAN-2: lo que se publica va en monedas. El voto del REGIMEN sigue en USD, y a sabiendas: es la regla 3, y una regla nueva pide
    # evidencia nueva y sus tres parejas en sql/schema.sql (REGIME_LOGIC_VERSION, arriba). Con la etiqueta 3 serian dos reglas en una.
    oi_chg = cambio_pct(monedas(oi_old, data.get("oi_old_px")), monedas(oi_now, data.get("oi_now_px"))) if oi_now else None
    oi_chg_regimen_3 = ((oi_now - oi_old) / oi_old * 100.0) if oi_now and oi_old else None
    vol_24h = optional_finite(data.get("vol_24h"))
    oi_vol_ratio = (oi_now / vol_24h) if oi_now and vol_24h else None

    # Cada pata conserva su ausencia: un CVD que no se pudo medir no es un CVD de cero.
    fut_24h = optional_finite(data.get("cvd_24h"))
    fut_session = optional_finite(data.get("cvd_session"))
    spot_24h = optional_finite(data.get("spot_cvd_24h"))
    spot_vol_24h = optional_finite(data.get("spot_vol_24h"))
    cvd_spot_imbalance_24h = normalized_cvd_imbalance(spot_24h, spot_vol_24h)
    cvd_fut_imbalance_24h = normalized_cvd_imbalance(fut_24h, vol_24h)
    spot_session = optional_finite(data.get("spot_cvd_session"))
    inst_buy = optional_finite(data.get("inst_buy"))
    inst_sell = optional_finite(data.get("inst_sell"))
    if inst_buy is None or inst_sell is None:
        whale_intensity, whale_label = None, "Sin datos"
    else:
        whale_intensity, whale_label = whale_classification(inst_buy, inst_sell, ws_symbol)

    long_liq = optional_finite(data.get("long_liq"))
    short_liq = optional_finite(data.get("short_liq"))
    if long_liq is None or short_liq is None:
        liq_ratio = None
    elif short_liq > 0:
        liq_ratio = min(long_liq / short_liq, 1000.0)
    else:
        liq_ratio = 10.0 if long_liq > 0 else 1.0
    fr_avg = optional_finite(data.get("fr_avg"))
    pfr_avg = optional_finite(data.get("pfr_avg"))

    snap: dict[str, float | str | int | None] = {
        "symbol": symbol,
        "price": price,
        "oi": oi_now,
        "oi_chg_24h_pct": oi_chg,
        "oi_vol_24h_ratio": oi_vol_ratio,
        "vol_24h": vol_24h,
        "spot_vol_24h": spot_vol_24h,
        "cvd_spot_imbalance_24h": cvd_spot_imbalance_24h,
        "cvd_fut_imbalance_24h": cvd_fut_imbalance_24h,
        "delta_3min": optional_finite(data.get("delta_3min")),
        # Compatibility names: cvd_session is 24h; cvd_nyse_session is current NYSE session.
        "cvd_session": fut_24h,
        "cvd_nyse_session": fut_session,
        "cvd_spot_24h": spot_24h,
        "cvd_spot_session": spot_session,
        "oi_bybit": optional_finite(data.get("oi_bybit")),
        # La hora de la fila de Bybit viaja con su valor: no tiene por que ser la de oi_ts.
        "oi_bybit_at": data.get("oi_bybit_ts"),
        "liq_ratio_24h": liq_ratio,
        # Un diferencial exige AMBAS patas: restar contra una ausencia publicaria la pata
        # presente con el signo cambiado y la llamaria "diferencial".
        "cvd_diff_24h": (spot_24h - fut_24h) if None not in (spot_24h, fut_24h) else None,
        "cvd_diff_ses": (
            (spot_session - fut_session) if None not in (spot_session, fut_session) else None
        ),
        "fr_avg": fr_avg,
        "pfr_avg": pfr_avg,
        "long_liq_24h": long_liq,
        "short_liq_24h": short_liq,
        "whale_intensity": whale_intensity,
        "whale_label": whale_label,
        "price_dir_1h": price_dir,
        "btr_15m": data.get("btr_15m"),
        "btr_1h": data.get("btr_1h"),
        "btr_24h": data.get("btr_24h"),
        "pfr_fr_div": (pfr_avg - fr_avg) if None not in (pfr_avg, fr_avg) else None,
        "price_cutoff_at": data.get("price_ts"),
        "metrics_cutoff_at": data.get("oi_ts"),
        "regime_logic_version": REGIME_LOGIC_VERSION,
    }
    regime_sources = {"fut_24h", "spot_24h", "oi_binance_24h", "funding_24h"}
    # Healthy source absence keeps the existing measured-component policy. An explicit
    # loss interval is different: renormalizing around it would present incomplete
    # evidence as a complete regime, so the aggregate itself fails closed.
    if blocked & regime_sources or not liquidations_measured:
        score, label = None, "Sin datos suficientes"
    else:
        score, label = compute_regime({**snap, "oi_chg_24h_pct": oi_chg_regimen_3})
    snap["regime_score"] = score
    snap["regime_label"] = label
    return snap


async def insert_snapshot(conn: asyncpg.Connection, snap: dict[str, object]) -> None:
    # ts = clock_timestamp() (app/datos/metrics_snapshot.py): with the exclusive advisory
    # lock in publish_snapshot(), `ts` ordering equals real publication order.
    await metrics_snapshot.inserta(
        conn,
        snap["symbol"], snap["price"], snap["oi"], snap["oi_chg_24h_pct"],
        snap["oi_vol_24h_ratio"], snap["vol_24h"], snap["delta_3min"],
        snap["cvd_session"], snap["cvd_nyse_session"], snap["cvd_spot_24h"],
        snap["cvd_spot_session"], snap["oi_bybit"], snap["liq_ratio_24h"],
        snap["cvd_diff_24h"], snap["cvd_diff_ses"], snap["fr_avg"], snap["pfr_avg"],
        snap["long_liq_24h"], snap["short_liq_24h"], snap["whale_intensity"],
        snap["whale_label"], snap["regime_score"], snap["regime_label"],
        snap["price_dir_1h"], snap["btr_15m"], snap["btr_1h"], snap["btr_24h"],
        snap["pfr_fr_div"], snap["price_cutoff_at"], snap["metrics_cutoff_at"],
        snap["spot_vol_24h"], snap["cvd_spot_imbalance_24h"],
        snap["cvd_fut_imbalance_24h"], snap["regime_logic_version"],
    )


async def compute_and_store_all(
    conn: asyncpg.Connection,
    symbols: tuple[str, ...],
    *,
    now_utc: datetime | None = None,
    price_cutoff: datetime | None = None,
    metrics_cutoff: datetime | None = None,
) -> None:
    for symbol in symbols:
        snap = await compute_snapshot(
            conn,
            symbol,
            WS_SYMBOL_MAP[symbol],
            now_utc,
            price_cutoff=price_cutoff,
            metrics_cutoff=metrics_cutoff,
        )
        await insert_snapshot(conn, snap)


async def sesiones_con_hueco(
    conn: asyncpg.Connection, symbol: str, fechas: list[date]
) -> dict[str, list[date]]:
    """Que sesiones calla enmascara_diario, por feed y en el orden de HUECOS_DIARIO: para quien tiene que callarlas dentro
    de su consulta, antes de acumular. Las marcas son las filas: la regla es la misma, no otra."""
    campo = {feed: next(c for c, fuentes in FUENTES_DIARIO.items() if fuentes == (feed,)) for feed, *_ in HUECOS_DIARIO}
    marcas: list[dict[str, Any]] = [{"session_date": f, **dict.fromkeys(campo.values(), True)} for f in sorted(fechas)]
    await enmascara_diario(conn, symbol, WS_SYMBOL_MAP[symbol], marcas, session_bounds, acumulados=())
    return {feed: [m["session_date"] for m in marcas if m[c] is None] for feed, c in campo.items()}


async def enmascara_para_leer(
    conn: asyncpg.Connection, symbol: str, filas: list[dict[str, Any]], *,
    lectura_90: Callable[[list[dict[str, Any]]], list[date]] | None = None,
) -> None:
    """La regla de /api/daily (enmascara_diario) para quien solo LEE las filas (evaluate_setups, cvd_swing_read).

    Cambia una cosa: el acumulado calla en la sesion del hueco y no en las siguientes. Ahi solo se usa la pendiente de las
    ultimas 5 sesiones, una resta que no depende de donde empezo la suma; callando tambien las siguientes, un hueco de
    hace un ano dejaba la pendiente sin medir. Con ``lectura_90``, cada sesion a la que le falta algo lleva ademas lo que
    necesita cvd_swing_read para decidir si cuenta (cobertura_para_leer). La funcion que se pasa dice de que sesiones hace
    falta el margen: con ninguna, porque la lectura no sale, no se mide."""
    enteras = [dict(fila) for fila in filas] if lectura_90 else []
    vistas = await enmascara_diario(conn, symbol, WS_SYMBOL_MAP[symbol], filas, session_bounds, acumulados=())
    if lectura_90:
        cobertura = await cobertura_para_leer(conn, symbol, WS_SYMBOL_MAP[symbol], enteras, *vistas)
        for n, suya in cobertura.items():
            filas[n]["cobertura_90"] = suya
        fechas = set(lectura_90(filas))
        await _pone_margenes(conn, symbol, WS_SYMBOL_MAP[symbol], [
            suya for n, suya in cobertura.items() if filas[n]["session_date"] in fechas
        ])


# CUANTO LE PUEDE FALTAR A UNA SESION Y SEGUIR CONTANDO EN LA LECTURA DE CVD DE 90 SESIONES. Decision del dueno (LR7-R,
# 2026-12-23): un 1 % de sus minutos (14 de 1440). Poniendo en los que faltan minutos de verdad del mismo dia, la senal cambia
# en el 0,5 % de los sorteos como mucho (auditoria de LR7, 200 sorteos). Probado otra vez con 8 a 14 minutos menos en 48 de las 91
# (1000 fechas de 2020 a 2026 por moneda, 200 sorteos): 0,64 % en BTC, 1,08 % en ETH y 1,18 % en SOL; con 14 en las 48, 1,29 %
# como mucho. Pedir ni un hueco apagaba la lectura 91 dias por una vela.
# UN MINUTO FUERTE QUE FALTA NO DEJA FUERA LA SESION: ENSANCHA EL MARGEN (decision del dueno, LR7-S). Dejarla fuera apagaba la
# lectura dos meses por 8 a 11 sesiones a las que les faltaban de 1 a 12 minutos. Entra con el volumen que tuvo, que lo sabe la
# otra pata (futuros si falta el contado, y al reves); si faltan las dos, con el del mas fuerte de esa hora en 20 sesiones.
FALTA_MAXIMA_DE_SESION = Decimal("0.01")
MINUTOS_FUERTES_DE_LA_HORA = 5
DESVIACIONES_DEL_MARGEN = 2
SESIONES_DE_LA_HORA = 20
MINUTO = timedelta(minutes=1)
# De que feed sale cada cifra que usa la lectura, y con que cuenta guardada se sabe cuantos minutos tuvo la sesion.
PATAS_DE_LA_LECTURA = {
    "spot_trades": (("cvd_spot_usd",), "spot_2v_minutes"),
    "ohlcv_1min": (("cvd_fut_usd", "price_close"), "futures_ohlcv_minutes"),
}

# El volumen de un minuto que falta en el contado es el de su vela, y el de una vela que falta, el del contado; y cuantos minutos
# de su hora tuvieron mas. Con empate en el quinto, es de los fuertes. Igual para el minuto que nadie declaro. Con LATERAL cada
# pedido lee su hora por el indice: unida por rango, el plan leia toda la historia del simbolo.
VOLUMEN_EN_FUTUROS_SQL = """
SELECT p.minuto, e.usd, 1 + (
  SELECT COUNT(*) FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts >= p.hora AND ts < p.hora + interval '1 hour'
    AND volume * close > e.usd) AS puesto
FROM unnest($2::timestamptz[], $3::timestamptz[]) AS p(minuto, hora)
CROSS JOIN LATERAL (
  SELECT volume * close AS usd FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts = p.minuto LIMIT 1) e
WHERE e.usd IS NOT NULL
"""
VOLUMEN_EN_CONTADO_SQL = """
SELECT p.minuto, e.usd, 1 + (
  SELECT COUNT(*) FROM spot_trades_agg WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min'
    AND ts >= p.hora AND ts < p.hora + interval '1 hour' AND buy_vol_usd + sell_vol_usd > e.usd) AS puesto
FROM unnest($2::timestamptz[], $3::timestamptz[]) AS p(minuto, hora)
CROSS JOIN LATERAL (
  SELECT buy_vol_usd + sell_vol_usd AS usd FROM spot_trades_agg
  WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min' AND ts = p.minuto
    AND covered_seconds >= $4::float8 * 60 LIMIT 1) e  -- V-12: el de un minuto corto no es su volumen, y pasaba por flojo
WHERE e.usd IS NOT NULL
"""

# El minuto mas fuerte de cada hora pedida, en una pata: ocupa el sitio del que falta en las dos.
MAXIMO_DE_LAS_HORAS_SQL = """
SELECT h.pedido, MAX(m.usd) AS usd
FROM unnest($3::int[], $4::boolean[], $5::timestamptz[]) AS h(pedido, con_velas, hora)
CROSS JOIN LATERAL (
  SELECT volume * close AS usd FROM ohlcv
  WHERE h.con_velas AND symbol = $1 AND interval = '1min' AND ts >= h.hora AND ts < h.hora + interval '1 hour'
  UNION ALL
  SELECT buy_vol_usd + sell_vol_usd FROM spot_trades_agg
  WHERE NOT h.con_velas AND symbol = $2 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min'
    AND ts >= h.hora AND ts < h.hora + interval '1 hour'
) m GROUP BY h.pedido
"""

# Los tramos de minutos sin fila de cada sesion. Una consulta por tabla: el plan de las dos juntas encendia el JIT. Si no
# queda ni una fila de la sesion no sale ningun tramo: la tabla no sabe.
MINUTOS_SIN_CONTADO_SQL = """
SELECT v.n, t.desde, t.hasta FROM unnest($2::int[], $3::timestamptz[], $4::timestamptz[]) AS v(n, desde, hasta)
CROSS JOIN LATERAL (
  SELECT f.ts + interval '1 minute' AS desde, f.siguiente AS hasta FROM (
    SELECT ts, lead(ts, 1, v.hasta) OVER (ORDER BY ts) AS siguiente FROM spot_trades_agg
    WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min' AND ts >= v.desde AND ts < v.hasta) f
  UNION ALL
  SELECT v.desde, MIN(ts) FROM spot_trades_agg
  WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min' AND ts >= v.desde AND ts < v.hasta
) t WHERE t.desde < t.hasta
"""
MINUTOS_SIN_VELA_SQL = """
SELECT v.n, t.desde, t.hasta FROM unnest($2::int[], $3::timestamptz[], $4::timestamptz[]) AS v(n, desde, hasta)
CROSS JOIN LATERAL (
  SELECT f.ts + interval '1 minute' AS desde, f.siguiente AS hasta FROM (
    SELECT ts, lead(ts, 1, v.hasta) OVER (ORDER BY ts) AS siguiente FROM ohlcv
    WHERE symbol = $1 AND interval = '1min' AND ts >= v.desde AND ts < v.hasta) f
  UNION ALL
  SELECT v.desde, MIN(ts) FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts >= v.desde AND ts < v.hasta
) t WHERE t.desde < t.hasta
"""

# Lo que movieron los minutos de cada sesion (su flujo neto de contado, o su vela en tanto por uno) y el volumen que tuvieron.
CONTADO_DE_SESION_SQL = """
SELECT v.n, t.* FROM unnest($2::int[], $3::timestamptz[], $4::timestamptz[]) AS v(n, desde, hasta)
CROSS JOIN LATERAL (
  SELECT COUNT(*) AS minutos, SUM((buy_vol_usd - sell_vol_usd) ^ 2) AS movido2, SUM(buy_vol_usd + sell_vol_usd) AS volumen,
         SUM((buy_vol_usd + sell_vol_usd) ^ 2) AS volumen2, MAX(buy_vol_usd + sell_vol_usd) AS maximo, MAX(ts) AS ultima
  FROM spot_trades_agg
  WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND interval = '1min' AND ts >= v.desde AND ts < v.hasta) t
"""
VELAS_DE_SESION_SQL = """
SELECT v.n, t.* FROM unnest($2::int[], $3::timestamptz[], $4::timestamptz[]) AS v(n, desde, hasta)
CROSS JOIN LATERAL (
  SELECT COUNT(*) AS minutos, SUM((close / open - 1) ^ 2) AS movido2, SUM(volume * close) AS volumen,
         SUM((volume * close) ^ 2) AS volumen2, MAX(volume * close) AS maximo, MAX(ts) AS ultima
  FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts >= v.desde AND ts < v.hasta) t
"""

def _de_un_feed(
    pedidos: list[tuple[int, str, tuple[datetime, datetime]]], feed: str,
) -> tuple[list[int], list[datetime], list[datetime]] | None:
    """Las sesiones (n, feed, ventana) que piden este feed, como las reciben las consultas; None si no lo pide ninguna."""
    suyos = [(n, ventana) for n, de, ventana in pedidos if de == feed]
    return ([n for n, _ in suyos], [v[0] for _, v in suyos], [v[1] for _, v in suyos]) if suyos else None


def minutos_que_pueden_faltar(esperados: int) -> int:
    """14 de los 1440 de una sesion normal; 13 en la de 23 h y 15 en la de 25 h."""
    return int(esperados * FALTA_MAXIMA_DE_SESION)


def _minutos_tocados(inicio: datetime, fin: datetime, ventana: tuple[datetime, datetime]) -> set[datetime]:
    """Los minutos de la sesion que toca [inicio, fin): medio minuto perdido es un minuto que falta."""
    desde, hasta = align_down(max(inicio, ventana[0]), MINUTO), min(fin, ventana[1])
    return {desde + k * MINUTO for k in range(-((desde - hasta) // MINUTO))} if desde < hasta else set()


# LO QUE YA SE BUSCO DE UNA SESION CERRADA, por (que, simbolo, sesion), con la huella con la que se busco: los huecos que la
# tocan y las cuentas y cifras guardadas en su fila. Rellenar un hueco cambia alguna, y entonces se busca otra vez. La comparten la
# tarjeta, el sobre y /api/daily. Hay una entrada por sesion, la ultima: no crece con las peticiones.
_BUSCADO: dict[tuple[str, str, date], tuple[object, Any]] = {}


def _recuerda(que: str, symbol: str, vista: dict[str, Any], huella: object, valor: Any) -> None:
    """Guarda lo buscado de una sesion si ya acabo: a la que sigue abierta le llegan minutos sin que cambie nada mas."""
    if vista["ventana"][1] <= datetime.now(UTC):
        _BUSCADO[(que, symbol, vista["sesion"])] = (huella, valor)


def _recordado(que: str, symbol: str, vista: dict[str, Any], huella: object) -> Any:
    guardada = _BUSCADO.get((que, symbol, vista["sesion"]))
    return guardada[1] if guardada and guardada[0] == huella else None


async def cobertura_para_leer(
    conn: asyncpg.Connection, symbol: str, activo: str, enteras: list[dict[str, Any]],
    ventanas: list[tuple[datetime, datetime] | None], huecos: list[asyncpg.Record],
) -> dict[int, dict[str, Any]]:
    """Que le falta a cada sesion a la que le falta algo, por su sitio en ``enteras`` (las filas antes de callarlas).

    Lo leen cvd_swing_read y el texto de /api/daily. Lleva cuantos minutos faltan (``faltan`` de ``esperados``), cuantos
    ``caben``, si con eso la sesion ``cuenta``, las cifras guardadas (``valores``) y las que calla si no cuenta (``calla``).
    Faltan los minutos que toca un hueco declarado y los que no tienen fila en las tablas de minutos o, si son mas, los que
    dice la cuenta guardada en la fila. De una sesion a la que no le falta nada no se dice nada.
    Coste medido en la 140 el 2026-12-23, con 532 sesiones, y aceptado: la primera vez por moneda y proceso, 160 a 205 ms de SQL, y
    unos 450 si la lectura habla (con los margenes); despues, de 9 a 12 ms de CPU por peticion (estimado).
    """
    de_la_lectura = [hueco for hueco in huecos if hueco["feed"] in PATAS_DE_LA_LECTURA]
    vistas: dict[int, dict[str, Any]] = {}
    huellas: dict[int, object] = {}  # por el ordinal de la sesion
    for n, ventana in enumerate(ventanas):
        if ventana is None:
            continue
        esperados = (ventana[1] - ventana[0]) // MINUTO
        vista: dict[str, Any] = {
            "esperados": esperados, "ventana": ventana, "sesion": ventana[1].date(),
            "donde": {feed: set() for feed in PATAS_DE_LA_LECTURA},
            "segun_cuenta": {feed: 0 if (hay := enteras[n][cuenta]) is None else esperados - hay
                             for feed, (_, cuenta) in PATAS_DE_LA_LECTURA.items()}}
        tocan = [hueco for hueco in de_la_lectura if hueco["start_ts"] < ventana[1] and hueco["end_ts"] > ventana[0]]
        for hueco in tocan:
            vista["donde"][hueco["feed"]] |= _minutos_tocados(hueco["start_ts"], hueco["end_ts"], ventana)
        huellas[vista["sesion"].toordinal()] = (
            *((h["feed"], max(h["start_ts"], ventana[0]), min(h["end_ts"], ventana[1])) for h in tocan),
            *(enteras[n][campo] for campos, cuenta in PATAS_DE_LA_LECTURA.values() for campo in (*campos, cuenta)))
        if _cuanto_falta(vista) > 0:
            vistas[n] = vista
    halladas: dict[int, dict[str, set[datetime]]] = {}
    sin_fila: list[tuple[int, str, tuple[datetime, datetime]]] = []
    for n, vista in vistas.items():
        if (sabidas := _recordado("minutos", symbol, vista, huellas[vista["sesion"].toordinal()])) is not None:
            halladas[n] = sabidas
        elif pide := [(n, feed, vista["ventana"]) for feed, cuantos in vista["segun_cuenta"].items() if cuantos > 0]:
            halladas[n] = {feed: set() for _, feed, _ in pide}
            sin_fila += pide
    # Cada consulta va con su nombre a conn.fetch: de otro modo, el generador de ARQUITECTURA/ no ve que /api/daily lee estas tablas.
    tramos: list[tuple[str, asyncpg.Record]] = []
    if de_contado := _de_un_feed(sin_fila, "spot_trades"):
        tramos += [("spot_trades", tramo) for tramo in await conn.fetch(MINUTOS_SIN_CONTADO_SQL, activo, *de_contado)]
    if de_velas := _de_un_feed(sin_fila, "ohlcv_1min"):
        tramos += [("ohlcv_1min", tramo) for tramo in await conn.fetch(MINUTOS_SIN_VELA_SQL, symbol, *de_velas)]
    for feed, tramo in tramos:
        halladas[tramo["n"]][feed] |= _minutos_tocados(tramo["desde"], tramo["hasta"], vistas[tramo["n"]]["ventana"])
    for n in {n for n, _, _ in sin_fila}:
        _recuerda("minutos", symbol, vistas[n], huellas[vistas[n]["sesion"].toordinal()], halladas[n])
    for n, por_feed in halladas.items():
        for feed, minutos in por_feed.items():
            # Mas minutos sin fila de los que faltaban al cerrar la sesion son minutos ya purgados: la tabla no sabe cuales eran.
            if len(minutos) <= vistas[n]["segun_cuenta"][feed]:
                vistas[n]["donde"][feed] |= minutos
        _cuanto_falta(vistas[n])
    return {n: {
        "faltan": v["faltan"], "esperados": v["esperados"], "cuenta": v["cuenta"],
        "caben": minutos_que_pueden_faltar(v["esperados"]),
        "valores": {c: enteras[n][c] for campos, _ in PATAS_DE_LA_LECTURA.values() for c in campos},
        "calla": [c for feed, (campos, _) in PATAS_DE_LA_LECTURA.items() if v["por_feed"][feed] > 0 for c in campos],
        "por_feed": v["por_feed"], "donde": v["donde"], "ventana": v["ventana"], "sesion": v["sesion"], "huellas": huellas,
        "fuertes": None, "margen": {},
    } for n, v in vistas.items()}


def _cuanto_falta(vista: dict[str, Any]) -> int:
    """Pone en ``vista`` los minutos que faltan, por feed y en total, y si con esos la sesion cuenta."""
    vista["por_feed"] = {feed: max(len(vista["donde"][feed]), cuantos) for feed, cuantos in vista["segun_cuenta"].items()}
    vista["faltan"] = max(len(set().union(*vista["donde"].values())), *vista["por_feed"].values())
    vista["cuenta"] = vista["faltan"] <= minutos_que_pueden_faltar(vista["esperados"])
    return int(vista["faltan"])


async def _volumenes(
    conn: asyncpg.Connection, symbol: str, activo: str, sesiones: list[dict[str, Any]],
) -> list[dict[tuple[str, datetime], tuple[float | None, int | None]]]:
    """De cada sesion, el volumen en la otra pata de cada (feed, minuto) que falta y su puesto en la hora.

    Sin puesto si en la otra pata tampoco esta, o esta corto: entonces es el del minuto mas fuerte de esa hora del reloj de Nueva York en las
    20 sesiones que acaban en esta, o None si no queda ninguno.
    """
    faltan = [(k, feed, minuto) for k, suya in enumerate(sesiones) for feed, donde in suya["donde"].items() for minuto in donde]
    volumenes: list[dict[tuple[str, datetime], tuple[float | None, int | None]]] = [{} for _ in sesiones]
    solo_en_una = {feed: [m for k, de, m in faltan if de == feed and not all(m in x for x in sesiones[k]["donde"].values())]
                   for feed in PATAS_DE_LA_LECTURA}
    medidos: dict[tuple[str, datetime], tuple[float | None, int | None]] = {}
    if pide := solo_en_una["spot_trades"]:
        for fila in await conn.fetch(VOLUMEN_EN_FUTUROS_SQL, symbol, pide, [align_down(m, 60 * MINUTO) for m in pide]):
            medidos["spot_trades", fila["minuto"]] = (fila["usd"], fila["puesto"])
    if pide := solo_en_una["ohlcv_1min"]:
        for fila in await conn.fetch(VOLUMEN_EN_CONTADO_SQL, activo, pide, [align_down(m, 60 * MINUTO) for m in pide], COBERTURA_MINIMA):
            medidos["ohlcv_1min", fila["minuto"]] = (fila["usd"], fila["puesto"])
    horas: dict[tuple[int, str, datetime], int] = {}
    for k, feed, minuto in faltan:
        if (suyo := medidos.get((feed, minuto))) is not None:
            volumenes[k][feed, minuto] = suyo
        else:
            horas.setdefault((k, feed, align_down(minuto, 60 * MINUTO)), len(horas))
    if horas:
        pedidas = []
        for (k, feed, hora), pedido in horas.items():
            dia = sesiones[k]["sesion"]
            desde_el_inicio = hora - session_bounds(dia)[0]
            pedidas += [(pedido, feed == "spot_trades", session_bounds(dia - timedelta(days=atras))[0] + desde_el_inicio)
                        for atras in range(SESIONES_DE_LA_HORA)]
        maximos = {fila["pedido"]: fila["usd"] for fila in await conn.fetch(
            MAXIMO_DE_LAS_HORAS_SQL, symbol, activo, [p for p, _, _ in pedidas], [v for _, v, _ in pedidas], [h for _, _, h in pedidas])}
        for k, feed, minuto in faltan:
            if (feed, minuto) not in volumenes[k]:
                volumenes[k][feed, minuto] = (maximos.get(horas[k, feed, align_down(minuto, 60 * MINUTO)]), None)
    return volumenes


def lo_que_mueven(volumenes: list[float], movido2: float, medio: float, medio2: float) -> float:
    """Cuanto mueven, en desviacion tipica, unos minutos de estos volumenes.

    ``movido2`` es la media del cuadrado de lo que movio un minuto de ese dia, y ``medio`` y ``medio2`` las medias de su volumen
    y del cuadrado de su volumen. Un minuto fuerte mueve en proporcion a su volumen y uno flojo con su raiz: vale la mayor de
    las dos. Son independientes: suman en cuadratura. Medido con minutos de 2020 a 2026: con el minuto medio en vez del suyo, al
    faltar el mas fuerte del dia el margen contenia del 84 al 87 % de los sorteos; asi, mas del 99 %.
    """
    return math.sqrt(movido2 * sum(max(usd * usd / medio2, usd / medio) for usd in volumenes))


def _margen(volumenes: list[tuple[float | None, int | None]], mia: asyncpg.Record, otra: asyncpg.Record) -> float | None:
    """El margen de unos minutos que faltan en una pata, con las sumas de las dos patas en esa sesion. None si no se sabe."""
    # el que esta en la otra pata sale de su media: en la mia no esta, y la media tiene que ser la de los mismos minutos
    fuera = [usd for usd, puesto in volumenes if usd is not None and puesto is not None]
    pesan = [usd for usd, _ in volumenes if usd is not None]
    quedan = otra["minutos"] - len(fuera)
    if not mia["minutos"] or quedan <= 0 or len(pesan) < len(volumenes) or (medio := (otra["volumen"] - sum(fuera)) / quedan) <= 0:
        return None
    medio2 = max(medio * medio, (otra["volumen2"] - sum(usd * usd for usd in fuera)) / quedan)
    return DESVIACIONES_DEL_MARGEN * lo_que_mueven(pesan, mia["movido2"] / mia["minutos"], medio, medio2)


async def _pone_margenes(conn: asyncpg.Connection, symbol: str, activo: str, sesiones: list[dict[str, Any]]) -> None:
    """Cuanto pueden mover los minutos que faltan el CVD spot (USD) y el cierre (tanto por uno) de cada sesion, y cuantos de
    ellos estaban entre los 5 de mas volumen de su hora.

    Dos desviaciones tipicas, con el volumen de cada minuto. El que solo dice la cuenta no tiene sitio: pesa como el mas fuerte
    de ese dia. El cierre es el de la ultima vela: solo se mueve si faltan las del final.
    """
    nuevas = []
    for suya in sesiones:
        # el margen mira esa hora en las sesiones de antes, y la hora de las 09:30 es tambien de la siguiente: si se rellena una de
        # ellas, se mide otra vez
        suya["huella"] = tuple(suya["huellas"].get(suya["sesion"].toordinal() - k) for k in range(-1, SESIONES_DE_LA_HORA))
        if (sabido := _recordado("margen", symbol, suya, suya["huella"])) is None:
            nuevas.append(suya)
        else:
            suya["margen"], suya["fuertes"] = sabido
    if not nuevas:
        return
    del_dia: list[dict[str, asyncpg.Record]] = [{} for _ in nuevas]
    pedidos = [(k, feed, suya["ventana"]) for k, suya in enumerate(nuevas) for feed in PATAS_DE_LA_LECTURA]
    for fila in await conn.fetch(CONTADO_DE_SESION_SQL, activo, *(_de_un_feed(pedidos, "spot_trades") or ())):
        del_dia[fila["n"]]["spot_trades"] = fila
    for fila in await conn.fetch(VELAS_DE_SESION_SQL, symbol, *(_de_un_feed(pedidos, "ohlcv_1min") or ())):
        del_dia[fila["n"]]["ohlcv_1min"] = fila
    for suya, dia, volumenes in zip(nuevas, del_dia, await _volumenes(conn, symbol, activo, nuevas), strict=True):
        spot, velas, margen = dia["spot_trades"], dia["ohlcv_1min"], {}
        if suya["por_feed"]["spot_trades"] > 0:
            suyos = [volumenes["spot_trades", minuto] for minuto in sorted(suya["donde"]["spot_trades"])]
            suyos += [(velas["maximo"], None)] * (suya["por_feed"]["spot_trades"] - len(suyos))
            margen["cvd_spot_usd"] = _margen(suyos, spot, velas)
        if suya["por_feed"]["ohlcv_1min"] > 0:
            finales, minuto = [], suya["ventana"][1] - MINUTO
            while velas["ultima"] and minuto >= suya["ventana"][0] and (
                minuto in suya["donde"]["ohlcv_1min"] or minuto > velas["ultima"]
            ):
                finales.append(volumenes.get(("ohlcv_1min", minuto), (spot["maximo"], None)))
                minuto -= MINUTO
            if finales or not velas["ultima"]:
                margen["price_close"] = _margen(finales, velas, spot)
        fuertes = {m for (_, m), (_, puesto) in volumenes.items() if puesto is not None and puesto <= MINUTOS_FUERTES_DE_LA_HORA}
        suya["margen"], suya["fuertes"] = margen, len(fuertes)
        if None not in margen.values():  # lo que no se pudo medir se intenta otra vez
            _recuerda("margen", symbol, suya, suya["huella"], (margen, len(fuertes)))
