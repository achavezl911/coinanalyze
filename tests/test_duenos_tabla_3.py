"""T15d: market_feed_health(_shard), liquidations_realtime, bot_estado, bot_evento y orderflow_* con UN modulo escritor.

(a) K130: ninguna tabla con dos modulos (y ROJO «dos duenos» si vuelve, aunque la lista lo recoja); sobre el arbol de la
base, exactamente las 10. (b) por texto, dos bases plantadas iguales: en una el SQL de 7da53970
(tests/fixtures/duenos_tabla_3_sql_7da53970.py) con los parametros de su llamador, en la otra el llamador publico nuevo;
mismas tablas (todas las columnas; las de reloj, nula o no) y mismos retornos. (c) cada texto que se lanza es el de
7da53970, con el mismo metodo y argumentos. (d) el cierre de imports solo gana los ficheros nuevos de app/datos/.
(e) tools/archivo/restaura_liq.py lanzado como en 140 sobre una copia liq-evento de la muestra de mercado (solo con
MUESTRA_MERCADO=<dir>; nada de la muestra entra en el repo): mismas cuentas que el de la base.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import copy
import csv
import gzip
import hashlib
import importlib
import importlib.util
import io
import os
import resource
import shutil
import subprocess
import sys
import tarfile
import types
import urllib.parse
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import asyncpg
import pytest
from borra_base import borra_base

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tests/fixtures"))
import duenos_tabla_3_sql_7da53970 as F  # noqa: E402

BASE = "75fb5105"  # la rama de la que sale esta (PR 22 R2)
MAIN_LOTE_3 = "a3e2f26b"  # main con el lote 3 (squash del PR #354), sobre el que se junta en el lote 4
K130 = RAIZ / "harness/checks/K130-el-dueno-de-cada-tabla.sh"
LISTA = "harness/checks/K130-escritores.tsv"
TABLAS = ("market_feed_health", "market_feed_health_shard", "liquidations_realtime", "bot_estado", "bot_evento",
          "orderflow_celda", "orderflow_cobertura", "orderflow_grande", "orderflow_hora_hecha", "orderflow_minuto_hecha")
NOMBRES = sorted(n for n in dir(F) if n.endswith("_SQL") or n == "OF_HORA_CERROJO")
A_MANO = "tools/archivo/repara_diario.py"  # el segundo escritor de los dos resumenes diarios
DUENO = {"MFH": "app/datos/market_feed_health.py", "LIQ": "app/datos/liquidations_realtime.py",
         "BOT": "app/datos/bot.py", "OF": "app/orderflow.py"}


def colapsa(sql: str) -> str:
    return " ".join(sql.split())


VIEJO = {colapsa(getattr(F, n)): n for n in NOMBRES}


def test_fixture_18_textos():
    assert len(NOMBRES) == len(VIEJO) == 18
    assert {p: sum(n.startswith(p + "_") for n in NOMBRES) for p in DUENO} == {"MFH": 6, "LIQ": 2, "BOT": 4, "OF": 6}


# ------------------------------------------------------------------------------------------------------------ (a)
def _k130(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([K130, *args], env={**os.environ, "REPO": str(repo)}, capture_output=True, text=True)


def _rojos(p: subprocess.CompletedProcess) -> list[str]:
    return [linea for linea in p.stdout.splitlines() if linea.startswith("ROJO")]


def _filas(repo: Path, lista: str = LISTA) -> list[list[str]]:
    return [linea.split("\t") for linea in (repo / lista).read_text().splitlines() if not linea.startswith("#")]


def test_a_k130_un_modulo_por_tabla():
    antes = resource.getrusage(resource.RUSAGE_CHILDREN)
    p = _k130(RAIZ)
    despues = resource.getrusage(resource.RUSAGE_CHILDREN)
    # CPU del check (no reloj: con la suite en -n 4 el reloj se estira); en reposo ~3 s, como en la base
    dura = despues.ru_utime + despues.ru_stime - antes.ru_utime - antes.ru_stime
    assert p.returncode == 0, p.stdout + p.stderr
    # cuantas parejas y cuantos sitios los dice K130-escritores.tsv, que K130 acaba de comparar con el arbol: la linea que
    # se declara es la suya y aqui no se repite la cuenta
    pares = [f for f in _filas(RAIZ) if f[0] != "sin_resolver" and f[1] != "excusa"]
    assert f" pares={len(pares)} " in p.stdout and "dos duenos" not in p.stdout, p.stdout
    assert dura < 10, dura  # 2026-12-22: 5 s caia con el servidor cargado (hilos hermanos); lo que caza es un check que se dispara
    # lote 5: los generadores de prueba declarados (K130-generadores-prueba.tsv) no son dueno, igual que en K130
    generadores = {g[0] for g in _filas(RAIZ, "harness/checks/K130-generadores-prueba.tsv")}
    assert generadores == {"tools/dato_sintetico.py"}
    filas = [f for f in _filas(RAIZ) if f[1] not in generadores]
    modulos = defaultdict(list)
    for f in filas:
        if f[0] != "sin_resolver" and f[1] != "excusa":
            modulos[f[0]].append(f[1:])
    # Uno por tabla es lo que K130 lee en el texto, y no quiere decir «un dueno cada una»: los dos resumenes diarios los
    # escribe tambien, a mano, repara_diario.py, cuyo UPDATE lleva la tabla en una variable y sale abajo en sin_resolver.
    assert set(TABLAS) < set(modulos) and all(len(m) == 1 for m in modulos.values())
    # Cuales son lo dice su lista cerrada: una tabla mas en ella cae aqui.
    lista = next(n.value for n in ast.parse((RAIZ / A_MANO).read_text(encoding="utf-8")).body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "COLUMNAS")
    assert {k.value: {modulos[k.value][0][0], A_MANO} for k in lista.keys} == {
        "daily_session_agg": {"app/daily_agg.py", A_MANO}, "open_interest_daily": {"app/daily_agg.py", A_MANO}}
    assert {t: modulos[t][0][0] for t in TABLAS} == {
        "market_feed_health": "app/datos/market_feed_health.py",
        "market_feed_health_shard": "app/datos/market_feed_health.py",
        "liquidations_realtime": "app/datos/liquidations_realtime.py",
        "bot_estado": "app/datos/bot.py",
        "bot_evento": "app/datos/bot.py",
        "orderflow_celda": "app/orderflow.py",
        "orderflow_cobertura": "app/orderflow.py",
        "orderflow_grande": "app/orderflow.py",
        "orderflow_hora_hecha": "app/orderflow.py",
        "orderflow_minuto_hecha": "app/orderflow.py",
    }
    # lote 4: + app/partitioning.py (tira_hija de PR 6b, que ya trae main)
    assert sorted(f[1] for f in filas if f[0] == "sin_resolver") == [
        "app/minuto_entero.py",  # CAP-6: devuelve, el deshacer de repone-sesiones --flujo (la tabla es la de su Mercado, dos y cerradas)
        "app/partitioning.py", "app/scalp_collector.py",
        A_MANO, A_MANO,  # LREP: _carga (solo temporales) y _pon
        "tools/archivo/restaura.sh"]


def _copia(tmp: Path) -> Path:
    for carpeta in ("app", "tools", "scripts", "deploy"):
        shutil.copytree(RAIZ / carpeta, tmp / carpeta, ignore=shutil.ignore_patterns("__pycache__"))
    for fichero in ("sql/schema.sql", LISTA, "harness/checks/K130-generadores-prueba.tsv"):  # lote 5: y los generadores de prueba
        (tmp / fichero).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAIZ / fichero, tmp / fichero)
    return tmp


def test_a_segundo_modulo_rojo_aunque_la_lista_lo_recoja(tmp_path):
    arbol = _copia(tmp_path)
    with (arbol / "app/ingest.py").open("a") as f:
        f.write('\nOTRO_SQL = "INSERT INTO market_feed_health(feed) VALUES ($1)"\n')
    rojo = ["ROJO dos duenos: market_feed_health app/datos/market_feed_health.py, app/ingest.py"]
    p = _k130(arbol, "--escribe")
    assert p.returncode == 1 and _rojos(p) == rojo, p.stdout
    assert ["market_feed_health", "app/ingest.py", "1"] in _filas(arbol)
    p = _k130(arbol)
    assert p.returncode == 1 and _rojos(p) == rojo, p.stdout


def _archivo(ref: str, tmp: Path, *rutas: str) -> Path:
    p = subprocess.run(["git", "-C", str(RAIZ), "archive", "--format=tar", ref, *rutas], capture_output=True)
    if p.returncode != 0:
        pytest.skip(f"{ref} no esta en este clon (la CI clona con profundidad 1)")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        tar.extractall(tmp, filter="data")
    return tmp


def test_a_el_arbol_de_la_base_tiene_las_10(tmp_path):
    arbol = _archivo(BASE, tmp_path, "app", "tools", "scripts", "deploy", "sql/schema.sql", LISTA)
    p = _k130(arbol)
    assert p.returncode == 1, p.stdout
    rojos = _rojos(p)
    assert all(r.startswith("ROJO dos duenos: ") for r in rojos), rojos
    assert sorted(r.split()[3] for r in rojos) == sorted(TABLAS)


# ------------------------------------------------------------------------------------------------------------ (c)
class Graba:
    """conn de mentira: guarda (metodo, sql, args)."""

    def __init__(self):
        self.vistas: list[tuple[str, str, tuple]] = []

    async def execute(self, sql, *a):
        self.vistas.append(("execute", sql, a))
        return "INSERT 0 1"

    async def executemany(self, sql, *a):
        self.vistas.append(("executemany", sql, a))

    async def fetchval(self, sql, *a):
        self.vistas.append(("fetchval", sql, a))
        return 0


def _cols(filas):
    return tuple(map(list, zip(*filas, strict=True)))


async def test_c_textos_de_7da53970():
    MFH = importlib.import_module("app.datos.market_feed_health")  # noqa: N806 -- en la base no existe
    LR = importlib.import_module("app.datos.liquidations_realtime")  # noqa: N806
    B = importlib.import_module("app.datos.bot")  # noqa: N806
    from app import orderflow as OF

    t = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    liq = [(t, "BTCUSDT_PERP.A", "binance", "long", 10.0, 100.0, 0.1, "e1", None)]
    celdas = {D("100"): [D("0.5"), D("0.2"), D("50"), D("20"), 3, 1]}
    grandes = [(t, "okx_swap", "BTC", D("100"), D("2"), D("200"), True, "g1", D("100"))]
    llamadas = [  # (funcion, args, [(nombre del fixture, metodo de 7da53970, args que le llegaban)])
        (MFH.conectado, ("f", "e", "d"), [("MFH_CONECTADO_SQL", "execute", ("f", "e", "d"))]),
        (MFH.no_sano, ("f", "e", "error", "d", True), [("MFH_NO_SANO_SQL", "execute", ("f", "e", "error", "d", True))]),
        (MFH.shard, ("f", "e", 1, 2, "ok", "d", False),
         [("MFH_SHARD_SQL", "execute", ("f", "e", 1, 2, "ok", "d", False))]),
        (MFH.agregado, ("f", "e", 2, [0, 1]), [("MFH_AGREGADO_SQL", "execute", ("f", "e", 2, [0, 1]))]),
        (MFH.latido_shard, ("binance", 0, 1, t), [("MFH_LATIDO_SHARD_SQL", "execute", ("binance", 0, 1, t))]),
        (MFH.latido_agregado, ("binance", 1, [0]), [("MFH_LATIDO_AGREGADO_SQL", "execute", ("binance", 1, [0]))]),
        (LR.inserta, (liq,), [("LIQ_COLECTOR_SQL", "executemany", (liq,))]),
        (LR.restaura, _cols(liq), [("LIQ_RESTAURA_SQL", "fetchval", _cols(liq))]),
        (B.evento, ("rafaga", "BTC", 7, 1, None, True, "{}"),
         [("BOT_EVENTO_SQL", "execute", ("rafaga", "BTC", 7, 1, None, True, "{}"))]),
        (B.latido, ("{}", False, ["libro"]), [("BOT_LATIDO_SQL", "execute", ("{}", False, ["libro"]))]),
        (B.evento_vigia, ('{"texto": "x"}',), [("BOT_EVENTO_VIGIA_SQL", "execute", ('{"texto": "x"}',))]),
        (B.estado_vigia, (t, "{}"), [("BOT_ESTADO_VIGIA_SQL", "execute", (t, "{}"))]),
        (OF.repone_minuto, ("BTC", t, "okx_swap", celdas, 4, grandes),
         [("OF_HORA_CERROJO", "execute", ()),
          ("OF_DESMARCA_SQL", "execute", (["BTC"], [t], ["okx_swap"])),
          ("OF_BORRA_SQL", "execute", ("BTC", t, "okx_swap")),
          ("OF_CELDAS_SQL", "execute", _cols([(t, "okx_swap", "BTC", n, *c) for n, c in celdas.items()])),
          ("OF_COBERTURA_SQL", "execute", (t, "okx_swap", "BTC", 4)),
          ("OF_GRANDES_SQL", "execute", _cols(grandes))]),
        (OF.repone_minuto, ("BTC", t, "okx_swap", {}, 0, []),
         [("OF_HORA_CERROJO", "execute", ()),
          ("OF_DESMARCA_SQL", "execute", (["BTC"], [t], ["okx_swap"])),
          ("OF_BORRA_SQL", "execute", ("BTC", t, "okx_swap")),
          ("OF_COBERTURA_SQL", "execute", (t, "okx_swap", "BTC", 0))]),
    ]
    conn = Graba()
    for funcion, args, _ in llamadas:
        await funcion(conn, *args)
    esperadas = [e for _, _, es in llamadas for e in es]
    assert len(conn.vistas) == len(esperadas) == 22 and sorted({e[0] for e in esperadas}) == NOMBRES
    for (metodo, sql, a), (nombre, de_antes, args) in zip(conn.vistas, esperadas, strict=True):
        assert colapsa(sql) == colapsa(getattr(F, nombre)), nombre
        assert (metodo, a) == (de_antes, args), nombre


async def test_c_vigia_sigue_tragando_y_diciendo_el_error(capsys):
    from app.bot import vigia as V

    B = importlib.import_module("app.datos.bot")  # noqa: N806

    class Rota:
        async def execute(self, sql, *a):
            raise asyncpg.PostgresError("la base no contesta")

    await V.en_la_base(Rota(), B.evento_vigia(Rota(), "{}"))
    await V.en_la_base(None, B.evento_vigia(None, "{}"))  # sin base: no se espera ni avisa
    assert capsys.readouterr().out.startswith("CAUSA=VIGIA_BASE PostgresError la base no contesta")


# ------------------------------------------------------------------------------------------------------------ (d)
def _cierre(arbol: Path, modulo: str) -> set[str]:
    p = subprocess.run([sys.executable, "-I", str(RAIZ / "scripts/cierre_imports.py"), "closure", str(arbol), modulo],
                       capture_output=True, text=True, check=True)
    return set(p.stdout.split())


def test_d_cierre_de_imports(tmp_path):
    base = _archivo(BASE, tmp_path, "app")
    nuevos = {f"app/datos/{m}.py" for m in ("market_feed_health", "liquidations_realtime", "bot")}
    assert not any((base / f).exists() for f in nuevos)
    mfh = "app/datos/market_feed_health.py"  # quien importa app.db la arrastra
    # L61 (Z2-11): scalp_collector declara el relevo entre repartos con app/relevo.py. LR3: app/liq_escucha.py entra
    # con app.scalp_logic, que el colector ya importaba; solo lee
    # L39-P: app/datos/ohlcv.py entra tambien por app.scalp_logic, que usa finales(); solo compone texto SQL
    ganan = {"app.scalp_collector": {mfh, "app/datos/liquidations_realtime.py", "app/relevo.py", "app/liq_escucha.py",
                                      "app/datos/ohlcv.py", "app/libro_local.py",  # tren 11 (K132): el libro en memoria salio de el
                                      "app/minuto_entero.py",  # CAP-4: rehace el minuto corto; lo escribe el colector
                                      "app/direccion.py"},  # PAN-1: lo importa app.scalp_logic; no lee la base
             "app.orderflow": {mfh},
             # CAP-6: con app.daily_agg, que suma la sesion con las dos capturas; solo lee. VEL-3: app/vela_contraste.py, con app.ingest
             "app.bot": {mfh, "app/datos/bot.py", "app/liq_escucha.py", "app/minuto_entero.py", "app/vela_contraste.py"},
             "app.bot.vigia": {mfh, "app/datos/bot.py", "app/liq_escucha.py", "app/minuto_entero.py", "app/vela_contraste.py"}}
    for modulo in ("app.orderflow", "app.bot", "app.bot.vigia"):  # LG1 (K132): Cobertura salio de app/orderflow.py
        ganan[modulo] |= {"app/orderflow_cobertura.py", "app/orderflow_poda.py", "app/orderflow_juicio.py"}
        ganan[modulo] |= {"app/escucha.py"}  # L73-S: si una conexion callada sigue viva; no toca la base
    for modulo in ("app.scalp_collector", "app.bot", "app.bot.vigia"):  # PAN-2: el cambio del OI en monedas; solo lee ohlcv
        ganan[modulo] |= {"app/oi_monedas.py"}
    for modulo in ("app.bot", "app.bot.vigia"):  # L67: lo importa app.libro; escribe solo libro_reposicion
        ganan[modulo] |= {"app/libro_reposicion.py"}
        ganan[modulo] |= {"app/respuestas_venue.py"}  # CAB-2 (N22): el freno de la bolsa, por app.libro; no toca la base
        ganan[modulo] |= {"app/direccion.py"}  # PAN-1: lo importa app.scalp_logic; no lee la base
        ganan[modulo] |= {"app/bot/errores.py"}  # LOG-1-R: el texto de un error; no toca la base
        ganan[modulo] |= {"app/bot/al_dia.py"}  # BOT-1: parte de Bot; solo lee bot_evaluacion
        ganan[modulo] |= {"app/bot/entregas.py"}  # LEC-1: parte de Bot; guarda por Bot.latido
    for modulo in ("app.scalp_collector", "app.bot", "app.bot.vigia"):  # MOT-1: ATR, perfil y cuadrante; no lee la base
        ganan[modulo] |= {"app/medidas_precio.py"}
    for modulo in ("app.scalp_collector", "app.bot", "app.bot.vigia"):  # REV-1: las ventanas de minutos; solo lee
        ganan[modulo] |= {"app/divergencias.py"}
        ganan[modulo] |= {"app/edad.py", "app/presion.py", "app/giros.py"}  # TAB-1: salieron de app.scalp_logic; solo leen
        ganan[modulo] |= {"app/impacto.py", "app/razones_flujo.py", "app/sesiones_plaza.py", "app/ventana_corta.py"}  # CAB-1: los importa app.scalp_logic; la ultima lee el cubo de 5 s, las otras no tocan la base
        ganan[modulo] |= {"app/llegada.py"}  # LEC-1: hasta que barra ya se ha podido escribir; solo lee
    for modulo in ganan:  # POOL-1: app.db abre el pool por aqui; no escribe nada
        ganan[modulo] |= {"app/conexiones.py"}
    for modulo in ("app.bot", "app.bot.vigia"):  # VIG-1: la ultima lectura buena de cada fuente informativa; solo lee
        ganan[modulo] |= {"app/bot/informativas.py"}
    # Lote 4: lo que esos cierres ya ganaban en main (lote 3, sin esta rama) no es de esta rama
    main = _archivo(MAIN_LOTE_3, tmp_path / "main", "app")
    assert not any((main / f).exists() for f in nuevos)
    for modulo, gana in ganan.items():
        antes, ahora = _cierre(base, modulo), _cierre(RAIZ, modulo) - {"app/flujo_ventana.py"}  # CAP-3: solo lee - {"app/flujo_ventana.py"}  # CAP-3: solo lee
        assert "app/datos/__init__.py" in antes and f"{modulo.replace('.', '/')}" in " ".join(antes), modulo
        assert ahora - antes - _cierre(main, modulo) == gana and antes <= ahora, (modulo, ahora - antes, antes - ahora)


# ------------------------------------------------------------------------------------------------------------ (b)
def _dsn(base: str) -> str:
    p = urllib.parse.urlsplit(os.environ["TEST_DATABASE_URL"])
    return f"{p.scheme}://{p.netloc}/{base}" + (f"?{p.query}" if p.query else "")


@contextlib.contextmanager
def _dos_bases(prefijo: str):
    """Dos bases con sql/schema.sql (la segunda, copia de la primera)."""
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    marca = uuid.uuid4().hex[:10]
    una, otra = f"{prefijo}_a_{marca}", f"{prefijo}_b_{marca}"
    esquema = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")

    async def crea():
        adm = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            await adm.execute(f"CREATE DATABASE {una}")
            c = await asyncpg.connect(_dsn(una))
            try:
                await c.execute(esquema)
            finally:
                await c.close()
            await adm.execute(f"CREATE DATABASE {otra} TEMPLATE {una}")
        finally:
            await adm.close()

    async def borra():
        adm = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            for b in (una, otra):
                await borra_base(adm, b)
        finally:
            await adm.close()

    try:
        asyncio.run(crea())
        yield _dsn(una), _dsn(otra)
    finally:
        asyncio.run(borra())


@pytest.fixture(scope="module")
def bases():
    with _dos_bases("dt3") as dsns:
        yield dsns


def _quien() -> Path:
    return Path(sys._getframe(2).f_code.co_filename).resolve()


class Mira:
    """El conn real, guardando cada sentencia que pasa por el, el fichero que la lanzo y lo que devolvio."""

    def __init__(self, conn):
        self._conn, self.sql = conn, []

    def __getattr__(self, nombre):
        return getattr(self._conn, nombre)

    def _apunta(self, sql, quien, r):
        self.sql.append((sql, quien, r))
        return r

    async def execute(self, sql, *a, **k):
        quien = _quien()
        return self._apunta(sql, quien, await self._conn.execute(sql, *a, **k))

    async def executemany(self, sql, *a, **k):
        quien = _quien()
        return self._apunta(sql, quien, await self._conn.executemany(sql, *a, **k))

    async def fetchval(self, sql, *a, **k):
        quien = _quien()
        return self._apunta(sql, quien, await self._conn.fetchval(sql, *a, **k))


class Piscina:
    """pool de una sola conexion, para flush_liquidations."""

    def __init__(self, conn):
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


# Las columnas de reloj (now() o su DEFAULT): lo escrito durante la prueba sale como RELOJ, lo plantado (pasado) tal cual.
RELOJ = {"market_feed_health": ("healthy_since", "last_loss_at", "updated_at"),
         "market_feed_health_shard": ("healthy_since", "last_loss_at", "updated_at"),
         "bot_estado": ("ts",), "bot_evento": ("ts",), "orderflow_cobertura": ("escrito",),
         "orderflow_hora_hecha": ("hecha",), "orderflow_minuto_hecha": ("hecha",)}


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Los dos instantes, al empezar cada prueba y con `bases` ya creada: leidos al importar, si pasaban las 00:00Z antes de
    crear las bases, `AHORA - 1 dia` caia en una particion que ellas no tienen (de ayer a pasado manana)."""
    global AHORA, PASADO
    AHORA = datetime.now(UTC).replace(microsecond=0)
    PASADO = AHORA - timedelta(hours=2)


async def planta(conn, plantas):
    await conn.execute("ALTER TABLE bot_evento DISABLE TRIGGER USER")  # solo_anadir y sin_truncate
    try:
        await conn.execute(f"TRUNCATE {', '.join(TABLAS)}")
    finally:
        await conn.execute("ALTER TABLE bot_evento ENABLE TRIGGER USER")
    for tabla, filas in plantas.items():
        for f in filas:
            columnas = list(f)
            await conn.execute(f"INSERT INTO {tabla}({','.join(columnas)}) "
                               f"VALUES ({','.join(f'${i}' for i in range(1, len(columnas) + 1))})",
                               *[f[c] for c in columnas])


async def foto(conn, desde):
    out = {}
    for tabla in TABLAS:
        filas = []
        for r in await conn.fetch(f"SELECT * FROM {tabla}"):
            d = dict(r)
            for c in RELOJ.get(tabla, ()):
                if desde is not None and d[c] is not None and d[c] >= desde:
                    d[c] = "RELOJ"
            filas.append(d)
        out[tabla] = sorted(filas, key=repr)
    return out


def sano(feed, exchange, status, **k):
    return {"feed": feed, "exchange": exchange, "status": status, "updated_at": PASADO, **k}


# ------------------------------------------------------------------------------------------------ market_feed_health
def _caso_conectado():
    from app.db import mark_feed_connected

    plantas = {"market_feed_health": [
        sano("liquidations", "binance", "ok", healthy_since=PASADO - timedelta(hours=1), detail="x"),
        sano("liquidations", "bybit", "error", healthy_since=PASADO - timedelta(hours=1), last_loss_at=PASADO)]}
    llamadas = [("liquidations", "binance", "a"), ("liquidations", "bybit", "b"), ("trades", "binance", None)]

    async def viejo(c):
        return [await c.execute(F.MFH_CONECTADO_SQL, *a) and None for a in llamadas]

    async def nuevo(c):
        return [await mark_feed_connected(c, *a) for a in llamadas]

    return plantas, viejo, nuevo, ["MFH_CONECTADO_SQL"] * 3


def _caso_no_sano():
    from app.db import mark_feed_degraded, mark_feed_error

    plantas = {"market_feed_health": [sano("liquidations", "binance", "ok", healthy_since=PASADO, last_loss_at=PASADO),
                                      sano("liquidations", "bybit", "degraded", last_loss_at=PASADO)]}
    llamadas = [(mark_feed_degraded, "liquidations", "binance", "degraded", "d1", False),
                (mark_feed_error, "liquidations", "bybit", "error", "e1", True),
                (mark_feed_degraded, "trades", "okx", "degraded", None, True),
                (mark_feed_error, "trades", "bitget", "error", "e2", False)]

    async def viejo(c):
        return [await c.execute(F.MFH_NO_SANO_SQL, f, e, s, d, p) and None for _, f, e, s, d, p in llamadas]

    async def nuevo(c):
        return [await m(c, f, e, d, data_loss=p) for m, f, e, _, d, p in llamadas]

    return plantas, viejo, nuevo, ["MFH_NO_SANO_SQL"] * 4


def _caso_shards():
    from app.db import mark_feed_shard_connected, mark_feed_shard_degraded, mark_feed_shard_error

    # 2 shards esperados: primero 1 (falta uno), luego los 2, luego uno en error con perdida y otro degradado sin ella;
    # el shard 0 ya estaba ok (su healthy_since no se toca). Y un feed de 1 shard esperado.
    plantas = {"market_feed_health_shard": [{**sano("liquidations", "binance", "ok", healthy_since=PASADO, detail="v"),
                                             "shard_index": 0, "shard_count": 2}]}
    llamadas = [(mark_feed_shard_connected, "liquidations", "binance", 0, 2, (0, 1), "ok", "s0", False),
                (mark_feed_shard_connected, "liquidations", "binance", 1, 2, (0, 1), "ok", "s1", False),
                (mark_feed_shard_error, "liquidations", "binance", 1, 2, (0, 1), "error", "s1 mal", True),
                (mark_feed_shard_degraded, "liquidations", "binance", 0, 2, (0, 1), "degraded", "s0 mal", False),
                (mark_feed_shard_connected, "liquidations", "bybit", 0, 1, (0,), "ok", "solo", False),
                (mark_feed_shard_degraded, "liquidations", "bybit", 0, 1, (0,), "degraded", "solo mal", True)]

    async def viejo(c):
        out = []
        for _, f, e, i, n, esperados, s, d, p in llamadas:
            async with c.transaction():
                await c.execute(F.MFH_SHARD_SQL, f, e, i, n, s, d, p)
                await c.execute(F.MFH_AGREGADO_SQL, f, e, n, list(esperados))
            out.append(None)
        return out

    async def nuevo(c):
        out = []
        for m, f, e, i, n, esperados, _, d, p in llamadas:
            k = {} if m is mark_feed_shard_connected else {"data_loss": p}
            out.append(await m(c, f, e, i, n, esperados, d, **k))
        return out

    return plantas, viejo, nuevo, ["MFH_SHARD_SQL", "MFH_AGREGADO_SQL"] * 6


def _caso_restaura_latido():
    from app import scalp_collector as SC

    i, n, esperados = SC.SETTINGS.COLLECTOR_SHARD_INDEX, SC.SETTINGS.COLLECTOR_SHARD_COUNT, SC.LIQUIDATION_HEALTH_SHARDS
    sano_antes = PASADO - timedelta(minutes=30)
    plantas = {
        "market_feed_health_shard": [{**sano("liquidations", x, "degraded", healthy_since=PASADO - timedelta(hours=1),
                                             detail="starting"), "shard_index": i, "shard_count": n}
                                     for x in ("binance", "bybit")],
        "market_feed_health": [sano("liquidations", x, "degraded", detail="shard_0=degraded") for x in ("binance", "bybit")]}

    async def viejo(c):
        await c.execute(F.MFH_LATIDO_SHARD_SQL, "binance", i, n, sano_antes)
        await c.execute(F.MFH_LATIDO_AGREGADO_SQL, "binance", n, list(esperados))

    async def nuevo(c):
        return await SC._restore_liquidation_heartbeat(c, "binance", sano_antes)

    return plantas, viejo, nuevo, ["MFH_LATIDO_SHARD_SQL", "MFH_LATIDO_AGREGADO_SQL"]


# --------------------------------------------------------------------------------------------- liquidations_realtime
def liq(ts, exchange, event_id, avg=None, symbol="BTCUSDT_PERP.A"):
    return {"ts": ts, "symbol": symbol, "exchange": exchange, "side": "long", "notional_usd": 1000.0, "price": 100.0,
            "qty": 10.0, "event_id": event_id, "avg_price": avg}


def tupla(f):
    return tuple(f.values())


def _caso_colector():
    from app import scalp_collector as SC

    repetida = liq(AHORA - timedelta(days=1), "binance", "e-repetida")  # otra particion: la descarta el disparador
    igual = liq(AHORA - timedelta(minutes=5), "bybit", "e-igual")
    plantas = {"liquidations_realtime": [repetida, igual]}
    buffer = [tupla(liq(AHORA - timedelta(minutes=2), "binance", "e-nueva-1", avg=101.5)),
              tupla(liq(AHORA - timedelta(minutes=2), "bybit", "e-nueva-2", symbol="ETHUSDT_PERP.A")),
              tupla({**repetida, "ts": AHORA - timedelta(minutes=1)}), tupla(igual)]

    async def viejo(c):
        async with c.transaction():
            await c.executemany(F.LIQ_COLECTOR_SQL, buffer)

    async def nuevo(c):
        cola, antes = asyncio.Queue(), SC.LAST_FLUSH["liquidations"]
        for item in buffer:
            cola.put_nowait(item)
        vieja, SC.LIQ_QUEUE = SC.LIQ_QUEUE, cola
        tarea = asyncio.create_task(SC.flush_liquidations(Piscina(c)))
        try:
            for _ in range(500):
                if SC.LAST_FLUSH["liquidations"] != antes:
                    break
                await asyncio.sleep(0.01)
            else:
                raise AssertionError("flush_liquidations no vacio la cola")
            assert cola.empty()
        finally:
            tarea.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await tarea
            SC.LIQ_QUEUE = vieja

    return plantas, viejo, nuevo, ["LIQ_COLECTOR_SQL"]


def _restaura_liq():
    if "restaura_liq_dt3" not in sys.modules:
        spec = importlib.util.spec_from_file_location("restaura_liq_dt3", RAIZ / "tools/archivo/restaura_liq.py")
        m = sys.modules["restaura_liq_dt3"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    return sys.modules["restaura_liq_dt3"]


def _caso_restaura():
    R = _restaura_liq()  # noqa: N806
    dia = (AHORA - timedelta(days=1)).date()
    t0 = datetime(dia.year, dia.month, dia.day, 0, 0, 1, tzinfo=UTC)
    ya = liq(t0 + timedelta(seconds=2), "bybit", "r-ya")
    otra = liq(AHORA - timedelta(minutes=1), "binance", "r-otra")  # la misma identidad, hoy: cuenta como presente
    plantas = {"liquidations_realtime": [ya, otra]}
    filas = [tupla(liq(t0, "binance", "r-1", avg=100.5)), tupla(liq(t0 + timedelta(seconds=1), "bybit", "r-2")),
             tupla(ya), tupla({**otra, "ts": t0 + timedelta(seconds=3)})]

    async def viejo(c):
        cols = R._columnas(filas)
        async with c.transaction():
            falta = await c.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text)) IS NULL",
                                     f"liquidations_realtime_p{dia:%Y%m%d}")
            presentes = await c.fetchval(R.PRESENTES_SQL, cols[2], cols[7])
            insertadas = await c.fetchval(F.LIQ_RESTAURA_SQL, *cols)
        return insertadas, presentes, falta

    async def nuevo(c):
        r = await R.restaura_dia(c, R.Dia(dia, Path("liq-evento"), filas), escribe=True)
        assert r == (2, 2, False)
        return r

    return plantas, viejo, nuevo, ["LIQ_RESTAURA_SQL"]


# -------------------------------------------------------------------------------------------------------------- bot
GUARDADO_PLANTADO = {"libro": {"v": 1}, "seguimiento": {"s": 2}, "estructura": {"e": 3}, "otra": "se va", "cargado": True}


def _caso_latido(estado, cargado):
    from app.bot import servicio as S

    plantas = {"bot_estado": [{"clave": "bot", "ts": PASADO, "estado": S.js(estado)},
                              {"clave": "vigia", "ts": PASADO, "estado": S.js({"v": 1})}]}
    bot = S.Bot({}, None, None)
    inicial = copy.deepcopy(bot.estado)
    vieja = types.SimpleNamespace(latido=lambda conn, *a: conn.execute(F.BOT_LATIDO_SQL, *a))

    async def corre(c):
        bot.db, bot.estado, bot.cargado = c, copy.deepcopy(inicial), cargado
        return await bot.latido()

    async def viejo(c):
        S.B, nuevo_b = vieja, S.B
        try:
            return await corre(c)
        finally:
            S.B = nuevo_b

    return plantas, viejo, corre, ["BOT_LATIDO_SQL"]


def _caso_evento():
    from app.bot import servicio as S

    minuto = int(PASADO.timestamp()) // 60
    plantas = {"bot_evento": [{"ts": PASADO, "tipo": "rafaga", "symbol": "BTC", "minuto": datetime.fromtimestamp(
        minuto * 60, UTC), "lado": 1, "enviada": True, "detalle": "{}"}]}
    llamadas = [("rafaga", "BTC", minuto, True, {"lado": 1}),  # repetido: ON CONFLICT DO NOTHING
                ("clase", "ETH", minuto, False, {"clase": "CASCADA", "detalle": {"x": 1}}),
                ("parte", None, None, True, {"detalle": {"texto": "p"}}),
                ("parte", None, None, True, {"detalle": {"texto": "p"}})]
    bot = S.Bot({}, None, None)

    async def viejo(c):
        out = []
        for tipo, activo, m, enviada, k in llamadas:
            out.append(await c.execute(F.BOT_EVENTO_SQL, tipo, activo, m, k.get("lado"), k.get("clase"), enviada,
                                       S.js(k.get("detalle") or {})) and None)
        return out

    async def nuevo(c):
        bot.db = c
        return [await bot.evento(tipo, activo, m, enviada, **k) for tipo, activo, m, enviada, k in llamadas]

    return plantas, viejo, nuevo, ["BOT_EVENTO_SQL"] * 4


def _caso_vigia():
    from app.bot import vigia as V

    B = importlib.import_module("app.datos.bot")  # noqa: N806
    plantas = {"bot_estado": [{"clave": "vigia", "ts": PASADO, "estado": V.js({"antes": 1})},
                              {"clave": "bot", "ts": PASADO, "estado": V.js({"b": 1})}],
               "bot_evento": [{"ts": PASADO, "tipo": "vigia", "enviada": True, "detalle": V.js({"texto": "a"})}]}
    aviso, publica, ts = V.js({"texto": "a"}), V.js({"problemas": {}}), PASADO + timedelta(minutes=5)

    async def viejo(c):
        await c.execute(F.BOT_EVENTO_VIGIA_SQL, aviso)
        await c.execute(F.BOT_ESTADO_VIGIA_SQL, ts, publica)
        return [None, None]

    async def nuevo(c):
        return [await V.en_la_base(c, B.evento_vigia(c, aviso)), await V.en_la_base(c, B.estado_vigia(c, ts, publica))]

    return plantas, viejo, nuevo, ["BOT_EVENTO_VIGIA_SQL", "BOT_ESTADO_VIGIA_SQL"]


# --------------------------------------------------------------------------------------------------------- orderflow
def _caso_repone():
    from app import orderflow as OF

    hora = (AHORA - timedelta(hours=3)).replace(minute=0, second=0)
    m, m2 = hora + timedelta(minutes=17), hora + timedelta(minutes=18)

    def celda(ts, venue, nivel, n):
        return {"ts": ts, "venue": venue, "symbol": "BTC", "nivel": D(nivel), "compra_base": D("0.1"),
                "venta_base": D("0.2"), "compra_usd": D(10), "venta_usd": D(20), "compras": n, "ventas": 1}

    def grande(i, ts):
        return {"ts": ts, "venue": "okx_swap", "symbol": "BTC", "precio": D(100), "base": D(3), "usd": D(300),
                "compra": True, "id": i, "umbral_usd": D(250)}

    plantas = {
        "orderflow_celda": [celda(m, "okx_swap", 100, 1), celda(m, "okx_swap", 101, 2), celda(m, "binance_usdm", 100, 3)],
        "orderflow_cobertura": [{"ts": m, "venue": "okx_swap", "symbol": "BTC", "segundos": 30, "operaciones": 7,
                                 "escrito": PASADO},
                                {"ts": m2, "venue": "okx_swap", "symbol": "BTC", "segundos": 0, "operaciones": 0,
                                 "definitivo": True, "escrito": PASADO}],
        "orderflow_hora_hecha": [{"ts": hora, "venue": v, "symbol": "BTC", "hecha": PASADO}
                                 for v in ("okx_swap", "binance_usdm")],
        "orderflow_minuto_hecha": [{"ts": hora, "symbol": s, "hecha": PASADO, "filas": 9} for s in ("BTC", "ETH")],
        "orderflow_grande": [grande("g1", m)]}
    celdas = {D(100): [D("0.5"), D("0.2"), D(50), D(20), 3, 1], D(102): [D(1), D(0), D(102), D(0), 2, 0]}
    grandes = [tupla(grande("g1", m)), tupla({**grande("g2", m + timedelta(seconds=5)), "compra": False})]
    llamadas = [("BTC", m, "okx_swap", celdas, 12, grandes), ("BTC", m2, "okx_swap", {}, 0, [])]

    async def viejo(c):
        for activo, t, venue, cel, ops, gr in llamadas:
            async with c.transaction():
                await c.execute(F.OF_HORA_CERROJO)
                await c.execute(F.OF_DESMARCA_SQL, [activo], [t], [venue])
                await c.execute(F.OF_BORRA_SQL, activo, t, venue)
                if cel:
                    await c.execute(F.OF_CELDAS_SQL, *map(list, zip(*[(t, venue, activo, n, *x) for n, x in cel.items()],
                                                                    strict=True)))
                await c.execute(F.OF_COBERTURA_SQL, t, venue, activo, ops)
                if gr:
                    await c.execute(F.OF_GRANDES_SQL, *map(list, zip(*gr, strict=True)))
        return [None, None]

    async def nuevo(c):
        out = []
        for a in llamadas:
            async with c.transaction():
                out.append(await OF.repone_minuto(c, *a))
        return out

    seis = ["OF_HORA_CERROJO", "OF_DESMARCA_SQL", "OF_BORRA_SQL", "OF_CELDAS_SQL", "OF_COBERTURA_SQL", "OF_GRANDES_SQL"]
    return plantas, viejo, nuevo, seis + [n for n in seis if n not in ("OF_CELDAS_SQL", "OF_GRANDES_SQL")]


CASOS = {
    "mfh_conectado": _caso_conectado,
    "mfh_no_sano": _caso_no_sano,
    "mfh_shards": _caso_shards,
    "mfh_restaura_latido": _caso_restaura_latido,
    "liq_colector": _caso_colector,
    "liq_restaura": _caso_restaura,
    "bot_latido_sin_cargar": lambda: _caso_latido(GUARDADO_PLANTADO, False),
    "bot_latido_cargado": lambda: _caso_latido(GUARDADO_PLANTADO, True),
    "bot_latido_no_objeto": lambda: _caso_latido([1, 2], False),
    "bot_evento": _caso_evento,
    "vigia": _caso_vigia,
    "orderflow_repone": _caso_repone,
}


def test_b_cubre_los_18():
    assert sorted({n for caso in CASOS.values() for n in caso()[3]}) == NOMBRES


async def _lado(dsn, plantas, correr):
    conn = await asyncpg.connect(dsn)
    try:
        await planta(conn, plantas)
        plantadas = await foto(conn, None)
        desde = await conn.fetchval("SELECT clock_timestamp()")
        mira = Mira(conn)
        async with conn.transaction():
            retorno = await correr(mira)
        escritas = [(VIEJO[colapsa(s)], f, r) for s, f, r in mira.sql if colapsa(s) in VIEJO]
        return await foto(conn, desde), retorno, escritas, plantadas
    finally:
        await conn.close()


@pytest.mark.parametrize("caso", sorted(CASOS))
async def test_b_misma_tabla_y_mismos_retornos(bases, caso):
    plantas, viejo, nuevo, orden = CASOS[caso]()
    foto_v, ret_v, escritas_v, plantadas = await _lado(bases[0], plantas, viejo)
    foto_n, ret_n, escritas_n, _ = await _lado(bases[1], plantas, nuevo)
    assert sum(map(len, plantadas.values())) == sum(map(len, plantas.values())) >= 1
    assert foto_n == foto_v
    assert ret_n == ret_v
    assert foto_v != plantadas  # las sentencias cambiaron algo: la igualdad no es vacia
    # el viejo lanzo los textos de 7da53970; el nuevo, los mismos, con el mismo resultado y desde el modulo dueno
    assert [n for n, _, _ in escritas_v] == [n for n, _, _ in escritas_n] == orden
    assert [r for _, _, r in escritas_n] == [r for _, _, r in escritas_v]
    assert {str(f.relative_to(RAIZ)) for _, f, _ in escritas_n} == {DUENO[n.split("_")[0]] for n in orden}


# ------------------------------------------------------------------------------------------------------------ (e)
def _liq_evento(muestra: Path, destino: Path) -> dict[str, int]:
    """La copia diaria liq-evento-AAAA-MM-DD.psv.gz (+ .sha256) de las filas de la muestra, como la escribe 140."""
    dias = defaultdict(list)
    with gzip.open(muestra / "liquidations_realtime.csv.gz", "rt", newline="") as f:
        for r in csv.DictReader(f):
            ts = datetime.fromisoformat(r["ts"]).astimezone(UTC)
            campos = [ts.isoformat(), r["symbol"], r["exchange"], r["side"], r["notional_usd"], r["price"], r["qty"],
                      r["event_id"], r["avg_price"]]  # avg_price NULL: vacio, como la copia real
            dias[ts.date()].append("|".join(campos))
    destino.mkdir()
    for dia, lineas in dias.items():
        crudo = gzip.compress(("\n".join(lineas) + "\n").encode())
        (destino / f"liq-evento-{dia}.psv.gz").write_bytes(crudo)
        (destino / f"liq-evento-{dia}.psv.gz.sha256").write_text(f"{hashlib.sha256(crudo).hexdigest()}  x\n")
    return {str(d): len(v) for d, v in dias.items()}


def _lanza(arbol: Path, directorio: Path, dsn: str, *opciones: str) -> subprocess.CompletedProcess:
    """Como coin-op en 140: el python del release con la RUTA del fichero, desde la raiz del release, sin PYTHONPATH."""
    entorno = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run([sys.executable, "tools/archivo/restaura_liq.py", str(directorio), "--dsn", dsn,
                           "--retencion-dias", "400", *opciones], cwd=arbol, env=entorno, capture_output=True,
                          text=True)


def _cuentas(salida: str) -> list[str]:
    return [linea for linea in salida.splitlines() if linea[:4].isdigit()]


def test_e_restaura_liq_como_en_140(tmp_path):
    muestra = Path(os.environ.get("MUESTRA_MERCADO", "/nonexistent"))
    if not (muestra / "liquidations_realtime.csv.gz").is_file():
        pytest.skip("sin MUESTRA_MERCADO=<dir de la muestra de mercado>: no se copia al repo")
    base = _archivo(BASE, tmp_path / "base", "app", "tools", "sql")
    por_dia = _liq_evento(muestra, tmp_path / "liq-evento")
    uno = min(por_dia)

    async def planta_presentes(dsn):  # unas filas ya estan: la base del dia con mas filas, las 50 primeras
        c = await asyncpg.connect(dsn)
        try:
            await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 0, 0)",
                            datetime.fromisoformat(uno).replace(tzinfo=UTC))
            filas = []
            with gzip.open(tmp_path / f"liq-evento/liq-evento-{uno}.psv.gz", "rt") as f:
                for linea in f.read().splitlines()[:50]:
                    x = linea.split("|")
                    filas.append((datetime.fromisoformat(x[0]), *x[1:4], *map(float, x[4:7]), x[7],
                                  float(x[8]) if x[8] else None))
            await c.executemany("INSERT INTO liquidations_realtime VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)", filas)
        finally:
            await c.close()

    async def tabla(dsn):
        c = await asyncpg.connect(dsn)
        try:
            return [tuple(r) for r in await c.fetch("SELECT * FROM liquidations_realtime ORDER BY exchange, event_id")]
        finally:
            await c.close()

    with _dos_bases("dt3e") as (dsn_rama, dsn_base):
        for dsn in (dsn_rama, dsn_base):
            asyncio.run(planta_presentes(dsn))
        antes = asyncio.run(tabla(dsn_rama))
        assert len(antes) == 50
        seco = {k: _lanza(a, tmp_path / "liq-evento", d) for k, a, d in (("rama", RAIZ, dsn_rama),
                                                                          ("base", base, dsn_base))}
        assert all(p.returncode == 0 for p in seco.values()), {k: p.stdout + p.stderr for k, p in seco.items()}
        assert asyncio.run(tabla(dsn_rama)) == antes  # sin --escribe no escribe
        hecho = {k: _lanza(a, tmp_path / "liq-evento", d, "--escribe") for k, a, d in (("rama", RAIZ, dsn_rama),
                                                                                        ("base", base, dsn_base))}
        assert all(p.returncode == 0 for p in hecho.values()), {k: p.stdout + p.stderr for k, p in hecho.items()}
        assert _cuentas(seco["rama"].stdout) == _cuentas(seco["base"].stdout)
        assert _cuentas(hecho["rama"].stdout) == _cuentas(hecho["base"].stdout)
        cuentas = _cuentas(hecho["rama"].stdout)
        assert len(cuentas) == len(por_dia) and f"{uno}\tfichero={por_dia[uno]}\t" in cuentas[0]
        assert "ya_estaban=50" in cuentas[0] and all("insertadas=" in x for x in cuentas)
        final = asyncio.run(tabla(dsn_rama))
        assert final == asyncio.run(tabla(dsn_base)) and len(final) > len(antes)
        print("\n".join(["(e) " + x for x in cuentas] + [f"(e) filas {len(antes)} -> {len(final)}"]))
