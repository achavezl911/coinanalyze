from __future__ import annotations

import json
import logging
import math
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol

import asyncpg

from app.datos import data_gap as DG

LOGGER = logging.getLogger(__name__)

GapStatus = Literal["unresolved", "recovered", "unrecoverable"]
FeedClass = Literal["cadence", "event_stream"]
EvidenceType = Literal[
    "missing_interval",
    "queue_full",
    "disconnect",
    "sequence_discontinuity",
    "collector_outage",
    "source_failure",
]

BLOCKING_GAP_STATUSES = frozenset({"unresolved", "unrecoverable"})
EVENT_LOSS_EVIDENCE = frozenset(
    {
        "queue_full",
        "disconnect",
        "sequence_discontinuity",
        "collector_outage",
        "source_failure",
    }
)

# Motivo de archivado que afirma algo sobre EL DATO, no sobre nuestra herramienta. La
# diferencia no es de estilo: "no exact historical source available" (_mark_unrecoverable)
# dice que NOSOTROS no sabemos ir a buscarlo, y eso no cierra nada, solo lo esconde.
# Esto otro dice que el bucket no existe en la fuente, y ademas solo se escribe cuando
# la respuesta de la fuente lo cubria y lo salto. Es una comprobacion, no un default.
SOURCE_ABSENCE_REASON = (
    "source does not publish this bucket: absent from a source response covering it"
)

# Y el motivo de NO archivar: una serie de cadencia sin adaptador registrado (H-02).
NO_CADENCE_ADAPTER_REASON = (
    "refused: no recovery adapter registered for this cadence series; not archived"
)

# OTRO hecho distinto, y por eso otro motivo: aqui la fuente no se salta un bucket,
# es que ya no sirve esa ventana entera. Medido el 2026-08-25: long_short_ratio 5min
# se sirve hasta 200 h atras y ni un bucket mas. La trampa es que "ya no lo sirve" y
# "esta caida" devuelven las dos lo mismo -vacio-, asi que archivar por respuesta
# vacia a secas convertiria una caida del proveedor en un barrido silencioso del
# atraso. Por eso hace falta un CONTROL reciente que SI devuelva serie.
PROVIDER_HORIZON_REASON = (
    "source no longer serves this window: it came back empty while a recent control "
    "window returned data"
)


def _aware_utc(value: datetime, name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(UTC)


def _validated_window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    start = _aware_utc(start, "start")
    end = _aware_utc(end, "end")
    if start >= end:
        raise ValueError("gap and metric windows must satisfy start < end")
    return start, end


@dataclass(frozen=True, slots=True)
class GapRequirement:
    """One exact source required by a metric over a half-open ``[start,end)`` window."""

    key: str
    feed: str
    exchange: str
    market: str
    symbol: str
    start: datetime
    end: datetime

    def normalized(self) -> GapRequirement:
        start, end = _validated_window(self.start, self.end)
        if not all((self.key, self.feed, self.exchange, self.market, self.symbol)):
            raise ValueError("gap requirement identity fields cannot be empty")
        return GapRequirement(
            self.key,
            self.feed,
            self.exchange,
            self.market,
            self.symbol,
            start,
            end,
        )


# Que fila de data_gap BLOQUEA. Un padre cerrado por close_partitioned_gap NO: sus hijos
# lo teselan entero (K04 lo re-deriva) y bloquean por si solos lo que de verdad falta.
# Si el padre siguiera bloqueando, partirlo no destaparia nunca los hijos recuperados
# (recupera-r1, apagon del 2026-11-16: 19978 min con precio tapados por padres de 34 h).
BLOQUEA_SQL = (
    "(status = 'unresolved' OR (status = 'unrecoverable' AND"
    " COALESCE(recovery_metadata->>'method', '') <> 'partitioned_by_source_coverage'))"
)


async def blocking_requirement_keys(
    conn: asyncpg.Connection,
    requirements: Sequence[GapRequirement],
) -> set[str]:
    """Return requirements overlapped by unresolved or unrecoverable gaps.

    Both the stored gap and requested metric window are half-open. Therefore
    ``gap.start_ts < window.end AND gap.end_ts > window.start`` is the only overlap
    predicate used by the application. Recovered gaps never block evaluation.
    """
    normalized = [item.normalized() for item in requirements]
    if not normalized:
        return set()
    rows = await conn.fetch(
        f"""
        WITH required(key,feed,exchange,market,symbol,start_ts,end_ts) AS (
          SELECT * FROM unnest(
            $1::text[], $2::text[], $3::text[], $4::text[], $5::text[],
            $6::timestamptz[], $7::timestamptz[]
          )
        )
        SELECT DISTINCT required.key
        FROM required
        JOIN data_gap AS gap
          ON gap.feed=required.feed
         AND gap.exchange=required.exchange
         AND gap.market=required.market
         AND gap.symbol=required.symbol
         AND gap.start_ts < required.end_ts
         AND gap.end_ts > required.start_ts
        WHERE {BLOQUEA_SQL}
        """,  # noqa: S608 -- BLOQUEA_SQL es una constante del modulo, no entrada
        [item.key for item in normalized],
        [item.feed for item in normalized],
        [item.exchange for item in normalized],
        [item.market for item in normalized],
        [item.symbol for item in normalized],
        [item.start for item in normalized],
        [item.end for item in normalized],
    )
    return {str(row["key"]) for row in rows}


# --- LO QUE EL SISTEMA YA SABE, DICHO EN VOZ ALTA -------------------------------
# blocking_requirement_keys responde "si o no" y con eso basta para poner un valor a
# null (K02). No basta para DECLARAR el hueco: para eso hay que devolver la ventana,
# su estado y de donde salio. Y hay una trampa medida el 2026-08-25 contra 140: el
# hueco NO esta guardado como una ventana. El del 2026-08-14 en ohlcv_1min de BTC son
# 86 FILAS ANIDADAS (16:47->18:13, 16:48->18:13, 16:49->18:13 ... todas acabando en el
# mismo punto), una por cada minuto que el barrido volvio a echar en falta. Devolverlas
# tal cual seria un bloque ilegible que ademas sugiere 86 incidentes donde hubo uno.
# Por eso se FUNDEN en islas. Se funden dentro de la misma identidad y el mismo estado
# -(feed, exchange, market, symbol, status)- y nunca entre estados distintos: que un
# tramo sea irrecuperable y el de al lado siga pendiente son dos hechos, no uno.
# Se conserva `declarations` para no perder cuantas filas lo sostienen.
GAP_ISLANDS_SQL = f"""
WITH solapan AS (
  SELECT feed, exchange, market, symbol, granularity, status,
         start_ts, end_ts, detection_source, resolution_reason
  FROM data_gap
  WHERE feed = $1 AND exchange = ANY($2::text[]) AND market = $3 AND symbol = $4
    AND {BLOQUEA_SQL}
    AND start_ts < $6 AND end_ts > $5
), marcado AS (
  SELECT *, CASE WHEN start_ts <= MAX(end_ts) OVER (
              PARTITION BY feed, exchange, market, symbol, status
              ORDER BY start_ts, end_ts
              ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
            THEN 0 ELSE 1 END AS abre_isla
  FROM solapan
), islas AS (
  SELECT *, SUM(abre_isla) OVER (
              PARTITION BY feed, exchange, market, symbol, status
              ORDER BY start_ts, end_ts
              ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS isla
  FROM marcado
)
SELECT feed, exchange, market, symbol, status,
       MIN(start_ts) AS start_ts, MAX(end_ts) AS end_ts,
       MIN(granularity) AS granularity,
       COUNT(*)::int AS declarations,
       array_agg(DISTINCT detection_source) AS detection_sources,
       MIN(resolution_reason) AS resolution_reason
FROM islas
GROUP BY feed, exchange, market, symbol, status, isla
ORDER BY MIN(start_ts)
"""


async def declared_gap_windows(
    conn: asyncpg.Connection,
    *,
    feed: str,
    exchanges: Sequence[str],
    market: str,
    symbol: str,
    start: datetime,
    end: datetime,
) -> list[dict[str, Any]]:
    """Ventanas de hueco que BLOQUEAN dentro de ``[start,end)``, ya fundidas en islas.

    Solo 'unresolved' y 'unrecoverable', las mismas que bloquean una evaluacion: un
    hueco 'recovered' ya no le falta a nadie y anunciarlo seria ruido.
    """
    start, end = _validated_window(start, end)
    rows = await conn.fetch(GAP_ISLANDS_SQL, feed, list(exchanges), market, symbol, start, end)
    return [
        {
            "feed": row["feed"],
            "exchange": row["exchange"],
            "market": row["market"],
            "symbol": row["symbol"],
            "granularity": row["granularity"],
            "start": row["start_ts"].astimezone(UTC).isoformat(),
            "end": row["end_ts"].astimezone(UTC).isoformat(),
            "status": row["status"],
            "declarations": row["declarations"],
            "detection_sources": sorted(row["detection_sources"] or ()),
            "reason": row["resolution_reason"],
        }
        for row in rows
    ]


def align_down(moment: datetime, cadence: timedelta) -> datetime:
    """El ultimo bucket cerrado de ``cadence`` en o antes de ``moment``, sobre la epoca.

    Sin esto, una ventana que acaba en ``now()`` no tiene un numero entero de buckets y
    "esperados" seria una opinion. Es la misma rejilla que usa date_bin con origen
    1970-01-01, asi que la cuenta cuadra con lo que hay en la tabla.
    """
    moment = _aware_utc(moment, "moment")
    if cadence <= timedelta(0):
        raise ValueError("cadence must be positive")
    return moment - (moment - datetime(1970, 1, 1, tzinfo=UTC)) % cadence


def expected_buckets(start: datetime, end: datetime, cadence: timedelta) -> int:
    """Cuantos buckets de ``cadence`` caben en ``[start,end)``. Sin cadencia no hay cuenta."""
    start, end = _validated_window(start, end)
    if cadence <= timedelta(0):
        raise ValueError("cadence must be positive")
    return int((end - start) / cadence)


def coverage_entry(
    start: datetime,
    end: datetime,
    *,
    sources: Sequence[tuple[str, int, int]],
) -> dict[str, Any]:
    """La cobertura de UNA ventana agregada, con sus patas separadas.

    ``sources`` son tripletas (etiqueta, esperados, observados). expected_buckets y
    observed_buckets son la SUMA de las patas, porque un promedio que necesita dos
    fuentes no esta completo si le falta una: complete es la conjuncion, no la de la
    pata mas afortunada. `sources` queda dentro para poder decir CUAL fallo.

    Los observados que reciba tienen que ser BUCKETS DISTINTOS, no filas. No se recorta
    observados a esperados a proposito: si sale mayor, la cadencia declarada no es la
    que tiene la tabla, y taparlo con un min() convertiria ese fallo en un numero
    tranquilizador.
    """
    start, end = _validated_window(start, end)
    esperados = sum(item[1] for item in sources)
    observados = sum(item[2] for item in sources)
    return {
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "expected_buckets": esperados,
        "observed_buckets": observados,
        "complete": observados == esperados,
        "sources": {
            etiqueta: {"expected_buckets": esperados_i, "observed_buckets": obs_i}
            for etiqueta, esperados_i, obs_i in sources
        },
    }


async def record_data_gap(
    conn: asyncpg.Connection,
    *,
    feed: str,
    feed_class: FeedClass,
    exchange: str,
    market: str,
    symbol: str,
    granularity: str,
    start: datetime,
    end: datetime,
    evidence_type: EvidenceType,
    detection_reason: str,
    detection_source: str,
    expected_cadence: timedelta | None = None,
) -> int:
    """Persist one gap idempotently after validating cadence/event semantics."""
    start, end = _validated_window(start, end)
    identity = (feed, exchange, market, symbol, granularity)
    if not all(identity) or not detection_reason or not detection_source:
        raise ValueError("gap identity and detection metadata cannot be empty")
    if feed_class == "cadence":
        if evidence_type != "missing_interval":
            raise ValueError("cadence gaps require missing_interval evidence")
        if expected_cadence is None or expected_cadence <= timedelta(0):
            raise ValueError("cadence gaps require their real positive cadence")
    elif feed_class == "event_stream":
        if evidence_type not in EVENT_LOSS_EVIDENCE:
            raise ValueError("event-stream silence is not positive evidence of data loss")
        if expected_cadence is not None:
            raise ValueError("event streams cannot declare an invented cadence")
    else:
        raise ValueError(f"unsupported feed class: {feed_class}")
    gap_id = await DG.registra(
        conn,
        feed,
        feed_class,
        exchange,
        market,
        symbol,
        granularity,
        start,
        end,
        expected_cadence,
        evidence_type,
        detection_reason[:500],
        detection_source[:120],
    )
    return int(gap_id)


async def record_event_stream_loss(
    conn: asyncpg.Connection,
    *,
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    start: datetime,
    end: datetime,
    evidence_type: EvidenceType,
    detection_reason: str,
    detection_source: str,
) -> int:
    """Record positive event-loss evidence without deriving anything from silence."""
    return await record_data_gap(
        conn,
        feed=feed,
        feed_class="event_stream",
        exchange=exchange,
        market=market,
        symbol=symbol,
        granularity="event",
        start=start,
        end=end,
        evidence_type=evidence_type,
        detection_reason=detection_reason,
        detection_source=detection_source,
    )


def missing_cadence_windows(
    observations: Iterable[datetime],
    *,
    start: datetime,
    end: datetime,
    cadence: timedelta,
) -> list[tuple[datetime, datetime]]:
    """Collapse missing expected cadence buckets into half-open gap intervals.

    The caller must pass the feed's configured cadence. There is intentionally no
    universal default.
    """
    start, end = _validated_window(start, end)
    if cadence <= timedelta(0):
        raise ValueError("cadence must be positive")
    present = {_aware_utc(item, "observation") for item in observations}
    missing: list[datetime] = []
    expected = start
    while expected < end:
        if expected not in present:
            missing.append(expected)
        expected += cadence
    if not missing:
        return []
    windows: list[tuple[datetime, datetime]] = []
    gap_start = previous = missing[0]
    for item in missing[1:]:
        if item != previous + cadence:
            windows.append((gap_start, min(previous + cadence, end)))
            gap_start = item
        previous = item
    windows.append((gap_start, min(previous + cadence, end)))
    return windows


@dataclass(frozen=True, slots=True)
class CadenceCoverage:
    """Coverage proof for one exact cadence identity and half-open window."""

    start: datetime
    end: datetime
    cadence: timedelta
    expected_buckets: int
    observed_buckets: int
    missing_buckets: int
    missing_windows: tuple[tuple[datetime, datetime], ...]
    recovered_gaps: int
    # Cuantos huecos se archivaron como ausencia probada de la fuente en esta pasada.
    # Sin esto el repaso no puede decir lo que hizo, y un contador que no se incrementa
    # nunca es peor que no tenerlo: parece que no paso nada.
    archived_gaps: int = 0
    # Ventanas que NO se apuntaron porque otro detector ya las cubria entera. Se publica
    # por el mismo motivo que archived_gaps: un barrido que omite en silencio y otro que
    # no encuentra nada imprimen la misma linea, y son cosas distintas.
    omitted_gaps: int = 0

    @property
    def complete(self) -> bool:
        return self.missing_buckets == 0


async def _cubierto_por_otro_detector(
    conn: asyncpg.Connection,
    *,
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    granularity: str,
    start: datetime,
    end: datetime,
    detection_source: str,
) -> bool:
    """Ya hay una fila de OTRO detector que cubre esta ventana ENTERA, en cualquier estado.

    El estado da igual a proposito: unresolved, recovered y unrecoverable son tres formas
    de que el sistema HAYA VISTO el tramo, que es lo unico que decide si hace falta una
    fila mas. Y la cobertura tiene que ser completa: un solape parcial deja fuera buckets
    que seguirian mudos.
    """
    return bool(
        await conn.fetchval(
            """
            SELECT EXISTS (
              SELECT 1 FROM data_gap
              WHERE feed=$1 AND feed_class='cadence' AND exchange=$2 AND market=$3
                AND symbol=$4 AND granularity=$5 AND evidence_type='missing_interval'
                AND detection_source <> $6
                AND start_ts <= $7 AND end_ts >= $8
            )
            """,
            feed, exchange, market, symbol, granularity, detection_source, start, end,
        )
    )


_FILA_LEIDA = "SELECT id, status, recovered_by, recovered_at, recovery_attempts FROM data_gap"


async def _apunta_y_reabre(conn: asyncpg.Connection, leidas: dict[int, asyncpg.Record], **hueco: Any) -> int:
    """Apunta un tramo que falta y reabre su fila SOLO si sigue como la leyo el barrido (``leidas``, por id). Si entre medias
    la cerro nuestro relleno, reabrirla le borraba recovered_by: acababa en present_in_table y el proveedor pisaba el valor
    (AUD-L62, N2). La escritura de record_data_gap deja la fila cogida hasta el final de la transaccion: lo que se compara
    aqui es lo que se reabre."""
    async with conn.transaction():
        gap_id = await record_data_gap(conn, **hueco)
        ahora = await conn.fetchrow(f"{_FILA_LEIDA} WHERE id=$1", gap_id)  # noqa: S608 -- constante
        if ahora["status"] != "recovered" or ahora == leidas.get(gap_id):
            await DG.reabre(conn, gap_id)
        else:
            LOGGER.info("data_gap_cambiada_desde_la_lectura id=%d recovered_by=%s: no se reabre", gap_id, ahora["recovered_by"])
    return gap_id


async def reconcile_cadence_coverage(
    conn: asyncpg.Connection,
    *,
    observations: Iterable[datetime],
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    granularity: str,
    start: datetime,
    end: datetime,
    cadence: timedelta,
    detection_source: str,
    source_response_buckets: Iterable[datetime] | None = None,
    omitir_ya_declarados: bool = False,
    guardados: Iterable[datetime] = (),
) -> CadenceCoverage:
    """Record missing cadence and recover only when every expected bucket is proven.

    ``observations`` are explicit proof supplied by the caller. They may come from accepted
    rows in the current provider response or from canonical persisted storage. Event feeds
    are deliberately excluded: silence in an event feed is never missing-cadence evidence.

    ``source_response_buckets`` are the buckets the SOURCE returned, before we validated
    anything. They are not the same as ``observations``: the difference between the two is
    exactly the row we dropped ourselves, and that one is never the source's fault. Given
    them, a bucket the source skipped inside a span it did answer is archived as absent at
    the source; everything else stays unresolved. Absence in our own storage proves nothing
    about the source, so callers reading persisted rows pass nothing here.

    ``omitir_ya_declarados`` es para el BARRIDO ANCHO, y existe por una razon medida: el
    mismo tramo visto por dos detectores son DOS filas, porque detection_source esta dentro
    de la clave de conflicto de ``record_data_gap``. Un barrido que mire long_short_ratio
    -que ya tiene 371 filas de otro detector- escribiria 371 duplicadas, que es exactamente
    la patologia que K04 lleva midiendo. Con la bandera puesta, una ventana que OTRO
    detection_source ya cubre ENTERA no se vuelve a apuntar: lo que se juzga es si el
    sistema LLEGO A VER el hueco, y ya lo vio.
    SOLO se omite lo declarado por OTRO detector, nunca lo nuestro, porque la fila propia
    hay que volver a apuntarla para que corra el re-abrir de mas abajo: un tramo que se
    recupero y vuelve a faltar tiene que bloquear otra vez. Y SOLO si la cobertura es
    COMPLETA -start_ts <= inicio AND end_ts >= fin-: con un solape parcial se apunta, que
    duplicar de mas es un ruido visible y callar de menos es perdida muda otra vez.

    ``guardados`` son los buckets que la tabla YA tiene (OJO3-07), cuando ``observations`` es solo la respuesta de esta pasada.
    Lo guardado no nos falta aunque la respuesta se lo salte: ni se declara ni se reabre, y cierra lo que estuviera apuntado.
    La cobertura que se devuelve sigue siendo la de las observaciones, como con la captura propia.
    """
    start, end = _validated_window(start, end)
    if cadence <= timedelta(0):
        raise ValueError("cadence must be positive")
    if not all((feed, exchange, market, symbol, granularity, detection_source)):
        raise ValueError("cadence coverage identity cannot be empty")

    present: set[datetime] = set()
    for item in observations:
        normalized = _aware_utc(item, "observation")
        if start <= normalized < end:
            present.add(normalized)

    expected: list[datetime] = []
    cursor = start
    while cursor < end:
        expected.append(cursor)
        cursor += cadence
    expected_set = set(expected)
    missing_windows = tuple(
        missing_cadence_windows(present, start=start, end=end, cadence=cadence)
    )

    # Hasta donde llego la respuesta de la fuente. Solo lo que cae ESTRICTAMENTE dentro
    # de ese tramo esta probado como ausencia suya: si contesto antes del hueco y volvio
    # a contestar en cuanto acabo, lo salto ella. Silencio total, corte por delante o
    # respuesta truncada por detras no prueban nada, y ahi el hueco sigue siendo nuestro.
    returned: set[datetime] = set()
    for item in source_response_buckets or ():
        normalized = _aware_utc(item, "source response bucket")
        if start <= normalized < end:
            returned.add(normalized)
    first_returned = min(returned) if returned else None
    last_returned = max(returned) if returned else None
    # Filas que llegaron sin decir de que bucket eran (app.ingest.Devueltos, L5-R): el bucket que falta puede ser el suyo.
    ilegibles = getattr(source_response_buckets, "ilegibles", 0)

    # Un bucket que rellenamos con nuestra captura (L62) no nos falta aunque la respuesta siga sin traerlo: ni se vuelve a
    # apuntar ni se reabre su fila. La cobertura que se devuelve sigue siendo la de las observaciones: es lo que contesto
    # la fuente, y con ella se juzga su silencio.
    tenidos = present | {b for item in guardados if start <= (b := _aware_utc(item, "stored bucket")) < end}
    por_declarar = missing_windows if len(tenidos) == len(present) else tuple(
        missing_cadence_windows(tenidos, start=start, end=end, cadence=cadence))
    serie = next((s for s in (*SERIES_CAPTURA.values(), *SERIES_PUBLICAS.values())
                  if (s.feed, s.exchange, s.market, s.granularity) == (feed, exchange, market, granularity)), None)
    leidas: dict[int, asyncpg.Record] = {}
    if por_declarar and serie is not None:
        # Antes que los buckets propios: lo que se rellene despues de esta lectura, o sale en ellos o cambia su fila.
        leidas = {f["id"]: f for f in await conn.fetch(
            f"{_FILA_LEIDA} WHERE feed=$1 AND feed_class='cadence' AND exchange=$2 AND market=$3 AND symbol=$4"  # noqa: S608
            " AND granularity=$5 AND evidence_type='missing_interval' AND detection_source=$6 AND status='recovered'"
            " AND start_ts >= $7 AND end_ts <= $8",
            feed, exchange, market, symbol, granularity, detection_source, start, end)}
        propios = (await buckets_de_captura(conn, serie, [symbol], start, end)).get(symbol, set())
        if propios:
            tenidos |= propios
            por_declarar = tuple(missing_cadence_windows(tenidos, start=start, end=end, cadence=cadence))

    omitidos = 0
    for gap_start, gap_end in por_declarar:
        if omitir_ya_declarados and await _cubierto_por_otro_detector(
            conn,
            feed=feed,
            exchange=exchange,
            market=market,
            symbol=symbol,
            granularity=granularity,
            start=gap_start,
            end=gap_end,
            detection_source=detection_source,
        ):
            omitidos += 1
            continue
        hueco: dict[str, Any] = {
            "feed": feed, "feed_class": "cadence", "exchange": exchange, "market": market, "symbol": symbol,
            "granularity": granularity, "start": gap_start, "end": gap_end, "evidence_type": "missing_interval",
            "detection_reason": "cadence reconciliation is missing expected source buckets",
            "detection_source": detection_source, "expected_cadence": cadence,
        }
        if serie is not None:  # solo estas series las cierra otro (nuestro relleno) mientras el barrido mira
            await _apunta_y_reabre(conn, leidas, **hueco)
            continue
        gap_id = await record_data_gap(conn, **hueco)
        # If the same evidence interval had previously recovered and disappears again,
        # it must block again. Explicitly unrecoverable rows remain immutable.
        await DG.reabre(conn, gap_id)

    def _source_skipped(gap_start: datetime, gap_end: datetime) -> bool:
        """La fuente cubrio este tramo entero y no mando ni uno de sus buckets.

        Las dos mitades importan. El straddle prueba que la respuesta LLEGABA hasta aqui:
        contesto antes del tramo y volvio a contestar en cuanto acabo. Y que ningun bucket
        del tramo este en lo devuelto descarta que el que falta lo tirasemos NOSOTROS al
        validar, que es la distincion returned/accepted de
        _liquidation_history_observation. Sin las dos, no hay prueba. Y con una sola fila
        ilegible en la respuesta tampoco: la segunda mitad no se puede afirmar.
        """
        if first_returned is None or ilegibles:
            return False
        if not (first_returned < gap_start and last_returned >= gap_end):
            return False
        cursor = gap_start
        while cursor < gap_end:
            if cursor in returned:
                return False
            cursor += cadence
        return True

    # Any exact cadence proof may recover an unresolved cadence gap for this source identity,
    # regardless of which detector originally found it. This lets a later canonical scan
    # recover a gap first detected from a current provider response.
    rows = await conn.fetch(
        """
        SELECT id,start_ts,end_ts
        FROM data_gap
        WHERE feed=$1 AND feed_class='cadence'
          AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5
          AND evidence_type='missing_interval'
          AND status='unresolved'
          AND start_ts >= $6 AND end_ts <= $7
        ORDER BY start_ts,id
        """,
        feed, exchange, market, symbol, granularity, start, end,
    )

    recovered = 0
    archived = 0
    for row in rows:
        gap_start = _aware_utc(row["start_ts"], "gap_start")
        gap_end = _aware_utc(row["end_ts"], "gap_end")
        bucket = gap_start
        proven = True
        while bucket < gap_end:
            if bucket not in expected_set or bucket not in tenidos:
                proven = False
                break
            bucket += cadence
        if not proven:
            # Un tramo que la fuente cubrio y se salto no es una tarea pendiente nuestra:
            # es un hecho sobre el dato. Se archiva AQUI, en el mismo barrido que la
            # recuperacion y por el mismo motivo: el atraso vive en filas apuntadas por
            # OTRO detection_source, y record_data_gap lleva detection_source en la clave
            # de conflicto, asi que el mismo bucket visto por dos detectores son dos filas.
            # Archivar solo la fila que este detector acaba de apuntar dejaria el atraso
            # intacto: medido en 140 el 2026-08-25, la primera pasada del repaso archivo
            # 172 filas recien creadas por el y dejo las 244 originales sin tocar.
            # Recuperar y archivar son excluyentes: una exige todos los buckets, la otra
            # ninguno.
            if _source_skipped(gap_start, gap_end):
                # LOS DOS CONTEOS SE MIDEN AQUI, no se afirman. _source_skipped ya
                # comprueba las dos mitades -- straddle y ni un bucket del tramo en lo
                # devuelto --, pero no las DEJABA ESCRITAS, y K04 solo puede re-derivar
                # lo escrito: auditado el 2026-08-30, su rama de ausencia aceptaba una
                # fila que declaraba 12 buckets dentro del hueco. 'dentro' se recuenta en
                # vez de poner un 0 literal porque un 0 escrito a mano no es una medida,
                # y si algun dia las dos comprobaciones se separaran, esto lo diria.
                dentro = sum(1 for b in returned if gap_start <= b < gap_end)
                resultado = await DG.archiva_ausencia_por_id(
                    conn, int(row["id"]), SOURCE_ABSENCE_REASON, detection_source,
                    first_returned, last_returned, dentro, len(returned),
                )
                if resultado == "UPDATE 1":
                    archived += 1
            continue
        result = await DG.recupera_por_cadencia(conn, int(row["id"]), start, end, detection_source)
        if result == "UPDATE 1":
            recovered += 1

    observed = len(expected_set & present)
    return CadenceCoverage(
        start=start,
        end=end,
        cadence=cadence,
        expected_buckets=len(expected),
        observed_buckets=observed,
        missing_buckets=len(expected) - observed,
        missing_windows=missing_windows,
        recovered_gaps=recovered,
        archived_gaps=archived,
        omitted_gaps=omitidos,
    )


# EL HUECO SE JUZGA CONTRA LA TABLA (L4: Z2-06, Z5-03). Una fila que bloquea y cuyos buckets estan TODOS hoy en su
# tabla no le falta a nadie, se llegara como se llegara: la ingesta trajo el bucket tarde despues de archivar la
# ausencia (Z2-06), un recuperador guardo y se corto antes de conciliar (Z5-03), o alguien la relleno por otra via cuando
# la fuente ya no la servia (L63O-N2). Solo 'unresolved', la ausencia en la fuente y su horizonte: los demas archivados
# (particion, libro, orderflow) no se tocan aqui.
_CANDIDATA_SQL = (
    "g.feed_class='cadence' AND g.evidence_type='missing_interval'"
    " AND (g.status='unresolved' OR (g.status='unrecoverable'"
    " AND g.recovery_metadata->>'method' IN ('source_response_absence', 'provider_horizon_exhausted')))"
    " AND g.end_ts > $1 AND g.end_ts <= $2"
)
_DE_HORIZONTE_SQL = " AND g.status='unrecoverable' AND g.recovery_metadata->>'method'='provider_horizon_exhausted'"


async def concilia_contra_tabla(
    conn: asyncpg.Connection,
    *,
    series: Iterable[tuple[str, str, str, str]],
    desde: datetime,
    hasta: datetime,
    proof_source: str,
    solo_horizonte: bool = False,
) -> dict[str, int]:
    """Pasa a recovered/present_in_table las filas candidatas con ``end_ts`` en ``(desde, hasta]`` que tienen todos
    sus buckets en su tabla. ``series`` son (tabla, feed, exchange, interval); solo se lee la tabla de las series que
    tienen alguna candidata en el tramo. Devuelve cuantas filas miro y cuantas cerro.

    Una fila sin cadencia positiva no tiene buckets que contar (L62): «no falta ninguno» no significa nada en ella. No se
    cierra: se nombra en el registro y se cuenta en ``sin_cadencia``, que solo sale si hay alguna.
    ``solo_horizonte``: solo las archivadas porque la fuente ya no las servia."""
    candidata = _CANDIDATA_SQL + (_DE_HORIZONTE_SQL if solo_horizonte else "")
    desde, hasta = _validated_window(desde, hasta)
    tablas = {(feed, exchange, interval): tabla for tabla, feed, exchange, interval in series}
    hay = await conn.fetch(
        f"SELECT DISTINCT feed, exchange, granularity FROM data_gap g WHERE {candidata}",  # noqa: S608 -- constante
        desde, hasta,
    )
    miradas = cerradas = 0
    sin_cadencia: list[int] = []
    for r in hay:
        tabla = tablas.get((r["feed"], r["exchange"], r["granularity"]))
        if tabla is None:
            continue
        if not tabla.isidentifier():
            raise ValueError(f"tabla de cadencia invalida: {tabla!r}")
        miradas += await conn.fetchval(
            f"SELECT count(*) FROM data_gap g WHERE {candidata}"  # noqa: S608 -- constante
            " AND g.feed=$3 AND g.exchange=$4 AND g.granularity=$5",
            desde, hasta, r["feed"], r["exchange"], r["granularity"],
        )
        sin_cadencia += [int(f["id"]) for f in await conn.fetch(
            f"SELECT g.id FROM data_gap g WHERE {candidata}"  # noqa: S608 -- constante
            " AND g.feed=$3 AND g.exchange=$4 AND g.granularity=$5"
            " AND (g.expected_cadence > interval '0') IS NOT TRUE ORDER BY g.id",
            desde, hasta, r["feed"], r["exchange"], r["granularity"],
        )]
        # Un bucket por paso de expected_cadence en [start_ts, end_ts), la misma rejilla que reconcile_cadence_coverage.
        # El CASE va dentro de generate_series: un paso 0 es un error de la base, y se evaluaria antes que un filtro.
        completas = await conn.fetch(
            f"""
            SELECT g.id, g.status, g.recovery_metadata->>'method' AS method
            FROM data_gap g
            WHERE {candidata} AND g.feed=$3 AND g.exchange=$4 AND g.granularity=$5
              AND g.expected_cadence > interval '0'
              AND NOT EXISTS (
                SELECT 1 FROM generate_series(g.start_ts, g.end_ts - interval '1 microsecond',
                                              CASE WHEN g.expected_cadence > interval '0' THEN g.expected_cadence END) b(ts)
                WHERE NOT EXISTS (SELECT 1 FROM {tabla} t WHERE t.symbol=g.symbol AND t.interval=$5 AND t.ts=b.ts))
            ORDER BY g.id
            """,  # noqa: S608 -- constante del modulo y tabla de una lista del llamador, comprobada arriba
            desde, hasta, r["feed"], r["exchange"], r["granularity"],
        )
        if completas:
            cerradas += len(await DG.recupera_en_tabla(
                conn, [(int(c["id"]), c["status"], c["method"]) for c in completas], proof_source, tabla,
            ))
    resumen = {"miradas": miradas, "cerradas": cerradas}
    if sin_cadencia:
        LOGGER.warning("data_gap_sin_cadencia filas=%d ids=%s: huecos de cadencia sin cadencia positiva, no se cierran",
                       len(sin_cadencia), sin_cadencia[:20])
        resumen["sin_cadencia"] = len(sin_cadencia)
    return resumen


def _filas(etiqueta: str) -> int:
    """Las filas que cuenta la etiqueta de la escritura («<verbo> <n>»); 0 si no trae recuento."""
    n = etiqueta.rsplit(" ", 1)[-1]
    return int(n) if n.isdigit() else 0


async def archive_beyond_source_horizon(
    conn: asyncpg.Connection,
    *,
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    granularity: str,
    window_start: datetime,
    window_end: datetime,
    control_start: datetime,
    control_end: datetime,
    control_returned_rows: int,
) -> int:
    """Archive a window the source no longer serves, proving the source is not merely down.

    ``reconcile_cadence_coverage`` deliberately abstains when the source answers nothing:
    no answer is not evidence of absence. That leaves gaps older than the source's horizon
    with no honest path out, so this is the other path, and it needs the other evidence.

    An exhausted horizon and an outage both come back empty. The only thing that tells them
    apart is a CONTROL: a recent window of the SAME identity that does return data. Without
    a positive control this refuses to touch anything, which is what stops a provider outage
    from silently sweeping the whole backlog into 'unrecoverable'.

    The proof is written to ``recovery_metadata`` so it can be re-derived from the row alone
    months later; harness/checks/K04-huecos.sh does exactly that.
    """
    window_start, window_end = _validated_window(window_start, window_end)
    control_start, control_end = _validated_window(control_start, control_end)
    if not all((feed, exchange, market, symbol, granularity)):
        raise ValueError("gap identity cannot be empty")
    if control_returned_rows <= 0:
        raise ValueError(
            "a silent source is not proof of an exhausted horizon: "
            "the control window must return rows"
        )
    if control_end <= window_end:
        raise ValueError("the control window must be more recent than the archived window")

    result = await DG.archiva_horizonte(
        conn, feed, exchange, market, symbol, granularity,
        window_start, window_end, PROVIDER_HORIZON_REASON,
        control_start, control_end, int(control_returned_rows),
    )
    return _filas(result)


async def archive_source_response_absence(
    conn: asyncpg.Connection,
    *,
    feed: str,
    exchange: str,
    market: str,
    symbol: str,
    granularity: str,
    window_start: datetime,
    window_end: datetime,
    response_first_bucket: datetime,
    response_last_bucket: datetime,
    window_returned_rows: int,
    response_returned_rows: int,
    proof_source: str,
) -> int:
    """Archive a window the source COVERS and does not publish. La OTRA prueba.

    POR QUE HACEN FALTA LAS DOS, y es la trampa que este proyecto ya piso una vez: una
    ventana de cinco minutos que vuelve VACIA se lee exactamente igual en los dos casos.
    Puede ser que la fuente ya no sirva ese tramo -- horizonte agotado -- o puede ser que
    lo sirva entero y no publique ese bucket -- ausencia suya --. Son hechos distintos
    sobre el dato y solo uno de los dos es "horizonte". Pedir una ventana ANCHA los
    separa: si la respuesta trae buckets ANTES del inicio y EN o DESPUES del final, la
    fuente CUBRIO el tramo, y lo que falta dentro falta en la fuente.

    Medido en 140 el 2026-08-30: de las 99 filas sin resolver, 80 son horizonte -- la
    ventana ancha vuelve vacia -- y 4 son ausencia -- la ancha trae 44 y 47 filas
    rodeando el hueco --. Archivar esas 4 como "horizonte" pasaria K04 igual, porque K04
    re-deriva lo que hay escrito, y seria falso: la fuente sirve ese tramo hoy mismo.

    El straddle se exige AQUI y no se acepta por parametro, por lo mismo que la otra
    funcion exige un control: si el llamante pudiera afirmar que la respuesta rodeaba el
    hueco, la prueba re-derivable seria lo que alguien tecleo.

    LOS DOS CONTEOS SE ESCRIBEN, Y ES UNA CORRECCION DE MI PROPIO CODIGO DE HOY. La
    primera version guardaba el straddle y nada mas, y el straddle prueba la mitad
    izquierda de la frase -- que la fuente CUBRIO el tramo -- pero no la derecha, que es
    la que de verdad afirma: que DENTRO no vino nada. Auditado el 2026-08-30, el
    predicado de K04 aceptaba una fila que declaraba 12 buckets DENTRO del hueco, y el
    censo lo remata: 492 filas de ausencia con CERO conteos frente a 409 de horizonte con
    409. La rama de horizonte si re-derivaba su afirmacion; esta no.

    Los dos numeros salen del MISMO sondeo que produjo las dos marcas -- una sola
    respuesta ancha --, nunca de la linea de ordenes: scripts/archive_beyond_horizon.py
    no tiene ni tendra una opcion para teclearlos, por lo mismo de siempre.
    """
    window_start, window_end = _validated_window(window_start, window_end)
    if not all((feed, exchange, market, symbol, granularity, proof_source)):
        raise ValueError("gap identity cannot be empty")
    if window_returned_rows != 0:
        raise ValueError(
            "this is not an absence: the response returned rows INSIDE the window, so "
            "the data exists and archiving it would both lie and throw it away"
        )
    if response_returned_rows <= 0:
        raise ValueError(
            "an empty response is not proof of coverage: without rows around the gap "
            "this is an exhausted horizon at best, and silence at worst"
        )
    response_first_bucket = _aware_utc(response_first_bucket, "response_first_bucket")
    response_last_bucket = _aware_utc(response_last_bucket, "response_last_bucket")
    if response_first_bucket >= window_start or response_last_bucket < window_end:
        raise ValueError(
            "the response does not cover the window: a response that starts inside the "
            "gap or ends before it proves nothing about the missing buckets"
        )

    result = await DG.archiva_ausencia(
        conn, feed, exchange, market, symbol, granularity,
        window_start, window_end, SOURCE_ABSENCE_REASON,
        proof_source, response_first_bucket, response_last_bucket,
        int(window_returned_rows), int(response_returned_rows),
    )
    return _filas(result)


# LA TERCERA VIA, y nace de un hueco que las otras dos no saben cerrar SIN MENTIR.
# Medido el 2026-08-30 contra el proveedor: las 3 filas de long_short_ratio del bloque
# 2026-08-28 07:45-19:05 piden 136 buckets y la fuente sirve 135, 135 y 127. Con eso:
#   validate_recovery exige timestamps == expected -- igualdad de CONJUNTOS -- y las
#     rechaza enteras, asi que la recuperacion no entra y los 135 que SI existen se
#     quedan fuera de la base.
#   archive_source_response_absence las rechaza tambien, y hace bien: sus
#     window_returned_rows serian 135 y no 0, o sea que archivarlas afirmaria que la
#     fuente no publica lo que si publica, y ademas tiraria el dato.
#   archive_beyond_source_horizon es falso de plano: la ventana devuelve 135 filas.
# El hueco no es de metodo, es de GRANULARIDAD: el detector escribio UNA fila para un
# tramo que la fuente cubre a trozos. La respuesta honesta no es elegir la excusa menos
# mala, es partir la fila en los trozos que la MEDICION distingue y resolver cada uno
# por su propia via.
PARTITION_REASON = (
    "partitioned by measured source coverage: the source serves this window only in "
    "part, so it was split into sub-gaps that tile it and are resolved one by one"
)

# Los hijos llevan detection_source PROPIO por dos razones que no son cosmeticas. Una:
# data_gap ya tiene 172 filas duplicadas -- el mismo bucket apuntado por dos detectores
# --, asi que "las filas contenidas en la ventana del padre" NO son los hijos, y probar
# la teselacion sobre ese conjunto daria solapes que no son de la particion. Dos: el
# padre GUARDA este valor en su metadata, asi que el check saca el conjunto de hijos de
# la propia fila y no de una constante escrita a mano en el check, que envejece sin
# avisar. Versionado porque el dia que cambie la forma de partir, las particiones viejas
# tienen que seguir re-derivandose con su propia regla.
PARTITION_DETECTION_SOURCE = "source_coverage_partition_v1"


def partition_runs(
    start: datetime,
    end: datetime,
    cadence: timedelta,
    present: Iterable[datetime],
) -> tuple[tuple[datetime, datetime, bool], ...]:
    """Trocear [start,end) en tramos contiguos de buckets PRESENTES y AUSENTES.

    Devuelve la particion entera -- teselada, sin hueco y sin solape --, no solo los
    trozos que faltan. Que salgan los dos tipos del MISMO recorrido es lo que garantiza
    que la union sea exactamente la ventana del padre: una funcion que solo listase los
    ausentes obligaria a deducir los presentes por complemento, y ahi es donde se cuela
    el bucket que no se cuenta en ningun sitio.
    """
    if cadence <= timedelta(0):
        raise ValueError("cadence must be positive to partition a window")
    start, end = _validated_window(start, end)
    marcas = {_aware_utc(marca, "present bucket") for marca in present}

    rejilla: list[datetime] = []
    bucket = start
    while bucket < end:
        rejilla.append(bucket)
        bucket += cadence
    fuera = marcas - set(rejilla)
    if fuera:
        # Una marca fuera de la rejilla significa que la fuente no responde en la
        # cadencia declarada, y entonces la particion entera se apoya en una rejilla que
        # no es la suya. Reventar es la unica salida honesta: alinearla por lo bajo
        # inventaria buckets.
        raise ValueError(
            f"{len(fuera)} source buckets are not on the declared cadence grid: "
            "partitioning against the wrong grid would invent buckets"
        )

    tramos: list[tuple[datetime, datetime, bool]] = []
    for bucket in rejilla:
        hay = bucket in marcas
        if tramos and tramos[-1][2] == hay and tramos[-1][1] == bucket:
            tramos[-1] = (tramos[-1][0], bucket + cadence, hay)
        else:
            tramos.append((bucket, bucket + cadence, hay))
    return tuple(tramos)


async def partition_gap_by_source_coverage(
    conn: asyncpg.Connection,
    *,
    gap_id: int,
    present_buckets: Sequence[datetime],
    proof_source: str,
) -> dict[str, Any]:
    """Partir un hueco que la fuente cubre A MEDIAS en hijos que TESELAN su ventana.

    NO cierra el padre y es deliberado: al salir de aqui el padre sigue 'unresolved' y
    los hijos nacen 'unresolved'. Cerrar el padre aqui escribiria una afirmacion --
    "cada trozo esta resuelto" -- que en ese instante todavia es falsa, y este proyecto
    ya tiene medido lo que cuesta una prueba escrita antes de ser cierta. El padre se
    cierra en ``close_partitioned_gap``, que lo VERIFICA contra la tabla.

    Se niega si la cobertura es COMPLETA (recuperese entero: partir seria trocear por
    gusto) o VACIA (eso es ausencia u horizonte, y esos tienen su via y su prueba).
    """
    if not proof_source:
        raise ValueError("a partition without a named prover cannot be audited")
    gap = await _load_gap(conn, gap_id)
    if gap is None:
        raise LookupError(f"data gap {gap_id} does not exist")
    if gap.status != "unresolved":
        raise ValueError(
            f"gap {gap_id} is '{gap.status}': partitioning a resolved gap would "
            "reopen an accounting that is already closed"
        )
    if gap.feed_class != "cadence" or gap.expected_cadence is None:
        raise ValueError("only cadence gaps have a bucket grid to partition")

    tramos = partition_runs(gap.start, gap.end, gap.expected_cadence, present_buckets)
    esperados = expected_buckets(gap.start, gap.end, gap.expected_cadence)
    presentes = len({_aware_utc(marca, "present bucket") for marca in present_buckets})
    if presentes == 0:
        raise ValueError(
            "the source returned nothing inside the window: that is an absence or an "
            "exhausted horizon, and each has its own proof -- not a partition"
        )
    if presentes >= esperados:
        raise ValueError(
            "the source covers the window completely: recover it whole instead of "
            "splitting it, so the recovery keeps validating the full cadence"
        )

    hijos: list[dict[str, Any]] = []
    async with conn.transaction():
        for inicio, fin, hay in tramos:
            motivo = (
                f"source coverage measured by {proof_source}: "
                f"{'serves' if hay else 'does not publish'} this run; "
                f"parent gap {gap.id} covers {gap.start.isoformat()}..{gap.end.isoformat()} "
                f"with {presentes}/{esperados} buckets served"
            )
            hijo = await record_data_gap(
                conn,
                feed=gap.feed,
                feed_class=gap.feed_class,
                exchange=gap.exchange,
                market=gap.market,
                symbol=gap.symbol,
                granularity=gap.granularity,
                start=inicio,
                end=fin,
                evidence_type="missing_interval",
                detection_reason=motivo,
                detection_source=PARTITION_DETECTION_SOURCE,
                expected_cadence=gap.expected_cadence,
            )
            hijos.append({"gap": hijo, "start": inicio, "end": fin, "served": hay})
    return {
        "gap": gap.id,
        "expected_buckets": esperados,
        "served_buckets": presentes,
        "children": hijos,
    }


async def close_partitioned_gap(
    conn: asyncpg.Connection,
    *,
    gap_id: int,
    proof_source: str,
) -> str:
    """Cerrar el padre SOLO si los hijos que lo solapan TESELAN su ventana: sin hueco ni solape.

    Que un hijo siga abierto NO lo impide (huecos-r1, H-01): ese hijo bloquea SU tramo por
    si solo, y el padre abierto solo tapaba ademas lo ya repuesto. Un hijo puede asomar por
    el borde (N2: un padre detectado despues de partir, con un borde que no es un corte):
    cuenta lo que cubre DENTRO. K04 rehace esta comprobacion desde la fila: esta impide
    ESCRIBIR la afirmacion falsa; la de K04, que siga en pie si manana alguien borra un hijo.
    """
    gap = await _load_gap(conn, gap_id)
    if gap is None:
        raise LookupError(f"data gap {gap_id} does not exist")
    if gap.status != "unresolved":
        return gap.status

    hijos = await conn.fetch(
        """
        SELECT start_ts, end_ts
        FROM data_gap
        WHERE feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5
          AND detection_source=$6 AND id <> $9
          AND start_ts < $8 AND end_ts > $7
        ORDER BY start_ts, end_ts
        """,
        gap.feed, gap.exchange, gap.market, gap.symbol, gap.granularity,
        PARTITION_DETECTION_SOURCE, gap.start, gap.end, gap_id,
    )
    if not hijos:
        raise ValueError(f"gap {gap_id} has no partition to close")
    cubierto = gap.start  # hasta donde llegan los hijos ya vistos, contando desde el padre
    for i, h in enumerate(hijos):
        if i and h["start_ts"] < hijos[i - 1]["end_ts"]:
            raise ValueError("the sub-gaps overlap: they are not a tiling of the parent window")
        if h["start_ts"] > cubierto:
            break
        cubierto = h["end_ts"]
    if cubierto < gap.end:
        raise ValueError(
            "the sub-gaps do not tile the parent window: closing it would leave "
            "buckets accounted for nowhere"
        )

    await DG.cierra_partido(
        conn, gap_id, PARTITION_REASON, proof_source,
        PARTITION_DETECTION_SOURCE, len(hijos),
    )
    return "unrecoverable"


@dataclass(frozen=True, slots=True)
class RecoveryObservation:
    timestamp: datetime
    key: str
    feed: str
    exchange: str
    market: str
    symbol: str
    granularity: str
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DataGap:
    id: int
    feed: str
    feed_class: FeedClass
    exchange: str
    market: str
    symbol: str
    granularity: str
    start: datetime
    end: datetime
    expected_cadence: timedelta | None
    status: GapStatus

    @classmethod
    def from_record(cls, row: asyncpg.Record) -> DataGap:
        return cls(
            id=int(row["id"]),
            feed=str(row["feed"]),
            feed_class=row["feed_class"],
            exchange=str(row["exchange"]),
            market=str(row["market"]),
            symbol=str(row["symbol"]),
            granularity=str(row["granularity"]),
            start=row["start_ts"],
            end=row["end_ts"],
            expected_cadence=row["expected_cadence"],
            status=row["status"],
        )


class RecoveryAdapter(Protocol):
    name: str
    feed: str
    exchange: str
    market: str
    granularity: str

    async def fetch(self, gap: DataGap) -> Sequence[RecoveryObservation]: ...

    async def persist(
        self,
        conn: asyncpg.Connection,
        observations: Sequence[RecoveryObservation],
    ) -> None: ...


class RecoveryValidationError(ValueError):
    pass


def validate_recovery(
    gap: DataGap,
    adapter: RecoveryAdapter,
    observations: Sequence[RecoveryObservation],
) -> None:
    """Validate exact source identity, coverage, timestamps, cadence and duplicates."""
    adapter_identity = (adapter.feed, adapter.exchange, adapter.market, adapter.granularity)
    gap_identity = (gap.feed, gap.exchange, gap.market, gap.granularity)
    if adapter_identity != gap_identity:
        raise RecoveryValidationError("recovery adapter does not exactly match the gap source")
    if gap.feed_class != "cadence" or gap.expected_cadence is None:
        raise RecoveryValidationError("event streams have no validated historical adapter")
    if not observations:
        raise RecoveryValidationError("historical source returned no observations")

    seen_keys: set[str] = set()
    timestamps: set[datetime] = set()
    for observation in observations:
        timestamp = _aware_utc(observation.timestamp, "recovery timestamp")
        if not gap.start <= timestamp < gap.end:
            raise RecoveryValidationError("recovery timestamp is outside the requested interval")
        identity = (
            observation.feed,
            observation.exchange,
            observation.market,
            observation.symbol,
            observation.granularity,
        )
        if identity != (*gap_identity[:3], gap.symbol, gap_identity[3]):
            raise RecoveryValidationError("recovery observation source identity mismatch")
        if observation.key in seen_keys or timestamp in timestamps:
            raise RecoveryValidationError("duplicate recovery observation")
        seen_keys.add(observation.key)
        timestamps.add(timestamp)

    expected: set[datetime] = set()
    timestamp = gap.start
    while timestamp < gap.end:
        expected.add(timestamp)
        timestamp += gap.expected_cadence
    if timestamps != expected:
        raise RecoveryValidationError("historical source does not completely cover the gap cadence")


async def _load_gap(conn: asyncpg.Connection, gap_id: int, *, locked: bool = False) -> DataGap | None:
    suffix = " FOR UPDATE" if locked else ""
    row = await conn.fetchrow(
        "SELECT id,feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,"
        "expected_cadence,status FROM data_gap WHERE id=$1" + suffix,
        gap_id,
    )
    return DataGap.from_record(row) if row else None


async def _mark_unrecoverable(
    conn: asyncpg.Connection,
    gap_id: int,
    reason: str,
) -> GapStatus:
    async with conn.transaction():
        gap = await _load_gap(conn, gap_id, locked=True)
        if gap is None:
            raise LookupError(f"data gap {gap_id} does not exist")
        if gap.status != "unresolved":
            return gap.status
        await DG.marca_irrecuperable(conn, gap_id, reason[:500])
    return "unrecoverable"


async def _record_recovery_failure(
    conn: asyncpg.Connection,
    gap_id: int,
    reason: str,
) -> None:
    await DG.apunta_fallo(conn, gap_id, reason[:500])


async def recover_gap(
    conn: asyncpg.Connection,
    gap_id: int,
    adapter: RecoveryAdapter | None,
) -> GapStatus:
    """Recover one gap transactionally; success means validated data was persisted."""
    gap = await _load_gap(conn, gap_id)
    if gap is None:
        raise LookupError(f"data gap {gap_id} does not exist")
    if gap.status != "unresolved":
        return gap.status
    # Sin adaptador, un flujo de sucesos no tiene fuente historica y se archiva. Una serie de
    # CADENCIA si la tiene -la fuente la sirve-: lo que falta es nuestro adaptador, y archivar
    # eso esconde el hueco (H-02). Se niega: la fila queda 'unresolved' con el motivo.
    if adapter is None and gap.feed_class == "cadence":
        await _record_recovery_failure(conn, gap_id, NO_CADENCE_ADAPTER_REASON)
        return "unresolved"
    if adapter is None:
        return await _mark_unrecoverable(conn, gap_id, "no exact historical source available")

    try:
        observations = list(await adapter.fetch(gap))
        validate_recovery(gap, adapter, observations)
    except RecoveryValidationError as exc:
        await _record_recovery_failure(conn, gap_id, str(exc))
        return "unresolved"
    except Exception as exc:
        await _record_recovery_failure(
            conn,
            gap_id,
            f"historical source failed: {type(exc).__name__}",
        )
        return "unresolved"

    try:
        async with conn.transaction():
            current = await _load_gap(conn, gap_id, locked=True)
            if current is None:
                raise LookupError(f"data gap {gap_id} does not exist")
            if current.status != "unresolved":
                return current.status
            validate_recovery(current, adapter, observations)
            await adapter.persist(conn, observations)
            await DG.marca_recuperado(
                conn,
                gap_id,
                adapter.name[:120],
                json.dumps(
                    {"observations": len(observations), "granularity": current.granularity}
                ),
            )
    except RecoveryValidationError as exc:
        await _record_recovery_failure(conn, gap_id, str(exc))
        return "unresolved"
    return "recovered"


AdapterResolver = Callable[[DataGap], RecoveryAdapter | None]


async def recover_unresolved_gaps(
    conn: asyncpg.Connection,
    resolver: AdapterResolver,
    *,
    gap_id: int | None = None,
    limit: int = 100,
) -> dict[GapStatus, int]:
    if limit <= 0:
        raise ValueError("limit must be positive")
    rows = await conn.fetch(
        """
        SELECT id,feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,
               expected_cadence,status
        FROM data_gap
        WHERE status='unresolved' AND ($1::bigint IS NULL OR id=$1)
        ORDER BY detected_at,id
        LIMIT $2
        """,
        gap_id,
        limit,
    )
    counts: dict[GapStatus, int] = {"unresolved": 0, "recovered": 0, "unrecoverable": 0}
    for row in rows:
        gap = DataGap.from_record(row)
        status = await recover_gap(conn, gap.id, resolver(gap))
        counts[status] += 1
    return counts


# --- EL HUECO DEL PROVEEDOR SE RELLENA CON NUESTRA CAPTURA (L62) ------------------------------------------------------
# derivados_vivo guarda cada 5 s el OI del perpetuo USD-M de Binance, que es el que el proveedor sirve como X_PERP.A.
# LA FORMULA DEL PROVEEDOR (medida en 140, solo lectura: 30 h con 357 buckets por moneda, y 573 mas del 12-15 al 12-17): su
# barra en USD es el OHLC de los CONTRATOS por UN precio, el ultimo de la barra. La nuestra es lo mismo: OHLC de oi_base x la
# ultima `marca` del bucket. Contra la suya difiere, en las cuatro columnas, 1,1-1,8 pb de mediana y hasta 14 pb de p99. El
# OHLC de oi_usd NO es su barra: lleva a cada muestra el precio de su momento, mete el recorrido del precio en el OI y solo
# coincide en el cierre (apertura, maximo y minimo: 6-13 pb de mediana, 38-80 de p99, y el signo del cambio de la barra
# salia distinto en 430 de 1.071). Con bybit_linear la razon es 1,6-3,5: NO es su gemela, y por eso el venue y los simbolos
# van escritos aqui y no se deducen.
# Las liquidaciones NO se rellenan: liquidations_realtime es por suceso (un silencio no prueba que no hubiera) y sus venues
# no son los del historico del proveedor.
CAPTURA_VENUE = "binance_usdm"
CAPTURA_POR = f"captura.derivados_vivo@{CAPTURA_VENUE}"  # recovered_by: quien lea un bucket relleno lo sabe por su fila
# Lo que publica la bolsa, cuando el proveedor calla (PROV-1). Quien decide que buckets y los trae es scripts/recupera_huecos.py;
# aqui estan los nombres porque la ingesta tiene que saber que esos buckets son nuestros.
CINTA_POR = f"captura.orderflow_cinta@{CAPTURA_VENUE}"
AGGTRADES_POR = "publico.aggTrades@data.binance.vision"
METRICS_POR = "publico.metrics@data.binance.vision"
CUENTAS_POR = "publico.globalLongShortAccountRatio@fapi.binance.com"
DE_MINUTOS_POR = "captura.ohlcv_1min"  # la vela de 5 min de sus cinco minutos guardados, con alguno nuestro
PUBLICO_POR = (CINTA_POR, AGGTRADES_POR, METRICS_POR, CUENTAS_POR, DE_MINUTOS_POR)
CAPTURA_ACTIVOS = {"BTCUSDT_PERP.A": "BTC", "ETHUSDT_PERP.A": "ETH", "SOLUSDT_PERP.A": "SOL"}
CAPTURA_CADENCIA = timedelta(minutes=5)
CAPTURA_MUESTRAS_MIN = 54  # el 90 % de las 60 de un bucket (una fila cada 5 s)
CAPTURA_AGUJERO_MAX = timedelta(seconds=30)
CAPTURA_LOTE = 288  # buckets por transaccion: un dia
_REJILLA = datetime(1970, 1, 1, tzinfo=UTC)


# (conn, tabla, symbol, filas {t, o, h, l, c}) -> cuantas guardo. Lo pone el llamador: este modulo lo importan servicios que
# no escriben esas tablas.
GuardaCaptura = Callable[[asyncpg.Connection, str, str, list[dict[str, Any]]], Awaitable[int]]


@dataclass(frozen=True, slots=True)
class SerieCaptura:
    """Una serie de 5 min del proveedor con gemela en derivados_vivo: donde vive, de que columna sale y en que unidad. Con
    ``precio``, la columna es una cantidad y la barra se pasa a dinero con el ultimo precio del bucket (barra_con_precio).

    ``publica`` (PROV-1): no sale de derivados_vivo sino de lo que publica la bolsa; ``columna`` es el campo publicado. De esas
    una fila archivada porque el proveedor contesto sin ella se rellena si la trae su fichero diario, que se mira INTENTOS_FICHERO veces
    (CER-1)."""

    tabla: str
    feed: str
    columna: str
    factor: Decimal  # columna x factor = unidad del proveedor
    minimo: Decimal | None  # una muestra que no lo supera no es un dato
    exchange: str = "binance"
    market: str = "perpetual"
    granularity: str = "5min"
    precio: str | None = None
    cadencia: timedelta = CAPTURA_CADENCIA
    publica: bool = False


SERIES_CAPTURA: dict[str, SerieCaptura] = {  # por la tabla donde vive la serie
    "open_interest": SerieCaptura(
        "open_interest", "open_interest_5min", "oi_base", Decimal(1), Decimal(0), precio="marca"),
    # El lastFundingRate de Binance es una fraccion y el proveedor da puntos porcentuales (0.005 = 0,005 %): x 100, mismo
    # signo. Medido con la respuesta grabada el 12-14 04:07Z: cae dentro de la barra 04:05 del proveedor en las tres
    # monedas (tests/test_l62_funding_previsto.py). Un 0 o un negativo aqui si son un dato. Es una tasa: no lleva precio.
    "predicted_funding_rate": SerieCaptura(
        "predicted_funding_rate", "predicted_funding_rate", "funding_previsto", Decimal(100), None),
}


# Las series del proveedor que se rehacen EXACTAS con lo que publica Binance, por (tabla, intervalo). Medido el 2026-12-23 contra la
# muestra de produccion (12-07 a 12-14, tres monedas):
# - VELAS: el proveedor las hace con los aggTrades. Con los del fichero publico (12-09 a 12-13), iguales en los ocho campos 21.525 de
#   21.600 velas de 1 min y 4.251 de 4.320 de 5; las demas caen en 25 minutos, los mismos en las tres monedas, y en todas el
#   proveedor trae MENOS operaciones: las perdio. Con orderflow_cinta, 171 de 171. La vela que publica la bolsa (klines) NO es la
#   misma: otro numero de operaciones siempre, y otro volumen en 7-19 de cada 100 minutos. No se usa.
# - LARGOS Y CORTOS: count_long_short_ratio del fichero diario `metrics`, con el largo redondeado a cuatro decimales (cuenta_lc en
#   scripts/recupera_huecos.py): 5.855 de 5.855 filas iguales en los tres campos.
# Las otras dos no se rellenan: el interes abierto de Bybit (apertura y cierre distintos en 7-20 de cada 100 barras; maximo y minimo
# no los publica) y el funding pagado (en 30 de 63 cobros el proveedor sigue 15 min con la tasa de antes).
SERIES_PUBLICAS: dict[tuple[str, str], SerieCaptura] = {
    ("ohlcv", "1min"): SerieCaptura("ohlcv", "ohlcv_1min", "aggTrades", Decimal(1), None, granularity="1min",
                                    cadencia=timedelta(minutes=1), publica=True),
    ("ohlcv", "5min"): SerieCaptura("ohlcv", "ohlcv_5min", "aggTrades", Decimal(1), None, publica=True),
    ("long_short_ratio", "5min"): SerieCaptura(
        "long_short_ratio", "long_short_ratio", "count_long_short_ratio", Decimal(1), None, publica=True),
}


def _igual(serie: SerieCaptura, nuestra: tuple[Any, ...], suya: tuple[Any, ...]) -> bool:
    """El volumen del proveedor trae cola de flotante (72.17500000000001) y el nuestro no: en las publicas eso no es otra cifra."""
    return nuestra == suya or serie.publica and all(
        math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(nuestra, suya, strict=True))


async def _guardadas(conn: asyncpg.Connection, serie: SerieCaptura, simbolos: list[str], desde: datetime,
                     hasta: datetime) -> list[asyncpg.Record]:
    """Las barras de la serie que ya estan en su tabla: symbol, ts y sus valores, en el orden de quien la escribe."""
    if serie.tabla == "ohlcv":
        return await conn.fetch(
            "SELECT symbol, ts, open, high, low, close, volume, buy_volume, tx, btx FROM ohlcv"
            " WHERE symbol = ANY($1::text[]) AND interval=$4 AND ts >= $2 AND ts < $3", simbolos, desde, hasta, serie.granularity)
    if serie.tabla == "long_short_ratio":
        return await conn.fetch(
            "SELECT symbol, ts, long_pct, short_pct, ratio FROM long_short_ratio"
            " WHERE symbol = ANY($1::text[]) AND interval='5min' AND ts >= $2 AND ts < $3", simbolos, desde, hasta)
    if serie.tabla == "open_interest":
        return await conn.fetch(
            "SELECT symbol, ts, oi_open AS o, oi_high AS h, oi_low AS l, oi_close AS c FROM open_interest"
            " WHERE symbol = ANY($1::text[]) AND interval='5min' AND ts >= $2 AND ts < $3", simbolos, desde, hasta)
    if serie.tabla == "predicted_funding_rate":
        return await conn.fetch(
            "SELECT symbol, ts, pfr_open AS o, pfr_high AS h, pfr_low AS l, pfr_close AS c FROM predicted_funding_rate"
            " WHERE symbol = ANY($1::text[]) AND interval='5min' AND ts >= $2 AND ts < $3", simbolos, desde, hasta)
    raise ValueError(f"serie sin tabla: {serie.tabla!r}")


def _es_dato(valor: Decimal | None, minimo: Decimal | None) -> bool:
    return valor is not None and valor.is_finite() and (minimo is None or valor > minimo)


def barra_de_captura(
    muestras: Iterable[tuple[datetime, Decimal | None]], inicio: datetime, minimo: Decimal | None = None,
) -> dict[str, Any] | None:
    """La barra de [inicio, inicio + 5 min) con sus muestras, o None si no llegan: menos del 90 % o un agujero de mas de
    30 s. El agujero se mide tambien del borde a la primera y de la ultima al borde: sin el final no hay cierre."""
    fin = inicio + CAPTURA_CADENCIA
    validas = sorted({ts: valor for ts, valor in muestras
                      if inicio <= ts < fin and _es_dato(valor, minimo)}.items())
    if len(validas) < CAPTURA_MUESTRAS_MIN:
        return None
    marcas = [inicio, *(ts for ts, _ in validas), fin]
    agujero = max(b - a for a, b in zip(marcas, marcas[1:], strict=False))
    if agujero > CAPTURA_AGUJERO_MAX:
        return None
    valores = [valor for _, valor in validas]
    return {"o": valores[0], "h": max(valores), "l": min(valores), "c": valores[-1],
            "muestras": len(validas), "agujero_s": agujero.total_seconds()}


def barra_con_precio(
    muestras: Iterable[tuple[datetime, Decimal | None, Decimal | None]], inicio: datetime, minimo: Decimal | None = None,
) -> dict[str, Any] | None:
    """La barra de [inicio, inicio + 5 min) como la hace el proveedor: OHLC de la cantidad x UN precio, el de la ultima
    muestra del bucket. ``muestras`` son (ts, cantidad, precio). None si la ultima no trae precio (no se toma otro), si
    alguna del bucket no trae cantidad, o si las que traen las dos cosas no llegan a la regla de barra_de_captura."""
    fin = inicio + CAPTURA_CADENCIA
    filas = [v for _, v in sorted({ts: (ts, cantidad, precio) for ts, cantidad, precio in muestras
                                   if inicio <= ts < fin}.items())]
    if not filas or not _es_dato(filas[-1][2], Decimal(0)) or not all(_es_dato(q, minimo) for _, q, _ in filas):
        return None
    completas = barra_de_captura([(ts, q) for ts, q, precio in filas if _es_dato(precio, Decimal(0))], inicio, minimo)
    if completas is None:
        return None
    cantidades, precio = [q for _, q, _ in filas], filas[-1][2]
    return {**completas, "o": cantidades[0] * precio, "h": max(cantidades) * precio, "l": min(cantidades) * precio,
            "c": cantidades[-1] * precio}


def _tramos(buckets: Iterable[datetime], cadencia: timedelta, lote: int) -> list[tuple[datetime, datetime]]:
    """Los buckets, en tramos seguidos de `lote` como mucho."""
    tramos: list[tuple[datetime, datetime]] = []
    for t in sorted(buckets):
        if tramos and tramos[-1][1] == t and t - tramos[-1][0] < lote * cadencia:
            tramos[-1] = (tramos[-1][0], t + cadencia)
        else:
            tramos.append((t, t + cadencia))
    return tramos


def _buckets(inicio: datetime, fin: datetime, cadencia: timedelta) -> list[datetime]:
    """Los de una fila de data_gap; ninguno si no cae en la rejilla del proveedor (no se sabria de que bucket habla)."""
    if (inicio - _REJILLA) % cadencia or (fin - inicio) % cadencia:
        return []
    return [inicio + i * cadencia for i in range((fin - inicio) // cadencia)]


async def _candado_captura(conn: asyncpg.Connection, serie: SerieCaptura) -> None:
    """Serializa, hasta el fin de la transaccion, el relleno con quien guarda lo del proveedor en la misma tabla."""
    await conn.fetch("SELECT pg_advisory_xact_lock(hashtextextended(current_schema() || ':data_gap:captura:' || $1::text, 0))",
                     serie.feed)


class AdaptadorCaptura:
    """RecoveryAdapter que rellena buckets de 5 min desde derivados_vivo. Va DESPUES de la fuente: quien lo llama decide que
    buckets le tocan (rellena_de_captura). ``guarda`` es el escritor de las metricas del proveedor, con sus validaciones."""

    name = CAPTURA_POR

    def __init__(self, conn: asyncpg.Connection, serie: SerieCaptura, guarda: GuardaCaptura) -> None:
        self.conn, self.serie, self.guarda = conn, serie, guarda
        self.feed, self.exchange = serie.feed, serie.exchange
        self.market, self.granularity = serie.market, serie.granularity

    async def fetch(self, gap: DataGap) -> list[RecoveryObservation]:
        """Una observacion por bucket de [start, end) que la captura cubre; el que no, no sale (no se inventa)."""
        activo = CAPTURA_ACTIVOS.get(gap.symbol)
        if activo is None:
            return []
        filas = await self.conn.fetch(
            "SELECT ts, oi_base, marca, funding_previsto FROM derivados_vivo"
            " WHERE symbol=$1 AND venue=$2 AND ts >= $3 AND ts < $4 ORDER BY ts",
            activo, CAPTURA_VENUE, gap.start, gap.end,
        )
        columnas = ("ts", self.serie.columna, *([self.serie.precio] if self.serie.precio else []))
        barra_de = barra_con_precio if self.serie.precio else barra_de_captura
        por_bucket: dict[datetime, list[tuple[Any, ...]]] = {}
        for f in filas:
            por_bucket.setdefault(align_down(f["ts"], CAPTURA_CADENCIA), []).append(tuple(f[k] for k in columnas))
        barras = ((t, barra_de(m, t, self.serie.minimo)) for t, m in sorted(por_bucket.items()))
        return [
            RecoveryObservation(
                timestamp=t, key=f"{gap.symbol}:{self.granularity}:{int(t.timestamp())}", feed=self.feed,
                exchange=self.exchange, market=self.market, symbol=gap.symbol, granularity=self.granularity,
                payload={k: v * self.serie.factor if k in ("o", "h", "l", "c") else v for k, v in barra.items()},
            )
            for t, barra in barras if barra is not None
        ]

    async def persist(self, conn: asyncpg.Connection, observations: Sequence[RecoveryObservation]) -> None:
        """Guarda SOLO los buckets que la tabla no tiene: nada guardado se sustituye. En la transaccion del llamador."""
        await _candado_captura(conn, self.serie)
        hay = await self.guardados(conn, observations[0].symbol, observations[0].timestamp,
                                   observations[-1].timestamp + self.serie.cadencia)
        nuevas = [{"t": int(x.timestamp.timestamp()), **self.valores(x)} for x in observations if x.timestamp not in hay]
        if nuevas and await self.guarda(conn, self.serie.tabla, observations[0].symbol, nuevas) != len(nuevas):
            raise RecoveryValidationError("validated capture rows were not all persistable")

    def valores(self, observacion: RecoveryObservation) -> dict[str, Any]:
        """Los campos de la fila que entiende ``guarda``."""
        return {k: float(observacion.payload[k]) for k in ("o", "h", "l", "c")}

    def meta(self, barras: list[RecoveryObservation], fila: asyncpg.Record | None) -> str:
        return _meta_captura(self.serie, barras, fila)

    async def guardados(self, conn: asyncpg.Connection, symbol: str, inicio: datetime, fin: datetime) -> set[datetime]:
        return {f["ts"] for f in await _guardadas(conn, self.serie, [symbol], inicio, fin)}


# Las filas que puede cerrar el relleno: las que siguen abiertas y las que se archivaron porque la fuente contesto sin el
# bucket. Una fila sin la cadencia de la serie no se toca.
INTENTOS_FICHERO = 3  # DG.INTENTO_FICHERO_SQL los cuenta; despues la fila se queda archivada, con el motivo

_CANDIDATAS_CAPTURA_SQL = f"""
SELECT id, symbol, start_ts, end_ts, status, detection_source, detected_at, resolved_at, resolution_reason, recovery_metadata
FROM data_gap
WHERE feed=$1 AND exchange=$2 AND market=$3 AND granularity=$4 AND symbol = ANY($5::text[])
  AND feed_class='cadence' AND evidence_type='missing_interval' AND expected_cadence=$6
  AND (status='unresolved' OR (status='unrecoverable' AND recovery_metadata->>'method'='source_response_absence'
       AND ($9 OR coalesce((recovery_metadata->'fichero_publico'->>'intentos')::int, 0) < {INTENTOS_FICHERO})))
  AND end_ts > $7 AND start_ts < $8
ORDER BY symbol, start_ts, id
"""


async def _candidatas_captura(conn: asyncpg.Connection, serie: SerieCaptura, simbolos: list[str], desde: datetime,
                              hasta: datetime, *, bloquea: bool = False) -> list[asyncpg.Record]:
    return await conn.fetch(
        _CANDIDATAS_CAPTURA_SQL + (" FOR UPDATE" if bloquea else ""),
        serie.feed, serie.exchange, serie.market, serie.granularity, simbolos, serie.cadencia, desde, hasta,
        not serie.publica,
    )


def _meta_captura(serie: SerieCaptura, barras: list[RecoveryObservation], fila: asyncpg.Record | None) -> str:
    """La prueba: de donde sale, que buckets son nuestros y con cuantas muestras; y lo que decia la fila antes."""
    meta: dict[str, Any] = {
        "method": "own_capture", "source": "derivados_vivo", "venue": CAPTURA_VENUE,
        "column": serie.columna + (f" x last {serie.precio}" if serie.precio else ""),
        "buckets": [b.timestamp.isoformat() for b in barras],
        "min_samples": min(b.payload["muestras"] for b in barras),
        "max_hole_s": max(b.payload["agujero_s"] for b in barras),
    }
    if fila is not None:
        meta["previous"] = como_estaba(fila)
    return json.dumps(meta)


def como_estaba(fila: asyncpg.Record) -> dict[str, Any]:
    """Lo que decia la fila de data_gap antes de rellenarla."""
    previa = fila["recovery_metadata"]
    return {
        "status": fila["status"], "detection_source": fila["detection_source"],
        "detected_at": fila["detected_at"].isoformat(),
        "resolved_at": fila["resolved_at"].isoformat() if fila["resolved_at"] else None,
        "resolution_reason": fila["resolution_reason"],
        "recovery_metadata": json.loads(previa) if isinstance(previa, str) else previa,
    }


async def _rellena_tramo(conn: asyncpg.Connection, adaptador: AdaptadorCaptura, symbol: str, inicio: datetime,
                         fin: datetime) -> int:
    """Un tramo, entero o nada: los buckets que la captura cubre y la tabla no tiene, y su traza en data_gap."""
    serie = adaptador.serie
    gap = DataGap(0, serie.feed, "cadence", serie.exchange, serie.market, symbol, serie.granularity, inicio, fin,
                  serie.cadencia, "unresolved")
    barras = await adaptador.fetch(gap)
    if not barras:
        return 0
    async with conn.transaction():
        await _candado_captura(conn, serie)  # antes de mirar: la otra corrida, o la ingesta, acaba primero
        filas = await _candidatas_captura(conn, serie, [symbol], inicio, fin, bloquea=True)
        abiertos = {t for f in filas for t in _buckets(f["start_ts"], f["end_ts"], serie.cadencia)}
        hay = await adaptador.guardados(conn, symbol, inicio, fin)
        barras = [b for b in barras if b.timestamp in abiertos and b.timestamp not in hay]
        if not barras:
            return 0
        await adaptador.persist(conn, barras)
        nuevas = {b.timestamp: b for b in barras}
        hay = await adaptador.guardados(conn, symbol, min(f["start_ts"] for f in filas), max(f["end_ts"] for f in filas))
        trazados: set[datetime] = set()
        for f in filas:
            suyos = _buckets(f["start_ts"], f["end_ts"], serie.cadencia)
            rellenos = [nuevas[t] for t in suyos if t in nuevas]
            if rellenos and hay.issuperset(suyos):
                await DG.marca_recuperado(conn, int(f["id"]), adaptador.name, adaptador.meta(rellenos, f))
                trazados.update(b.timestamp for b in rellenos)
        # Un hueco al que le falta algun otro bucket sigue como esta. Lo relleno dentro de el lleva su propia fila: sin ella
        # nadie sabria que ese bucket es nuestro.
        for a, b in _tramos(nuevas.keys() - trazados, serie.cadencia, CAPTURA_LOTE):
            propia = await record_data_gap(
                conn, feed=serie.feed, feed_class="cadence", exchange=serie.exchange, market=serie.market, symbol=symbol,
                granularity=serie.granularity, start=a, end=b, evidence_type="missing_interval",
                detection_reason="parte rellena de un hueco que sigue abierto", detection_source=adaptador.name,
                expected_cadence=serie.cadencia,
            )
            await DG.marca_recuperado(conn, propia, adaptador.name, adaptador.meta(
                [nuevas[t] for t in _buckets(a, b, serie.cadencia)], None))
    return len(barras)


async def rellena_de_captura(
    conn: asyncpg.Connection,
    serie: SerieCaptura,
    *,
    simbolos: Iterable[str],
    desde: datetime,
    hasta: datetime,
    toca: Callable[[str, datetime, bool], bool],
    guarda: GuardaCaptura,
) -> tuple[int, int]:
    """Rellena desde derivados_vivo los buckets de los huecos de ``serie`` que caben en ``[desde, hasta)``, faltan en su
    tabla y ``toca(symbol, bucket, archivado)`` da por suyos (archivado: la fuente ya contesto sin el). Devuelve cuantos
    relleno y cuantos tramos aplazo porque otra conexion los tenia cogidos."""
    faltan = await buckets_que_faltan(conn, serie, simbolos=simbolos, desde=desde, hasta=hasta, toca=toca)
    return await rellena_buckets(conn, AdaptadorCaptura(conn, serie, guarda), faltan)


async def buckets_que_faltan(conn: asyncpg.Connection, serie: SerieCaptura, *, simbolos: Iterable[str], desde: datetime,
                             hasta: datetime, toca: Callable[[str, datetime, bool], bool]) -> dict[str, set[datetime]]:
    """Los buckets de los huecos de ``serie`` que caben en ``[desde, hasta)``, faltan en su tabla y ``toca`` da por suyos."""
    desde, hasta = _validated_window(desde, hasta)
    propios = sorted(set(simbolos) & set(CAPTURA_ACTIVOS))
    pedidos: dict[str, set[datetime]] = {}
    for f in await _candidatas_captura(conn, serie, propios, desde, hasta):
        for t in _buckets(f["start_ts"], f["end_ts"], serie.cadencia):
            if desde <= t and t + serie.cadencia <= hasta and toca(f["symbol"], t, f["status"] != "unresolved"):
                pedidos.setdefault(f["symbol"], set()).add(t)
    faltan = {}
    for symbol, buckets in sorted(pedidos.items()):
        hay = {f["ts"] for f in await _guardadas(conn, serie, [symbol], min(buckets), max(buckets) + serie.cadencia)}
        if buckets - hay:
            faltan[symbol] = buckets - hay
    return faltan


async def rellena_buckets(conn: asyncpg.Connection, adaptador: AdaptadorCaptura,
                          faltan: dict[str, set[datetime]]) -> tuple[int, int]:
    """Los que ``adaptador`` tenga de ``faltan``, por tramos. Devuelve cuantos relleno y cuantos tramos aplazo por un candado."""
    serie = adaptador.serie
    rellenos = aplazados = 0
    for symbol, buckets in sorted(faltan.items()):
        for a, b in _tramos(buckets, serie.cadencia, CAPTURA_LOTE):
            try:
                rellenos += await _rellena_tramo(conn, adaptador, symbol, a, b)
            except (asyncpg.exceptions.LockNotAvailableError, asyncpg.exceptions.DeadlockDetectedError) as exc:
                LOGGER.warning("captura_aplazada feed=%s symbol=%s desde=%s hasta=%s: %s", serie.feed, symbol,
                               a.isoformat(), b.isoformat(), exc)
                aplazados += 1
    return rellenos, aplazados


async def buckets_de_captura(conn: asyncpg.Connection, serie: SerieCaptura, simbolos: Iterable[str], desde: datetime,
                             hasta: datetime) -> dict[str, set[datetime]]:
    """Los buckets de ``[desde, hasta)`` que rellenamos nosotros, por simbolo: lo que dicen sus filas de data_gap."""
    propios: dict[str, set[datetime]] = {}
    for f in await conn.fetch(
        "SELECT g.symbol, b.ts::timestamptz AS ts FROM data_gap g"
        " CROSS JOIN LATERAL jsonb_array_elements_text(g.recovery_metadata->'buckets') AS b(ts)"
        " WHERE g.feed=$1 AND g.exchange=$2 AND g.market=$3 AND g.granularity=$4 AND g.symbol = ANY($5::text[])"
        " AND g.status='recovered' AND g.recovered_by = ANY($6::text[]) AND g.end_ts > $7 AND g.start_ts < $8",
        serie.feed, serie.exchange, serie.market, serie.granularity, sorted(set(simbolos)),
        list(PUBLICO_POR if serie.publica else (CAPTURA_POR,)), desde, hasta,
    ):
        if desde <= f["ts"] < hasta:
            propios.setdefault(f["symbol"], set()).add(f["ts"])
    return propios


_DIFERENCIAS: dict[tuple[str, str, datetime], tuple[float, ...]] = {}  # lo ya anotado: la ingesta relee 26 h cada 5 min


async def sin_pisar_captura(conn: asyncpg.Connection, tabla: str, records: list[tuple[object, ...]]) -> list[tuple[object, ...]]:
    """Las filas del proveedor que se pueden guardar en ``tabla``: todas menos las de los buckets que rellenamos nosotros
    (L62). Si el proveedor publica despues uno de esos con otro valor, el nuestro se queda y la diferencia va al registro,
    una vez por valor. En la transaccion del llamador: el candado dura hasta su commit. Una fila es (ts, symbol, intervalo, sus
    valores)."""
    if not records:
        return records
    serie = SERIES_CAPTURA.get(tabla) or SERIES_PUBLICAS.get((tabla, str(records[0][2])))
    if serie is None:
        return records
    await _candado_captura(conn, serie)
    desde, hasta = min(r[0] for r in records), max(r[0] for r in records) + serie.cadencia
    propios = await buckets_de_captura(conn, serie, {r[1] for r in records}, desde, hasta)
    if not propios:
        return records
    nuestras = {(f["symbol"], f["ts"]): tuple(f)[2:]
                for f in await _guardadas(conn, serie, sorted(propios), desde, hasta)
                if f["ts"] in propios[f["symbol"]]}
    for clave in [k for k in _DIFERENCIAS if k[0] == tabla and k[2] < desde]:
        del _DIFERENCIAS[clave]
    for r in records:
        nuestra, suya = nuestras.get((r[1], r[0])), tuple(r[3:])
        if nuestra is None or _igual(serie, nuestra, suya) or _DIFERENCIAS.get((tabla, r[1], r[0])) == suya:
            continue
        _DIFERENCIAS[(tabla, r[1], r[0])] = suya
        LOGGER.warning("captura_difiere_del_proveedor tabla=%s symbol=%s bucket=%s nuestra=%s proveedor=%s: se queda la nuestra",
                       tabla, r[1], r[0].isoformat(), nuestra, suya)
    return [r for r in records if (r[1], r[0]) not in nuestras]


# DE QUE FUENTES SALE CADA CIFRA DE UNA FILA DE /api/daily: un hueco anula las suyas y ninguna otra. Es la SESSION_QUERY
# de app/daily_agg.py (que tabla lee cada columna) y las columnas GENERATED de daily_session_agg en sql/schema.sql
# (cvd_diff_usd = spot - futuros de velas; cvd_diff_2v_usd = spot - futuros de dos mercados; price_chg_pct; oi_chg_usd);
# lo que calcula daily_data lleva las fuentes de lo que usa. Los nombres son los `feed` de data_gap: ohlcv_1min = ohlcv,
# futures_trades = futures_trades_agg, spot_trades = spot_trades_agg.
FUENTES_DIARIO: dict[str, tuple[str, ...]] = {
    "price_open": ("ohlcv_1min",),
    "price_high": ("ohlcv_1min",),
    "price_low": ("ohlcv_1min",),
    "price_close": ("ohlcv_1min",),
    "price_chg_pct": ("ohlcv_1min",),
    "volume_usd": ("ohlcv_1min",),
    "cvd_fut_usd": ("ohlcv_1min",),
    "cvd_fut_2v_usd": ("futures_trades",),
    "cvd_spot_usd": ("spot_trades",),
    "inst_delta_usd": ("spot_trades",),
    "cumulative_spot": ("spot_trades",),
    "cvd_spot_percentile": ("spot_trades",),
    "cvd_diff_usd": ("spot_trades", "ohlcv_1min"),
    "cumulative_diff": ("spot_trades", "ohlcv_1min"),
    "cvd_diff_percentile": ("spot_trades", "ohlcv_1min"),
    "cvd_diff_2v_usd": ("spot_trades", "futures_trades"),
    "flow_direction": ("spot_trades", "ohlcv_1min"),
    "price_response": ("spot_trades", "ohlcv_1min"),
    "oi_open": ("open_interest_5min",),
    "oi_close": ("open_interest_5min",),
    "oi_chg_usd": ("open_interest_5min",),
    "fr_avg": ("funding_rate",),
    # Los huecos «liquidations» de data_gap son del canal en directo (liquidations_realtime), no de esta tabla, que
    # llena el historico de 5 min: no la anulan. Su propia prueba es liquidation_coverage_version: sin ella ya es null
    "long_liq_usd": ("liquidations",),
    "short_liq_usd": ("liquidations",),
}
# Acumulan desde la primera sesion servida: un hueco anula la suya y todas las siguientes.
ACUMULADOS_DIARIO = ("cumulative_diff", "cumulative_spot")
# los agregados de dos mercados se cuentan en 'combined': un hueco de cualquiera de los tres los invalida
DOS_MERCADOS = ("binance", "bybit", "combined")


# Los feeds cuyos huecos anulan algo de /api/daily, en el orden en que se declaran: (feed, exchanges, market, en spot).
# open_interest y funding_rate son de binance; el OI de bybit va a su tabla y esta ruta no lo sirve
HUECOS_DIARIO = (
    ("ohlcv_1min", ("binance",), "perpetual", False),
    ("futures_trades", DOS_MERCADOS, "perpetual", False),
    ("spot_trades", DOS_MERCADOS, "spot", True),
    ("open_interest_5min", ("binance",), "perpetual", False),
    ("funding_rate", ("binance",), "perpetual", False),
)


def _consulta_huecos_diario() -> str:
    """GAP_ISLANDS_SQL una vez por feed, en UN viaje: los mismos tramos y el mismo orden que preguntando feed a feed."""
    de_un_feed = GAP_ISLANDS_SQL
    for hueco, valor in (
        ("$1", "f.feed"), ("$2::text[]", "string_to_array(f.exchanges, ',')"), ("$3", "f.market"), ("$4", "f.symbol"),
    ):
        de_un_feed = de_un_feed.replace(hueco, valor)
    return f"""
SELECT f.orden, h.*
FROM unnest($1::text[], $2::text[], $3::text[], $4::text[]) WITH ORDINALITY AS f(feed, exchanges, market, symbol, orden),
LATERAL ({de_un_feed}) AS h
"""


HUECOS_DIARIO_SQL = _consulta_huecos_diario()


async def _huecos_diarios(
    conn: asyncpg.Connection, symbol: str, activo: str, inicio: datetime, fin: datetime
) -> list[asyncpg.Record]:
    """Los huecos que bloquean en [inicio, fin) de todos los feeds de HUECOS_DIARIO, fundidos en islas."""
    filas = await conn.fetch(
        HUECOS_DIARIO_SQL,
        [feed for feed, _, _, _ in HUECOS_DIARIO],
        [",".join(bolsas) for _, bolsas, _, _ in HUECOS_DIARIO],
        [mercado for _, _, mercado, _ in HUECOS_DIARIO],
        [activo if en_spot else symbol for _, _, _, en_spot in HUECOS_DIARIO],
        inicio,
        fin,
    )
    return sorted(filas, key=lambda fila: fila["orden"])  # estable: dentro de cada feed, el orden de la consulta


def _anula_diario(
    filas: list[dict[str, Any]],
    ventanas: list[tuple[datetime, datetime] | None],
    huecos: list[asyncpg.Record],
    acumulados: tuple[str, ...] = ACUMULADOS_DIARIO,
) -> None:
    """Pone a null, en cada sesion, los campos cuya fuente (FUENTES_DIARIO) tiene un hueco dentro de ella.

    Una isla es la union, sin agujeros, de sus huecos: tocar la isla es tocar alguno. Los acumulados suman desde la
    primera sesion servida, asi que un hueco anula el suyo y todos los siguientes.
    """
    for hueco in huecos:
        campos = [campo for campo, fuentes in FUENTES_DIARIO.items() if hueco["feed"] in fuentes]
        for fila, ventana in zip(filas, ventanas, strict=True):
            if ventana is None or hueco["start_ts"] >= ventana[1]:
                continue
            for campo in campos:
                if campo in acumulados or hueco["end_ts"] > ventana[0]:
                    fila[campo] = None


def ventana_de_sesion(
    row: dict[str, Any], limites: Callable[[date], tuple[datetime, datetime]]
) -> tuple[datetime, datetime] | None:
    """La ventana REAL de una fila de /api/daily: la sesion de Nueva York que agrego.

    ``limites`` es session_bounds (app/metrics.py, que importa este modulo): la define de 09:30 a 09:30 ET, asi que no
    empieza a medianoche y no siempre mide 24 h. La fila puede traer session_date como date o como str segun por donde
    haya pasado; si no se puede resolver, se devuelve None y esa fila no se enmascara, que es preferible a enmascarar una
    ventana inventada.
    """
    valor = row.get("session_date")
    if isinstance(valor, str):
        try:
            valor = date.fromisoformat(valor)
        except ValueError:
            return None
    if not isinstance(valor, date) or isinstance(valor, datetime):
        return None
    return limites(valor)


async def enmascara_diario(
    conn: asyncpg.Connection, symbol: str, activo: str, filas: list[dict[str, Any]],
    limites: Callable[[date], tuple[datetime, datetime]], *, acumulados: tuple[str, ...] = ACUMULADOS_DIARIO,
) -> tuple[list[tuple[datetime, datetime] | None], list[asyncpg.Record]]:
    """LA regla de las filas diarias, para todo el que las lee: calla lo que toca un hueco y devuelve (ventanas, huecos).

    ``activo`` es el simbolo en spot y ``limites`` es session_bounds: los pone quien llama, que este modulo lo cargan
    colectores que no usan ni app/config.py ni app/metrics.py."""
    ventanas = [ventana_de_sesion(fila, limites) for fila in filas]
    huecos: list[asyncpg.Record] = []
    if servidas := [v for v in ventanas if v]:
        huecos = await _huecos_diarios(conn, symbol, activo, min(v[0] for v in servidas), max(v[1] for v in servidas))
        _anula_diario(filas, ventanas, huecos, acumulados)
    return ventanas, huecos
