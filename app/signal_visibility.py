from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import asyncpg

from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# PR25: research knowledge-time visibility certification.
#
# A3-01 fix. PR11 must never treat a pre-commit timestamp (created_at,
# finalized_at) as proof that a row was historically knowable: those columns
# are populated with clock_timestamp() BEFORE the enclosing collector
# transaction commits, so a fixed historical cutoff can fall after the stored
# timestamp but before the actual COMMIT. This module adds a NEW, ADDITIVE,
# APPEND-ONLY certification contract instead of reinterpreting those columns.
#
# verified_visible_at means: "a later transaction successfully read the
# already-committed source state, and only AFTER that successful read
# obtained this PostgreSQL clock timestamp." It is a conservative upper bound
# proving the source was externally visible no later than verified_visible_at.
# It is NOT a PostgreSQL commit timestamp and must never be documented as one.
#
# The timestamp sequence is always:
#   1. a NEW transaction starts, strictly after the source-writing
#      transaction has already committed
#   2. SELECT and validate the committed source state (candidate selection)
#   3. SELECT clock_timestamp()
#   4. INSERT the append-only certificate
# Never the reverse: clock_timestamp() is never read before the source SELECT.
#
# RESEARCH_VISIBILITY_VERSION = 1 certifies exactly ONE frozen scientific
# tuple, hardcoded below rather than imported from each module's "current"
# constant. This is deliberate: if evidence_version, context_version,
# outcome_version, execution_snapshot_version, the outcome horizon grid or
# the execution exchange set advance again in a future PR, this module must
# NOT silently start certifying the new shape under the same
# visibility_version -- a new RESEARCH_VISIBILITY_VERSION and a new frozen
# shape must be defined explicitly, exactly like PR11 spec v2's tuple. There
# is no v1-v5 backfill: RESEARCH_VISIBILITY_VERSION=1 only ever applies to
# evidence_version=6, the frozen horizon grid and the frozen exchange set
# below.
#
# K75 · PUERTA CONCEDIDA POR ALEJANDRO 2026-08-31. La v2 se declara para la evidencia 7
# EXACTAMENTE como este comentario exigia: version NUEVA con tupla NUEVA, en vez de
# ensanchar la 1. Las otras tres patas -- contexto, outcome y snapshot de ejecucion -- NO
# se mueven, y eso NO es pereza: se midio que no habian cambiado. Las 6 observaciones de
# evidencia 7 con el bundle entero traen context_version=1, snapshot_version=1 y los 8
# horizontes con outcome_version=1, o sea la misma forma que la v1 salvo la evidencia.
#
# Y SE CONCEDIO EN EL MISMO CAMBIO QUE LOS DOS CHECK, por una razon medida y no razonada:
# los dos tienen la forma "visibility_version <> 1 OR <regla>", asi que con
# visibility_version=2 el primer disyuntivo es TRUE y el CHECK ENTERO PASA TRIVIALMENTE.
# Declarar la version sin fijar su tupla cambiaria una deuda VISIBLE -- K25 en rojo,
# contando y con su tasa -- por una puerta abierta INVISIBLE. Es la quinta y sexta
# instancia de la enfermedad que cerro #111, y esta vez se cierra a la vez que se abre.
#
# LA EVIDENCIA 6 NO QUEDA HUERFANA, y es lo primero que habia que descartar antes de
# mover el contrato: esta DRENADA. 785684 outcomes finales con cero sin certificado y
# 68868 bundles completos con cero sin certificar. Cambiar el objetivo del certificador
# de la 6 a la 7 no abandona trabajo a medias.
#
# L56-R · LA v3 ES LA EVIDENCIA 7 CON EL RESULTADO DE LA VERSION 2 (parte del punto medio de Binance), y NO retira a
# la v2: al cambiar el codigo quedan resultados de la version 1 por terminar -hasta 240 min de horizonte mas la
# liquidacion- y por certificar, y los certifica la v2, que es la suya. La version del RESULTADO decide que
# visibilidad lleva cada fila; las dos salen de la misma pasada, con un solo cursor, porque una observacion tiene
# sus ocho resultados de una sola version y por tanto un solo certificado posible.
# ---------------------------------------------------------------------------

RESEARCH_VISIBILITY_VERSION = 3

_CERTIFIED_EVIDENCE_VERSION = 7
_CERTIFIED_CONTEXT_VERSION = 1
# version del resultado -> visibilidad que lo certifica. Literales: una version nueva del resultado no se certifica
# hasta que alguien declare aqui (y en los dos CHECK de sql/schema.sql) con cual.
_VISIBILITY_BY_OUTCOME_VERSION: dict[int, int] = {1: 2, 2: RESEARCH_VISIBILITY_VERSION}
_CERTIFIED_OUTCOME_VERSION = 2
_CERTIFIED_EXECUTION_SNAPSHOT_VERSION = 1

# EL CONTRATO, EXPUESTO PARA QUE SE PUEDA EJECUTAR EN VEZ DE LEERSE.
#
# El mapa es PRIVADO y la funcion es lo unico publico, y no es estilo: es la leccion de
# K71. Un vigilante que comprueba "existe un diccionario" no se distingue del codigo que
# le pedia el simbolo canonico a las dos bolsas; solo EJECUTAR la traduccion los separa.
# Asi que K25 no puede leer el conjunto certificable: tiene que sacar las versiones VIVAS
# de signal_observation y preguntar por cada una. Una version nueva que produccion empiece
# a escribir aparece sola en esa comparacion, sin que nadie acuerde de tocar el check.
#
# Deriva de _CERTIFIED_EVIDENCE_VERSION en vez de repetir el numero, para que no haya dos
# sitios que puedan discrepar: el certificador pasa esa misma constante como parametro de
# su consulta (:146 y :180), asi que la fuente sigue siendo una sola. Por eso este mapa NO
# se toco al pasar a la v2: sigue la constante sola.
#
# CONSECUENCIA DE LA v2 QUE SE DECLARA EN VEZ DE DESCUBRIRSE DESPUES: a partir de ahora
# este mapa dice que la evidencia 6 NO tiene contrato, porque el certificador ya no la
# mira. No gatea nada y esta medido: (b) de K25 solo muerde si la version SIGUE VIVA, y la
# 6 dejo de escribirse; y sus finales estan certificados al 100 % -- 785684 con cero sin
# certificado --, asi que tampoco aporta a (a). Quedan 2361 outcomes de evidencia 6 en
# 'pending', TODOS vencidos el 2026-08-28 por el apagon: mientras sigan pending no son
# finales y no entran en el conjunto elegible. Si algun dia se evaluasen, apareceran en
# (b) como version sin contrato y PARADA -- visibles, sin gatear -- que es exactamente
# donde tienen que salir.
_CERTIFICATION_CONTRACT: dict[tuple[int, int], int] = {
    (_CERTIFIED_EVIDENCE_VERSION, outcome_version): visibility_version
    for outcome_version, visibility_version in _VISIBILITY_BY_OUTCOME_VERSION.items()
}


def visibility_version_for_evidence(
    evidence_version: int, outcome_version: int = _CERTIFIED_OUTCOME_VERSION
) -> int | None:
    """La visibility_version que certifica esa evidencia con esa version del resultado, o None si NO HAY CONTRATO.

    None no es "todavia no le ha tocado": es que nadie ha declarado como se certifica esa
    forma. La cabecera de este modulo lo dice para v1-v5 y vale igual hacia adelante --
    "no v1-v5 backfill" --, asi que una evidencia sin contrato NO se certifica nunca por
    si sola, por mucho que el certificador siga corriendo. Distinguir las dos cosas es
    justo lo que K25 no sabia hacer el 2026-08-31: contaba como "certificado que falta" lo
    que en realidad era "contrato que nadie ha escrito", y con la evidencia 7 viva eso
    crecia a ~1600/h sin que el check dijera que estaba acelerando.
    """
    return _CERTIFICATION_CONTRACT.get((int(evidence_version), int(outcome_version)))

# Frozen v1 bundle-completeness shape. Literal, not imported from
# app.signal_outcomes.OUTCOME_HORIZONS_MINUTES / app.signal_execution.
# EXECUTION_EXCHANGES: a future horizon or exchange change must define a new
# visibility contract/version instead of silently changing what
# visibility_version=1 certifies.
_CERTIFIED_OUTCOME_HORIZONS: tuple[int, ...] = (1, 3, 5, 15, 30, 60, 120, 240)
_CERTIFIED_EXECUTION_EXCHANGES: tuple[str, ...] = ("binance", "bybit")

DEFAULT_CERTIFICATION_BATCH_SIZE = 500

# La ventana que se escanea buscando pendientes antes de mirar si el bundle esta
# completo. Existe porque filtrar la completitud en el mismo WHERE que el anti-join
# es lo que paro la certificacion: el planificador no sabe estimar la selectividad de
# las dos subconsultas COUNT(DISTINCT), calculaba rows=1 donde habia 17982, y elegia
# un nested loop con Join Filter contra signal_replay_frame. Medido en 140 el
# 2026-08-25: coste 4091158 y TimeoutError cada 40 s sin certificar ni una fila.
# Sacando primero los pendientes por indice y mirando la completitud solo sobre esta
# ventana, el trabajo por pasada deja de depender del tamano de las tablas.
_CERTIFICATION_SCAN_MULTIPLIER = 4


@dataclass(frozen=True, slots=True)
class _Tramo:
    certificadas: int
    lleno: bool  # quedaron candidatas sin mirar dentro del tramo: la pasada acaba aqui
    sigue: int | None  # la primera fila despues del tramo, donde empieza el siguiente; None: no hay mas
    cursor: int = 0  # hasta donde puede ir el cursor cuando esta transaccion confirme


@dataclass(frozen=True, slots=True)
class CertificationCycleResult:
    bundles_certified: int
    final_outcomes_certified: int


# PR 17 (T10b) · EL CURSOR. Las dos busquedas recorrian cada pasada sus tablas DESDE EL PRINCIPIO: en 140, ~3,6
# veces por minuto, toda signal_outcome (la evidencia 6 entera sobrevive al anti-join contra los certificados v2
# y cada fila buscaba su observacion: 18,3e9 busquedas por indice) y toda signal_observation, para dar las pocas
# filas nuevas de la cola. El cursor es el id por debajo del cual NINGUNA fila puede volver a ser candidata: todas
# estan certificadas (los certificados son de solo anadir) o no son certificables NUNCA (evidencia, version y
# observacion de una fila no cambian). Asi que la busqueda con `id >= cursor` da EXACTAMENTE las mismas filas.
#
# Por que avanza solo hasta min(primera abierta, r + 1), con r = el id mas alto de una fila creada hace mas de
# _CURSOR_MARGEN_SEGUNDOS: los ids se reparten al insertar y se hacen visibles al confirmar, en otro orden. Una fila x < r
# que aun no se ve tendria su transaccion abierta desde antes de crearse r, hace mas del margen (la piscina de la
# app corta a 20 s por sentencia y a 30 s ociosa en transaccion), asi que no existe; una x > r queda >= cursor.
# "Abierta" es la primera fila que aun puede certificarse cuando la transaccion confirme: la primera de la ventana que
# la pasada no certifica (bundles) o la primera salida certificable que sigue en 'pending' (salidas finales).
# Vive en memoria del proceso que certifica (un recolector, una base). Al arrancar vale 0 y se busca UNA vez en los
# certificados ya escritos (CERT1, abajo); si de ellos no sale, se recorre todo por tramos.
_CURSOR_MARGEN_SEGUNDOS = 3600

# CERT1 · EL ARRANQUE. La primera pasada de cada proceso recorria toda la historia (5,9 a 19,6 s en 140 contra un
# statement_timeout de 20 s: tres cancelaciones tras el despliegue del 2026-12-22) y crece cada dia. El cursor de
# salida se LEE de los certificados, sin guardar nada nuevo:
#
#   Una pasada certifica las candidatas de id MAS BAJO, en orden. Asi que si dejo un certificado de la fila M a la hora
#   V, ninguna fila de id < M era candidata y quedo sin certificado: todo lo que hoy siga abierto por debajo de M
#   (a) seguia pendiente, y hoy sigue (se busca en signal_outcome_due_idx) o paso a final despues de V (se busca por
#   finalized_at en signal_outcome_status_finalized_idx), o (b) no era visible a la hora V, y entonces se creo despues de
#   V menos el margen: su id es mayor que el de cualquier fila creada antes. El margen, el del cursor, cubre tambien lo
#   que va de poner finalized_at a confirmarlo y lo que dura una pasada de varios tramos (quien termina las salidas es
#   el mismo bucle que certifica, y antes de certificar), y un reloj que salte atras hasta eso. Un certificado con la
#   hora por venir no se usa.
#
# No depende del tamaño del lote ni de que la ultima pasada acabara: vale con cualquier certificado. Solo cuentan los de
# RESEARCH_VISIBILITY_VERSION, porque los escribio un codigo con ESTE contrato (cambiarlo obliga a subir la version, ver
# la cabecera); uno anterior no miraba los resultados de la version 2 y no dice nada de ellos.
# De las observaciones basta (b): observacion, marco, libros y resultados entran en la misma transaccion
# (app/signal_ledger.py), asi que una incompleta no se completa despues.
_ARRANQUE_CERTIFICADOS = 2_000
# Salidas terminadas desde V: unas 1.400 por hora en 140. Con mas que esto (la certificacion llevaba dias parada) no se
# buscan una a una: se recorre todo por tramos.
_ARRANQUE_FINALES = 50_000

# CERT1 · LOS TRAMOS. Cada pasada va del cursor al final en trozos de ids, cada uno en su transaccion, y el cursor se
# mueve cuando confirma: una consulta que se corta no deshace los anteriores ni lo deja por delante de lo leido. El trozo
# se encoge si se corta o si pasa de medio tercio del statement_timeout, y vuelve a crecer. Por debajo de la primera
# abierta lo recorrido queda en el cursor, y ahi la vuelta se corta a los _VUELTA_SEGUNDOS para no parar el bucle de las
# señales; por encima no se corta, porque la siguiente tendria que empezar otra vez. LOS HUECOS SE SALTAN: en 140 hay 580
# millones de ids para 6,8 millones de salidas (hasta L56-R, cada despliegue gastaba uno por fila en la siembra de
# sql/schema.sql). El cursor cruza un hueco con la regla de siempre: solo si detras hay una fila de hace mas del margen.
_TERCIO_DEL_TOPE_SEGUNDOS = 20 / 3  # statement_timeout de app/db.py (create_pool)
_VUELTA_SEGUNDOS = 2.0
_TRAMO_MINIMO = 1_000
_TRAMO_OBSERVACIONES = 15_000
_TRAMO_SALIDAS = 120_000  # ocho por observacion
_SIN_TECHO = 2**63 - 1

# CERT1 · lo que puede llevar sin acabar una pasada entera antes de que se diga (log y latido de scalp).
CERTIFICACION_ATRASADA_SEGUNDOS = 900


@dataclass(slots=True)
class _Tramos:
    maximo: int
    tamano: int = 0
    buscado: bool = False  # el arranque se busca una vez por proceso
    entera: bool = False  # la ultima pasada llego al final

    def __post_init__(self) -> None:
        self.tamano = self.tamano or self.maximo

    def cortado(self) -> None:
        # el tope baja a la mitad del que se corto: creciendo otra vez hasta el, se cortaria otra vez
        self.maximo = max(_TRAMO_MINIMO, self.tamano // 2)
        self.tamano = max(_TRAMO_MINIMO, self.tamano // 4)

    def tardo(self, segundos: float) -> None:
        if segundos > _TERCIO_DEL_TOPE_SEGUNDOS / 2:
            self.tamano = max(_TRAMO_MINIMO, self.tamano // 2)
        elif segundos < 1:
            self.tamano = min(self.maximo, self.tamano * 2)


@dataclass(slots=True)
class CertificationCursor:
    observation_id: int = 0
    outcome_id: int = 0
    observaciones: _Tramos = field(default_factory=lambda: _Tramos(_TRAMO_OBSERVACIONES))
    salidas: _Tramos = field(default_factory=lambda: _Tramos(_TRAMO_SALIDAS))
    ultima_entera: float = field(default_factory=time.monotonic)


def aviso_de_atraso(cursor: CertificationCursor, ahora: float) -> str | None:
    """Lo que hay que decir si no se acaba una pasada entera desde hace CERTIFICACION_ATRASADA_SEGUNDOS; None si va bien.
    Sin «:» ni «;»: va en el detalle del latido, que se parte por ellos."""
    segundos = ahora - cursor.ultima_entera
    if segundos < CERTIFICACION_ATRASADA_SEGUNDOS:
        return None
    return f"certificacion de señales sin una pasada entera desde hace {int(segundos // 60)} min"


def _avanza(cursor: int, primera_abierta: int | None, ultima_vieja: int | None, hasta: int = _SIN_TECHO) -> int:
    """`hasta`: el final (sin incluir) de lo leido, con el hueco que le siga."""
    if ultima_vieja is None:
        return cursor
    tope = min(ultima_vieja + 1, hasta)
    if primera_abierta is not None:
        tope = min(tope, primera_abierta)
    return max(cursor, tope)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _validate_batch_size(batch_size: int) -> None:
    if not 1 <= batch_size <= 10_000:
        raise ValueError("batch_size must be between 1 and 10000")


async def _ultima_vieja(conn: asyncpg.Connection, sql: str, desde: int) -> int | None:
    """El id mas alto (>= desde) de una fila creada hace mas de _CURSOR_MARGEN_SEGUNDOS: recorre la pk hacia
    atras solo por lo creado en ese margen."""
    valor = await conn.fetchval(sql, desde, _CURSOR_MARGEN_SEGUNDOS)
    return None if valor is None else int(valor)


async def _sigue(conn: asyncpg.Connection, sql: str, hasta: int) -> int | None:
    """La primera fila de id >= hasta. DESPUES de las candidatas: una que se vea entre las dos lecturas sale aqui."""
    return None if hasta == _SIN_TECHO else await conn.fetchval(sql, hasta)


async def _primera_pendiente(conn: asyncpg.Connection, desde: int, hasta: int) -> int | None:
    """La primera salida certificable de [desde, hasta) que sigue en 'pending'. Por el indice de las pendientes (unos
    miles): con ORDER BY outcome_id LIMIT 1 se recorria la tabla por la pk hasta dar con una. La evidencia va en la
    lista de salida, una busqueda por pk de cada una, para que no sea un cruce contra signal_observation entera."""
    return await conn.fetchval(
        """
        WITH pendientes AS MATERIALIZED (
          SELECT p.outcome_id, (
            SELECT obs.evidence_version FROM signal_observation AS obs
            WHERE obs.observation_id=p.observation_id
          ) AS evidence_version
          FROM signal_outcome AS p
          WHERE p.status='pending'
            AND p.outcome_id >= $3 AND p.outcome_id < $4
            AND p.outcome_version=ANY($1::smallint[])
        )
        SELECT min(outcome_id) FROM pendientes WHERE evidence_version=$2
        """,
        list(_VISIBILITY_BY_OUTCOME_VERSION),
        _CERTIFIED_EVIDENCE_VERSION,
        desde,
        hasta,
    )


async def _arranque_observaciones(conn: asyncpg.Connection) -> int:
    """El cursor de salida de las observaciones, sacado de los ultimos certificados (ver EL ARRANQUE); 0 si no sale."""
    ultimo = await conn.fetchrow(
        """
        WITH ultimos AS MATERIALIZED (
          SELECT observation_id,visibility_version,verified_visible_at
          FROM signal_research_bundle_visibility
          ORDER BY bundle_visibility_id DESC
          LIMIT $2
        )
        SELECT observation_id AS id,verified_visible_at FROM ultimos
        WHERE visibility_version=$1 AND verified_visible_at <= clock_timestamp()
        ORDER BY observation_id DESC
        LIMIT 1
        """,
        RESEARCH_VISIBILITY_VERSION,
        _ARRANQUE_CERTIFICADOS,
    )
    if ultimo is None:
        return 0
    vieja = await conn.fetchval(
        """
        SELECT observation_id FROM signal_observation
        WHERE observation_id <= $1 AND created_at <= $2
        ORDER BY observation_id DESC
        LIMIT 1
        """,
        ultimo["id"],
        ultimo["verified_visible_at"] - timedelta(seconds=_CURSOR_MARGEN_SEGUNDOS),
    )
    return 0 if vieja is None else int(vieja) + 1


async def _arranque_salidas(conn: asyncpg.Connection) -> int:
    """El cursor de salida de las salidas finales, sacado de los ultimos certificados (ver EL ARRANQUE); 0 si no sale."""
    ultimo = await conn.fetchrow(
        """
        WITH ultimos AS MATERIALIZED (
          SELECT outcome_id,visibility_version,verified_visible_at
          FROM signal_outcome_final_visibility
          ORDER BY final_visibility_id DESC
          LIMIT $2
        )
        SELECT outcome_id AS id,verified_visible_at FROM ultimos
        WHERE visibility_version=$1 AND verified_visible_at <= clock_timestamp()
        ORDER BY outcome_id DESC
        LIMIT 1
        """,
        RESEARCH_VISIBILITY_VERSION,
        _ARRANQUE_CERTIFICADOS,
    )
    if ultimo is None:
        return 0
    desde = ultimo["verified_visible_at"] - timedelta(seconds=_CURSOR_MARGEN_SEGUNDOS)
    vieja = await conn.fetchval(
        """
        SELECT outcome_id FROM signal_outcome
        WHERE outcome_id <= $1 AND created_at <= $2
        ORDER BY outcome_id DESC
        LIMIT 1
        """,
        ultimo["id"],
        desde,
    )
    if vieja is None:
        return 0
    # ANTES que las finales: una que pase a final entre las dos lecturas sale en la segunda.
    pendiente = await _primera_pendiente(conn, 0, int(vieja) + 1)
    # Las dos busquedas de cada fila van en la lista de salida, por indice: son pocas filas contra tablas enormes.
    finales = await conn.fetchrow(
        """
        WITH finales AS MATERIALIZED (
          (SELECT outcome_id,observation_id,outcome_version FROM signal_outcome
           WHERE status='evaluated' AND finalized_at >= $1
           ORDER BY finalized_at DESC LIMIT $5)
          UNION ALL
          (SELECT outcome_id,observation_id,outcome_version FROM signal_outcome
           WHERE status='not_evaluable' AND finalized_at >= $1
           ORDER BY finalized_at DESC LIMIT $5)
        ), miradas AS MATERIALIZED (
          SELECT fin.outcome_id, (
            SELECT obs.evidence_version FROM signal_observation AS obs
            WHERE obs.observation_id=fin.observation_id
          ) AS evidence_version, (
            SELECT v.outcome_id FROM signal_outcome_final_visibility AS v
            WHERE v.outcome_id=fin.outcome_id
              AND v.visibility_version=ANY($4::smallint[])
            LIMIT 1
          ) AS certificada
          FROM finales AS fin
          WHERE fin.outcome_version=ANY($2::smallint[])
        )
        SELECT (SELECT count(*) FROM finales) AS leidas,
          min(outcome_id) FILTER (WHERE evidence_version=$3 AND certificada IS NULL) AS primera
        FROM miradas
        """,
        desde,
        list(_VISIBILITY_BY_OUTCOME_VERSION),
        _CERTIFIED_EVIDENCE_VERSION,
        list(_VISIBILITY_BY_OUTCOME_VERSION.values()),
        _ARRANQUE_FINALES,
    )
    if finales["leidas"] >= _ARRANQUE_FINALES:
        return 0
    return min(int(v) for v in (vieja + 1, pendiente, finales["primera"]) if v is not None)


async def _por_tramos(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership | None,
    *,
    batch_size: int,
    cursor: CertificationCursor,
    campo: str,
    tramos: _Tramos,
    arranque: Callable[[asyncpg.Connection], Awaitable[int]],
    una: Callable[..., Awaitable[_Tramo]],
) -> int:
    """Una pasada del cursor al final, por tramos (ver LOS TRAMOS): las candidatas de id mas bajo, hasta batch_size."""
    tramos.entera = False
    if not getattr(cursor, campo) and not tramos.buscado:
        tramos.buscado = True  # antes de leer: si se corta, la siguiente recorre por tramos
        async with fenced_transaction(conn, ownership):
            setattr(cursor, campo, await arranque(conn))
        LOGGER.info("certificacion_arranque %s=%d", campo, getattr(cursor, campo))
    desde, certificadas, inicio = getattr(cursor, campo), 0, time.monotonic()
    while True:
        hasta, antes = desde + tramos.tamano, time.monotonic()
        try:
            async with fenced_transaction(conn, ownership):
                tramo = await una(
                    conn, batch_size=batch_size - certificadas, desde=desde, hasta=hasta,
                    mueve=getattr(cursor, campo) == desde,
                )
        except (asyncpg.QueryCanceledError, TimeoutError):
            tramos.cortado()
            raise
        ahora = time.monotonic()
        tramos.tardo(ahora - antes)
        setattr(cursor, campo, max(getattr(cursor, campo), tramo.cursor))
        certificadas += tramo.certificadas
        if tramo.lleno:
            return certificadas
        if tramo.sigue is None:
            tramos.entera = True
            return certificadas
        desde = tramo.sigue
        if getattr(cursor, campo) == desde and ahora - inicio >= _VUELTA_SEGUNDOS:
            return certificadas


async def _certify_research_bundles_once(
    conn: asyncpg.Connection,
    *,
    batch_size: int,
    desde: int = 0,
    hasta: int = _SIN_TECHO,
    mueve: bool = False,
) -> _Tramo:
    """One bounded, idempotent pass. Caller must already hold a NEW transaction.

    Selects complete v6 research bundles (observation + replay frame + every
    scheduled outcome horizon + both execution venues) not yet certified,
    reads the PostgreSQL clock only AFTER that read, then appends certificate
    rows. An incomplete bundle is silently skipped this pass -- it becomes
    eligible on a later run once the rest of the bundle has committed.

    La version de sus ocho resultados decide el certificado (_VISIBILITY_BY_OUTCOME_VERSION); una mezcla de
    versiones no completa ninguno.

    Lee solo [desde, hasta); con `mueve` (el tramo empieza en el cursor) da el cursor siguiente (CERT1).
    """

    # PR 17: la ventana empieza en el cursor, y la completitud va en la lista de salida (una subconsulta por
    # pendiente, por indice) en vez de en el WHERE: alli el EXISTS se convertia en un bucle anidado contra un
    # recorrido entero de signal_replay_frame por cada pendiente. Mismas filas: las completas de la ventana,
    # en orden, hasta batch_size.
    pendientes = await conn.fetch(
        """
        WITH pendientes AS MATERIALIZED (
          SELECT obs.observation_id
          FROM signal_observation AS obs
          WHERE obs.observation_id >= $11 AND obs.observation_id < $12
            AND obs.signal_family='scalp'
            AND obs.is_periodic
            AND obs.evidence_version=$1
            AND NOT EXISTS (
              SELECT 1 FROM signal_research_bundle_visibility AS v
              WHERE v.observation_id=obs.observation_id
                AND v.visibility_version=ANY($2::smallint[])
            )
          ORDER BY obs.observation_id
          LIMIT $10
        )
        SELECT p.observation_id,
          EXISTS (
            SELECT 1 FROM signal_replay_frame AS frame
            WHERE frame.observation_id=p.observation_id
              AND frame.context_version=$3
          )
          AND (
            SELECT COUNT(DISTINCT snap.exchange)
            FROM signal_execution_snapshot AS snap
            WHERE snap.observation_id=p.observation_id
              AND snap.snapshot_version=$7
              AND snap.exchange=ANY($8::text[])
          ) = $9 AS completo,
          (
            SELECT out.outcome_version
            FROM signal_outcome AS out
            WHERE out.observation_id=p.observation_id
              AND out.outcome_version=ANY($4::smallint[])
              AND out.horizon_minutes=ANY($5::integer[])
            GROUP BY out.outcome_version
            HAVING COUNT(DISTINCT out.horizon_minutes) = $6
          ) AS outcome_version
        FROM pendientes AS p
        ORDER BY p.observation_id
        """,
        _CERTIFIED_EVIDENCE_VERSION,
        list(_VISIBILITY_BY_OUTCOME_VERSION.values()),
        _CERTIFIED_CONTEXT_VERSION,
        list(_VISIBILITY_BY_OUTCOME_VERSION),
        list(_CERTIFIED_OUTCOME_HORIZONS),
        len(_CERTIFIED_OUTCOME_HORIZONS),
        _CERTIFIED_EXECUTION_SNAPSHOT_VERSION,
        list(_CERTIFIED_EXECUTION_EXCHANGES),
        len(_CERTIFIED_EXECUTION_EXCHANGES),
        batch_size * _CERTIFICATION_SCAN_MULTIPLIER,
        desde,
        hasta,
    )
    candidates = [row for row in pendientes if row["completo"] and row["outcome_version"] is not None][:batch_size]
    ventana_llena = len(pendientes) == batch_size * _CERTIFICATION_SCAN_MULTIPLIER
    lleno = len(candidates) == batch_size or ventana_llena
    siguiente = 0  # este tramo no mueve el cursor
    sigue = await _sigue(
        conn, "SELECT observation_id FROM signal_observation WHERE observation_id >= $1 ORDER BY observation_id LIMIT 1", hasta
    )
    if mueve:
        ultima_vieja = await _ultima_vieja(
            conn,
            """
            SELECT observation_id FROM signal_observation
            WHERE observation_id >= $1
              AND created_at <= clock_timestamp() - make_interval(secs => $2)
            ORDER BY observation_id DESC
            LIMIT 1
            """,
            desde,
        )
        # abiertas al confirmar: las pendientes de la ventana que esta pasada no certifica
        van = {int(row["observation_id"]) for row in candidates}
        abiertas = [i for row in pendientes if (i := int(row["observation_id"])) not in van]
        leido = int(pendientes[-1]["observation_id"]) + 1 if ventana_llena else sigue or hasta
        siguiente = _avanza(desde, min(abiertas, default=None), ultima_vieja, leido)
    if not candidates:
        return _Tramo(0, lleno, sigue, siguiente)
    observation_ids = [int(row["observation_id"]) for row in candidates]
    outcome_versions = [int(row["outcome_version"]) for row in candidates]

    verified_visible_at = await conn.fetchval("SELECT clock_timestamp()")
    if not isinstance(verified_visible_at, datetime):
        raise RuntimeError("PostgreSQL did not return a timestamp")
    verified_visible_at = _aware_utc(verified_visible_at)

    inserted = await conn.fetch(
        """
        INSERT INTO signal_research_bundle_visibility(
          observation_id,visibility_version,evidence_version,context_version,
          outcome_version,execution_snapshot_version,verified_visible_at
        )
        SELECT t.observation_id,t.visibility_version,$3,$4,t.outcome_version,$6,$7::timestamptz
        FROM unnest($1::bigint[],$2::smallint[],$5::smallint[])
          AS t(observation_id,visibility_version,outcome_version)
        ON CONFLICT (observation_id,visibility_version) DO NOTHING
        RETURNING bundle_visibility_id
        """,
        observation_ids,
        [_VISIBILITY_BY_OUTCOME_VERSION[version] for version in outcome_versions],
        _CERTIFIED_EVIDENCE_VERSION,
        _CERTIFIED_CONTEXT_VERSION,
        outcome_versions,
        _CERTIFIED_EXECUTION_SNAPSHOT_VERSION,
        verified_visible_at,
    )
    return _Tramo(len(inserted), lleno, sigue, siguiente)


async def _certify_final_outcomes_once(
    conn: asyncpg.Connection,
    *,
    batch_size: int,
    desde: int = 0,
    hasta: int = _SIN_TECHO,
    mueve: bool = False,
) -> _Tramo:
    """One bounded, idempotent pass. Caller must already hold a NEW transaction.

    Only certifies final state (evaluated/not_evaluable) for outcomes owned
    by an evidence_version=6 observation. Never certifies v1-v5 outcomes.
    Lee solo [desde, hasta); con `mueve` (el tramo empieza en el cursor) da el cursor siguiente (CERT1).
    """

    # ANTES que las candidatas: una certificable que pase a final entre las dos lecturas sale en la segunda.
    barrera = await _primera_pendiente(conn, desde, hasta) if mueve else None

    # The id search touches only signal_outcome_final_certify_idx and the
    # visibility unique index (index-only anti-join); the heap is read for the
    # <= batch_size survivors. Selecting status/finalized_at in the search
    # itself walked the whole signal_outcome heap on every pass and hit the
    # statement_timeout in 140 (P26).
    # PR 17: los ids van en un ARRAY (busqueda por pk de cada uno): con IN el plan podia ser un hash semi join
    # contra un recorrido entero de signal_outcome. Y la busqueda empieza en el cursor.
    candidates = await conn.fetch(
        """
        SELECT out.outcome_id, out.status, out.finalized_at, out.outcome_version
        FROM signal_outcome AS out
        WHERE out.outcome_id = ANY (ARRAY(
          SELECT fin.outcome_id
          FROM signal_outcome AS fin
          JOIN signal_observation AS obs
            ON obs.observation_id=fin.observation_id
          WHERE fin.outcome_id >= $5 AND fin.outcome_id < $6
            AND fin.outcome_version=ANY($1::smallint[])
            AND fin.status IN ('evaluated','not_evaluable')
            AND obs.evidence_version=$2
            AND NOT EXISTS (
              SELECT 1 FROM signal_outcome_final_visibility AS v
              WHERE v.outcome_id=fin.outcome_id
                AND v.visibility_version=ANY($3::smallint[])
            )
          ORDER BY fin.outcome_id
          LIMIT $4
        ))
        ORDER BY out.outcome_id
        """,
        list(_VISIBILITY_BY_OUTCOME_VERSION),
        _CERTIFIED_EVIDENCE_VERSION,
        list(_VISIBILITY_BY_OUTCOME_VERSION.values()),
        batch_size,
        desde,
        hasta,
    )
    lleno, siguiente = len(candidates) == batch_size, 0  # 0: este tramo no mueve el cursor
    sigue = await _sigue(
        conn, "SELECT outcome_id FROM signal_outcome WHERE outcome_id >= $1 ORDER BY outcome_id LIMIT 1", hasta
    )
    if mueve:
        ultima_vieja = await _ultima_vieja(
            conn,
            """
            SELECT outcome_id FROM signal_outcome
            WHERE outcome_id >= $1
              AND created_at <= clock_timestamp() - make_interval(secs => $2)
            ORDER BY outcome_id DESC
            LIMIT 1
            """,
            desde,
        )
        leido = int(candidates[-1]["outcome_id"]) + 1 if lleno else sigue or hasta
        siguiente = _avanza(desde, barrera, ultima_vieja, leido)
    if not candidates:
        return _Tramo(0, lleno, sigue, siguiente)

    outcome_ids: list[int] = []
    outcome_versions: list[int] = []
    statuses: list[str] = []
    finalized_ats: list[datetime] = []
    for row in candidates:
        finalized_at = row["finalized_at"]
        if not isinstance(finalized_at, datetime):
            # The signal_outcome CHECK constraint guarantees evaluated/
            # not_evaluable rows always carry finalized_at. Never certify on
            # an assumption if that ever fails to hold -- skip, retry later.
            siguiente = min(siguiente, int(row["outcome_id"]))
            continue
        outcome_ids.append(int(row["outcome_id"]))
        outcome_versions.append(int(row["outcome_version"]))
        statuses.append(str(row["status"]))
        finalized_ats.append(_aware_utc(finalized_at))
    if not outcome_ids:
        return _Tramo(0, lleno, sigue, siguiente)

    verified_visible_at = await conn.fetchval("SELECT clock_timestamp()")
    if not isinstance(verified_visible_at, datetime):
        raise RuntimeError("PostgreSQL did not return a timestamp")
    verified_visible_at = _aware_utc(verified_visible_at)

    inserted = await conn.fetch(
        """
        INSERT INTO signal_outcome_final_visibility(
          outcome_id,visibility_version,outcome_version,source_status,
          source_finalized_at,verified_visible_at
        )
        SELECT t.outcome_id,t.visibility_version,t.outcome_version,
               t.source_status,t.source_finalized_at,$4::timestamptz
        FROM unnest($1::bigint[],$2::smallint[],$3::smallint[],$5::text[],$6::timestamptz[])
          AS t(outcome_id,visibility_version,outcome_version,source_status,source_finalized_at)
        ON CONFLICT (outcome_id,visibility_version) DO NOTHING
        RETURNING final_visibility_id
        """,
        outcome_ids,
        [_VISIBILITY_BY_OUTCOME_VERSION[version] for version in outcome_versions],
        outcome_versions,
        verified_visible_at,
        statuses,
        finalized_ats,
    )
    return _Tramo(len(inserted), lleno, sigue, siguiente)


async def certify_research_bundles(
    conn: asyncpg.Connection,
    *,
    ownership: ServiceOwnership | None = None,
    batch_size: int = DEFAULT_CERTIFICATION_BATCH_SIZE,
    cursor: CertificationCursor | None = None,
) -> int:
    """Certify a bounded batch of complete v6 research bundles.

    Opens exactly one NEW transaction here -- the caller must invoke this
    only after any source-writing transaction has already exited/committed.
    Safe to retry: unqualified/incomplete bundles are simply skipped, and
    ON CONFLICT DO NOTHING makes a repeated pass over the same rows a no-op.
    With a cursor it goes in pieces of ids, each in its own transaction (CERT1).
    """

    _validate_batch_size(batch_size)
    if cursor is not None:
        return await _por_tramos(
            conn, ownership, batch_size=batch_size, cursor=cursor, campo="observation_id",
            tramos=cursor.observaciones, arranque=_arranque_observaciones, una=_certify_research_bundles_once,
        )
    async with fenced_transaction(conn, ownership):
        return (await _certify_research_bundles_once(conn, batch_size=batch_size)).certificadas


async def certify_final_outcomes(
    conn: asyncpg.Connection,
    *,
    ownership: ServiceOwnership | None = None,
    batch_size: int = DEFAULT_CERTIFICATION_BATCH_SIZE,
    cursor: CertificationCursor | None = None,
) -> int:
    """Certify a bounded batch of final (evaluated/not_evaluable) v6 outcomes.

    Same transaction/idempotency contract as certify_research_bundles.
    """

    _validate_batch_size(batch_size)
    if cursor is not None:
        return await _por_tramos(
            conn, ownership, batch_size=batch_size, cursor=cursor, campo="outcome_id",
            tramos=cursor.salidas, arranque=_arranque_salidas, una=_certify_final_outcomes_once,
        )
    async with fenced_transaction(conn, ownership):
        return (await _certify_final_outcomes_once(conn, batch_size=batch_size)).certificadas


async def run_certification_cycle(
    conn: asyncpg.Connection,
    *,
    ownership: ServiceOwnership | None = None,
    batch_size: int = DEFAULT_CERTIFICATION_BATCH_SIZE,
    cursor: CertificationCursor | None = None,
) -> CertificationCycleResult:
    """Run one bundle-certification pass and one final-outcome-certification pass.

    Each pass is its own distinct transaction, or several with a cursor (see
    certify_research_bundles / certify_final_outcomes). A failure in one pass does not roll back the
    other, and neither pass ever touches already-committed source evidence --
    only this module's own append-only certificate tables.
    """

    # Las dos pasadas se aislan de verdad, no solo de palabra. Hasta el 2026-08-25
    # esto eran dos await seguidos: cuando la primera empezo a lanzar TimeoutError,
    # la segunda dejo de ejecutarse y las DOS tablas se pararon a la vez, con 206884
    # outcomes certificables esperando detras de un fallo que no era suyo. Que una
    # pasada falle no puede dejar a la otra sin correr; el error se sigue propagando
    # al final para que el que llama lo registre.
    bundles = 0
    bundles_error: Exception | None = None
    try:
        bundles = await certify_research_bundles(
            conn, ownership=ownership, batch_size=batch_size, cursor=cursor
        )
    except ServiceOwnershipLost:
        raise
    except Exception as exc:  # noqa: BLE001 - se re-lanza mas abajo
        bundles_error = exc

    final_outcomes = await certify_final_outcomes(
        conn, ownership=ownership, batch_size=batch_size, cursor=cursor
    )

    if bundles_error is not None:
        raise bundles_error
    if cursor is not None and cursor.observaciones.entera and cursor.salidas.entera:
        cursor.ultima_entera = time.monotonic()

    return CertificationCycleResult(
        bundles_certified=bundles,
        final_outcomes_certified=final_outcomes,
    )
