"""PRU-1 · que cuenta como «distinta» y que no, una clase cada vez, contra una copia propia de la base de pruebas.

La corrida entera con xdist, en tests/test_base_limpia_corrida.py. Aqui, tests/base_limpia.py pieza a pieza.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
import uuid

import asyncpg
import base_limpia
import pytest
from base_limpia import Foto, de_un_muerto, difiere, firma, fotografia, mira, nacio, nombre_de_copia
from conftest import _borra, _con_base, _copia


@pytest.fixture
async def copia():
    """(dsn de una copia recien hecha, su foto)."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"pru1u_{uuid.uuid4().hex[:12]}"
    await _copia(dsn, dsn.partition("?")[0].rsplit("/", 1)[1], nombre)
    try:
        suya = _con_base(dsn, nombre)
        yield suya, await mira(suya)
    finally:
        await _borra(dsn, nombre)


async def hace(dsn: str, *ordenes: str) -> None:
    c = await asyncpg.connect(dsn)
    try:
        for o in ordenes:
            await c.execute(o)
    finally:
        await c.close()


async def dejo(copia) -> list[str]:
    dsn, nacio = copia
    return [que for _, que in difiere(nacio, await mira(dsn, nacio))]


HOY = "to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDD')"
LATE = "INSERT INTO pipeline_heartbeat(service, updated_at, status) VALUES('pru1', now(), 'ok')"
SE_VE = {
    "una_fila": ([LATE], ["public.pipeline_heartbeat +1 filas"]),
    "fila_de_nacimiento_borrada": (["DELETE FROM schema_migration WHERE ctid = (SELECT min(ctid) FROM schema_migration)"],
                                   ["public.schema_migration -1 filas"]),
    "fila_de_nacimiento_cambiada": (["UPDATE schema_migration SET applied_at = '2020-01-01Z'"], ["public.schema_migration con otro contenido"]),
    "fila_en_una_particion": ([f"DO $$ BEGIN EXECUTE 'INSERT INTO orderbook_snapshot_p' || {HOY} || '(ts, symbol, exchange, venue_count) "
                               "SELECT now(), symbol, ''binance'', 1 FROM symbols LIMIT 1'; END $$"], [" +1 filas"]),
    "particion_tirada": ([f"DO $$ BEGIN EXECUTE 'DROP TABLE orderbook_snapshot_p' || {HOY}; END $$"], ["falta public.orderbook_snapshot_p"]),
    "particion_suelta": ([f"DO $$ BEGIN EXECUTE 'ALTER TABLE orderbook_snapshot DETACH PARTITION orderbook_snapshot_p' || {HOY}; END $$"],
                         [" cambiada", "catalogo pg_inherits -"]),
    "particion_nueva": (["CREATE TABLE orderbook_snapshot_p20200101 PARTITION OF orderbook_snapshot FOR VALUES FROM ('2020-01-01Z') TO ('2020-01-02Z')"],
                        ["sobra public.orderbook_snapshot_p20200101"]),
    "esquema_vacio": (["CREATE SCHEMA resto"], ["catalogo pg_namespace +1"]),
    "tabla_en_otro_esquema": (["CREATE SCHEMA resto", "CREATE TABLE resto.t(a int)"], ["sobra resto.t"]),
    "funcion_cambiada": (["CREATE OR REPLACE FUNCTION public.ensure_temporal_partitions() RETURNS void LANGUAGE sql AS 'SELECT NULL::void'"],
                         ["catalogo pg_proc"]),
    "columna": (["ALTER TABLE pipeline_heartbeat ALTER COLUMN detail SET DEFAULT 'x'"], ["catalogo pg_attrdef +1"]),
    "permiso": (["GRANT SELECT ON pipeline_heartbeat TO PUBLIC"], ["public.pipeline_heartbeat cambiada"]),
    "ajuste_de_la_base": (["DO $$ BEGIN EXECUTE format('ALTER DATABASE %I SET search_path = resto', current_database()); END $$"],
                          ["ajustes de la base: search_path=resto"]),
    "limite_de_conexiones": (["DO $$ BEGIN EXECUTE format('ALTER DATABASE %I CONNECTION LIMIT 50', current_database()); END $$"],
                             ["dueno, limite o permisos de la base"]),
}


@pytest.mark.parametrize("clase", SE_VE)
async def test_se_ve(copia, clase) -> None:
    ordenes, esperado = SE_VE[clase]
    await hace(copia[0], *ordenes)
    dicho = await dejo(copia)
    assert all(any(e in d for d in dicho) for e in esperado), dicho


NO_CUENTA = {
    "nada": [],
    "fila_deshecha": ["BEGIN", LATE, "ROLLBACK"],
    "fila_puesta_y_quitada": [LATE, "DELETE FROM pipeline_heartbeat"],
    "truncate_de_una_vacia": ["TRUNCATE pipeline_heartbeat"],
    "esquema_puesto_y_quitado": ["CREATE SCHEMA resto", "CREATE TABLE resto.t(a serial PRIMARY KEY)", "DROP SCHEMA resto CASCADE"],
    "tabla_temporal": ["CREATE TEMP TABLE t(a serial)", "INSERT INTO t DEFAULT VALUES"],
    "estadisticas": ["ANALYZE schema_migration", "ANALYZE symbols", "VACUUM schema_migration"],
}


@pytest.mark.parametrize("clase", NO_CUENTA)
async def test_no_cuenta(copia, clase) -> None:
    await hace(copia[0], *NO_CUENTA[clase])
    assert await dejo(copia) == []


async def test_secuencia_movida_por_una_transaccion_deshecha(copia) -> None:
    dsn, nacio = copia
    s = next(iter(nacio.secuencias))
    await hace(dsn, "BEGIN", f"SELECT nextval('{s}')", "ROLLBACK")
    assert await dejo(copia) == [f"secuencia {s} movida"]
    await hace(dsn, f"SELECT setval('{s}', 1, false)")
    assert await dejo(copia) == []


@pytest.mark.parametrize(("ordenes", "candados"), [([], 0), (["SELECT pg_advisory_lock(1)", "SELECT pg_advisory_lock(1, 2)"], 2)])
async def test_conexion_que_se_queda_y_su_candado(copia, ordenes, candados) -> None:
    dsn, nacio = copia
    c = await asyncpg.connect(dsn)
    try:
        for o in ordenes:
            await c.execute(o)
        f = await mira(dsn, nacio, espera=0.1)
        assert len(f.conexiones) == 1 and f.candados == candados
        assert "1 conexion(es) abierta(s)" in [q for _, q in difiere(nacio, f)]
    finally:
        await c.close()
    assert await dejo(copia) == []


async def test_una_conexion_que_tarda_en_irse_no_es_una_que_se_queda(copia) -> None:
    dsn, nacio = copia
    c = await asyncpg.connect(dsn)
    quien_mira = asyncio.create_task(mira(dsn, nacio, espera=30))
    await asyncio.sleep(0.5)
    assert not quien_mira.done()
    await c.close()
    assert difiere(nacio, await quien_mira) == []


async def test_los_ajustes_de_la_base_no_mueven_la_foto(copia) -> None:
    """La huella del contenido sale del texto de la fila: con otra zona o formato de fecha seria «otro contenido» sin serlo."""
    pon = "DO $$ BEGIN EXECUTE format('ALTER DATABASE %I SET {}', current_database()); END $$"
    await hace(copia[0], pon.format("timezone = ''Asia/Tokyo''"), pon.format("datestyle = ''German''"))
    assert len(await dejo(copia)) == 1


class _Item:
    def __init__(self, fichero: str) -> None:
        self.nodeid = f"{fichero}::test_x"


async def test_la_que_no_se_puede_mirar_se_copia(copia) -> None:
    """Sin poder entrar no se sabe si cambio: no se da por limpia."""
    dsn, _ = copia
    nombre, veces = dsn.partition("?")[0].rsplit("/", 1)[1], []

    async def otra() -> None:
        veces.append(1)
    v = base_limpia.Vigila(object(), dsn, otra)
    v.pytest_runtest_setup(_Item("a"))
    adm = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    await adm.execute(f'ALTER DATABASE "{nombre}" ALLOW_CONNECTIONS false')
    await adm.close()
    v.pytest_runtest_setup(_Item("a"))
    assert not veces and not v.cuenta["ficheros"]  # el mismo fichero: ni se mira
    v.pytest_runtest_setup(_Item("b"))
    assert veces == [1] and v.cuenta["sucios"][0][0] == "a" and "no se pudo mirar" in v.cuenta["sucios"][0][2][0]


async def test_la_conexion_que_no_deja_mirar_se_dice_con_su_fichero(copia) -> None:
    """Se fue con una tabla tomada: leerla no se puede, y aun asi se sabe que habia una conexion abierta."""
    async def otra() -> None:
        pass
    v = base_limpia.Vigila(object(), copia[0], otra)
    v.pytest_runtest_setup(_Item("a"))
    c = await asyncpg.connect(copia[0])
    try:
        await c.execute("BEGIN; LOCK TABLE schema_migration IN ACCESS EXCLUSIVE MODE")
        v.pytest_runtest_setup(_Item("b"))
    finally:
        await c.close()
    _, _, que, _, abiertas, cuantas = v.cuenta["sucios"][0]
    assert "no se pudo mirar" in que[0] and cuantas == 1 and "LOCK TABLE" in abiertas[0]


async def test_si_la_copia_falla_cae_la_prueba_y_la_siguiente_lo_reintenta(copia) -> None:
    dsn, _ = copia
    fallos = [OSError("sin sitio"), None]

    async def otra() -> None:
        if e := fallos.pop(0):
            raise e
        await hace(dsn, "DELETE FROM pipeline_heartbeat")
    v = base_limpia.Vigila(object(), dsn, otra)
    v.pytest_runtest_setup(_Item("a"))
    await hace(dsn, LATE)
    with pytest.raises(OSError, match="sin sitio"):
        v.pytest_runtest_setup(_Item("b"))
    v.pytest_runtest_setup(_Item("b"))
    assert not fallos and v.fichero == "b" and v.cuenta["ficheros"] == ["a"] and v.cuenta["copias"] == 1


def test_difiere_ordena_por_cuanto() -> None:
    a = Foto(filas={"t": (1, "h")}, catalogos={"pg_depend": (90, "x")})
    b = Foto(filas={"t": (1, "i"), "u": (9, "")}, relaciones={"u": "1"}, catalogos={"pg_depend": (0, "")})
    assert difiere(a, b) == [(9, "u +9 filas"), (1, "t con otro contenido"), (1, "sobra u"), (1, "catalogo pg_depend -90")]
    assert difiere(a, a) == []


# ------------------------------------------------------------------------------------------- nombres y procesos muertos
@pytest.mark.parametrize("largo", [1, 51, 52, 53, 63])
def test_nombre_de_copia_no_pasa_de_63_ni_repite(largo) -> None:
    """El sufijo de aqui mide 11: con 52 cabe entero y con 53 ya no."""
    origen = "x" * largo
    uno = nombre_de_copia(origen, 12345, "gw3")
    assert len(uno) == (largo + 11 if largo <= 52 else 63) and uno.endswith("_p12345_gw3")
    assert (uno == origen + "_p12345_gw3") == (largo <= 52)
    otros = {nombre_de_copia(o, p, g) for o in (origen, origen[:-1] + "y") for p in (12345, 12346) for g in ("gw3", "gw30")}
    assert len(otros) == 8 and max(map(len, otros)) <= 63


def _pid_muerto() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def test_nacio(monkeypatch) -> None:
    assert int(nacio(os.getpid())) > 0 and nacio(_pid_muerto()) is None
    zombi = subprocess.Popen(["true"])
    os.waitid(os.P_PID, zombi.pid, os.WEXITED | os.WNOWAIT)  # acabo, y nadie lo ha recogido
    try:
        assert nacio(zombi.pid) is None
    finally:
        zombi.wait()

    def escondido(self, *a, **k):
        raise FileNotFoundError(self)
    monkeypatch.setattr(base_limpia.Path, "read_text", escondido)
    assert nacio(os.getpid()) == "" and nacio(_pid_muerto()) is None  # /proc no lo ensena y existe: no se da por muerto


def _firma(**cambia: object) -> str:
    """La de este proceso, vivo, con lo que se le cambie."""
    f = firma(os.getpid())
    for clave, valor in cambia.items():
        f = base_limpia.re.sub(rf"{clave}=\S+", f"{clave}={valor}", f)
    return f


def test_de_un_muerto_lo_que_no_se_sabe_es_que_no() -> None:
    pid, muerto, ahora = os.getpid(), _pid_muerto(), time.time()
    suya, del_muerto = f"x_p{pid}_gw0", f"x_p{muerto}_gw0"
    assert not de_un_muerto(suya, _firma(), ahora + 9)
    assert de_un_muerto(del_muerto, _firma(pid=muerto), 0)
    assert de_un_muerto(suya, _firma(nacio=1), 0)  # el mismo numero, otro proceso
    assert not de_un_muerto(del_muerto, _firma(pid=muerto, espacio="pid:[1]"), ahora + 9)  # en un bwrap: aqui no se le ve
    assert not de_un_muerto(del_muerto, _firma(pid=muerto, maquina="otra"), ahora - 60)  # el servidor es anterior a la copia
    assert de_un_muerto(del_muerto, _firma(pid=muerto, maquina="otra"), ahora + 60)  # la maquina se apago con ella hecha
    assert not de_un_muerto("la_guardo", _firma(pid=muerto), 0)
    for texto in (None, "", "copia de pruebas", _firma(pid=muerto) + " y algo mas", "Mi " + _firma(pid=muerto)):
        assert not de_un_muerto(del_muerto, texto, ahora + 9)


async def test_barre_solo_las_firmadas_de_procesos_muertos_y_sin_nadie_dentro(copia, monkeypatch) -> None:
    dsn = os.environ["TEST_DATABASE_URL"]
    raiz, muerto = f"pru1b_{uuid.uuid4().hex[:8]}", _pid_muerto()
    monkeypatch.setattr(base_limpia, "ROTULO", raiz)  # otra corrida que empiece o acabe ahora no puede barrer estas
    otro = _pid_muerto()

    def de(pid: int, k: int) -> str:
        return nombre_de_copia(raiz, pid, f"gw{k}")
    firmadas = {de(muerto, 0): muerto, de(muerto, 1): muerto, de(os.getpid(), 0): os.getpid(), de(muerto, 2): muerto, de(muerto, 3): muerto,
                de(muerto, 5): muerto, f"{raiz}_guardada": muerto}
    se_va = [de(muerto, 0), de(muerto, 1), de(muerto, 1) + "_l61"]
    se_queda = [de(os.getpid(), 0), f"{raiz}_gw0", raiz, f"{raiz}_guardada",
                de(muerto, 2),  # con alguien dentro
                de(muerto, 3), de(muerto, 3) + "_l61",  # con alguien en la hija: se quedan las dos, y la siguiente las reconoce
                de(muerto, 5),  # la plantilla de esta corrida
                de(otro, 0), de(muerto, 0) + "_copia", f"{raiz}_p{otro}"]  # sin firma: el nombre solo no dice de quien es
    adm = await asyncpg.connect(_con_base(dsn, "postgres"))
    dentro = []
    try:
        for b in se_va + se_queda:
            await adm.execute(f'CREATE DATABASE "{b}" TEMPLATE template0')
            if b in firmadas:
                await adm.execute(f"COMMENT ON DATABASE \"{b}\" IS '{_firma(pid=firmadas[b])}'")
        dentro = [await asyncpg.connect(_con_base(dsn, b)) for b in (de(muerto, 2), de(muerto, 3) + "_l61")]
        barridas = await base_limpia.barre(_con_base(dsn, "postgres"), menos=de(muerto, 5))
        assert sorted(b for b in barridas if b.startswith(raiz)) == sorted(se_va)
        assert {r[0] for r in await adm.fetch("SELECT datname FROM pg_database WHERE starts_with(datname, $1)", raiz)} == set(se_queda)
    finally:
        for c in dentro:
            await c.close()
        await adm.close()
        for b in se_va + se_queda:
            await _borra(dsn, b)


async def test_fotografia_no_deja_nada(copia) -> None:
    """Mirar dos veces seguidas da lo mismo, tambien con la conexion de quien mira abierta."""
    dsn, nacio = copia
    c = await asyncpg.connect(dsn, server_settings=base_limpia.AJUSTES)
    try:
        assert difiere(nacio, await fotografia(c, nacio)) == [] == difiere(nacio, await fotografia(c, nacio))
    finally:
        await c.close()
