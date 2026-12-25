from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.cutoffs import OHLCV_1M_REFRESH_LOOKBACK_SECONDS
from app.data_gaps import GapRequirement, blocking_requirement_keys

OUTCOME_HORIZONS_MINUTES = (1, 3, 5, 15, 30, 60, 120, 240)
# LA REGLA DEL RESULTADO, POR VERSION. Fin, maximo y minimo salen en las dos de las mismas velas de Binance; cambia
# de donde PARTE el resultado:
#   1  signal_observation.reference_price: el ultimo cruce de CUALQUIERA de los dos mercados (el de Bybit en el
#      22-32 % de las filas), de unos 7 s antes. Un hueco entre mercados se apuntaba como ganancia de la senal.
#   2  el punto medio del libro de Binance congelado con la misma observacion (signal_execution_snapshot.mid_px).
#      Sin libro valido de Binance el resultado es NO EVALUABLE y dice por que: ningun otro precio lo sustituye.
# Una fila se termina SIEMPRE con la regla de la version que lleva escrita, no con la vigente. Las filas de la
# version 1 no se tocan; su resultado con la regla 2 se CALCULA al leer, en un solo sitio: outcome_rows_sql.
OUTCOME_VERSION = 2
SUPPORTED_OUTCOME_VERSIONS = (1, 2)
# El mercado del que sale end_price: ohlcv solo guarda velas de un minuto de los contratos de Binance.
OUTCOME_PRICE_EXCHANGE = "binance"
# ohlcv-history is re-fetched/upserted for the previous 40 minutes. Final
# outcome rows are immutable, so settle only after that source revision
# window has closed, plus the existing 2-minute ingest-delivery buffer.
OUTCOME_SETTLEMENT_LAG = timedelta(
    seconds=OHLCV_1M_REFRESH_LOOKBACK_SECONDS, minutes=2
)
MISSING_DATA_FINAL_GRACE = timedelta(days=7)
MISSING_DATA_RETRY = timedelta(minutes=15)
DEFAULT_BATCH_LIMIT = 128
# Z3-01: por encima de este tanto por ciento de resultados vencidos al corte y no conocidos entonces (FUERA), el
# periodo no se presenta como limpio. Es un CONVENIO: aqui no hay filas de signal_outcome con que medirlo. La escala
# que lo situa: vencen 24 resultados por minuto (3 simbolos x 8 horizontes), asi que un minuto de retraso al corte
# deja fuera 1 de cada 10.080 de un descubrimiento de 7 dias (0,01 %), y pasar del 10 % exige unas 17 h paradas.
MAX_OUTSIDE_CUTOFF_PCT = 10.0


@dataclass(frozen=True, slots=True)
class OutcomeWindow:
    start: datetime
    end: datetime
    due_at: datetime
    horizon_minutes: int
    start_delay_seconds: float


@dataclass(frozen=True, slots=True)
class PathMetrics:
    end_price: float
    max_high: float
    min_low: float
    market_return_pct: float
    up_excursion_pct: float
    down_excursion_pct: float
    directional_return_pct: float | None
    mfe_pct: float | None
    mae_pct: float | None


@dataclass(frozen=True, slots=True)
class MaterializationResult:
    selected: int = 0
    evaluated: int = 0
    finalized_not_evaluable: int = 0
    deferred: int = 0


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _finite_positive(value: object) -> float | None:
    try:
        if value is None:
            return None
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) and parsed > 0 else None


def require_outcome_version(version: int) -> int:
    """La version pedida, o error si no existe: pedir una que no existe no puede leerse como «sin muestra»."""

    if version not in SUPPORTED_OUTCOME_VERSIONS:
        raise ValueError(
            f"no existe la version {version} del resultado de una senal; existen {list(SUPPORTED_OUTCOME_VERSIONS)}"
        )
    return version


# Por que el libro del mercado propio no da precio de partida, o NULL si lo da. `libro` es la fila de Binance de
# signal_execution_snapshot. 'valid' ya exige, al congelarla, menos de REALTIME_STALE_SECONDS (30 s) de edad, los dos
# lados presentes y ordenados y que no esten cruzados; lo que no lo cumple trae ahi su estado y su motivo. Lo usan el
# materializador (al terminar una fila de la version 2) y outcome_rows_sql (al calcular una de la version 1).
_OWN_BOOK_REASON_SQL = """CASE
            WHEN libro.observation_id IS NULL THEN 'own_market_book_missing'
            WHEN libro.status='valid' AND libro.mid_px > 0 THEN NULL
            ELSE left('own_market_book_' || libro.status || COALESCE(':' || libro.reason, ''), 120)
          END"""


def outcome_rows_sql(version: int) -> str:
    """EL SITIO UNICO del que un lector saca los resultados de UNA version: una subconsulta que va donde iria
    ``signal_outcome`` en su FROM, con las mismas columnas y dos mas:

      stored_outcome_version  la version con que la fila esta GUARDADA;
      computed                true si no es la pedida, o sea, si el resultado esta CALCULADO aqui y no guardado.

    Version 1: las filas guardadas con la 1, tal cual (las de la 2 no se deshacen: no salen).
    Version 2: las guardadas con la 2, tal cual, y las guardadas con la 1 recalculadas desde el punto medio de su
    libro de Binance con su mismo end_price, max_high y min_low. Una de la 1 sin libro valido sale 'not_evaluable'
    con el motivo que le daria el materializador; una pendiente sigue pendiente; una que ya era no evaluable lo sigue
    siendo con su motivo (no guarda precios con que calcular). No escribe nada.
    """

    require_outcome_version(version)
    if version == 1:
        return """(
          SELECT sto.*,sto.outcome_version AS stored_outcome_version,false AS computed
          FROM signal_outcome AS sto
          WHERE sto.outcome_version=1
        )"""
    # Los precios de una fila que no se puede evaluar van a NULL uno a uno: GREATEST(0, NULL) es 0, y un dato que
    # falta no es un cero.
    return f"""(
          SELECT
            sto.outcome_id,sto.observation_id,sto.horizon_minutes,
            sto.window_start,sto.window_end,sto.due_at,sto.finalized_at,
            2::smallint AS outcome_version,
            sto.outcome_version AS stored_outcome_version,
            sto.outcome_version<>2 AS computed,
            CASE WHEN falta.motivo IS NULL THEN sto.status ELSE 'not_evaluable' END AS status,
            COALESCE(falta.motivo,sto.final_reason) AS final_reason,
            parte.precio AS entry_reference_price,
            CASE WHEN parte.precio IS NOT NULL THEN sto.end_price END AS end_price,
            CASE WHEN parte.precio IS NOT NULL THEN sto.max_high END AS max_high,
            CASE WHEN parte.precio IS NOT NULL THEN sto.min_low END AS min_low,
            ret.mercado AS market_return_pct,
            ret.sube AS up_excursion_pct,
            ret.baja AS down_excursion_pct,
            CASE
              WHEN sto.outcome_version=2 THEN sto.directional_return_pct
              WHEN sob.direction='long' THEN ret.mercado
              WHEN sob.direction='short' THEN -ret.mercado
            END AS directional_return_pct,
            CASE
              WHEN sto.outcome_version=2 THEN sto.mfe_pct
              WHEN parte.precio IS NULL THEN NULL
              WHEN sob.direction='long' THEN GREATEST(0::float8,ret.sube)
              WHEN sob.direction='short' THEN GREATEST(0::float8,-ret.baja)
            END AS mfe_pct,
            CASE
              WHEN sto.outcome_version=2 THEN sto.mae_pct
              WHEN parte.precio IS NULL THEN NULL
              WHEN sob.direction='long' THEN GREATEST(0::float8,-ret.baja)
              WHEN sob.direction='short' THEN GREATEST(0::float8,ret.sube)
            END AS mae_pct
          FROM signal_outcome AS sto
          JOIN signal_observation AS sob
            ON sob.observation_id=sto.observation_id
          LEFT JOIN signal_execution_snapshot AS libro
            ON libro.observation_id=sto.observation_id
           AND libro.exchange='{OUTCOME_PRICE_EXCHANGE}'
           AND sto.outcome_version=1
          CROSS JOIN LATERAL (
            SELECT CASE WHEN sto.outcome_version=1 AND sto.status='evaluated' THEN {_OWN_BOOK_REASON_SQL} END
              AS motivo
          ) AS falta
          CROSS JOIN LATERAL (
            SELECT CASE
              WHEN sto.outcome_version=2 THEN sto.entry_reference_price
              WHEN sto.status='evaluated' AND falta.motivo IS NULL THEN libro.mid_px
            END AS precio
          ) AS parte
          CROSS JOIN LATERAL (
            SELECT
              CASE WHEN sto.outcome_version=2 THEN sto.market_return_pct
                ELSE (sto.end_price-parte.precio)/parte.precio*100.0 END AS mercado,
              CASE WHEN sto.outcome_version=2 THEN sto.up_excursion_pct
                ELSE (sto.max_high-parte.precio)/parte.precio*100.0 END AS sube,
              CASE WHEN sto.outcome_version=2 THEN sto.down_excursion_pct
                ELSE (sto.min_low-parte.precio)/parte.precio*100.0 END AS baja
          ) AS ret
          WHERE sto.outcome_version IN (1,2)
        )"""


def mature_outcome_rule_text(version: int, *, rows: int, computed: int) -> str:
    """La regla de madurez de un informe y, si parte de la version 2, cuantas filas estan guardadas con ella y
    cuantas se han CALCULADO al leer sobre filas de la version 1. Va dentro de un texto que el informe ya traia."""

    rule = "signal_outcome.due_at <= generated_at"
    if version == 1:
        return rule
    return (
        f"{rule}. Resultado version {version} (parte del punto medio de Binance congelado con la observacion): "
        f"{rows} filas, {rows - computed} guardadas con esa version y {computed} calculadas al leer sobre filas "
        "guardadas con la version 1; las que no tienen libro valido de Binance cuentan como no evaluables"
    )


def outcome_window(observed_at: datetime, horizon_minutes: int) -> OutcomeWindow:
    if horizon_minutes not in OUTCOME_HORIZONS_MINUTES:
        raise ValueError("unsupported signal outcome horizon")
    observed_at = _aware_utc(observed_at)
    minute_floor = observed_at.replace(second=0, microsecond=0)
    start = minute_floor + timedelta(minutes=1)
    end = start + timedelta(minutes=horizon_minutes)
    return OutcomeWindow(
        start=start,
        end=end,
        due_at=end + OUTCOME_SETTLEMENT_LAG,
        horizon_minutes=horizon_minutes,
        start_delay_seconds=(start - observed_at).total_seconds(),
    )


def outside_cutoff_excess(counters: dict[str, Any]) -> bool:
    """Z3-01: True si, de lo vencido al corte, lo que quedo FUERA pasa del limite (el 10 % justo no pasa)."""

    outside = int(counters.get("outside_cutoff_outcome_rows") or 0)
    matured = int(counters.get("knowledge_eligible_outcome_rows") or 0)
    return outside * 100.0 > MAX_OUTSIDE_CUTOFF_PCT * matured


def other_outcome_rule_rows(rows: Sequence[dict[str, Any]], version: int) -> int:
    """Cuantos resultados que EXISTEN estan guardados con otra version de la regla (los que faltan no cuentan)."""

    return sum(1 for row in rows if row["status"] is not None and row["outcome_version"] != version)


def outcome_rule_change_text(rows: Sequence[dict[str, Any]], version: int) -> str | None:
    """Lo que un estudio dice, en palabras, de un periodo con resultados de otra version que la que congelo; None si
    no los hay."""

    otros = other_outcome_rule_rows(rows, version)
    if not otros:
        return None
    versiones = sorted(
        {int(row["outcome_version"]) for row in rows if row["status"] is not None} - {version}
    )
    return (
        f"el periodo cruza el cambio de la regla del resultado: {otros} de sus {len(rows)} resultados estan guardados "
        f"con la version {', '.join(map(str, versiones))} y el manifiesto congelo la {version}. No se mezclan ni se "
        f"recalculan, asi que este periodo no da veredicto; los que tienen todos sus resultados de la version {version} "
        "se evaluan como siempre. Lo posterior al cambio se estudia con un manifiesto nuevo (spec 5)"
    )


def expected_bar_timestamps(start: datetime, horizon_minutes: int) -> tuple[datetime, ...]:
    start = _aware_utc(start)
    if horizon_minutes not in OUTCOME_HORIZONS_MINUTES:
        raise ValueError("unsupported signal outcome horizon")
    return tuple(start + timedelta(minutes=i) for i in range(horizon_minutes))


def compute_path_metrics(
    entry_price: float,
    direction: str,
    bars: Sequence[dict[str, Any] | asyncpg.Record],
) -> PathMetrics:
    entry = _finite_positive(entry_price)
    if entry is None:
        raise ValueError("entry price must be finite and positive")
    if not bars:
        raise ValueError("outcome path requires at least one bar")

    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    for bar in bars:
        high = _finite_positive(bar["high"])
        low = _finite_positive(bar["low"])
        close = _finite_positive(bar["close"])
        if high is None or low is None or close is None or high < low:
            raise ValueError("invalid OHLCV outcome bar")
        highs.append(high)
        lows.append(low)
        closes.append(close)

    end_price = closes[-1]
    max_high = max(highs)
    min_low = min(lows)
    market_return = (end_price - entry) / entry * 100.0
    up_excursion = (max_high - entry) / entry * 100.0
    down_excursion = (min_low - entry) / entry * 100.0

    if direction == "long":
        directional_return = market_return
        mfe = max(0.0, up_excursion)
        mae = max(0.0, -down_excursion)
    elif direction == "short":
        directional_return = -market_return
        mfe = max(0.0, -down_excursion)
        mae = max(0.0, up_excursion)
    elif direction in {"neutral", "unavailable"}:
        directional_return = None
        mfe = None
        mae = None
    else:
        raise ValueError(f"unsupported signal direction: {direction}")

    return PathMetrics(
        end_price=end_price,
        max_high=max_high,
        min_low=min_low,
        market_return_pct=market_return,
        up_excursion_pct=up_excursion,
        down_excursion_pct=down_excursion,
        directional_return_pct=directional_return,
        mfe_pct=mfe,
        mae_pct=mae,
    )


async def schedule_signal_outcomes(
    conn: asyncpg.Connection,
    observation_id: int,
    observed_at: datetime,
) -> int:
    """Create all deterministic pending horizon jobs idempotently."""

    if observation_id <= 0:
        raise ValueError("observation_id must be positive")
    inserted = 0
    for horizon in OUTCOME_HORIZONS_MINUTES:
        window = outcome_window(observed_at, horizon)
        row = await conn.fetchrow(
            """
            INSERT INTO signal_outcome(
              observation_id,horizon_minutes,window_start,window_end,due_at,
              next_attempt_at,path_start_delay_seconds,bars_expected,outcome_version
            ) VALUES($1,$2,$3,$4,$5,$5,$6,$2,$7)
            ON CONFLICT(observation_id,horizon_minutes) DO NOTHING
            RETURNING outcome_id
            """,
            observation_id,
            horizon,
            window.start,
            window.end,
            window.due_at,
            window.start_delay_seconds,
            OUTCOME_VERSION,
        )
        if row is not None:
            inserted += 1
    return inserted


async def _finalize_not_evaluable(
    conn: asyncpg.Connection,
    outcome_id: int,
    *,
    now: datetime,
    reason: str,
    bars_found: int,
) -> bool:
    result = await conn.execute(
        """
        UPDATE signal_outcome
        SET status='not_evaluable',
            attempts=attempts+1,
            last_attempt_at=$2,
            finalized_at=$2,
            bars_found=$3,
            final_reason=$4,
            next_attempt_at=$2
        WHERE outcome_id=$1 AND status='pending'
        """,
        outcome_id,
        now,
        bars_found,
        reason[:120],
    )
    return result.endswith("1")


async def _defer_missing_path(
    conn: asyncpg.Connection,
    outcome_id: int,
    *,
    now: datetime,
    bars_found: int,
) -> bool:
    result = await conn.execute(
        """
        UPDATE signal_outcome
        SET attempts=attempts+1,
            last_attempt_at=$2,
            bars_found=$3,
            next_attempt_at=$2::timestamptz + $4::interval
        WHERE outcome_id=$1 AND status='pending'
        """,
        outcome_id,
        now,
        bars_found,
        MISSING_DATA_RETRY,
    )
    return result.endswith("1")


async def _finalize_evaluated(
    conn: asyncpg.Connection,
    outcome_id: int,
    *,
    now: datetime,
    entry_price: float,
    bars_found: int,
    metrics: PathMetrics,
) -> bool:
    result = await conn.execute(
        """
        UPDATE signal_outcome
        SET status='evaluated',
            attempts=attempts+1,
            last_attempt_at=$2,
            finalized_at=$2,
            bars_found=$3,
            entry_reference_price=$4,
            end_price=$5,
            max_high=$6,
            min_low=$7,
            market_return_pct=$8,
            up_excursion_pct=$9,
            down_excursion_pct=$10,
            directional_return_pct=$11,
            mfe_pct=$12,
            mae_pct=$13,
            final_reason=NULL,
            next_attempt_at=$2
        WHERE outcome_id=$1 AND status='pending'
        """,
        outcome_id,
        now,
        bars_found,
        entry_price,
        metrics.end_price,
        metrics.max_high,
        metrics.min_low,
        metrics.market_return_pct,
        metrics.up_excursion_pct,
        metrics.down_excursion_pct,
        metrics.directional_return_pct,
        metrics.mfe_pct,
        metrics.mae_pct,
    )
    return result.endswith("1")


async def materialize_due_signal_outcomes(
    conn: asyncpg.Connection,
    *,
    limit: int = DEFAULT_BATCH_LIMIT,
) -> MaterializationResult:
    """Finalize a bounded batch from exact closed 1-minute futures bars.

    Missing bars are never interpolated/zero-filled. They remain pending for
    seven days so delayed exact ingest/recovery can complete the path.

    Cada fila se termina con la regla de SU outcome_version: las de la version 1 que quedaron pendientes al
    cambiar el codigo parten de reference_price, como todas las suyas. Una version que este codigo no conoce no
    se toca: sigue pendiente, sin tapar a las demas.

    The batch is taken in next_attempt_at order (signal_outcome_due_idx), so a
    deferred outcome goes to the back of the queue: after an outage, thousands
    of incomplete paths re-qualify every MISSING_DATA_RETRY and, ordered by
    due_at, they starved every later outcome (V-01).
    """

    if limit <= 0 or limit > 10_000:
        raise ValueError("outcome batch limit must be between 1 and 10000")

    now = await conn.fetchval("SELECT clock_timestamp()")
    if not isinstance(now, datetime):
        raise RuntimeError("PostgreSQL did not return a timestamp")
    now = _aware_utc(now)

    jobs = await conn.fetch(
        f"""
        SELECT
          out.outcome_id,out.horizon_minutes,out.window_start,out.window_end,
          out.due_at,out.bars_expected,
          obs.symbol,obs.direction,
          CASE
            WHEN out.outcome_version=1 THEN obs.reference_price
            WHEN falta.motivo IS NULL THEN libro.mid_px
          END AS entry_price,
          CASE WHEN out.outcome_version=1 THEN 'missing_reference_price' ELSE falta.motivo END AS no_entry_reason
        FROM signal_outcome AS out
        JOIN signal_observation AS obs
          ON obs.observation_id=out.observation_id
        LEFT JOIN signal_execution_snapshot AS libro
          ON libro.observation_id=out.observation_id
         AND libro.exchange=$3
        CROSS JOIN LATERAL (SELECT {_OWN_BOOK_REASON_SQL} AS motivo) AS falta
        WHERE out.status='pending'
          AND out.outcome_version=ANY($4::smallint[])
          AND out.due_at <= $1
          AND out.next_attempt_at <= $1
        ORDER BY out.next_attempt_at,out.due_at,out.outcome_id
        FOR UPDATE OF out SKIP LOCKED
        LIMIT $2
        """,
        now,
        limit,
        OUTCOME_PRICE_EXCHANGE,
        list(SUPPORTED_OUTCOME_VERSIONS),
    )

    evaluated = 0
    finalized_not_evaluable = 0
    deferred = 0

    for job in jobs:
        outcome_id = int(job["outcome_id"])
        horizon = int(job["horizon_minutes"])
        start = _aware_utc(job["window_start"])
        end = _aware_utc(job["window_end"])
        due_at = _aware_utc(job["due_at"])
        bars_expected = int(job["bars_expected"])
        direction = str(job["direction"])
        entry = _finite_positive(job["entry_price"])

        if horizon != bars_expected:
            raise RuntimeError("signal_outcome horizon/bars_expected invariant violated")

        if entry is None:
            if await _finalize_not_evaluable(
                conn,
                outcome_id,
                now=now,
                reason=str(job["no_entry_reason"] or "missing_entry_price"),
                bars_found=0,
            ):
                finalized_not_evaluable += 1
            continue

        bars = await conn.fetch(
            """
            SELECT ts,high,low,close
            FROM ohlcv
            WHERE symbol=$1
              AND interval='1min'
              AND ts >= $2
              AND ts < $3
            ORDER BY ts
            """,
            str(job["symbol"]),
            start,
            end,
        )

        actual_ts = tuple(_aware_utc(row["ts"]) for row in bars)
        expected_ts = expected_bar_timestamps(start, horizon)
        exact_path = len(bars) == horizon and actual_ts == expected_ts

        blocked = bool(
            await blocking_requirement_keys(
                conn,
                [
                    GapRequirement(
                        key=f"outcome:{outcome_id}",
                        feed="ohlcv_1min",
                        exchange=OUTCOME_PRICE_EXCHANGE,
                        market="perpetual",
                        symbol=str(job["symbol"]),
                        start=start,
                        end=end,
                    )
                ],
            )
        )

        if blocked or not exact_path:
            reason = (
                "blocking_ohlcv_gap_after_grace"
                if blocked
                else "incomplete_exact_ohlcv_path_after_grace"
            )
            if now >= due_at + MISSING_DATA_FINAL_GRACE:
                if await _finalize_not_evaluable(
                    conn,
                    outcome_id,
                    now=now,
                    reason=reason,
                    bars_found=len(bars),
                ):
                    finalized_not_evaluable += 1
            else:
                if await _defer_missing_path(
                    conn,
                    outcome_id,
                    now=now,
                    bars_found=len(bars),
                ):
                    deferred += 1
            continue

        metrics = compute_path_metrics(entry, direction, bars)
        if await _finalize_evaluated(
            conn,
            outcome_id,
            now=now,
            entry_price=entry,
            bars_found=len(bars),
            metrics=metrics,
        ):
            evaluated += 1

    return MaterializationResult(
        selected=len(jobs),
        evaluated=evaluated,
        finalized_not_evaluable=finalized_not_evaluable,
        deferred=deferred,
    )
