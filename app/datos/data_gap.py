"""Las escrituras de data_gap, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones, los recortes y las lecturas siguen en los llamadores.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import asyncpg

# LA UNICA FILA QUE SE PUEDE REESCRIBIR es la que no tiene NINGUN metodo escrito. La
# noche del 2026-08-29 un --limit de recover_gaps.py archivo 10 filas con
# recovery_metadata='{}' -- sin prueba --, y K04 las cuenta como archivado en falso. Para
# repararlas hace falta poder escribir sobre una fila que ya esta 'unrecoverable', y esa
# es una capacidad peligrosa: mal acotada, permite tapar una prueba buena con otra. Se
# acota por AUSENCIA de method, no por "la prueba no se sostiene": una fila con un method
# desconocido o con una prueba mala NO se toca, se mira. Reescribir en silencio lo que no
# entiendes es como se fabrica una prueba con buena letra.
_REESCRIBIBLE = (
    "(status='unresolved' OR "
    " (status='unrecoverable' AND recovery_metadata->>'method' IS NULL))"
)

# ------------------------------------------------------------------------------------------- app/data_gaps.py
REGISTRA_SQL = """
        INSERT INTO data_gap(
          feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,
          expected_cadence,evidence_type,detection_reason,detection_source
        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
        ON CONFLICT(
          feed,exchange,market,symbol,granularity,
          start_ts,end_ts,evidence_type,detection_source
        ) DO UPDATE SET detection_reason=EXCLUDED.detection_reason
        RETURNING id
        """

REABRE_SQL = """
            UPDATE data_gap
            SET status='unresolved', resolved_at=NULL, recovered_at=NULL,
                recovered_by=NULL, resolution_reason=NULL
            WHERE id=$1 AND status='recovered'
            """

AUSENCIA_POR_ID_SQL = """
                    UPDATE data_gap
                    SET status='unrecoverable',
                        resolved_at=clock_timestamp(), recovered_at=NULL,
                        recovery_attempts=recovery_attempts+1,
                        last_recovery_attempt_at=clock_timestamp(),
                        resolution_reason=$2,
                        recovery_metadata=jsonb_build_object(
                            'method','source_response_absence',
                            'proof_source',$3::text,
                            'response_first_bucket',$4::timestamptz,
                            'response_last_bucket',$5::timestamptz,
                            'window_returned_rows',$6::int,
                            'response_returned_rows',$7::int
                        )
                    WHERE id=$1 AND status='unresolved'
                    """

CADENCIA_SQL = """
            UPDATE data_gap
            SET status='recovered',
                resolved_at=clock_timestamp(), recovered_at=clock_timestamp(),
                recovered_by='cadence_reconciliation',
                recovery_attempts=recovery_attempts+1,
                last_recovery_attempt_at=clock_timestamp(),
                resolution_reason='all expected buckets are present in explicit cadence proof',
                recovery_metadata=jsonb_build_object(
                    'method','cadence_reconciliation',
                    'proof_source',$4::text,
                    'verified_start',$2::timestamptz,
                    'verified_end',$3::timestamptz
                )
            WHERE id=$1 AND status='unresolved'
            """

# present_in_table (L4): todos los buckets de la fila estan HOY en su tabla. Por id y con el estado que se leyo (status
# y method): si otro proceso la cambio entre la lectura y esta escritura, no se pisa y la cierra la corrida siguiente.
# La traza de quien la abrio o archivo, y cuando, queda en recovery_metadata->'previous'.
EN_TABLA_SQL = """
UPDATE data_gap d
SET status='recovered',
    resolved_at=clock_timestamp(), recovered_at=clock_timestamp(),
    recovered_by='present_in_table',
    recovery_attempts=d.recovery_attempts+1,
    last_recovery_attempt_at=clock_timestamp(),
    resolution_reason='all expected buckets are present in their table',
    recovery_metadata=jsonb_build_object(
        'method','present_in_table',
        'proof_source',$4::text,
        'proof_table',$5::text,
        'checked_at',clock_timestamp(),
        'previous',jsonb_build_object(
            'status',d.status,
            'detection_source',d.detection_source,
            'detected_at',d.detected_at,
            'resolved_at',d.resolved_at,
            'resolution_reason',d.resolution_reason,
            'recovery_metadata',d.recovery_metadata
        )
    )
FROM unnest($1::bigint[], $2::text[], $3::text[]) AS e(id, status, method)
WHERE d.id=e.id AND d.status=e.status AND d.recovery_metadata->>'method' IS NOT DISTINCT FROM e.method
RETURNING d.id
"""

PARTIDO_SQL = """
        UPDATE data_gap
        SET status='unrecoverable',
            resolved_at=clock_timestamp(), recovered_at=NULL,
            recovery_attempts=recovery_attempts+1,
            last_recovery_attempt_at=clock_timestamp(),
            resolution_reason=$2,
            recovery_metadata=jsonb_build_object(
                'method','partitioned_by_source_coverage',
                'proof_source',$3::text,
                'partition_detection_source',$4::text,
                'partition_children',$5::int,
                'checked_at',clock_timestamp()
            )
        WHERE id=$1 AND status='unresolved'
        """

# Sin guarda de estado: la pone el FOR UPDATE del llamador.
IRRECUPERABLE_SQL = """
            UPDATE data_gap SET
              status='unrecoverable',resolved_at=now(),recovered_at=NULL,
              recovery_attempts=recovery_attempts+1,last_recovery_attempt_at=now(),
              resolution_reason=$2,recovery_metadata='{}'::jsonb
            WHERE id=$1
            """

FALLO_SQL = """
        UPDATE data_gap SET
          recovery_attempts=recovery_attempts+1,last_recovery_attempt_at=now(),
          resolution_reason=$2
        WHERE id=$1 AND status='unresolved'
        """

RECUPERADO_SQL = """
                UPDATE data_gap SET
                  status='recovered',resolved_at=now(),recovered_at=now(),recovered_by=$2,
                  recovery_attempts=recovery_attempts+1,last_recovery_attempt_at=now(),
                  resolution_reason='validated exact-source recovery',
                  recovery_metadata=$3::jsonb
                WHERE id=$1
                """

# CER-1 · scripts/recupera_huecos.py: el fichero diario de la bolsa tampoco dio lo que el proveedor no publico. Se cuenta en la fila, con el
# motivo, y sigue archivada con su prueba de antes: K04 no mira esta clave.
INTENTO_FICHERO_SQL = """
UPDATE data_gap SET recovery_attempts=recovery_attempts+1, last_recovery_attempt_at=now(),
       recovery_metadata = recovery_metadata || jsonb_build_object('fichero_publico', jsonb_build_object(
         'intentos', coalesce((recovery_metadata->'fichero_publico'->>'intentos')::int, 0) + 1, 'motivo', $8::text, 'visto', now()))
 WHERE feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5 AND feed_class='cadence'
   AND status='unrecoverable' AND recovery_metadata->>'method'='source_response_absence' AND start_ts<$7 AND end_ts>$6
"""

# ------------------------------------------------------------------------------ app/libro.py y app/orderflow.py
# ING1-N8: la misma regla que el order-flow (L32-P, abajo). Repetir el minuto cuando se pierde la respuesta de su COMMIT, o volver a
# arrancar antes de escribir ninguno, abria otra fila encima de la que ya lo decia: la primera vez la habia alargado, y ya no acababa en $5.
HUECO_LIBRO_SQL = """
WITH suyas AS (
  SELECT id, start_ts, end_ts FROM data_gap
   WHERE feed='libro' AND exchange=$1 AND market=$2 AND symbol=$3 AND granularity='event'
     AND evidence_type=$4 AND detection_source='app.libro' AND status='unrecoverable'
     AND start_ts<=$5 AND end_ts>=$5
), ya AS (
  SELECT 1 FROM suyas WHERE end_ts>=$6
), ext AS (
  UPDATE data_gap SET end_ts=$6
   WHERE id=(SELECT id FROM suyas ORDER BY end_ts DESC, start_ts LIMIT 1) AND NOT EXISTS (SELECT 1 FROM ya)
     AND status='unrecoverable' AND end_ts>=$5 AND end_ts<$6
  RETURNING id
)
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,resolution_reason,recovery_metadata)
SELECT 'libro','event_stream',$1,$2,$3,'event',$5,$6,$4,$7,'app.libro','unrecoverable',now(),
       'decision OF-4a: un libro que no se escucho no se rellena; el minuto queda declarado incompleto',
       '{"method": "libro_sin_cobertura", "tabla": "libro_cobertura"}'::jsonb
 WHERE NOT EXISTS (SELECT 1 FROM ext) AND NOT EXISTS (SELECT 1 FROM ya)
ON CONFLICT DO NOTHING
"""
# L32-P: declarar dos veces el mismo hueco no cambia nada. El volcado repite el minuto entero si la respuesta de su COMMIT
# se pierde (y el arranque, su parada): si una fila abierta ya cubre [$5,$6) es esa (`ya`) y no se toca; si llega a $5 o
# lo pasa sin llegar a $6, se alarga. Se alarga UNA, la que mas lejos llega: dos filas pisadas que acababan a la vez y
# empezaban igual chocaban con la clave unica, y con ella caian todos los volcados siguientes. El estado y los bordes van
# tambien fuera del subselect: si la herramienta de reposicion cierra la fila entre tanto, no se alarga y se abre otra.
# L76-A: $8 es el metodo, y dice QUE falta: orderflow_sin_cobertura (segundos) u orderflow_tope (el minuto tiene sus 60 s y
# lo que se perdio es cinta, por CINTA_TOPE o GRANDES_TOPE). Los dos caben en queue_full, y una fila no puede decir las dos
# cosas: ahi solo se alarga la del mismo metodo. Lo ya declarado (`ya`) lo esta con cualquiera.
# CIN2-N8: la fila guarda el motivo de su primer minuto. Un minuto al que le faltan operaciones con la conexion abierta
# (CON_ELLA_ABIERTA, app/orderflow_cobertura.py) y uno sin operaciones que oir no comparten fila: la puerta de 72 h los distingue por el.
# CER-1: tampoco uno que comprobo que sus celdas estan enteras (ENTERAS) y uno que no lo sabe.
HUECO_ORDERFLOW_SQL = """
WITH suyas AS (
  SELECT id, end_ts, start_ts, (evidence_type <> 'queue_full' OR recovery_metadata->>'method' = $8::text)
         AND (strpos(detection_reason, 'con ella abierta faltan ') > 0) = (strpos($7::text, 'con ella abierta faltan ') > 0)
         AND (strpos(detection_reason, '; celdas enteras') > 0) = (strpos($7::text, '; celdas enteras') > 0) AS suya
    FROM data_gap
   WHERE feed='orderflow' AND exchange=$1 AND market=$2 AND symbol=$3 AND granularity='event'
     AND evidence_type=$4 AND detection_source='app.orderflow' AND status='unrecoverable'
     AND start_ts<=$5 AND end_ts>=$5
), ya AS (
  SELECT 1 FROM suyas WHERE end_ts>=$6
), ext AS (
  UPDATE data_gap SET end_ts=$6
   WHERE id=(SELECT id FROM suyas WHERE suya ORDER BY end_ts DESC, start_ts LIMIT 1) AND NOT EXISTS (SELECT 1 FROM ya)
     AND status='unrecoverable' AND end_ts>=$5 AND end_ts<$6
  RETURNING id
)
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,resolution_reason,recovery_metadata)
SELECT 'orderflow','event_stream',$1,$2,$3,'event',$5,$6,$4,$7,'app.orderflow','unrecoverable',now(),
       'decision OF-1: un flujo de operaciones no se rellena; el minuto queda declarado incompleto',
       jsonb_build_object('method', $8::text, 'tabla', 'orderflow_cobertura')
 WHERE NOT EXISTS (SELECT 1 FROM ext) AND NOT EXISTS (SELECT 1 FROM ya)
ON CONFLICT DO NOTHING
"""

# ------------------------------------------------------------------------------------------------ app/derivados.py
# Un hueco abierto se alarga en su misma fila (la clave es su inicio); si no esta, se inserta. LG2-U: $9 son sus motivos, todos y
# con sus segundos ([[segundos, motivo], ...]), o NULL: van en recovery_metadata.motivos y cambian solo si la fila no se acorta.
HUECO_DERIVADOS_SQL = """
WITH ext AS (
  UPDATE data_gap SET end_ts=greatest(end_ts, $5),
         recovery_metadata=CASE WHEN $5 >= end_ts THEN recovery_metadata || jsonb_strip_nulls(jsonb_build_object('motivos', $9::jsonb))
                                ELSE recovery_metadata END
   WHERE feed='derivados' AND exchange=$1 AND market=$7 AND symbol=$2 AND granularity=$8
     AND evidence_type=$3 AND detection_source='app.derivados' AND start_ts=$4
  RETURNING id
)
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,resolution_reason,recovery_metadata)
SELECT 'derivados','event_stream',$1,$7,$2,$8,$4,$5,$3,$6,'app.derivados','unrecoverable',now(),
       'decision T30a: un derivado en vivo que no se leyo no se rellena (el REST solo da el valor de ahora)',
       '{"method": "derivados_sin_muestra", "tabla": "derivados_vivo"}'::jsonb
         || jsonb_strip_nulls(jsonb_build_object('motivos', $9::jsonb))
 WHERE NOT EXISTS (SELECT 1 FROM ext) AND $4 < $5
ON CONFLICT DO NOTHING
"""

# ---------------------------------------------------------------------------------------- app/scalp_collector.py
# Sin guarda de fuente ni de estado, a proposito: alarga cualquier collector_outage de liquidaciones que acabe en el
# latido. Por eso no se funde con los HUECO_*_SQL.
SILENCIO_LIQ_SQL = (
    "WITH ext AS (UPDATE data_gap SET end_ts=$3 "
    " WHERE feed='liquidations' AND exchange=$1 AND market='perpetual' AND symbol=ANY($4::text[]) "
    "   AND granularity='event' AND evidence_type='collector_outage' AND end_ts=$2 RETURNING 1) "
    "SELECT count(*) FROM ext"
)

# ---------------------------------------------------------------------------------- scripts/recupera_huecos.py
SIN_EVENTOS_SQL = """
UPDATE data_gap SET
  status='unrecoverable', resolved_at=clock_timestamp(), recovered_at=NULL,
  recovery_attempts=recovery_attempts+1, last_recovery_attempt_at=clock_timestamp(),
  resolution_reason='sin eventos del venue en el intervalo y sin liquidaciones en el agregado de 5 min' || $3::text,
  recovery_metadata=$2::jsonb || jsonb_build_object('method','liquidaciones_sin_eventos','checked_at',clock_timestamp())
 WHERE id=$1 AND status='unresolved' AND feed='liquidations' AND evidence_type <> 'queue_full'"""

# L76A-N2: nuestra captura estaba sorda. Los sucesos no se recuperan; $3 lo dice, con el importe del agregado ($4, sucesos_perdidos) o,
# de una bolsa que el agregado no cubre, con que no se sabe (perdidas_sin_importe). Esta ultima corrige tambien las que se cerraron
# «sin eventos» con el cero del agregado de otra bolsa, y `corrige` guarda que decian y desde cuando.
SUCESOS_PERDIDOS_SQL = """
UPDATE data_gap SET
  status='unrecoverable', resolved_at=clock_timestamp(), recovered_at=NULL,
  recovery_attempts=recovery_attempts+1, last_recovery_attempt_at=clock_timestamp(), resolution_reason=$3,
  recovery_metadata=$2::jsonb || jsonb_build_object('method',$4::text,'checked_at',clock_timestamp()) || CASE status WHEN 'unresolved'
    THEN '{}' ELSE jsonb_build_object('corrige', jsonb_build_object('method', recovery_metadata->>'method', 'resolved_at', resolved_at)) END
 WHERE id=$1 AND feed='liquidations' AND evidence_type <> 'queue_full' AND (status='unresolved'
    OR $4::text='liquidaciones_perdidas_sin_importe' AND status='unrecoverable' AND recovery_metadata->>'method'='liquidaciones_sin_eventos')"""

# ---------------------------------------------------------------------------------- scripts/orderflow_repone.py
GAP_REPUESTO_SQL = """
UPDATE data_gap SET
  recovery_metadata = recovery_metadata || jsonb_build_object('repone', $2::jsonb),
  recovery_attempts = recovery_attempts + 1, last_recovery_attempt_at = now(),
  status = CASE WHEN $3 THEN 'recovered' ELSE status END,
  recovered_at = CASE WHEN $3 THEN now() ELSE recovered_at END,
  recovered_by = CASE WHEN $3 THEN $4 ELSE recovered_by END,
  resolution_reason = CASE WHEN $3 THEN $5 ELSE resolution_reason END
 WHERE id = $1 AND status = 'unrecoverable'"""
GAP_SUELTO_SQL = """
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,recovered_at,recovered_by,
                     resolution_reason,recovery_metadata)
VALUES ('orderflow','event_stream',$1,$2,$3,'event',$4::timestamptz,$4::timestamptz + interval '1 minute','disconnect',
        $5,$6,'recovered',now(),now(),$6,'repuesto desde el historico publico del venue, con contraste previo',
        jsonb_build_object('repone', $7::jsonb))
ON CONFLICT DO NOTHING"""
# HAL1-N1: una fila repuesta a medias se parte. Un trozo repuesto lleva como origen «<herramienta>#<id de la fila partida>»: con
# app.orderflow, la clave unica se tragaria en silencio el hueco que el servicio declarase despues sobre esos mismos minutos.
GAP_TROZO_SQL = """
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
                     detection_source,status,detected_at,resolved_at,recovered_at,recovered_by,recovery_attempts,
                     last_recovery_attempt_at,resolution_reason,recovery_metadata)
SELECT feed,feed_class,exchange,market,symbol,granularity,$2,$3,evidence_type,detection_reason,
       CASE WHEN $5 THEN $6 || '#' || id ELSE detection_source END, CASE WHEN $5 THEN 'recovered' ELSE 'unrecoverable' END,
       detected_at, resolved_at, CASE WHEN $5 THEN now() END, CASE WHEN $5 THEN $6 END, recovery_attempts,
       last_recovery_attempt_at, CASE WHEN $5 THEN $7 ELSE recovery_metadata->'partido'->>'motivo' END,
       recovery_metadata - 'repone' || jsonb_build_object('partido', jsonb_build_object('id', id)) || $4::jsonb
  FROM data_gap WHERE id = $1
ON CONFLICT DO NOTHING"""
GAP_PARTIDO_SQL = """
UPDATE data_gap SET start_ts = $2, end_ts = $3,
  recovery_metadata = recovery_metadata - 'repone' || $4::jsonb,
  recovery_attempts = recovery_attempts + $8, last_recovery_attempt_at = CASE WHEN $8 > 0 THEN now() ELSE last_recovery_attempt_at END,
  status = CASE WHEN $5 THEN 'recovered' ELSE 'unrecoverable' END,
  recovered_at = CASE WHEN $5 THEN now() END, recovered_by = CASE WHEN $5 THEN $6 END,
  resolution_reason = CASE WHEN $5 THEN $7 ELSE $4::jsonb->'partido'->>'motivo' END
 WHERE id = $1 AND status IN ('unrecoverable', 'recovered')"""


async def registra(conn: asyncpg.Connection, feed: str, feed_class: str, exchange: str, market: str, symbol: str,
                   granularity: str, start: datetime, end: datetime, expected_cadence: timedelta | None,
                   evidence_type: str, detection_reason: str, detection_source: str) -> Any:
    """La fila del hueco o, si ya estaba, su motivo nuevo. Devuelve el id."""
    return await conn.fetchval(REGISTRA_SQL, feed, feed_class, exchange, market, symbol, granularity, start, end,
                               expected_cadence, evidence_type, detection_reason, detection_source)


async def reabre(conn: asyncpg.Connection, gap_id: int) -> str:
    """recovered -> unresolved."""
    return await conn.execute(REABRE_SQL, gap_id)


async def archiva_ausencia_por_id(conn: asyncpg.Connection, gap_id: int, reason: str, proof_source: str,
                                  first: datetime | None, last: datetime | None, dentro: int, devueltas: int) -> str:
    """source_response_absence de 6 claves, sobre una fila unresolved."""
    return await conn.execute(AUSENCIA_POR_ID_SQL, gap_id, reason, proof_source, first, last, dentro, devueltas)


async def recupera_por_cadencia(conn: asyncpg.Connection, gap_id: int, start: datetime, end: datetime,
                                proof_source: str) -> str:
    return await conn.execute(CADENCIA_SQL, gap_id, start, end, proof_source)


async def recupera_en_tabla(conn: asyncpg.Connection, esperadas: list[tuple[int, str, str | None]], proof_source: str,
                            tabla: str) -> list[int]:
    """(id, status, method) leidos -> recovered/present_in_table. Devuelve los ids que cambio."""
    filas = await conn.fetch(EN_TABLA_SQL, [e[0] for e in esperadas], [e[1] for e in esperadas],
                             [e[2] for e in esperadas], proof_source, tabla)
    return [int(f["id"]) for f in filas]


async def archiva_horizonte(conn: asyncpg.Connection, feed: str, exchange: str, market: str, symbol: str,
                            granularity: str, window_start: datetime, window_end: datetime, reason: str,
                            control_start: datetime, control_end: datetime, control_rows: int) -> str:
    return await conn.execute(
        f"""
            UPDATE data_gap
            SET status='unrecoverable',
                resolved_at=clock_timestamp(), recovered_at=NULL,
                recovery_attempts=recovery_attempts+1,
                last_recovery_attempt_at=clock_timestamp(),
                resolution_reason=$8,
                recovery_metadata=jsonb_build_object(
                    'method','provider_horizon_exhausted',
                    'window_start',$6::timestamptz,
                    'window_end',$7::timestamptz,
                    'window_returned_rows',0,
                    'control_start',$9::timestamptz,
                    'control_end',$10::timestamptz,
                    'control_returned_rows',$11::int,
                    'checked_at',clock_timestamp()
                )
            WHERE feed=$1 AND feed_class='cadence'
              AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5
              AND {_REESCRIBIBLE}
              AND start_ts >= $6 AND end_ts <= $7
        """,  # noqa: S608 -- _REESCRIBIBLE es una constante del modulo, no entrada
        feed, exchange, market, symbol, granularity, window_start, window_end, reason, control_start, control_end,
        control_rows,
    )


async def archiva_ausencia(conn: asyncpg.Connection, feed: str, exchange: str, market: str, symbol: str,
                           granularity: str, window_start: datetime, window_end: datetime, reason: str,
                           proof_source: str, first: datetime, last: datetime, window_rows: int,
                           response_rows: int) -> str:
    """source_response_absence de 9 claves (con checked_at), por ventana."""
    return await conn.execute(
        f"""
            UPDATE data_gap
            SET status='unrecoverable',
                resolved_at=clock_timestamp(), recovered_at=NULL,
                recovery_attempts=recovery_attempts+1,
                last_recovery_attempt_at=clock_timestamp(),
                resolution_reason=$8,
                recovery_metadata=jsonb_build_object(
                    'method','source_response_absence',
                    'proof_source',$9::text,
                    'response_first_bucket',$10::timestamptz,
                    'response_last_bucket',$11::timestamptz,
                    'window_start',$6::timestamptz,
                    'window_end',$7::timestamptz,
                    'window_returned_rows',$12::int,
                    'response_returned_rows',$13::int,
                    'checked_at',clock_timestamp()
                )
            WHERE feed=$1 AND feed_class='cadence'
              AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5
              AND {_REESCRIBIBLE}
              AND start_ts >= $6 AND end_ts <= $7
        """,  # noqa: S608 -- _REESCRIBIBLE es una constante del modulo, no entrada
        feed, exchange, market, symbol, granularity, window_start, window_end, reason, proof_source, first, last,
        window_rows, response_rows,
    )


async def archiva_sin_eventos(conn: asyncpg.Connection, gap_id: int, prueba: str, cola: str = "") -> str:
    """Un hueco de liquidaciones en el que no hubo nada que perder. La prueba la re-deriva K04."""
    return await conn.execute(SIN_EVENTOS_SQL, gap_id, prueba, cola)


async def cierra_partido(conn: asyncpg.Connection, gap_id: int, reason: str, proof_source: str,
                         partition_source: str, hijos: int) -> str:
    return await conn.execute(PARTIDO_SQL, gap_id, reason, proof_source, partition_source, hijos)


async def marca_irrecuperable(conn: asyncpg.Connection, gap_id: int, reason: str) -> str:
    return await conn.execute(IRRECUPERABLE_SQL, gap_id, reason)


async def apunta_fallo(conn: asyncpg.Connection, gap_id: int, reason: str) -> str:
    return await conn.execute(FALLO_SQL, gap_id, reason)


async def marca_recuperado(conn: asyncpg.Connection, gap_id: int, recovered_by: str, metadata: str) -> str:
    return await conn.execute(RECUPERADO_SQL, gap_id, recovered_by, metadata)


async def apunta_intento_fichero(conn: asyncpg.Connection, feed: str, exchange: str, market: str, symbol: str, granularity: str,
                                 desde: datetime, hasta: datetime, motivo: str) -> str:
    return await conn.execute(INTENTO_FICHERO_SQL, feed, exchange, market, symbol, granularity, desde, hasta, motivo[:300])


async def declara_hueco(conn: asyncpg.Connection, feed: str, venue: str, mercado: str, activo: str, evidencia: str,
                        desde: datetime, hasta: datetime, motivo: str,
                        metodo: str = "orderflow_sin_cobertura") -> str:
    """libro u orderflow: alarga la fila contigua de la misma evidencia o abre otra. `metodo`, solo en orderflow."""
    if feed == "libro":
        return await conn.execute(HUECO_LIBRO_SQL, venue, mercado, activo, evidencia, desde, hasta, motivo)
    if feed == "orderflow":
        return await conn.execute(HUECO_ORDERFLOW_SQL, venue, mercado, activo, evidencia, desde, hasta, motivo, metodo)
    raise ValueError(f"declara_hueco solo es de libro y orderflow, no de {feed!r}")


async def recorta_hueco(conn: asyncpg.Connection, gap_id: int, hasta: datetime, motivo: str | None) -> bool:
    """CIN2-N10: la fila acaba en `hasta` y, con `motivo`, lo dice. False, sin tocarla, si otra ya dice esos mismos minutos (la clave
    unica): con ella caeria el volcado."""
    return bool(await conn.fetchval("""
        UPDATE data_gap g SET end_ts=$2, detection_reason=coalesce($3, detection_reason)
         WHERE id=$1 AND NOT EXISTS (SELECT 1 FROM data_gap o WHERE o.id<>g.id AND o.feed=g.feed AND o.exchange=g.exchange
                     AND o.market=g.market AND o.symbol=g.symbol AND o.granularity=g.granularity AND o.start_ts=g.start_ts
                     AND o.end_ts=$2 AND o.evidence_type=g.evidence_type AND o.detection_source=g.detection_source)
        RETURNING true""", gap_id, hasta, motivo))


async def tope_a_cobertura(conn: asyncpg.Connection, venue: str, activo: str, minuto: datetime) -> None:
    """LR6-N3: `minuto` perdio cinta y se cerro con 60 s que despues bajaron (app.orderflow.rebaja_minuto). Su hueco deja de decir
    orderflow_tope, que afirma los 60 s, y dice lo que habria dicho de saberse al cerrar: tampoco que sus celdas esten enteras (CER-1).
    La fila entera: si junta minutos con sus 60 s, su cuenta de operaciones los sostiene (K04, la misma prueba de las filas de antes de L76-A)."""
    await conn.execute("""
        UPDATE data_gap SET recovery_metadata = recovery_metadata || '{"method": "orderflow_sin_cobertura"}'::jsonb,
               detection_reason = replace(detection_reason, '; celdas enteras', '')
         WHERE feed='orderflow' AND exchange=$1 AND symbol=$2 AND start_ts<=$3 AND end_ts>$3
           AND recovery_metadata->>'method'='orderflow_tope'""", venue, activo, minuto)



async def declara_hueco_derivados(conn: asyncpg.Connection, venue: str, activo: str, evidencia: str, desde: datetime,
                                  hasta: datetime, motivo: str, mercado: str = "perp",
                                  granularidad: str = "5s", motivos: list[list[Any]] | None = None) -> str:
    """derivados: alarga la fila abierta que empieza en `desde` o abre otra. L68: los trimestrales, con su mercado y su
    cadencia ('trimestral', '1min'). motivos: [[segundos, motivo], ...] desde `desde`, en orden."""
    return await conn.execute(HUECO_DERIVADOS_SQL, venue, activo, evidencia, desde, hasta, motivo, mercado,
                              granularidad, json.dumps(motivos) if motivos else None)

# ------------------------------------------------------------------------------------------ scripts/spot_repone.py
# La marca de un tramo repuesto en spot_trades_agg: nace cerrada (recovered), asi que no tapa nada, y dice de donde salio.
MARCA_SPOT_SQL = """
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,recovered_at,recovered_by,
                     resolution_reason,recovery_metadata)
VALUES ('spot_trades','event_stream',$1,'spot',$2,'event',$3,$4,'disconnect',
        $7,$5,'recovered',now(),now(),$5,$8,jsonb_build_object('repone', $6::jsonb))
RETURNING id"""
MOTIVO_SPOT = ("minutos que faltaban o quedaron cortos en spot_trades_agg",
               "repuesto desde el fichero publico del dia, con contraste previo")
# LR10-R: no falto nada; lo que faltaba era decirlo
MOTIVO_SPOT_SIN_SEGUNDOS = ("minutos de spot_trades_agg que no decian cuantos segundos cubren",
                            "el fichero publico del dia prueba que estan enteros; sus cifras no cambian")
# VEL-1, tools/archivo/repone_velas.py: la marca de un tramo de velas (o de long_short_ratio) puesto desde el fichero de la
# bolsa. Tambien nace cerrada. De un dia como mucho: app/datos/ohlcv.py la busca asi antes de guardar lo del proveedor.
MARCA_VELAS_SQL = """
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,recovered_at,recovered_by,
                     resolution_reason,recovery_metadata)
VALUES ($1,'event_stream','binance','perpetual',$2,$3,$4,$5,'source_failure',
        'filas que faltaban o no eran las de la bolsa',$6,'recovered',now(),now(),$6,
        $8,jsonb_build_object('repone', $7::jsonb))
ON CONFLICT DO NOTHING RETURNING id"""
QUITA_MARCAS_SPOT_SQL = "DELETE FROM data_gap WHERE id = ANY($1::bigint[]) AND feed = 'spot_trades' AND detection_source = $2"


async def alarga_silencio_liquidaciones(conn: asyncpg.Connection, exchange: str, desde: datetime, hasta: datetime,
                                        simbolos: list[str]) -> Any:
    """Cuantas filas acababan en `desde` y ahora acaban en `hasta`."""
    return await conn.fetchval(SILENCIO_LIQ_SQL, exchange, desde, hasta, simbolos)


async def archiva_sucesos_perdidos(conn: asyncpg.Connection, gap_id: int, prueba: str, razon: str,
                                   metodo: str = "liquidaciones_sucesos_perdidos") -> str:
    """unresolved -> unrecoverable: faltan los sucesos; el importe se sabe por el agregado (`prueba`) o, con el otro metodo, no se sabe."""
    return await conn.execute(SUCESOS_PERDIDOS_SQL, gap_id, prueba, razon, metodo)


async def repone(conn: Any, gap_id: int, meta: str, completo: bool, fuente: str, razon: str) -> Any:
    return await conn.execute(GAP_REPUESTO_SQL, gap_id, meta, completo, fuente, razon)


async def repone_suelto(conn: Any, venue: str, mercado: str, activo: str, ts: datetime, motivo: str, fuente: str,
                        meta: str) -> Any:
    return await conn.execute(GAP_SUELTO_SQL, venue, mercado, activo, ts, motivo, fuente, meta)


async def trozo(conn: Any, gap_id: int, desde: datetime, hasta: datetime, meta: str, hecho: bool, fuente: str, razon: str) -> None:
    """Un trozo de la fila `gap_id`, ya partida: repuesto (`hecho`) o tal como estaba ella. `meta`: su repone, si lo lleva."""
    await conn.execute(GAP_TROZO_SQL, gap_id, desde, hasta, meta, hecho, fuente, razon)


async def parte(conn: Any, gap_id: int, desde: datetime, hasta: datetime, meta: str, hecho: bool, fuente: str, razon: str,
                intentos: int = 1) -> None:
    """La fila que se parte se queda con uno de sus trozos. `meta`: partido (de que fila entera viene) y su repone, si lo lleva."""
    await conn.execute(GAP_PARTIDO_SQL, gap_id, desde, hasta, meta, hecho, fuente, razon, intentos)


async def junta(conn: Any, gap_id: int, desde: datetime, hasta: datetime, motivo: str) -> None:
    """La fila partida, otra vez entera y como estaba sin reponer. Sus trozos se quitan antes (quita_trozos)."""
    await conn.execute("""
        UPDATE data_gap SET start_ts = $2, end_ts = $3, status = 'unrecoverable', recovered_at = NULL, recovered_by = NULL,
               resolution_reason = $4, recovery_metadata = recovery_metadata - 'partido' - 'repone'
         WHERE id = $1""", gap_id, desde, hasta, motivo)


async def quita_trozos(conn: Any, gap_id: int, ids: list[int]) -> None:
    """Los trozos `ids` de la fila `gap_id`. A ella, nunca."""
    await conn.execute("""
        DELETE FROM data_gap WHERE id = ANY($2::bigint[]) AND id <> $1 AND feed = 'orderflow'
           AND recovery_metadata->'partido'->>'id' = $1::bigint::text""", gap_id, ids)


async def devuelve(conn: Any, fila: str) -> None:
    """Una fila partida, byte a byte como en la copia (row_to_json)."""
    await conn.execute("""
        UPDATE data_gap d SET start_ts = v.start_ts, end_ts = v.end_ts, status = v.status, resolved_at = v.resolved_at,
               recovered_at = v.recovered_at, recovered_by = v.recovered_by, resolution_reason = v.resolution_reason,
               recovery_attempts = v.recovery_attempts, last_recovery_attempt_at = v.last_recovery_attempt_at,
               recovery_metadata = v.recovery_metadata
          FROM json_populate_record(NULL::data_gap, $1::json) v WHERE d.id = v.id""", fila)


async def devuelve_trozo(conn: Any, fila: str) -> None:
    """Un trozo que ya habia, byte a byte como en la copia y con su id."""
    await conn.execute("""
        INSERT INTO data_gap OVERRIDING SYSTEM VALUE SELECT v.* FROM json_populate_record(NULL::data_gap, $1::json) v""", fila)


async def reabre_repuesto(conn: asyncpg.Connection, antes: str, meta: str) -> None:
    """El estado que la fila tenia en la copia (tambien «sin resolver»), con su origen contado de nuevo. El final no: el vivo
    pudo alargarla."""
    await conn.execute("""
        UPDATE data_gap d SET status = v.status, resolved_at = v.resolved_at, recovered_at = v.recovered_at, recovered_by = v.recovered_by,
               resolution_reason = v.resolution_reason, recovery_attempts = v.recovery_attempts,
               last_recovery_attempt_at = v.last_recovery_attempt_at, recovery_metadata = $2::jsonb
          FROM json_populate_record(NULL::data_gap, $1::json) v WHERE d.id = v.id""", antes, meta)


async def quita_sueltos(conn: asyncpg.Connection, venue: str, claves: list[tuple[str, datetime]], fuente: str,
                        habia: list[int]) -> None:
    """Las filas propias de un minuto que la reposicion anadio (repone_suelto), menos las que ya habia."""
    await conn.execute("""
        DELETE FROM data_gap g USING unnest($1::text[], $2::timestamptz[]) AS m(symbol, ts)
         WHERE g.feed = 'orderflow' AND g.exchange = $3 AND g.symbol = m.symbol AND g.start_ts = m.ts
           AND g.detection_source = $4 AND g.id <> ALL($5::bigint[])""",
                       [c[0] for c in claves], [c[1] for c in claves], venue, fuente, habia)


async def deshace_rebaja(conn: asyncpg.Connection, fuera: list[int], finales: list[tuple[int, datetime]]) -> None:
    """LR8-B-R: lo que declaro app.orderflow.rebaja_minuto en una corrida que se deshace: `fuera`, las filas que abrio; `finales`, donde
    acababan las que alargo."""
    await conn.execute("DELETE FROM data_gap WHERE id = ANY($1::bigint[])", fuera)
    await conn.execute("UPDATE data_gap g SET end_ts = v.fin FROM unnest($1::bigint[], $2::timestamptz[]) AS v(id, fin) WHERE g.id = v.id",
                       [i for i, _ in finales], [fin for _, fin in finales])


async def marca_spot(conn: asyncpg.Connection, venue: str, activo: str, desde: datetime, hasta: datetime, fuente: str,
                     meta: str, motivo: tuple[str, str] = MOTIVO_SPOT) -> Any:
    """La fila de un tramo repuesto de spot_trades_agg. Devuelve su id. motivo: (que le pasaba, como se resolvio)."""
    return await conn.fetchval(MARCA_SPOT_SQL, venue, activo, desde, hasta, fuente, meta, *motivo)


async def quita_marcas_spot(conn: asyncpg.Connection, ids: list[int], fuente: str) -> str:
    return await conn.execute(QUITA_MARCAS_SPOT_SQL, ids, fuente)


async def marca_velas(conn: asyncpg.Connection, feed: str, symbol: str, intervalo: str, desde: datetime, hasta: datetime,
                      fuente: str, meta: str, razon: str = "puesto desde el fichero publico de la bolsa, fila entera") -> Any:
    """Su id, o None si ese tramo ya lo decia otra reposicion."""
    return await conn.fetchval(MARCA_VELAS_SQL, feed, symbol, intervalo, desde, hasta, fuente, meta, razon)


async def declara_libro_parado(conn: asyncpg.Connection, venue: str, mercado: str, activo: str, desde: datetime, hasta: datetime, fuente: str,
                               motivo: str, prueba: str) -> Any:
    """CAB-2 (CIN1-N5): un tramo que se guardo como bueno con el libro parado. Su id; la prueba, en la fila. Nunca alarga la de otro."""
    return await conn.fetchval("""
        INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                             detection_reason,detection_source,status,resolved_at,resolution_reason,recovery_metadata)
        VALUES ('libro','event_stream',$1,$2,$3,'event',$4,$5,'source_failure',$7,$6,'unrecoverable',now(),
                'decision OF-4a: un libro que no se escucho no se rellena; el minuto queda declarado incompleto',
                jsonb_build_object('method','libro_sin_cobertura','tabla','libro_cobertura','prueba',$8::jsonb))
        RETURNING id""", venue, mercado, activo, desde, hasta, fuente, motivo, prueba)


async def adjunta_prueba(conn: asyncpg.Connection, feed: str, symbol: str, intervalo: str, desde: datetime, hasta: datetime, fuente: str,
                         meta: str) -> str:
    """CAB-2: a lo recien archivado por `fuente`, que se pregunto, cuando y que contesto la bolsa. K04 no mira esa clave."""
    return await conn.execute("""
        UPDATE data_gap SET recovery_metadata = recovery_metadata || $7::jsonb
         WHERE feed=$1 AND exchange='binance' AND market='perpetual' AND symbol=$2 AND granularity=$3 AND start_ts>=$4 AND end_ts<=$5
           AND status='unrecoverable' AND recovery_metadata->>'method'='source_response_absence'
           AND recovery_metadata->>'proof_source'=$6 AND NOT recovery_metadata ? 'prueba'""", feed, symbol, intervalo, desde, hasta, fuente, meta)


async def quita_marcas_velas(conn: asyncpg.Connection, ids: list[int], fuente: str) -> str:
    return await conn.execute("DELETE FROM data_gap WHERE id = ANY($1::bigint[]) AND detection_source = $2", ids, fuente)
