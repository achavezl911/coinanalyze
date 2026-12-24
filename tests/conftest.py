"""La base de las pruebas en paralelo (CI rapida, C1 y C2).

`TEST_DATABASE_URL` apunta a una base con sql/schema.sql YA cargado (el paso «Create disposable test
database» de ci.yml lo carga UNA vez por corrida). En serie se usa tal cual, como siempre.

Con pytest-xdist (`-n N`) cada proceso `gwK` copia esa base con `CREATE DATABASE <base>_p<pid>_gwK TEMPLATE
<base>` -una copia de ficheros, el esquema no se vuelve a ejecutar- y reescribe `TEST_DATABASE_URL`
antes de recoger las pruebas: los `_dsn()` de cada fichero y los subprocesos que la heredan van a la
copia del proceso. Por que una base por proceso y no la compartida: los candados consultivos
(pg_advisory_lock de los tests de takeover) y lo que una prueba escribe en `public` son de la BASE;
dos procesos sobre la misma se pisarian. La copia se borra al acabar el proceso, y se hace de nuevo cuando el
proceso pasa a otro fichero y el anterior la dejo cambiada (PRU-1, tests/base_limpia.py).

La base de origen no puede tener a NADIE conectado mientras se copia (Postgres lo exige): por eso la
copia se hace aqui, antes de la primera prueba, y el proceso coordinador no abre ninguna conexion a ella (a
`postgres` si: tira las copias de procesos muertos, al empezar y al acabar).

Tambien activa, solo en la CI, la cuenta de pruebas saltadas (tests/saltadas.py, L18). Y cierra la red: ninguna prueba, ni los python
que arranca, sale de esta maquina (tests/red_cerrada/sin_red.py, PROV-1).
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import uuid
from pathlib import Path

import asyncpg
import pytest
from borra_base import borra_base
from saltadas import activa as cuenta_saltadas

RED_CERRADA = Path(__file__).resolve().parent / "red_cerrada"
if RED_CERRADA.is_dir():  # test_l18_saltadas copia este fichero sin la carpeta: ahi la trae PYTHONPATH, como a cualquier hijo
    sys.path.insert(0, str(RED_CERRADA))
import sin_red  # noqa: E402

_CLONADA: dict[str, str] = {}


def _con_base(dsn: str, base: str) -> str:
    p = urllib.parse.urlsplit(dsn)  # a mano: urlunsplit se come el «//» vacio de postgresql:///db
    return f"{p.scheme}://{p.netloc}/{base}" + (f"?{p.query}" if p.query else "")


async def _copia(dsn: str, origen: str, destino: str) -> None:
    adm = await asyncpg.connect(_con_base(dsn, "postgres"))
    try:
        await borra_base(adm, destino)
        for intento in range(30):  # otro proceso copiando a la vez tiene la plantilla un instante
            try:
                await adm.execute(f'CREATE DATABASE "{destino}" TEMPLATE "{origen}"')
                return
            except asyncpg.ObjectInUseError:
                if intento == 29:
                    raise
                await asyncio.sleep(0.5)
    finally:
        await adm.close()


async def _borra(dsn: str, base: str) -> None:
    adm = await asyncpg.connect(_con_base(dsn, "postgres"))
    try:
        await borra_base(adm, base)
    finally:
        await adm.close()


def _cierra_la_red(config: pytest.Config) -> None:
    carpeta = tempfile.mkdtemp(prefix="sin-red-")
    config.add_cleanup(lambda: shutil.rmtree(carpeta, ignore_errors=True))
    os.environ[sin_red.APUNTE] = os.path.join(carpeta, "intentos")
    sitio = str(Path(sin_red.__file__).parent)  # su sitecustomize.py cierra la de cada python que arranque una prueba
    os.environ["PYTHONPATH"] = os.pathsep.join([sitio, *(x for x in os.environ.get("PYTHONPATH", "").split(os.pathsep) if x not in ("", sitio))])
    sin_red.cierra()


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown() -> None:
    """Un intento de salir a la red que el codigo se trago, o de un hijo que nadie miro, tambien es un fallo."""
    if dicho := sin_red.lo_apuntado():
        pytest.fail(dicho, pytrace=False)


def pytest_configure(config: pytest.Config) -> None:
    _cierra_la_red(config)
    cuenta_saltadas(config, os.environ)  # L18: en la CI, saltar sin estar en la lista es fallo
    # PROV-1: una prueba que corre entero scripts/recupera_huecos.py bajaria los ficheros de Binance DE VERDAD, por la misma
    # direccion que la captura. Quien pruebe ese relleno lo enciende con su bolsa de mentira (tests/prov1_apoyo.py).
    os.environ["RECUPERA_PUBLICO"] = "0"
    proceso = os.environ.get("PYTEST_XDIST_WORKER")
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        return
    if not proceso:
        if config.getoption("dist", "no") != "no" and config.getoption("tx", None):  # el que reparte con xdist
            import base_limpia  # aqui dentro: test_l18_saltadas copia este fichero sin lo demas

            asyncio.run(base_limpia.barre(_con_base(dsn, "postgres"), menos=urllib.parse.urlsplit(dsn).path.lstrip("/")))
            config.pluginmanager.register(base_limpia.Resume(), "base-limpia-pru1")
        return
    import base_limpia

    origen = urllib.parse.urlsplit(dsn).path.lstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9_]+", origen) or not re.fullmatch(r"gw[0-9]+", proceso):
        raise pytest.UsageError(f"TEST_DATABASE_URL con un nombre de base que no se copia: {origen!r}")
    destino = base_limpia.nombre_de_copia(origen, os.getpid(), proceso)

    async def copia() -> None:
        await _copia(dsn, origen, destino)
        await base_limpia.firma_copia(_con_base(dsn, "postgres"), destino)

    asyncio.run(copia())
    _CLONADA["origen"], _CLONADA["destino"] = dsn, destino
    os.environ["TEST_DATABASE_URL"] = _con_base(dsn, destino)
    config.pluginmanager.register(
        base_limpia.Vigila(config, _con_base(dsn, destino), copia), "base-limpia-pru1")


@pytest.fixture(autouse=True)
def _nada_buscado():
    """Lo que app.metrics recuerda de cada sesion cerrada (LR7-S) no pasa de una prueba a otra: cada una siembra las suyas en
    las mismas fechas. Sin importar nada: test_l18_saltadas copia este fichero sin app/."""
    if metrics := sys.modules.get("app.metrics"):
        metrics._BUSCADO.clear()


@pytest.fixture(autouse=True)
def _nada_oido():
    """Lo que cada colector ha oido a cada bolsa (app/escucha.py) es del proceso: sin esto, la prueba que mueve un consumidor deja a
    la siguiente con el canal cortado y sus minutos en 0 segundos (LR10-S). Sin importar nada, como arriba."""
    for modulo in ("app.ws_collector", "app.scalp_collector"):
        for venue, escucha in getattr(sys.modules.get(modulo), "ESCUCHA", {}).items():
            escucha.__init__()
            escucha.venue = venue


@pytest.fixture
def reloj(monkeypatch: pytest.MonkeyPatch):
    """El reloj parado de tests/reloj_fijo.py, para una prueba que compara dos respuestas o una cifra de antes (LR4)."""
    from reloj_fijo import (
        RelojFijo,  # aqui dentro: test_l18_saltadas copia este fichero sin lo demas
    )

    return RelojFijo(monkeypatch)


@pytest.fixture(scope="session")
def plantilla_sql_ascii():
    """La plantilla de las bases SQL_ASCII de tests/test_bot.py (`base_ascii`): ENCODING 'SQL_ASCII'
    TEMPLATE template0, LC C, con sql/schema.sql entero, como la de 140. Se crea y se carga UNA vez
    por proceso; cada prueba se la copia con `CREATE DATABASE ... TEMPLATE` (la copia hereda la
    codificacion y el locale). Devuelve (dsn de la base de pruebas, nombre de la plantilla)."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"bot_sqlascii_tpl_{uuid.uuid4().hex[:10]}"
    esquema = (Path(__file__).resolve().parents[1] / "sql" / "schema.sql").read_text(encoding="utf-8")

    async def crea() -> bool:
        adm = await asyncpg.connect(dsn)
        try:
            await adm.execute(
                f"CREATE DATABASE {nombre} ENCODING 'SQL_ASCII' TEMPLATE template0 LC_COLLATE 'C' LC_CTYPE 'C'"
            )
        except asyncpg.InsufficientPrivilegeError:
            return False
        finally:
            await adm.close()
        c = await asyncpg.connect(_con_base(dsn, nombre))
        try:
            await c.execute(esquema)
        finally:
            await c.close()
        return True

    if not asyncio.run(crea()):
        pytest.skip("el rol de las pruebas no puede crear bases")
    try:
        yield dsn, nombre
    finally:
        asyncio.run(_borra(dsn, nombre))


def pytest_unconfigure(config: pytest.Config) -> None:
    if _CLONADA:
        asyncio.run(_borra(_CLONADA["origen"], _CLONADA["destino"]))
        os.environ["TEST_DATABASE_URL"] = _CLONADA.pop("origen")
        _CLONADA.clear()
    elif config.pluginmanager.hasplugin("base-limpia-pru1"):  # el que reparte: sus procesos ya acabaron, bien o mal
        import base_limpia

        dsn = os.environ["TEST_DATABASE_URL"]
        asyncio.run(base_limpia.barre(_con_base(dsn, "postgres"), menos=urllib.parse.urlsplit(dsn).path.lstrip("/")))


@pytest.fixture(autouse=True)
def _sin_la_conexion_de_otra_prueba():
    """29 pruebas acaban binance_loop a mitad y dejan su conexion falsa en BINANCE_WS (en marcha, solo queda asi al apagar). Mas de
    BINANCE_MUDO_S despues, el monitor() de otra prueba del mismo proceso la daba por callada y lo decia en el log (CI de PR 387)."""
    yield
    if colector := sys.modules.get("app.scalp_collector"):
        colector.BINANCE_WS.clear()
        colector.BINANCE_OIDO.clear()
        if tarde := getattr(colector, "LIBROS_TARDE", None):  # y el libro que esa prueba dejo tarde (L73-T)
            tarde.__init__()
