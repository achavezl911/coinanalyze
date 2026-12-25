from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import asyncpg

from app import conexiones
from app.config import MARKET_SYMBOL_CATALOG, MarketSymbol, Settings
from app.datos import market_feed_health as MFH
from app.partitioning import ensure_temporal_partitions

# Un despliegue parcial puede mover current sin reiniciar este proceso.
RELEASE = next(
    (p.name for p in Path(__file__).resolve().parents if p.parent.name == "releases"),
    "desconocido",
)

INGEST_COMPONENT_MAX_AGES = {"ohlcv_1m": 180.0, "metrics_5m": 420.0}

# T4 B · el umbral de latido de cada colector, una sola vez (P5). El guardian (app/guardian.py) le suma 60 s y eso es
# su vivo_s; /api/healthz lo lee por healthz_required_max_ages. orderflow y libro son informativos en healthz y alli
# caen en DEFAULT_HEARTBEAT_MAX_AGE; aqui llevan 120 s para que su vivo_s sea 180 s, el VIVO_S que orderflow ya usaba.
HEARTBEAT_MAX_AGES = {
    "ws": 90.0,
    "scalp": 90.0,
    "daily": 3900.0,
    "orderflow": 120.0,
    "libro": 120.0,
    **{f"ingest:{c}": a for c, a in INGEST_COMPONENT_MAX_AGES.items()},
}

# PR 30 (T14b) · las demas edades de /api/healthz y de data_confidence (app/ai_context.py), aqui y con nombre. Fuera de
# HEARTBEAT_MAX_AGES a proposito: alli "api" moveria su vivo_s del guardian (hoy cae en el DEFAULT).
EDADES_MAX_S = {
    "api": 180.0,  # latido de la API, requerido en healthz
    "metrics_snapshot": 180.0,  # la ultima foto de cada simbolo, en healthz y en data_confidence
    "metrics_snapshot_tramo": 90.0,  # tramo de quality_score, no edad maxima: mas vieja resta 15 y no 35
    "libro_combinado": 30.0,  # el libro combinado de data_confidence
}


def _ingest_required_max_ages() -> dict[str, float]:
    return {
        "ingest": max(INGEST_COMPONENT_MAX_AGES.values()),
        **{f"ingest:{c}": a for c, a in INGEST_COMPONENT_MAX_AGES.items()},
    }


def healthz_required_max_ages() -> dict[str, float]:
    """Los latidos que /api/healthz exige, con su umbral. Sin los informativos: esos caen en el DEFAULT."""
    return {
        **_ingest_required_max_ages(),
        **{s: HEARTBEAT_MAX_AGES[s] for s in ("ws", "scalp", "daily")},
        "api": EDADES_MAX_S["api"],
    }


def ai_context_required_max_ages() -> dict[str, float]:
    """Los latidos que data_confidence mira para collectors_stale, con el limite de healthz. Con ws y scalp a 180 s, de 91 a
    180 la misma pantalla decia «Datos OK» al lado de «DEGRADED» y de un colector en rojo (PAN4-N4)."""
    return {**{s: HEARTBEAT_MAX_AGES[s] for s in ("ws", "scalp")}, **_ingest_required_max_ages()}

# Remate R1 (F-2): la cadencia de los colectores de ciclo largo, una sola vez. ingest y daily alinean sus ciclos con
# ella y el guardian no deja que su vivo_s baje de dos ciclos: un ciclo que choca con un cerrojo se reintenta en el
# siguiente, no se mata (umbral + 60 era menos de dos cadencias: 480 s con 300, 3960 s con 3600).
CADENCIAS_S = {"ingest:metrics_5m": 300, "daily": 3600}

# Umbral para un latido que no aparece en la lista de servicios requeridos. Existe
# para que un colector nuevo quede vigilado el dia que empieza a latir, sin que
# nadie tenga que acordarse de anadirlo a mano.
DEFAULT_HEARTBEAT_MAX_AGE = 900.0

# K08 · A QUE BASE NOS CONECTAMOS SE LEE ANTES DE ESCRIBIR, Y SE PUBLICA.
#
# Hasta el 2026-09-01 la primera operacion despues de conectar era sync_market_catalog, que
# ESCRIBE en market_assets y symbols, y detras ensure_temporal_partitions, que crea
# particiones por DDL. No habia ni una lectura de verificacion por delante, asi que un
# despliegue apuntando a la base equivocada NO SE DISTINGUIA de uno bueno: escribia igual, y
# encima escribia antes de que nadie pudiera mirar.
#
# QUE DISTINGUE CADA COSA, MEDIDO EL 2026-09-01 Y NO SUPUESTO:
#   nombre + host   SI separan 140 de su espejo. 140 contesta 'coinalyze' por TCP 127.0.0.1;
#                   143 contesta 'coinalyze_espejo' y por socket unix, o sea con
#                   inet_server_addr() a NULL.
#   huella          NO los separa hoy: las dos dan 03471ad7c37946bab098bc5ebbe793bc sobre
#                   548 columnas, porque el espejo es copia fiel (eso es lo que mide K82).
#                   Sirve para lo otro: ver que el esquema vivo es el que el release espera.
#                   Y ya lo demostro el dia que nacio: al correr los tests contra el espejo
#                   la huella salto a 447f0bf5a464fa1ce2292ca1cee1bab7 con 550 columnas, y
#                   las dos de mas eran service_fencing_test_write, la tabla de usar y
#                   tirar de _prepare_fencing_schema. Una tabla que no deberia estar se ve
#                   en un md5 de 32 caracteres sin mirar el catalogo entero.
# Se publican los tres porque responden a preguntas distintas.
_DB_IDENTITY: dict[str, object] | None = None

# La huella EXCLUYE LAS PARTICIONES (NOT c.relispartition) a proposito. Con ellas dentro
# cambiaria sola cada vez que ensure_temporal_partitions crea la del dia siguiente, y una
# huella que cambia sola no distingue una base equivocada de un martes.
_SCHEMA_FINGERPRINT_SQL = """
SELECT md5(string_agg(f, ',' ORDER BY f))
FROM (
    SELECT c.relname || ':' || a.attname || ':'
           || format_type(a.atttypid, a.atttypmod) AS f
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p')
      AND NOT c.relispartition
      AND a.attnum > 0
      AND NOT a.attisdropped
) AS cols
"""


def db_identity() -> dict[str, object] | None:
    """Lo que se leyo de la base al abrir el pool. None si todavia no se abrio ninguno."""
    return _DB_IDENTITY


async def read_db_identity(conn: asyncpg.Connection) -> dict[str, object]:
    """Identidad de la base al otro lado de esta conexion. Solo lee."""
    fila = await conn.fetchrow(
        "SELECT current_database() AS database,"
        " current_user AS db_user,"
        # host() y no ::text: el cast de un inet arrastra la mascara y en 140 publicaria
        # "127.0.0.1/32", que como host no lo es. Medido alli el 2026-09-01.
        " host(inet_server_addr()) AS db_host,"
        " inet_server_port() AS db_port,"
        " current_setting('server_version') AS server_version"
    )
    huella = await conn.fetchval(_SCHEMA_FINGERPRINT_SQL)
    return {
        "database": fila["database"],
        "db_user": fila["db_user"],
        # inet_server_addr() devuelve NULL por socket unix. Decir "127.0.0.1" ahi seria
        # inventarse un host que nadie uso; se dice lo que es.
        "db_host": fila["db_host"] or "unix-socket",
        "db_port": fila["db_port"],
        "server_version": fila["server_version"],
        # Si no hay ni una tabla, string_agg devuelve NULL: una base VACIA tiene que verse
        # como vacia y no como una huella cualquiera.
        "schema_fingerprint": huella or "sin-tablas",
    }


def heartbeat_max_age(service: str, required: Mapping[str, float]) -> float:
    """Umbral de un latido. Hereda del prefijo antes de ':' (los shards del estilo
    'ws:0/1' o 'scalp:0/1' usan el de su servicio base) y si no, el por defecto."""
    if service in required:
        return required[service]
    base = service.split(":", 1)[0]
    if base in required:
        return required[base]
    return DEFAULT_HEARTBEAT_MAX_AGE


# Lo que se espera a que la base despida la conexion del cerrojo al parar: es lo ultimo que hace un colector.
CIERRE_CERROJO_S = 3.0


class ServiceOwnershipLost(RuntimeError):
    """The process no longer owns the persistent fencing generation for its shard."""


def estado_de_latido(status: object, lag_s: object, max_age: float | None) -> str | None:
    """Lo que vale HOY un latido, juzgado al contestar: None si no hay, «stale» si su ultima palabra tiene mas de
    `max_age` segundos (o no se sabe cuando fue) y, si no, lo que el colector escribio.

    La palabra guardada no caduca sola: un colector muerto deja su «ok» puesto y nadie lo cambia. La regla es una para
    healthz (required_heartbeat_failures), /api/quality/feeds y los tres contextos de data_quality. El borde justo vale."""
    if status is None:
        return None
    try:
        vigente = max_age is None or float(lag_s) <= max_age  # type: ignore[arg-type]
    except (TypeError, ValueError):
        vigente = False
    return str(status) if vigente else "stale"


def required_heartbeat_failures(
    rows: Iterable[Mapping[str, object]],
    required: Mapping[str, float],
    *,
    now_utc: datetime | None = None,
) -> list[str]:
    """Return missing, unhealthy, or stale required services (fail closed)."""
    observed = {str(dict(row).get("service")): dict(row) for row in rows}
    now_utc = now_utc or datetime.now(UTC)
    failed: list[str] = []
    for service, max_age in required.items():
        row = observed.get(service)
        if row is None or row.get("status") != "ok":
            failed.append(service)
            continue
        lag = row.get("lag_seconds")
        if lag is None:
            updated_at = row.get("updated_at")
            if not isinstance(updated_at, datetime):
                failed.append(service)
                continue
            lag = (now_utc - updated_at).total_seconds()
        if estado_de_latido("ok", lag, max_age) != "ok":
            failed.append(service)
    return failed


@dataclass(frozen=True, slots=True)
class ServiceOwnership:
    connection: asyncpg.Connection
    service: str
    shard_index: int
    shard_count: int
    generation: int

    @property
    def key(self) -> str:
        return (
            f"coinanalyze:{self.service}:{self.shard_index}:{self.shard_count}"
        )

    async def close(self) -> None:
        try:
            await asyncio.wait_for(self.connection.close(), CIERRE_CERROJO_S)
        except TimeoutError:  # la base no contesta: el cerrojo cae con la conexion
            self.connection.terminate()

    def is_closed(self) -> bool:
        return self.connection.is_closed()


async def create_pool(
    settings: Settings,
    *,
    application_name: str,
    ownership: ServiceOwnership | None = None,
    espera_s: float = conexiones.ESPERA_COLECTOR_S,
) -> conexiones.Pool:
    # ESTO VA EN server_settings Y NO EN init=, Y NO ES UNA PREFERENCIA DE ESTILO.
    #
    # Hasta el 2026-08-31 estas cinco cosas se ponian con SET dentro de un init=. asyncpg
    # ejecuta RESET ALL al DEVOLVER cada conexion al pool (pool.py:239 llama a
    # Connection.reset(), y connection.py:1746-1754 arma esa consulta), mientras que init=
    # corre UNA sola vez, al crear la conexion (pool.py:558-560). O sea que la configuracion
    # existia durante la primera adquisicion y se borraba en la primera devolucion, para
    # siempre. Medido en el espejo con el codigo de entonces:
    #     1a adquisicion   UTC · 20s · 3s · 30s · <nombre>
    #     2a adquisicion   America/Mexico_City · 0 · 0 · 0 · ''
    # Y en 140, la huella: las 9 conexiones agrupadas con application_name VACIO frente a las
    # 4 de acquire_service_lock, que SI conservaban el suyo -- porque el suyo ya viajaba en
    # server_settings. Dos mecanismos, dos resultados, en la misma pg_stat_activity.
    #
    # Lo que se perdia no era solo la zona horaria: los tres timeouts caian al boot_val del
    # servidor, que es 0 = SIN LIMITE. La app creia tener tres frenos y no tenia ninguno. Y
    # la zona caia a America/Mexico_City (default de 140 por configuration file), que es lo
    # que hacia que un ts::date crudo leyera el dia equivocado.
    #
    # server_settings viaja en el paquete de arranque, asi que pasa a ser el reset_val de la
    # sesion y SOBREVIVE al RESET ALL. Es la unica via que no toca la base viva; la otra
    # -- ALTER ROLE / ALTER DATABASE -- si la tocaria.
    #
    # SI ALGUIEN VUELVE A MOVER ESTO A UN SET, K77 se pone ROJO. Que sea un init= con
    # setup= tambien funcionaria (setup si corre en cada acquire, pool.py:174-176), pero
    # cuesta cinco viajes de ida y vuelta por adquisicion en vez de cero.
    pool = await conexiones.abre(
        settings.pg_dsn,
        espera_s=espera_s,
        min_size=settings.PG_POOL_MIN,
        max_size=settings.PG_POOL_MAX,
        max_inactive_connection_lifetime=300,
        command_timeout=30,
        server_settings={
            "timezone": "UTC",
            "statement_timeout": "20s",
            "lock_timeout": "3s",
            "idle_in_transaction_session_timeout": "30s",
            "application_name": application_name,
        },
    )
    # K08 · ESTA LECTURA VA ANTES QUE sync_market_catalog Y NO ES DECORATIVA. Lo que viene
    # detras escribe (market_assets, symbols) y crea particiones por DDL; si la base que
    # contesta no es la que se pidio, el dano ya esta hecho cuando alguien se entera.
    global _DB_IDENTITY
    try:
        async with pool.acquire() as conn:
            identidad = await read_db_identity(conn)
        # FALLO CERRADO. Es lo unico de este modulo que puede impedir un arranque, y esa es
        # su razon de ser: mejor un servicio que no levanta que un servicio que escribe en
        # la base de al lado. Se compara contra PG_DB, que es lo que la configuracion pidio.
        if identidad["database"] != settings.PG_DB:
            raise RuntimeError(
                f"K08: la base que contesta en {identidad['db_host']}:"
                f"{identidad['db_port']} se llama {identidad['database']!r}, pero la"
                f" configuracion pidio {settings.PG_DB!r}. No se escribe nada."
            )
    except BaseException:
        # Si no se puede verificar, no se deja el pool abierto detras.
        await pool.close()
        raise
    _DB_IDENTITY = identidad
    await sync_market_catalog(pool, ownership=ownership)
    async with pool.acquire() as conn:
        await ensure_temporal_partitions(conn)
    return pool


async def sync_market_catalog(
    pool: asyncpg.Pool,
    catalog: tuple[MarketSymbol, ...] = MARKET_SYMBOL_CATALOG,
    *,
    ownership: ServiceOwnership | None = None,
) -> None:
    assets = [(item.base_asset,) for item in catalog]
    symbols = [(item.symbol, item.base_asset, True) for item in catalog]
    symbols.extend((item.spot_history_symbol, item.base_asset, False) for item in catalog)
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, ownership):
            await conn.executemany(
                "INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING",
                assets,
            )
            await conn.executemany(
                """
                INSERT INTO symbols(symbol,base_asset,is_perpetual)
                VALUES($1,$2,$3)
                ON CONFLICT(symbol) DO UPDATE SET
                  base_asset=EXCLUDED.base_asset,
                  is_perpetual=EXCLUDED.is_perpetual
                """,
                symbols,
            )


# Z2-11 · UN SOLO REPARTO POR SERVICIO. El cerrojo de un shard lleva el conteo en la clave, asi que «0 de 1» y «1 de 2»
# no se estorban aunque los dos escriban BTC. Antes de entrar se mira que ningun shard de OTRO conteo siga vivo.
# El arriendo es la sesion que guarda el cerrojo: Postgres la suelta en cuanto el proceso muere, y monitor_service_lock
# la usa cada 10 s (20 s si la consulta tarda su tope). Un dueno congelado la conserva sin usarla: pasado este plazo su
# arriendo esta vencido. Todo se mide con el reloj de la base, nunca con el de los procesos.
ARRIENDO_S = 60.0


def arriendo_vigente(callado_s: float | None) -> bool:
    """Si el dueno de un cerrojo sigue contando. None: la base no dice cuando lo uso, y eso no prueba que venciera."""
    return callado_s is None or callado_s <= ARRIENDO_S


async def _duenos_de_otro_reparto(conn: asyncpg.Connection, service: str, shard_count: int) -> list[str]:
    """Los shards de otro conteo con el cerrojo tomado y el arriendo vigente. pg_locks parte la clave de 64 bits en dos."""
    filas = await conn.fetch(
        """
        SELECT o.shard_index, o.shard_count,
               extract(epoch FROM clock_timestamp()-a.state_change)::float8 AS callado_s
        FROM service_ownership AS o
        JOIN pg_locks AS l
          ON l.locktype='advisory' AND l.granted AND l.objsubid=1
         AND l.database=(SELECT oid FROM pg_database WHERE datname=current_database())
         AND ((l.classid::bigint << 32) | l.objid::bigint) = hashtextextended(
               'coinanalyze:' || o.service || ':' || o.shard_index || ':' || o.shard_count, 0)
        LEFT JOIN pg_stat_activity AS a ON a.pid=l.pid
        WHERE o.service=$1 AND o.shard_count<>$2
        ORDER BY o.shard_count, o.shard_index
        """,
        service,
        shard_count,
    )
    return [f"{f['shard_index']}/{f['shard_count']}" for f in filas if arriendo_vigente(f["callado_s"])]


async def acquire_service_lock(
    settings: Settings,
    service: str,
    shard_index: int = 0,
    shard_count: int = 1,
) -> ServiceOwnership:
    conn = await asyncpg.connect(
        dsn=settings.pg_dsn,
        server_settings={"application_name": f"coinalyze-lock-{service}"},
    )
    key = f"coinanalyze:{service}:{shard_index}:{shard_count}"
    turno = f"coinanalyze:reparto:{service}"
    try:
        # De uno en uno por servicio: dos repartos que arrancan a la vez se ven, y entra uno y solo uno.
        await conn.fetchval("SELECT pg_advisory_lock(hashtextextended($1, 0))", turno)
        locked = await conn.fetchval(
            "SELECT pg_try_advisory_lock(hashtextextended($1, 0))",
            key,
        )
        if not locked:
            raise RuntimeError(f"service shard already active: {key}")
        async with conn.transaction():
            otros = await _duenos_de_otro_reparto(conn, service, shard_count)
            if otros:
                raise RuntimeError(
                    f"service layout still active: {key} waits for {service} {', '.join(otros)}"
                )
            # El que tenia el arriendo vencido puede despertar con una escritura a medias. Subir su generacion espera a
            # la transaccion que tenga abierta y le cierra las siguientes (assert_service_ownership).
            await conn.execute(
                "UPDATE service_ownership SET generation=generation+1 WHERE service=$1 AND shard_count<>$2",
                service,
                shard_count,
            )
            generation = await conn.fetchval(
                """
                INSERT INTO service_ownership(
                  service,shard_index,shard_count,generation,acquired_at
                ) VALUES($1,$2,$3,1,now())
                ON CONFLICT(service,shard_index,shard_count) DO UPDATE SET
                  generation=service_ownership.generation+1,
                  acquired_at=now()
                RETURNING generation
                """,
                service,
                shard_index,
                shard_count,
            )
        await conn.fetchval("SELECT pg_advisory_unlock(hashtextextended($1, 0))", turno)
    except BaseException:
        await conn.close()
        raise
    return ServiceOwnership(conn, service, shard_index, shard_count, int(generation))


async def assert_service_ownership(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership,
) -> None:
    """Fence one writer while its surrounding transaction remains open.

    ``FOR SHARE`` prevents a new owner from incrementing the generation until the
    current batch commits. Once the increment has committed, an old generation can
    no longer pass this check.
    """
    is_in_transaction = getattr(conn, "is_in_transaction", None)
    if callable(is_in_transaction) and not is_in_transaction():
        raise RuntimeError("service ownership must be checked inside the write transaction")
    generation = await conn.fetchval(
        """
        SELECT generation
        FROM service_ownership
        WHERE service=$1 AND shard_index=$2 AND shard_count=$3
        FOR SHARE
        """,
        ownership.service,
        ownership.shard_index,
        ownership.shard_count,
    )
    if generation is None or int(generation) != ownership.generation:
        raise ServiceOwnershipLost(
            "service ownership lost: "
            f"{ownership.key} generation={ownership.generation} current={generation}"
        )


@asynccontextmanager
async def fenced_transaction(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership | None,
) -> AsyncIterator[None]:
    async with conn.transaction():
        if ownership is not None:
            await assert_service_ownership(conn, ownership)
        yield


async def monitor_service_lock(
    conn: asyncpg.Connection | ServiceOwnership,
    service: str | None = None,
    shard_index: int = 0,
    shard_count: int = 1,
    *,
    poll_seconds: float = 10.0,
    query_timeout: float = 10.0,
) -> None:
    """Fail when the PostgreSQL session that owns a service lock is lost."""
    if isinstance(conn, ServiceOwnership):
        ownership = conn
        raw_conn = ownership.connection
        service = ownership.service
        shard_index = ownership.shard_index
        shard_count = ownership.shard_count
    else:
        raw_conn = conn
    if service is None:
        raise ValueError("service is required for an unfenced lock connection")
    key = f"coinanalyze:{service}:{shard_index}:{shard_count}"
    while True:
        await asyncio.sleep(poll_seconds)
        try:
            await asyncio.wait_for(raw_conn.fetchval("SELECT 1"), timeout=query_timeout)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise RuntimeError(f"service lock connection lost: {key}") from exc


async def wait_for_stop_or_lock_loss(
    stop: asyncio.Event,
    lock_monitor: asyncio.Task[None],
    *,
    critical_tasks: tuple[asyncio.Task[None], ...] = (),
    timeout: float | None = None,
) -> bool:
    """Return whether shutdown was requested, and propagate lock loss immediately."""
    stop_wait = asyncio.create_task(stop.wait())
    try:
        done, _ = await asyncio.wait(
            (stop_wait, lock_monitor, *critical_tasks),
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        # El apagado se mira PRIMERO. Si ya se pidio parar, que una tarea critica
        # termine en el mismo despertar es lo esperado -la esta cancelando el apagado-,
        # no una muerte inesperada. Con el orden anterior cada SIGTERM podia salir por
        # el raise de abajo: medido en 140, cada despliegue dejaba a coinalyze-ingest en
        # "Failed with result exit-code" con un RuntimeError que no era un fallo real,
        # y un fallo falso repetido es lo que hace que nadie mire el que si lo sea.
        if stop_wait in done:
            return True
        if lock_monitor in done:
            await lock_monitor
        for task in critical_tasks:
            if task in done:
                await task
                raise RuntimeError(f"critical task stopped unexpectedly: {task.get_name()}")
        return False
    finally:
        stop_wait.cancel()
        await asyncio.gather(stop_wait, return_exceptions=True)


def piezas_enteras(piezas: list[str], tope: int = 500) -> str:
    """Las piezas que caben ENTERAS en el latido, por orden de importancia, y al final cuantas no cupieron (FIN1-N5).

    El corte a 500 caracteres partia un contador por la mitad y /metrics lo daba por bueno (1.234 salia 1)."""
    texto = ";".join(piezas)
    quedan = len(piezas)
    while len(texto) > tope:
        quedan -= 1
        texto = ";".join([*piezas[:quedan], f"no_caben:{len(piezas) - quedan}"])
    return texto


async def heartbeat(
    pool: asyncpg.Pool,
    service: str,
    *,
    status: str = "ok",
    detail: str | None = None,
) -> None:
    await pool.execute(
        """
        INSERT INTO pipeline_heartbeat(service, updated_at, status, detail, release)
        VALUES ($1, now(), $2, $3, $4)
        ON CONFLICT (service) DO UPDATE
          SET updated_at = EXCLUDED.updated_at,
              status = EXCLUDED.status,
              detail = EXCLUDED.detail,
              release = EXCLUDED.release
        """,
        service,
        status,
        detail,
        RELEASE,
    )


async def retira_latido(conn: asyncpg.Connection, service: str) -> None:
    """VEL-3: quita la fila de un latido que solo escribe esta version, al parar bien. Los que healthz exige no se quitan nunca."""
    await conn.execute("DELETE FROM pipeline_heartbeat WHERE service = $1", service)


async def heartbeat_owned(
    conn: asyncpg.Connection,
    ownership: ServiceOwnership,
    service: str,
    *,
    status: str = "ok",
    detail: str | None = None,
) -> None:
    async with fenced_transaction(conn, ownership):
        await heartbeat(conn, service, status=status, detail=detail)


async def heartbeat_component(
    conn: asyncpg.Connection,
    aggregate_service: str,
    component: str,
    required_components: Mapping[str, float],
    *,
    status: str = "ok",
    detail: str | None = None,
    ownership: ServiceOwnership | None = None,
) -> None:
    """Publish one component and refresh a fail-closed compatible aggregate."""
    if component not in required_components:
        raise ValueError(f"unexpected heartbeat component: {component}")
    components = list(required_components)
    max_ages = [float(required_components[name]) for name in components]
    lock_key = f"coinanalyze:heartbeat-components:{aggregate_service}"
    async with fenced_transaction(conn, ownership):
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            lock_key,
        )
        await heartbeat(
            conn,
            f"{aggregate_service}:{component}",
            status=status,
            detail=detail,
        )
        await conn.execute(
            """
            WITH required(component,max_age) AS (
              SELECT * FROM unnest($2::text[],$3::double precision[])
            ), observed AS (
              SELECT required.component,required.max_age,
                     heartbeat.updated_at,heartbeat.status,heartbeat.detail
              FROM required
              LEFT JOIN pipeline_heartbeat AS heartbeat
                ON heartbeat.service=$1 || ':' || required.component
            ), aggregate AS (
              SELECT
                COUNT(updated_at)::int AS observed_components,
                bool_or(status='error') AS has_error,
                bool_or(
                  status='degraded'
                  OR updated_at < now()-make_interval(secs => max_age)
                ) AS has_degraded,
                MIN(updated_at) AS updated_at,
                left(
                  string_agg(
                    component || '=' || COALESCE(status,'missing') || ':' ||
                    COALESCE(detail,''),
                    ';' ORDER BY component
                  ),
                  500
                ) AS detail
              FROM observed
            )
            INSERT INTO pipeline_heartbeat(service,updated_at,status,detail,release)
            SELECT
              $1,
              COALESCE(updated_at,now()),
              CASE
                WHEN has_error THEN 'error'
                WHEN observed_components <> cardinality($2::text[]) THEN 'degraded'
                WHEN has_degraded THEN 'degraded'
                ELSE 'ok'
              END,
              detail,
              $4
            FROM aggregate
            ON CONFLICT(service) DO UPDATE SET
              updated_at=EXCLUDED.updated_at,
              status=EXCLUDED.status,
              detail=EXCLUDED.detail,
              release=EXCLUDED.release
            """,
            aggregate_service,
            components,
            max_ages,
            RELEASE,
        )


async def heartbeat_shard(
    conn: asyncpg.Connection,
    service: str,
    shard_index: int,
    shard_count: int,
    *,
    status: str = "ok",
    detail: str | None = None,
    ownership: ServiceOwnership | None = None,
) -> None:
    instance = f"{service}:{shard_index}/{shard_count}"
    lock_key = f"coinanalyze:heartbeat-shards:{service}:{shard_count}"
    async with fenced_transaction(conn, ownership):
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            lock_key,
        )
        await heartbeat(conn, instance, status=status, detail=detail)
        await conn.execute(
            """
            INSERT INTO pipeline_heartbeat(service,updated_at,status,detail,release)
            SELECT $1,
                   COALESCE(MIN(updated_at),now()),
                   CASE
                     WHEN bool_or(status='error') THEN 'error'
                     WHEN COUNT(*) <> $3 THEN 'degraded'
                     WHEN bool_or(status='degraded') THEN 'degraded'
                     ELSE 'ok'
                   END,
                   CASE
                     WHEN $3=1 THEN MAX(detail)
                     ELSE left(
                       string_agg(service || '=' || COALESCE(detail,''), ';' ORDER BY service),
                       500
                     )
                   END,
                   $4
            FROM pipeline_heartbeat
            WHERE service LIKE $2
            ON CONFLICT(service) DO UPDATE SET
              updated_at=EXCLUDED.updated_at,
              status=EXCLUDED.status,
              detail=EXCLUDED.detail,
              release=EXCLUDED.release
            """,
            service,
            f"{service}:%/{shard_count}",
            shard_count,
            RELEASE,
        )


async def mark_feed_connected(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    detail: str | None = None,
) -> None:
    """Mark a market feed healthy without resetting an existing healthy period."""
    await MFH.conectado(conn, feed, exchange, detail)


async def _mark_feed_unhealthy(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    status: str,
    detail: str | None,
    data_loss: bool,
) -> None:
    await MFH.no_sano(conn, feed, exchange, status, detail, data_loss)


async def mark_feed_degraded(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    detail: str | None = None,
    data_loss: bool = False,
) -> None:
    await _mark_feed_unhealthy(conn, feed, exchange, "degraded", detail, data_loss)


async def mark_feed_error(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    detail: str | None = None,
    data_loss: bool = False,
) -> None:
    await _mark_feed_unhealthy(conn, feed, exchange, "error", detail, data_loss)


async def _mark_feed_shard_health(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    shard_index: int,
    shard_count: int,
    expected_shards: tuple[int, ...],
    status: str,
    detail: str | None,
    data_loss: bool,
    ownership: ServiceOwnership | None,
) -> None:
    """Persist one shard and refresh the fail-closed feed/exchange aggregate."""
    if shard_index not in expected_shards:
        raise ValueError("feed health cannot be written by a shard without symbols")
    lock_key = f"coinanalyze:feed-health:{feed}:{exchange}:{shard_count}"
    async with fenced_transaction(conn, ownership):
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            lock_key,
        )
        await MFH.shard(conn, feed, exchange, shard_index, shard_count, status, detail, data_loss)
        await MFH.agregado(conn, feed, exchange, shard_count, list(expected_shards))


async def mark_feed_shard_connected(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    shard_index: int,
    shard_count: int,
    expected_shards: tuple[int, ...],
    detail: str | None = None,
    ownership: ServiceOwnership | None = None,
) -> None:
    await _mark_feed_shard_health(
        conn,
        feed,
        exchange,
        shard_index,
        shard_count,
        expected_shards,
        "ok",
        detail,
        False,
        ownership,
    )


async def mark_feed_shard_degraded(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    shard_index: int,
    shard_count: int,
    expected_shards: tuple[int, ...],
    detail: str | None = None,
    data_loss: bool = False,
    ownership: ServiceOwnership | None = None,
) -> None:
    await _mark_feed_shard_health(
        conn,
        feed,
        exchange,
        shard_index,
        shard_count,
        expected_shards,
        "degraded",
        detail,
        data_loss,
        ownership,
    )


async def mark_feed_shard_error(
    conn: asyncpg.Connection,
    feed: str,
    exchange: str,
    shard_index: int,
    shard_count: int,
    expected_shards: tuple[int, ...],
    detail: str | None = None,
    data_loss: bool = False,
    ownership: ServiceOwnership | None = None,
) -> None:
    await _mark_feed_shard_health(
        conn,
        feed,
        exchange,
        shard_index,
        shard_count,
        expected_shards,
        "error",
        detail,
        data_loss,
        ownership,
    )
