"""PRU-1 · ningun fichero de pruebas ve lo que otro dejo en la base: corridas enteras de pytest con el conftest de la rama.

Cada prueba monta en tmp unos ficheros de mentira (los que ensucian y el que mira) y los corre con xdist sobre una plantilla
propia, copiada de la de este proceso. Lo que se comprueba sale de SQL escrito aqui, no de lo que tests/base_limpia.py mira.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import asyncpg
import base_limpia
import pytest
from borra_base import borra_base
from conftest import _con_base, _copia

TESTS = Path(__file__).resolve().parent
ROTULO = base_limpia.ROTULO

APOYO = '''
import asyncio, os, time, urllib.parse
from pathlib import Path
import asyncpg
AQUI = Path(__file__).resolve().parent
ABIERTAS = []

def sql(*ordenes):
    async def corre():
        c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            for o in ordenes[:-1]:
                await c.execute(o)
            return await c.fetchval(ordenes[-1])
        finally:
            await c.close()
    return asyncio.run(corre())

def deja_abierta(*ordenes):
    bucle = asyncio.new_event_loop()
    c = bucle.run_until_complete(asyncpg.connect(os.environ["TEST_DATABASE_URL"]))
    for o in ordenes:
        bucle.run_until_complete(c.execute(o))
    ABIERTAS.append((bucle, c))

def espera(nombre, s=60):
    fin = time.monotonic() + s
    while not (AQUI / nombre).exists():
        assert time.monotonic() < fin, f"no llego {nombre}"
        time.sleep(0.05)
'''

ESTA_BASE = "(SELECT oid FROM pg_database WHERE datname = current_database())"
# que: (lo que hace el que ensucia, la consulta del que mira). Cada una vale lo mismo en una base recien copiada.
SUCIEDADES = {
    "filas": ("sql(\"INSERT INTO pipeline_heartbeat(service, updated_at, status) VALUES('pru1', now(), 'ok')\", 'SELECT 1')",
              "SELECT count(*) FROM pipeline_heartbeat"),
    "contenido": ("sql(\"UPDATE schema_migration SET applied_at = '2020-01-01Z'\", 'SELECT 1')",
                  "SELECT count(*) FROM schema_migration WHERE applied_at = '2020-01-01Z'"),
    "particion_tirada": ("sql(\"DO $$ DECLARE t text; BEGIN SELECT inhrelid::regclass INTO t FROM pg_inherits WHERE inhparent = "
                         "'orderbook_snapshot'::regclass ORDER BY 1 LIMIT 1; EXECUTE 'DROP TABLE ' || t; END $$\", 'SELECT 1')",
                         "SELECT count(*) FROM pg_inherits WHERE inhparent = 'orderbook_snapshot'::regclass"),
    "particion_nueva": ("sql(\"CREATE TABLE orderbook_snapshot_p20200101 PARTITION OF orderbook_snapshot FOR VALUES FROM ('2020-01-01Z') "
                        "TO ('2020-01-02Z')\", 'SELECT 1')",
                        "SELECT count(*) FROM pg_inherits WHERE inhparent = 'orderbook_snapshot'::regclass"),
    "secuencia": ("sql('BEGIN', \"SELECT nextval('pru1_seq')\", 'ROLLBACK', 'SELECT 1')", "SELECT is_called::int FROM pru1_seq"),
    "esquema": ("sql('CREATE SCHEMA pru1_resto', 'SELECT 1')", "SELECT count(*) FROM pg_namespace WHERE nspname = 'pru1_resto'"),
    "ajuste": ("sql(\"DO $$ BEGIN EXECUTE format('ALTER DATABASE %I SET work_mem = ''77MB''', current_database()); END $$\", 'SELECT 1')",
               f"SELECT count(*) FROM pg_db_role_setting WHERE setdatabase = {ESTA_BASE}"),
    "candado": ("deja_abierta('SELECT pg_advisory_lock(72)')",
                f"SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND database = {ESTA_BASE}"),
    "conexion": ("deja_abierta()", "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() "
                                   "AND backend_type = 'client backend'"),
}


@pytest.fixture
def plantilla():
    """Hace plantillas con el esquema y una secuencia; al acabar tira todo lo que empiece por su nombre."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    hechas: list[str] = []

    async def haz(nombre: str) -> None:
        await _copia(dsn, dsn.partition("?")[0].rsplit("/", 1)[1], nombre)
        c = await asyncpg.connect(_con_base(dsn, nombre))
        await c.execute("CREATE SEQUENCE pru1_seq")
        await c.close()

    def da(largo: int = 0) -> tuple[str, str]:
        nombre = f"pru1_{uuid.uuid4().hex[:12]}".ljust(largo, "x")
        hechas.append(nombre)
        asyncio.run(haz(nombre))
        return nombre, _con_base(dsn, nombre)

    async def tira() -> None:
        adm = await asyncpg.connect(_con_base(dsn, "postgres"))
        for nombre in hechas:
            for b in await adm.fetch("SELECT datname FROM pg_database WHERE starts_with(datname, $1)", nombre[:17]):
                await borra_base(adm, b["datname"])
        await adm.close()

    yield da
    asyncio.run(tira())


def bases_de(nombre: str) -> list[str]:
    async def lee() -> list[str]:
        adm = await asyncpg.connect(_con_base(os.environ["TEST_DATABASE_URL"], "postgres"))
        try:
            return [r[0] for r in await adm.fetch("SELECT datname FROM pg_database WHERE starts_with(datname, $1) ORDER BY 1", nombre[:17])]
        finally:
            await adm.close()
    return asyncio.run(lee())


def rotulo(carpeta: Path) -> str:
    """El de las corridas de una prueba: otra que empiece o acabe a la vez en este servidor no barre las suyas a mitad."""
    return f"PRU-1 {hashlib.sha256(str(carpeta).encode()).hexdigest()[:12]}"


def monta(carpeta: Path, ficheros: dict[str, str]) -> Path:
    (carpeta / "tests").mkdir(parents=True)
    for f in ("conftest.py", "saltadas.py", "saltadas_lista.py", "borra_base.py", "base_limpia.py"):
        if (TESTS / f).exists():
            shutil.copy(TESTS / f, carpeta / "tests" / f)
    if (suya := carpeta / "tests/base_limpia.py").exists():
        texto = suya.read_text()
        assert texto.count(f'ROTULO = "{ROTULO}"') == 1
        suya.write_text(texto.replace(f'ROTULO = "{ROTULO}"', f'ROTULO = "{rotulo(carpeta.parent)}"'))
    shutil.copytree(TESTS / "red_cerrada", carpeta / "tests/red_cerrada", ignore=shutil.ignore_patterns("__pycache__"))
    (carpeta / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\nasyncio_mode = "auto"\npythonpath = ["tests"]\n')
    (carpeta / "tests/apoyo_pru1.py").write_text(APOYO)
    for nombre, texto in ficheros.items():
        (carpeta / "tests" / nombre).write_text("from apoyo_pru1 import *\n" + texto)
    return carpeta


def lanza(carpeta: Path, dsn: str | None, *args: str) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "TEST_DATABASE_URL") and not k.startswith("PYTEST_")}
    if dsn:
        env["TEST_DATABASE_URL"] = dsn
    return subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--basetemp", str(carpeta / "bt"), *args],
                            cwd=carpeta, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)


def corre(carpeta: Path, dsn: str | None, *args: str) -> tuple[int, str]:
    p = lanza(carpeta, dsn, *args)
    try:
        return (salida := p.communicate(timeout=240)[0]) and p.returncode, salida
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)


def limpio(dsn: str) -> dict[str, int]:
    async def lee() -> dict[str, int]:
        c = await asyncpg.connect(dsn)
        try:
            return {q: await c.fetchval(consulta) for q, (_, consulta) in SUCIEDADES.items()}
        finally:
            await c.close()
    return asyncio.run(lee())


def el_que_mira(vale: dict[str, int], antes: str = "", despues: str = "") -> str:
    """Una prueba por cada clase, para que el rojo diga cual se colo."""
    pares = [(q, SUCIEDADES[q][1], v) for q, v in vale.items()]
    return (f"import pytest\ndef test_aa_espera():\n    {antes or 'pass'}\n"
            f"@pytest.mark.parametrize('que,consulta,vale', {pares!r})\ndef test_mira(que, consulta, vale):\n    assert sql(consulta) == vale, que\n"
            f"def test_zz_suelta():\n    {despues or 'pass'}\n")


def ensucia(*que: str, antes: str = "pass", despues: str = "pass") -> str:
    return "def test_ensucia():\n    " + "\n    ".join([antes, *(SUCIEDADES[q][0] for q in que), despues]) + "\n"


TODAS = [q for q in SUCIEDADES if q != "particion_nueva"]  # tirar una y poner otra se compensan en la cuenta
XDIST = ("-n", "1", "--dist", "worksteal")


def test_cada_clase_sola_y_el_que_mira_detras_y_delante(plantilla, tmp_path) -> None:
    """mira, ensucia A, mira, ensucia B, mira...: el que mira va detras de cada una y tambien delante."""
    _, dsn = plantilla()
    vale = limpio(dsn)
    ficheros = {"test_00_mira.py": el_que_mira(vale)}
    for i, q in enumerate(SUCIEDADES, 1):
        ficheros |= {f"test_{i:02d}_a_{q}.py": ensucia(q), f"test_{i:02d}_b_mira.py": el_que_mira(vale)}
    rc, salida = corre(monta(tmp_path / "p", ficheros), dsn, *XDIST)
    n = len(SUCIEDADES)
    assert rc == 0 and f"{(n + 1) * (n + 2) + n} passed" in salida, salida
    assert f"{n} de {2 * n + 1} fichero(s) dejaron su base distinta; {n} copia(s) nueva(s)" in salida, salida
    assert "conexion sin cerrar: tests/test_09_a_conexion.py (1)" in salida and "tests/test_08_a_candado.py (1)" in salida, salida
    assert salida.count("conexion sin cerrar") == 2, salida


@pytest.mark.parametrize("primero", ["ensucia", "mira"])
def test_todas_juntas_en_los_dos_ordenes(plantilla, tmp_path, primero) -> None:
    _, dsn = plantilla()
    a, b = ("test_1.py", "test_2.py") if primero == "ensucia" else ("test_2.py", "test_1.py")
    rc, salida = corre(monta(tmp_path / "p", {a: ensucia(*TODAS), b: el_que_mira(limpio(dsn))}), dsn, *XDIST)
    assert rc == 0, salida
    assert f"1 de 2 fichero(s) dejaron su base distinta; {1 if primero == 'ensucia' else 0} copia(s)" in salida, salida


def test_el_que_mira_en_otro_proceso_y_a_la_vez(plantilla, tmp_path) -> None:
    _, dsn = plantilla()
    ficheros = {"test_1.py": ensucia(*TODAS, despues="(AQUI / 'sucio').touch(); espera('visto')"),
                "test_2.py": el_que_mira(limpio(dsn), "espera('sucio')", "(AQUI / 'visto').touch()")}
    rc, salida = corre(monta(tmp_path / "p", ficheros), dsn, "-n", "2", "--dist", "loadfile")
    assert rc == 0 and "sumados los 2 proceso(s)" in salida, salida


def test_volver_a_un_fichero_no_devuelve_lo_que_dejo(plantilla, tmp_path) -> None:
    """worksteal parte los ficheros: el proceso puede volver al que ya dejo. Y dentro de uno, la base se comparte como siempre."""
    _, dsn = plantilla()
    deja, n = SUCIEDADES["filas"]
    uno = (f"def test_a():\n    {deja}\ndef test_b():\n    assert sql({n!r}) == 1\n"
           f"def test_c():\n    assert sql({n!r}) == 0\n    {deja}\n")
    dos = f"def test_x():\n    assert sql({n!r}) == 0\ndef test_y():\n    assert sql({n!r}) == 0\n"
    p = monta(tmp_path / "p", {"test_1.py": uno, "test_2.py": dos})
    orden = [f"tests/test_{x}" for x in ("1.py::test_a", "1.py::test_b", "2.py::test_x", "1.py::test_c", "2.py::test_y")]
    rc, salida = corre(p, dsn, *XDIST, *orden)
    assert rc == 0 and "5 passed" in salida, salida
    assert "1 de 2 fichero(s) dejaron su base distinta; 2 copia(s) nueva(s)" in salida and "tests/test_1.py (2)" in salida, salida


def test_las_fixtures_de_modulo_y_de_sesion_siguen_valiendo(plantilla, tmp_path) -> None:
    """La de modulo se deshace antes de mirar (no cuenta); la de sesion vio el nombre de la base y le sigue sirviendo."""
    _, dsn = plantilla()
    comun = ("import pytest\n@pytest.fixture(scope='session')\ndef quien():\n    return os.environ['TEST_DATABASE_URL']\n")
    uno = ("from comun_pru1 import *\n@pytest.fixture(scope='module')\ndef esquema():\n    sql('CREATE SCHEMA m', 'SELECT 1')\n    yield 'm'\n"
           "    sql('DROP SCHEMA m CASCADE', 'SELECT 1')\n"
           "def test_a(esquema, quien): sql('CREATE TABLE m.t(a int)', 'SELECT 1')\ndef test_b(esquema): assert sql('SELECT count(*) FROM m.t') == 0\n")
    dos = ("from comun_pru1 import *\ndef test_c(quien):\n    assert quien == os.environ['TEST_DATABASE_URL']\n"
           "    assert quien.partition('?')[0].endswith(sql('SELECT current_database()'))\n")
    p = monta(tmp_path / "p", {"test_1.py": uno, "test_2.py": ensucia("filas"), "test_3.py": dos, "comun_pru1.py": comun})
    rc, salida = corre(p, dsn, *XDIST)
    assert rc == 0 and "1 de 3 fichero(s) dejaron su base distinta" in salida, salida


def test_la_linea_nombra_los_cinco_que_mas_dejan(plantilla, tmp_path) -> None:
    _, dsn = plantilla()
    mete = "sql(\"INSERT INTO pipeline_heartbeat(service, updated_at, status) SELECT 'f' || g, now(), 'ok' FROM generate_series(1, {}) g\", 'SELECT 1')"
    p = monta(tmp_path / "p", {f"test_{n}.py": f"def test_a():\n    {mete.format(n)}\n" for n in range(1, 8)} | {"test_9.py": "def test_a(): pass\n"})
    rc, salida = corre(p, dsn, *XDIST)
    assert rc == 0 and "7 de 8 fichero(s) dejaron su base distinta" in salida, salida
    dichos = [ln.split()[0] for ln in salida.splitlines() if ln.startswith("  tests/")]
    assert dichos == [f"tests/test_{n}.py" for n in (7, 6, 5, 4, 3)], salida
    assert "tests/test_7.py (7): public.pipeline_heartbeat +7 filas" in salida, salida


def test_un_proceso_muerto_a_mitad_no_deja_su_base(plantilla, tmp_path) -> None:
    """Muere en la copia de despues de ensuciar: la nueva tambien va firmada."""
    nombre, dsn = plantilla()
    muere = f"def test_muere():\n    {SUCIEDADES['filas'][0]}\n    sql('CREATE DATABASE ' + sql('SELECT current_database()') + '_l61', 'SELECT 1')\n    os.kill(os.getpid(), 9)\n"
    rc, salida = corre(monta(tmp_path / "p", {"test_0.py": ensucia("filas"), "test_1.py": muere, "test_2.py": el_que_mira(limpio(dsn))}), dsn, *XDIST)
    assert rc == 1 and "1 failed" in salida and f"{len(SUCIEDADES) + 3} passed" in salida, salida
    assert "1 proceso(s) murieron sin entregar su cuenta" in salida, salida
    assert bases_de(nombre) == [nombre]


def test_una_corrida_matada_entera_la_limpia_la_siguiente(plantilla, tmp_path) -> None:
    nombre, dsn = plantilla()
    p = monta(tmp_path / "p", {"test_1.py": "def test_a():\n    (AQUI / 'dentro').touch(); espera('nunca')\n"})
    matada = lanza(p, dsn, *XDIST)
    fin = time.monotonic() + 60
    while not (p / "tests/dentro").exists():
        assert matada.poll() is None and time.monotonic() < fin
        time.sleep(0.05)
    grupo = subprocess.run(["ps", "-o", "pid=", "--ppid", str(matada.pid)], capture_output=True, text=True, check=True).stdout.split()
    for pid in (*map(int, grupo), matada.pid):
        os.kill(pid, signal.SIGKILL)
    matada.communicate(timeout=30)
    assert len(bases_de(nombre)) == 2
    rc, salida = corre(monta(tmp_path / "q", {"test_1.py": "def test_a(): pass\n"}), dsn, *XDIST)
    assert rc == 0 and bases_de(nombre) == [nombre], salida


def test_la_plantilla_con_nombre_de_copia_muerta_no_se_tira(plantilla, tmp_path, monkeypatch) -> None:
    """La base que pide TEST_DATABASE_URL no es una sobra, aunque la hiciera un proceso muerto. Ni la de otro que solo se le parece."""
    nombre, dsn = plantilla()
    muerto = subprocess.Popen(["true"])
    muerto.wait()
    sobra, parecida = f"{nombre}_p{muerto.pid}_gw3", f"{nombre}_p{muerto.pid}_gw4"
    monkeypatch.setattr(base_limpia, "ROTULO", rotulo(tmp_path))
    firmada = base_limpia.firma(muerto.pid).replace("'", "''")

    async def ordena(*ordenes: str) -> None:
        adm = await asyncpg.connect(_con_base(dsn, "postgres"))
        for o in ordenes:
            await adm.execute(o)
        await adm.close()
    asyncio.run(ordena(*(f'CREATE DATABASE "{b}" TEMPLATE "{nombre}"' for b in (sobra, parecida)), f"COMMENT ON DATABASE \"{sobra}\" IS '{firmada}'"))
    p, q = (monta(tmp_path / c, {"test_1.py": "def test_a(): pass\n"}) for c in "pq")
    rc, salida = corre(p, _con_base(dsn, sobra), *XDIST)
    assert rc == 0 and bases_de(nombre) == [nombre, sobra, parecida], salida
    rc, salida = corre(q, dsn, *XDIST)
    assert rc == 0 and bases_de(nombre) == [nombre, parecida], salida


def test_dos_corridas_a_la_vez_sobre_la_misma_plantilla(plantilla, tmp_path) -> None:
    """La segunda empieza con la primera dentro de una prueba: ni le tira la base ni ve sus filas."""
    nombre, dsn = plantilla()
    n = SUCIEDADES["filas"][1]
    una = monta(tmp_path / "p", {"test_1.py": f"def test_a():\n    {SUCIEDADES['filas'][0]}\n    (AQUI / 'dentro').touch(); espera('sigue')\n    assert sql({n!r}) == 1\n"})
    primera = lanza(una, dsn, *XDIST)
    fin = time.monotonic() + 60
    while not (una / "tests/dentro").exists():
        assert primera.poll() is None and time.monotonic() < fin
        time.sleep(0.05)
    rc, salida = corre(monta(tmp_path / "q", {"test_1.py": f"def test_a(): assert sql({n!r}) == 0\n"}), dsn, *XDIST)
    (una / "tests/sigue").touch()
    de_la_primera = primera.communicate(timeout=120)[0]
    assert rc == 0, salida
    assert primera.returncode == 0, de_la_primera
    assert bases_de(nombre) == [nombre]


@pytest.mark.parametrize("largo", [47, 63])
def test_el_nombre_en_el_limite_de_63(plantilla, tmp_path, largo) -> None:
    """Con 63 letras `<base>_gw0` se recortaba a la propia plantilla, y copiarla empezaba por tirarla."""
    nombre, dsn = plantilla(largo)
    assert len(nombre) == largo
    ficheros = {f"test_{i}.py": ensucia("filas", despues=f"(AQUI / 'v{i}').touch(); espera('v{3 - i}'); assert sql('SELECT count(*) FROM pipeline_heartbeat') == 1")
                for i in (1, 2)}
    rc, salida = corre(monta(tmp_path / "p", ficheros), dsn, "-n", "2", "--dist", "loadfile")
    assert rc == 0 and "2 passed" in salida, salida
    assert bases_de(nombre) == [nombre] and limpio(dsn)["filas"] == 0


def test_en_serie_y_sin_base_todo_sigue_igual(plantilla, tmp_path) -> None:
    """-n 0: la base es la de TEST_DATABASE_URL, compartida por todos los ficheros. Sin TEST_DATABASE_URL, ni se nombra."""
    nombre, dsn = plantilla()
    mira = f"def test_x():\n    assert sql('SELECT current_database()') == {nombre!r}\n    assert sql({SUCIEDADES['filas'][1]!r}) == 1\n"
    p = monta(tmp_path / "p", {"test_1.py": ensucia("filas"), "test_2.py": mira})
    rc, salida = corre(p, dsn, "-n", "0", "--dist", "worksteal")
    assert rc == 0 and "2 passed" in salida and "PRU-1" not in salida, salida
    rc, salida = corre(monta(tmp_path / "q", {"test_1.py": "def test_a(): assert 'TEST_DATABASE_URL' not in os.environ\n"}), None, *XDIST)
    assert rc == 0 and "1 passed" in salida and "PRU-1" not in salida, salida
