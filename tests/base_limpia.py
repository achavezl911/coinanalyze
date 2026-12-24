"""PRU-1 · con pytest-xdist, cada fichero de pruebas empieza con la base recien copiada.

Las pruebas de un proceso comparten una base y `--dist worksteal` cambia el orden en cada corrida: lo que un fichero dejaba
confirmado (una fila del latido, una particion tirada) hacia caer a otro que no tenia nada que ver. Ahora, cuando el proceso
pasa de un fichero a otro, se compara la base con como nacio y, si algo cambio, se tira y se copia otra vez de la plantilla
con el MISMO nombre (hay ficheros que leen TEST_DATABASE_URL al importar). Mirar cuesta decimas; copiar, medio segundo.
Dentro de un mismo fichero las pruebas siguen compartiendo la base.

«Distinta» es cualquiera de estas cosas, y tambien no poder mirarla:
  · filas en una tabla: cuantas y, en las que nacen con filas, tambien su contenido;
  · una tabla, particion, indice, secuencia o vista de mas, de menos o cambiada;
  · una secuencia movida (tambien si la transaccion se deshizo);
  · cualquier fila cambiada en los demas catalogos: esquemas, funciones, columnas, restricciones, permisos;
  · un ajuste de la base (ALTER DATABASE) o de un rol en ella;
  · una conexion abierta o un candado consultivo.
No se mira: las estadisticas del planificador, el sitio que ocupan las filas muertas, ni lo que es del servidor entero
(roles, otras bases). Dejar la base sucia no es un fallo: al acabar la corrida se dice cuantos ficheros y cuales mas.

El nombre de la copia lleva el pid de su proceso: dos corridas sobre la misma plantilla no se pisan. Y la copia va firmada
(COMMENT ON DATABASE) con quien la hizo: la de un proceso muerto a mitad se tira al acabar la corrida o al empezar la
siguiente. Sin firma no se tira nada, se llame como se llame: un nombre lo puede llevar la base de cualquiera.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import asyncpg
import pytest

TOPE_NOMBRE = 63  # NAMEDATALEN - 1: Postgres recorta lo que pase, y dos copias recortadas serian la misma base
ROTULO = "PRU-1 copia de pruebas"
FIRMA = re.compile(r"(.+): maquina=(\S+) espacio=(\S+) pid=([0-9]+) nacio=([0-9]+) hecha=([0-9]+)")
HIJAS = ("_l61",)  # lo que una prueba crea con el nombre de su copia delante (tests/base_l61.py): se va con ella
ESPERA_CIERRE_S = 2.0  # lo que se da a un proceso del servidor para irse despues de que el cliente cerro
LOS_QUE_MAS = 5
_CLAVE = "base_limpia_pru1"

# Las de la conexion mandan sobre las que un fichero haya dejado con ALTER DATABASE.
AJUSTES = {"search_path": "pg_catalog", "timezone": "UTC", "datestyle": "ISO, MDY", "intervalstyle": "postgres",
           "extra_float_digits": "1", "bytea_output": "hex", "statement_timeout": "60000", "lock_timeout": "1000",
           "row_security": "off", "default_transaction_read_only": "off", "application_name": "pru1-base-limpia"}

RELACIONES_SQL = """
SELECT n.nspname || '.' || c.relname AS nombre, c.relkind::text AS tipo,
       format('%I.%I', n.nspname, c.relname) AS citado,
       CASE WHEN c.relkind IN ('r', 'm') THEN pg_relation_size(c.oid) ELSE 0 END AS bytes,
       concat_ws('|', c.oid, c.relowner, c.relpersistence, c.relispartition, c.relrowsecurity, c.relforcerowsecurity,
                 c.relreplident, c.reltablespace, c.reloptions::text, c.relacl::text) AS huella
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'"""

# Los catalogos de esta base, sin los que ANALYZE reescribe solo. pg_class va aparte: TRUNCATE y ANALYZE tocan sus filas.
CATALOGOS_SQL = """
SELECT relname FROM pg_class
 WHERE relnamespace = 'pg_catalog'::regnamespace AND relkind = 'r' AND NOT relisshared
   AND relname NOT IN ('pg_class', 'pg_statistic', 'pg_statistic_ext_data') AND has_table_privilege(oid, 'SELECT')
 ORDER BY 1"""

# datname no va: es el mismo nombre siempre. Los ajustes, tambien los de un rol en esta base.
BASE_SQL = """
SELECT concat_ws('|', datdba, datallowconn, datconnlimit, datistemplate, dattablespace, datacl::text) AS base,
       ARRAY(SELECT coalesce((SELECT rolname || ': ' FROM pg_roles WHERE oid = s.setrole), '') || unnest(s.setconfig)
               FROM pg_db_role_setting s WHERE s.setdatabase = d.oid ORDER BY 1) AS ajustes
  FROM pg_database d WHERE datname = current_database()"""

CONEXIONES_SQL = """
SELECT pid, coalesce(state, '?') AS estado, left(regexp_replace(query, '\\s+', ' ', 'g'), 80) AS consulta
  FROM pg_stat_activity
 WHERE datname = current_database() AND pid <> pg_backend_pid() AND backend_type = 'client backend' ORDER BY backend_start"""

CANDADOS_SQL = """
SELECT count(*) FROM pg_locks
 WHERE locktype = 'advisory' AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
   AND pid IS DISTINCT FROM pg_backend_pid()"""


@dataclass
class Foto:
    """Lo que se compara de una base. `filas`: tabla -> (cuantas, huella del contenido o '' si no se pidio)."""

    relaciones: dict[str, str] = field(default_factory=dict)
    filas: dict[str, tuple[int, str]] = field(default_factory=dict)
    secuencias: dict[str, tuple[int, bool]] = field(default_factory=dict)
    catalogos: dict[str, tuple[int, str]] = field(default_factory=dict)
    ajustes: list[str] = field(default_factory=list)
    base: str = ""
    conexiones: list[str] = field(default_factory=list)
    candados: int = 0


def _literal(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


async def fotografia(conn: asyncpg.Connection, nacio: Foto | None = None, espera: float = ESPERA_CIERRE_S, en: Foto | None = None) -> Foto:
    """La base de `conn`. Sin `nacio` guarda el contenido de todas las tablas; con ella, solo el de las que nacen con filas.
    Si no se puede acabar, lo visto hasta ahi se queda en `en`: las conexiones van lo primero."""
    f = Foto() if en is None else en
    limite = time.monotonic() + espera
    while (abiertas := await conn.fetch(CONEXIONES_SQL)) and time.monotonic() < limite:
        await asyncio.sleep(0.02)
    f.conexiones = [f"{c['estado']}: {c['consulta']}" for c in abiertas]
    f.candados = await conn.fetchval(CANDADOS_SQL)
    fila = await conn.fetchrow(BASE_SQL)
    f.base, f.ajustes = fila["base"], list(fila["ajustes"])
    tablas, secuencias = [], []
    for r in await conn.fetch(RELACIONES_SQL):
        f.relaciones[r["nombre"]] = r["huella"]
        if r["tipo"] == "S":
            secuencias.append(f"SELECT {_literal(r['nombre'])} AS n, last_value AS v, is_called AS c FROM {r['citado']}")
        elif r["bytes"]:  # sin un bloque no hay filas
            huella = "''"
            if nacio is None or r["nombre"] in nacio.filas:
                huella = "coalesce(sum(hashtextextended(fila_pru1::text, 0)), 0)::text"
            tablas.append(f"SELECT {_literal(r['nombre'])} AS n, count(*) AS v, {huella} AS c FROM {r['citado']} fila_pru1")
    if secuencias:
        f.secuencias = {r["n"]: (r["v"], r["c"]) for r in await conn.fetch(" UNION ALL ".join(secuencias))}
    if tablas:
        f.filas = {r["n"]: (r["v"], r["c"]) for r in await conn.fetch(" UNION ALL ".join(tablas)) if r["v"]}
    catalogos = []
    for c in await conn.fetch(CATALOGOS_SQL):
        # los esquemas pg_temp_N nacen con la primera tabla temporal de cada conexion y se quedan: no son de nadie
        solo = " WHERE nspname !~ '^pg_(toast_)?temp_'" if c["relname"] == "pg_namespace" else ""
        catalogos.append(f"SELECT '{c['relname']}' AS n, count(*) AS v, coalesce(sum(hashtextextended(xmin::text || ctid::text, 0)), 0)::text AS c"
                         f" FROM pg_catalog.{c['relname']}{solo}")
    f.catalogos = {r["n"]: (r["v"], r["c"]) for r in await conn.fetch(" UNION ALL ".join(catalogos))}
    return f


def difiere(nacio: Foto, ahora: Foto) -> list[tuple[int, str]]:
    """Lo que cambio, [(cuanto, que)]: de mas a menos, y los catalogos detras. Vacia si la base esta como nacio."""
    dice: list[tuple[int, str]] = []
    for t in sorted(nacio.filas.keys() | ahora.filas.keys()):
        antes, hay = nacio.filas.get(t, (0, "")), ahora.filas.get(t, (0, ""))
        if antes[0] != hay[0]:
            dice.append((abs(hay[0] - antes[0]), f"{t} {hay[0] - antes[0]:+d} filas"))
        elif antes != hay:
            dice.append((1, f"{t} con otro contenido"))
    for r in sorted(nacio.relaciones.keys() | ahora.relaciones.keys()):
        if r not in ahora.relaciones:
            dice.append((1, f"falta {r}"))
        elif r not in nacio.relaciones:
            dice.append((1, f"sobra {r}"))
        elif nacio.relaciones[r] != ahora.relaciones[r]:
            dice.append((1, f"{r} cambiada"))
    for s in sorted(nacio.secuencias.keys() & ahora.secuencias.keys()):
        if nacio.secuencias[s] != ahora.secuencias[s]:
            dice.append((1, f"secuencia {s} movida"))
    if nacio.ajustes != ahora.ajustes:
        dice.append((1, f"ajustes de la base: {', '.join(ahora.ajustes) or 'ninguno'}"))
    if nacio.base != ahora.base:
        dice.append((1, "dueno, limite o permisos de la base"))
    if ahora.candados:
        dice.append((ahora.candados, f"{ahora.candados} candado(s) consultivo(s)"))
    if ahora.conexiones:
        dice.append((len(ahora.conexiones), f"{len(ahora.conexiones)} conexion(es) abierta(s)"))
    dice.sort(key=lambda d: -d[0])
    for c in sorted(nacio.catalogos.keys() | ahora.catalogos.keys()):  # una particion mueve ocho: cuentan uno cada uno
        antes, hay = nacio.catalogos.get(c, (0, "")), ahora.catalogos.get(c, (0, ""))
        if antes != hay:
            dice.append((1, f"catalogo {c} {hay[0] - antes[0]:+d}"))
    return dice


async def mira(dsn: str, nacio: Foto | None = None, espera: float = ESPERA_CIERRE_S, en: Foto | None = None) -> Foto:
    conn = await asyncpg.connect(dsn, server_settings=AJUSTES, timeout=30)
    try:
        return await fotografia(conn, nacio, espera, en)
    finally:
        await conn.close()


# ------------------------------------------------------------------------------------------- el nombre de la copia
def nombre_de_copia(origen: str, pid: int, proceso: str) -> str:
    sufijo = f"_p{pid}_{proceso}"
    if len(origen) + len(sufijo) > TOPE_NOMBRE:
        origen = f"{origen[:TOPE_NOMBRE - len(sufijo) - 9]}_{hashlib.sha256(origen.encode()).hexdigest()[:8]}"
    return origen + sufijo


def nacio(pid: int) -> str | None:
    """Cuando nacio el proceso `pid` (un numero puede volver a salir); "" si existe y no se deja leer; None si ya no existe.
    Un zombi esta muerto: ya no tiene conexiones ni va a borrar su base."""
    try:
        campos = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    except (FileNotFoundError, ProcessLookupError):
        try:
            os.kill(pid, 0)  # /proc puede esconder los procesos de otro usuario
        except ProcessLookupError:
            return None
        except OSError:
            pass
        return ""
    except OSError:
        return ""
    return None if campos[0] in ("Z", "X") else campos[19]


def _maquina() -> tuple[str, str]:
    """(este arranque de la maquina, este espacio de procesos): el pid de una firma solo se entiende dentro de los dos."""
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip(), os.readlink("/proc/self/ns/pid")


def firma(pid: int) -> str:
    maquina, espacio = _maquina()
    return f"{ROTULO}: maquina={maquina} espacio={espacio} pid={pid} nacio={nacio(pid) or 0} hecha={int(time.time())}"


async def firma_copia(dsn_postgres: str, copia: str) -> None:
    """Sin /proc no hay firma, y sin firma nadie la barre."""
    if not Path("/proc/self/stat").exists():
        return
    adm = await asyncpg.connect(dsn_postgres)
    try:
        await adm.execute(f'COMMENT ON DATABASE "{copia}" IS {_literal(firma(os.getpid()))}')
    finally:
        await adm.close()


def de_un_muerto(base: str, comentario: str | None, servidor_desde: float) -> bool:
    """Si `base` es la copia de un proceso que ya no existe. Lo que no se sabe es que no."""
    m = FIRMA.fullmatch(comentario or "")
    if not m or m[1] != ROTULO or not re.search(rf"_p{m[4]}_gw[0-9]+$", base):  # quien le cambio el nombre la quiere guardar
        return False
    maquina, espacio = _maquina()
    if m[2] != maquina:  # de otro arranque, o de otra maquina por un socket reenviado: solo si el servidor arranco despues
        return int(m[6]) < servidor_desde
    vive = nacio(int(m[4]))
    return m[3] == espacio and (vive is None or vive not in ("", m[5]))


async def barre(dsn_postgres: str, menos: str = "") -> list[str]:
    """Tira las copias de procesos que ya no existen, y sus HIJAS. `menos`: la plantilla de esta corrida."""
    if not Path("/proc/self/stat").exists():
        return []
    barridas = []
    adm = await asyncpg.connect(dsn_postgres)
    try:
        if await adm.fetchval("SELECT inet_server_addr() IS NOT NULL"):
            return []  # por red los pid pueden ser de otra maquina
        mias = {f["datname"]: f for f in await adm.fetch(
            "SELECT datname, shobj_description(oid, 'pg_database') AS firma, extract(epoch FROM pg_postmaster_start_time())::float8 AS desde"
            " FROM pg_database WHERE pg_get_userbyid(datdba) = current_user ORDER BY 1")}
        for copia, f in mias.items():
            if copia == menos or not de_un_muerto(copia, f["firma"], f["desde"]):
                continue
            try:  # sin FORCE: si hay alguien dentro, no es una sobra. Las hijas, antes: sin la copia nadie las reconoceria
                for base in (*(copia + h for h in HIJAS if copia + h in mias), copia):
                    await adm.execute(f'DROP DATABASE IF EXISTS "{base}"')
                    barridas.append(base)
            except asyncpg.PostgresError:
                pass
    finally:
        await adm.close()
    return barridas


def en_hilo(corrutina: Callable[[], Awaitable]):
    """En un hilo con su bucle: asyncio.run en el principal le quitaria el suyo a la prueba siguiente."""
    with ThreadPoolExecutor(1) as hilo:
        return hilo.submit(lambda: asyncio.run(corrutina())).result()


# ------------------------------------------------------------------------------------------- el proceso que corre pruebas
class Vigila:
    """Plugin de cada proceso de xdist: al cambiar de fichero mira la base y, si cambio, `copia` la hace de nuevo."""

    def __init__(self, config: pytest.Config, dsn: str, copia: Callable[[], Awaitable[None]]) -> None:
        self.config, self.dsn, self.copia = config, dsn, copia
        self.nacio: Foto = en_hilo(lambda: mira(dsn))
        self.fichero: str | None = None
        self.cuenta = {"ficheros": [], "sucios": [], "copias": 0, "mirar_s": 0.0, "copiar_s": 0.0}

    def _cierra(self, de_nuevo: bool) -> None:
        """Acabo `self.fichero`: apunta lo que dejo y, si `de_nuevo`, devuelve la base a como nacio."""
        t = time.monotonic()
        ahora = Foto()
        try:
            en_hilo(lambda: mira(self.dsn, self.nacio, en=ahora))
            dejo = difiere(self.nacio, ahora)
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError) as e:
            dejo = [(1, f"no se pudo mirar ({type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''})")]
        abiertas = ahora.conexiones  # tambien las de una que tenia una tabla tomada y no dejo mirar mas
        t, antes = time.monotonic(), t
        self.cuenta["mirar_s"] += t - antes
        if dejo and de_nuevo:
            en_hilo(self.copia)  # si no se puede, cae la prueba que iba a empezar, y la siguiente lo intenta otra vez
            self.cuenta["copias"] += 1
            self.cuenta["copiar_s"] += time.monotonic() - t
        self.cuenta["ficheros"].append(self.fichero)
        if dejo:
            self.cuenta["sucios"].append([self.fichero, sum(n for n, _ in dejo), [q for _, q in dejo[:4]], len(dejo), abiertas[:3], len(abiertas)])

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> None:
        fichero = item.nodeid.split("::", 1)[0]
        if fichero != self.fichero:
            if self.fichero is not None:
                self._cierra(de_nuevo=True)
            self.fichero = fichero

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self) -> None:
        if self.fichero is not None:
            self._cierra(de_nuevo=False)
        if hasattr(self.config, "workeroutput"):
            self.config.workeroutput[_CLAVE] = self.cuenta


# ------------------------------------------------------------------------------------------- el que coordina
class Resume:
    """Plugin del coordinador: suma lo de cada proceso y lo dice al final. Nunca cambia el resultado de la corrida."""

    def __init__(self) -> None:
        self.procesos, self.sin_cuenta, self.cuentas = 0, 0, []

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error) -> None:
        self.procesos += 1
        cuenta = getattr(node, "workeroutput", {}).get(_CLAVE)
        if cuenta is None:
            self.sin_cuenta += 1
        else:
            self.cuentas.append(cuenta)

    def lineas(self) -> list[str]:
        ficheros = {f for c in self.cuentas for f in c["ficheros"]}
        sucios: dict[str, list] = {}
        for fichero, cuanto, que, cosas, abiertas, n_abiertas in (s for c in self.cuentas for s in c["sucios"]):
            s = sucios.setdefault(fichero, [0, que, cosas, [], 0])  # un fichero repartido en varios procesos se suma
            s[0] += cuanto
            s[3] += abiertas
            s[4] += n_abiertas
        copias, mirar, copiar = (sum(c[k] for c in self.cuentas) for k in ("copias", "mirar_s", "copiar_s"))
        dice = [f"{len(sucios)} de {len(ficheros)} fichero(s) dejaron su base distinta; {copias} copia(s) nueva(s) en {copiar:.1f} s y "
                f"{mirar:.1f} s de mirar, sumados los {self.procesos} proceso(s)"]
        for f, (cuanto, que, cosas, _, _) in sorted(sucios.items(), key=lambda s: (-s[1][0], s[0]))[:LOS_QUE_MAS]:
            dice.append(f"  {f} ({cuanto}): {'; '.join(que)}{f' y {cosas - len(que)} mas' if cosas > len(que) else ''}")
        for f, (_, _, _, abiertas, n) in sorted(sucios.items()):
            if n:
                dice.append(f"conexion sin cerrar: {f} ({n}): {' | '.join(abiertas[:3])}")
        if self.sin_cuenta:
            dice.append(f"{self.sin_cuenta} proceso(s) murieron sin entregar su cuenta: lo que dejaron sus ficheros no se sabe")
        return dice

    def pytest_terminal_summary(self, terminalreporter) -> None:
        if self.procesos:
            terminalreporter.section("base de las pruebas (PRU-1)")
            for linea in self.lineas():
                terminalreporter.line(linea)
