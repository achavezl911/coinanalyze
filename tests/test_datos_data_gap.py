"""T15b: data_gap con un solo modulo escritor (app/datos/data_gap.py), sin cambiar ni una fila.

(a) K130: data_gap solo la escribe app/datos/data_gap.py. (b) por sentencia, dos bases plantadas iguales: en una el SQL
de 5c3a4305 (tests/fixtures/data_gap_sql_5c3a4305.py) con los parametros de su llamador, en la otra el llamador
publico nuevo; misma tabla y mismos retornos. (c) cada texto que lanza app/datos/data_gap.py es el de 5c3a4305.
(d) el cierre de imports de los tres servicios solo gana app/datos/.
"""

from __future__ import annotations

import asyncio
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.parse
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from borra_base import borra_base

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tests/fixtures"))
sys.path.insert(0, str(RAIZ / "scripts"))
import data_gap_sql_5c3a4305 as F  # noqa: E402

BASE = "5c3a4305"
K130 = RAIZ / "harness/checks/K130-el-dueno-de-cada-tabla.sh"
LISTA = "harness/checks/K130-escritores.tsv"
NOMBRES = sorted(n for n in dir(F) if n.endswith("_SQL"))
VIEJO = {" ".join(getattr(F, n).split()): n for n in NOMBRES}
# L32-P la cambio a proposito (declarar dos veces el mismo hueco no abre otra fila): el texto no es el de 5c3a4305; lo que
# deja en la tabla con huecos sin repetir si lo es, y eso lo sigue mirando test_b. Lo demas, en test_l53r_volcado.py.
# ING1-N8: y la del libro, por lo mismo; lo demas, en test_ing1_hueco_libro.py.
CAMBIADOS = {"HUECO_LIBRO_SQL", "HUECO_ORDERFLOW_SQL"}


def colapsa(sql: str) -> str:
    return " ".join(sql.split())


def DG():  # noqa: N802 -- dentro de cada prueba: en la base no existe y cada una falla por su cuenta
    return importlib.import_module("app.datos.data_gap")


# ------------------------------------------------------------------------------------------------------------ (a)
def _k130(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run([K130], env={**os.environ, "REPO": str(repo)}, capture_output=True, text=True)


def test_a_k130_un_solo_escritor(tmp_path):
    p = _k130(RAIZ)
    assert p.returncode == 0, p.stdout + p.stderr
    filas = [linea.split("\t") for linea in (RAIZ / LISTA).read_text().splitlines()]
    # 20: los 17 de PR 21, los 2 de app/derivados.py (lote 1), que pasan aqui en el lote 3, y EN_TABLA_SQL (L4); 22: los dos de deshace (LR2);
    # 23: SIN_EVENTOS_SQL (L76-A); 25: el DELETE y el UPDATE de deshace_rebaja (LR8-B-R);
    # 27: la marca de lo repuesto en spot_trades_agg y quitarla (LR10); 37: la de las velas y quitarla (VEL-1);
    # 38: el hueco corriente que pasa a decir su salto (CAP-2); 39: el fichero que tampoco trajo lo archivado (CER-1)
    # 40: la prueba de lo que la bolsa no tiene, y 41: el libro que se guardo parado (CAB-2)
    assert [f[1:] for f in filas if f[0] == "data_gap"] == [["app/datos/data_gap.py", "41"]]
    assert not [f for f in filas if f[0] == "sin_resolver" and f[1] == "app/data_gaps.py"]

    for carpeta in ("app", "tools", "scripts", "deploy"):
        shutil.copytree(RAIZ / carpeta, tmp_path / carpeta, ignore=shutil.ignore_patterns("__pycache__"))
    for fichero in ("sql/schema.sql", LISTA):
        (tmp_path / fichero).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAIZ / fichero, tmp_path / fichero)
    with (tmp_path / "app/libro.py").open("a") as f:
        f.write('\nOTRO_SQL = "INSERT INTO data_gap(feed) VALUES ($1)"\n')
    p = _k130(tmp_path)
    assert p.returncode == 1, p.stdout
    assert "ROJO fuera de lista: data_gap app/libro.py:" in p.stdout, p.stdout


# ------------------------------------------------------------------------------------------------------------ (c)
class Graba:
    """conn de mentira: guarda (metodo, sql, args) y devuelve lo que diria la base."""

    def __init__(self):
        self.vistas: list[tuple[str, str, tuple]] = []

    async def execute(self, sql, *a):
        self.vistas.append(("execute", sql, a))
        return "UPDATE 1"

    async def fetchval(self, sql, *a):
        self.vistas.append(("fetchval", sql, a))
        return 7


async def test_c_textos_de_5c3a4305():
    d, t = DG(), datetime(2026, 12, 10, tzinfo=UTC)
    llamadas = [  # (funcion, args, nombre del fixture, metodo de 5c3a4305)
        (d.registra, ("f", "cadence", "e", "m", "s", "1min", t, t, timedelta(minutes=1), "missing_interval", "r", "d"),
         "REGISTRA_SQL", "fetchval"),
        (d.reabre, (1,), "REABRE_SQL", "execute"),
        (d.archiva_ausencia_por_id, (1, "r", "d", t, t, 0, 9), "AUSENCIA_POR_ID_SQL", "execute"),
        (d.recupera_por_cadencia, (1, t, t, "d"), "CADENCIA_SQL", "execute"),
        (d.archiva_horizonte, ("f", "e", "m", "s", "1min", t, t, "r", t, t, 5), "HORIZONTE_SQL", "execute"),
        (d.archiva_ausencia, ("f", "e", "m", "s", "1min", t, t, "r", "d", t, t, 0, 9), "AUSENCIA_SQL", "execute"),
        (d.cierra_partido, (1, "r", "d", "p", 3), "PARTIDO_SQL", "execute"),
        (d.marca_irrecuperable, (1, "r"), "IRRECUPERABLE_SQL", "execute"),
        (d.apunta_fallo, (1, "r"), "FALLO_SQL", "execute"),
        (d.marca_recuperado, (1, "a", "{}"), "RECUPERADO_SQL", "execute"),
        (d.declara_hueco, ("libro", "v", "m", "BTC", "disconnect", t, t, "x"), "HUECO_LIBRO_SQL", "execute"),
        (d.declara_hueco, ("orderflow", "v", "m", "BTC", "disconnect", t, t, "x"), "HUECO_ORDERFLOW_SQL", "execute"),
        (d.alarga_silencio_liquidaciones, ("e", t, t, ["BTC"]), "SILENCIO_LIQ_SQL", "fetchval"),
        (d.repone, (1, "{}", True, "q", "r"), "GAP_REPUESTO_SQL", "execute"),
        (d.repone_suelto, ("v", "m", "BTC", t, "x", "q", "{}"), "GAP_SUELTO_SQL", "execute"),
    ]
    conn = Graba()
    for funcion, args, _, _ in llamadas:
        await funcion(conn, *args)
    assert len(conn.vistas) == len(llamadas) == len(NOMBRES) == 15
    for (metodo, sql, a), (_, args, nombre, de_antes) in zip(conn.vistas, llamadas, strict=True):
        assert (colapsa(sql) == colapsa(getattr(F, nombre))) == (nombre not in CAMBIADOS), nombre
        args = args[1:] if nombre.startswith("HUECO_") else args  # el feed elige el texto, no viaja
        if nombre == "HUECO_ORDERFLOW_SQL":
            args = (*args, "orderflow_sin_cobertura")  # L76-A: viaja el metodo, y sin decirlo es el de siempre
        assert (metodo, a) == (de_antes, args), nombre


# ------------------------------------------------------------------------------------------------------------ (d)
def _cierre(arbol: Path, modulo: str) -> set[str]:
    p = subprocess.run([sys.executable, "-I", str(RAIZ / "scripts/cierre_imports.py"), "closure", str(arbol), modulo],
                       capture_output=True, text=True, check=True)
    return set(p.stdout.split())


def test_d_cierre_de_imports(tmp_path):
    p = subprocess.run(["git", "-C", str(RAIZ), "archive", "--format=tar", BASE, "app"], capture_output=True)
    if p.returncode != 0:
        pytest.skip(f"{BASE} no esta en este clon (la CI clona con profundidad 1)")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        tar.extractall(tmp_path, filter="data")
    for modulo in ("app.libro", "app.orderflow", "app.scalp_collector"):
        base = _cierre(tmp_path, modulo)
        assert f"{modulo.replace('.', '/')}.py" in base and "app/datos/data_gap.py" not in base, modulo
        # T15c: scalp_collector importa app.metrics, que escribe metrics_snapshot por app/datos/metrics_snapshot.py
        # Tren 11 (K132): el libro en memoria salio de scalp_collector a app/libro_local.py
        t15c = {"app/datos/metrics_snapshot.py", "app/libro_local.py"} if modulo == "app.scalp_collector" else set()
        # T15d: app.db escribe market_feed_health por app/datos/market_feed_health.py; el colector, sus liquidaciones
        t15d = {"app/datos/market_feed_health.py"} | (
            {"app/datos/liquidations_realtime.py"} if modulo == "app.scalp_collector" else set())
        # L61 (Z2-11): el colector declara el relevo entre repartos con app/relevo.py
        l61 = {"app/relevo.py"} if modulo == "app.scalp_collector" else set()
        # LR3: app/liq_escucha.py entra con app.scalp_logic, que el colector ya importaba; solo lee
        # PAN-1: app/direccion.py entra igual, por app.scalp_logic; no lee la base
        # MOT-1: app/medidas_precio.py, tambien por app.scalp_logic; recibe listas y no lee la base
        # REV-1: app/divergencias.py, tambien por app.scalp_logic; solo lee
        lr3 = {"app/liq_escucha.py", "app/direccion.py", "app/medidas_precio.py", "app/divergencias.py"} if modulo == "app.scalp_collector" else set()
        # L39-P: app/datos/ohlcv.py entra tambien por app.scalp_logic, que usa finales(); solo compone texto SQL
        l39 = {"app/datos/ohlcv.py"} if modulo == "app.scalp_collector" else set()
        ganados = {"app/datos/__init__.py", "app/datos/data_gap.py"} | t15c | t15d | l61 | lr3 | l39
        # LG1 (K132): Cobertura salio de app/orderflow.py a app/orderflow_cobertura.py; el libro la importa por aquel
        # K132: tambien la poda de la cinta y el juicio de los tamanos
        lg1 = {"app/orderflow_cobertura.py", "app/orderflow_poda.py", "app/orderflow_juicio.py"} if modulo != "app.scalp_collector" else set()
        l67 = {"app/libro_reposicion.py"} if modulo == "app.libro" else set()  # la escritura de su tabla
        l67 |= {"app/respuestas_venue.py"} if modulo == "app.libro" else set()  # CAB-2 (N22): el freno de la bolsa; no toca la base
        l73s = {"app/escucha.py"}  # si una conexion callada sigue viva; no toca la base (scalp ya la importaba)
        # CAP3: el juicio de las ventanas de flujo entra por app.scalp_logic; solo lee
        cap3 = {"app/flujo_ventana.py"} if modulo == "app.scalp_collector" else set()
        pool1 = {"app/conexiones.py"}  # POOL-1: app.db abre el pool por aqui; no escribe nada
        cap4 = {"app/minuto_entero.py"} if modulo == "app.scalp_collector" else set()  # rehace el minuto corto; escribe el colector
        pan2 = {"app/oi_monedas.py"} if modulo == "app.scalp_collector" else set()  # el cambio del OI en monedas; solo lee ohlcv
        # TAB-1: los giros, el esfuerzo de 15 minutos y la edad del dato, que salieron de app.scalp_logic; solo leen
        tab1 = {"app/edad.py", "app/presion.py", "app/giros.py"} if modulo == "app.scalp_collector" else set()
        # CAB-1: los importa app.scalp_logic; la ultima lee el cubo de 5 s, las otras no tocan la base
        cab1 = {"app/impacto.py", "app/razones_flujo.py", "app/sesiones_plaza.py", "app/ventana_corta.py"} if modulo == "app.scalp_collector" else set()
        lec1 = {"app/llegada.py"} if modulo == "app.scalp_collector" else set()  # LEC-1: que barra ya se ha podido escribir; solo lee
        assert _cierre(RAIZ, modulo) == base | ganados | lg1 | l67 | l73s | cap3 | cap4 | pool1 | pan2 | tab1 | cab1 | lec1, modulo


# ------------------------------------------------------------------------------------------------------------ (b)
def _dsn(base: str) -> str:
    p = urllib.parse.urlsplit(os.environ["TEST_DATABASE_URL"])
    return f"{p.scheme}://{p.netloc}/{base}" + (f"?{p.query}" if p.query else "")


@pytest.fixture(scope="module")
def bases():
    """Dos bases con sql/schema.sql: la del SQL viejo y la del llamador nuevo."""
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    marca = uuid.uuid4().hex[:10]
    viejo, nuevo = f"ddg_viejo_{marca}", f"ddg_nuevo_{marca}"
    esquema = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")

    async def crea():
        adm = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            await adm.execute(f"CREATE DATABASE {viejo}")
            c = await asyncpg.connect(_dsn(viejo))
            try:
                await c.execute(esquema)
            finally:
                await c.close()
            await adm.execute(f"CREATE DATABASE {nuevo} TEMPLATE {viejo}")
        finally:
            await adm.close()

    async def borra():
        adm = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            for b in (viejo, nuevo):
                await borra_base(adm, b)
        finally:
            await adm.close()

    try:
        asyncio.run(crea())
        yield _dsn(viejo), _dsn(nuevo)
    finally:
        asyncio.run(borra())


class Mira:
    """El conn real, guardando cada sentencia que pasa por el y el fichero que la lanzo."""

    def __init__(self, conn):
        self._conn, self.sql = conn, []

    def __getattr__(self, nombre):
        return getattr(self._conn, nombre)

    def _apunta(self, sql):
        self.sql.append((sql, Path(sys._getframe(2).f_code.co_filename).resolve()))

    async def execute(self, sql, *a, **k):
        self._apunta(sql)
        return await self._conn.execute(sql, *a, **k)

    async def fetchval(self, sql, *a, **k):
        self._apunta(sql)
        return await self._conn.fetchval(sql, *a, **k)

    async def fetchrow(self, sql, *a, **k):
        self._apunta(sql)
        return await self._conn.fetchrow(sql, *a, **k)

    async def fetch(self, sql, *a, **k):
        self._apunta(sql)
        return await self._conn.fetch(sql, *a, **k)


T = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
T0 = datetime(2026, 12, 9, tzinfo=UTC)  # el reloj de las filas plantadas
M = timedelta(minutes=1)
RELOJ = ("detected_at", "resolved_at", "recovered_at", "last_recovery_attempt_at")
COLUMNAS = ("feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,evidence_type,"
            "detection_reason,detection_source,status,detected_at,resolved_at,recovered_at,recovered_by,"
            "recovery_attempts,last_recovery_attempt_at,resolution_reason,recovery_metadata")
CADENCIA = {"feed": "ohlcv_1min", "feed_class": "cadence", "exchange": "binance", "market": "perpetual",
            "symbol": "BTCUSDT_PERP.A", "granularity": "1min", "expected_cadence": M,
            "evidence_type": "missing_interval", "detection_source": "det"}


def fila(desde, hasta, status="unresolved", **k):
    cerrada = status != "unresolved"
    d = {"feed_class": "event_stream", "granularity": "event", "expected_cadence": None, "detection_reason": "plantada",
         "status": status, "detected_at": T0, "resolved_at": T0 if cerrada else None,
         "recovered_at": T0 if status == "recovered" else None, "recovered_by": "x" if status == "recovered" else None,
         "recovery_attempts": 1 if cerrada else 0, "last_recovery_attempt_at": T0 if cerrada else None,
         "resolution_reason": "plantada" if cerrada else None, "recovery_metadata": {}, "start_ts": desde,
         "end_ts": hasta, **k}
    d["recovery_metadata"] = json.dumps(d["recovery_metadata"])
    return d


def cad(desde, hasta, status="unresolved", **k):
    return fila(desde, hasta, status, **{**CADENCIA, **k})


def libro_(desde, hasta, evidencia, symbol="BTC"):
    return fila(desde, hasta, "unrecoverable", feed="libro", exchange="binance_usdm", market="perp", symbol=symbol,
                evidence_type=evidencia, detection_source="app.libro",
                recovery_metadata={"method": "libro_sin_cobertura", "tabla": "libro_cobertura"})


def of_(desde, hasta, evidencia, symbol="BTC", status="unrecoverable"):
    return fila(desde, hasta, status, feed="orderflow", exchange="binance_usdm", market="perp", symbol=symbol,
                evidence_type=evidencia, detection_source="app.orderflow",
                recovery_metadata={"method": "orderflow_sin_cobertura", "tabla": "orderflow_cobertura"})


def liq(desde, hasta, status, symbol, evidencia="collector_outage", exchange="binance", fuente="scalp_collector.startup"):
    return fila(desde, hasta, status, feed="liquidations", exchange=exchange, market="perpetual", symbol=symbol,
                evidence_type=evidencia, detection_source=fuente)


async def planta(conn, filas, latido=None):
    await conn.execute("TRUNCATE data_gap RESTART IDENTITY; TRUNCATE market_feed_health_shard")
    columnas = COLUMNAS.split(",")
    for f in filas:
        await conn.execute(
            f"INSERT INTO data_gap({COLUMNAS}) VALUES ({','.join(f'${i}' for i in range(1, len(columnas) + 1))})",
            *[f[c] for c in columnas])
    if latido:
        await conn.execute("INSERT INTO market_feed_health_shard(feed,exchange,shard_index,shard_count,status,updated_at)"
                           " VALUES ('liquidations','binance',$1,$2,'degraded',$3)", *latido)


async def foto(conn, ahora):
    out = []
    for r in await conn.fetch("SELECT * FROM data_gap"):
        d = dict(r)
        del d["id"]
        for c in RELOJ:
            d[c] = d[c] is not None
        meta = json.loads(d["recovery_metadata"])
        meta.pop("checked_at", None)
        d["recovery_metadata"] = meta
        out.append({k: "AHORA" if isinstance(v, datetime) and v == ahora else v for k, v in d.items()})
    return sorted(out, key=lambda d: (d["feed"], d["symbol"], d["start_ts"], d["end_ts"], d["evidence_type"],
                                      d["detection_source"]))


ID = ("ohlcv_1min", "cadence", "binance", "perpetual", "BTCUSDT_PERP.A", "1min")
REG = "cadence reconciliation is missing expected source buckets"


async def sql_viejo(conn, nombre, *args, metodo="execute"):
    return await getattr(conn, metodo)(getattr(F, nombre), *args)


def _caso_registra():
    from app.data_gaps import record_data_gap

    k = {"feed": "ohlcv_1min", "feed_class": "cadence", "exchange": "binance", "market": "perpetual",
         "symbol": "BTCUSDT_PERP.A", "granularity": "1min", "expected_cadence": M, "evidence_type": "missing_interval"}
    motivo, fuente = "r" * 600, "f" * 130
    filas = [cad(T, T + M, detection_source=fuente[:120])]

    async def viejo(c):
        a = await sql_viejo(c, "REGISTRA_SQL", *ID, T, T + M, M, "missing_interval", motivo[:500], fuente[:120],
                            metodo="fetchval")
        b = await sql_viejo(c, "REGISTRA_SQL", *ID, T + M, T + 2 * M, M, "missing_interval", "nuevo", "det",
                            metodo="fetchval")
        return [int(a), int(b)]

    async def nuevo(c):
        return [await record_data_gap(c, **k, start=T, end=T + M, detection_reason=motivo, detection_source=fuente),
                await record_data_gap(c, **k, start=T + M, end=T + 2 * M, detection_reason="nuevo",
                                      detection_source="det")]

    return filas, viejo, nuevo, ["REGISTRA_SQL", "REGISTRA_SQL"]


def _reconcilia(observaciones, respuesta):
    from app.data_gaps import reconcile_cadence_coverage

    async def nuevo(c):
        cob = await reconcile_cadence_coverage(
            c, observations=observaciones, feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min", start=T, end=T + 10 * M, cadence=M, detection_source="det",
            source_response_buckets=respuesta)
        return [cob.recovered_gaps, cob.archived_gaps]

    return nuevo


def _caso_reabre():
    # 1 recovered que vuelve a faltar y 1 unrecoverable con method que tambien falta: el reabre solo toca la primera
    filas = [cad(T + 2 * M, T + 3 * M, "recovered"),
             cad(T + 4 * M, T + 5 * M, "unrecoverable", recovery_metadata={"method": "x"})]
    obs = [T + i * M for i in range(10) if i not in (2, 4)]

    async def viejo(c):
        for i in (2, 4):
            g = await sql_viejo(c, "REGISTRA_SQL", *ID, T + i * M, T + (i + 1) * M, M, "missing_interval", REG, "det",
                                metodo="fetchval")
            await sql_viejo(c, "REABRE_SQL", g)
        return [0, 0]

    orden = ["REGISTRA_SQL", "REABRE_SQL"] * 2
    return filas, viejo, _reconcilia(obs, None), orden


def _caso_cadencia():
    # cadencia unresolved (de otro detector), recovered, unrecoverable con y sin method; la prueba esta completa
    filas = [cad(T + M, T + 2 * M, detection_source="otro"), cad(T + 3 * M, T + 4 * M, "recovered"),
             cad(T + 5 * M, T + 6 * M, "unrecoverable", recovery_metadata={"method": "x"}),
             cad(T + 7 * M, T + 8 * M, "unrecoverable")]

    async def viejo(c):
        r = await sql_viejo(c, "CADENCIA_SQL", 1, T, T + 10 * M, "det")
        return [int(r == "UPDATE 1"), 0]

    return filas, viejo, _reconcilia([T + i * M for i in range(10)], None), ["CADENCIA_SQL"]


def _caso_ausencia_por_id():
    # una recovered que vuelve a faltar, la fuente la salta (se archiva); otra unresolved probada (se recupera)
    from app.data_gaps import SOURCE_ABSENCE_REASON

    filas = [cad(T + 2 * M, T + 3 * M, "recovered"), cad(T + 5 * M, T + 6 * M, detection_source="otro"),
             cad(T + 8 * M, T + 9 * M, "unrecoverable")]
    devueltos = [T + i * M for i in range(10) if i != 2]

    async def viejo(c):
        g = await sql_viejo(c, "REGISTRA_SQL", *ID, T + 2 * M, T + 3 * M, M, "missing_interval", REG, "det",
                            metodo="fetchval")
        await sql_viejo(c, "REABRE_SQL", g)
        a = await sql_viejo(c, "AUSENCIA_POR_ID_SQL", int(g), SOURCE_ABSENCE_REASON, "det", T, T + 9 * M, 0, 9)
        r = await sql_viejo(c, "CADENCIA_SQL", 2, T, T + 10 * M, "det")
        return [int(r == "UPDATE 1"), int(a == "UPDATE 1")]

    orden = ["REGISTRA_SQL", "REABRE_SQL", "AUSENCIA_POR_ID_SQL", "CADENCIA_SQL"]
    return filas, viejo, _reconcilia(devueltos, devueltos), orden


VENTANA = [cad(T + M, T + 2 * M), cad(T + 2 * M, T + 3 * M, "unrecoverable"),
           cad(T + 3 * M, T + 4 * M, "unrecoverable", recovery_metadata={"method": "x"}),
           cad(T + 4 * M, T + 5 * M, "recovered"), cad(T + 20 * M, T + 21 * M)]


def _caso_horizonte():
    from app.data_gaps import PROVIDER_HORIZON_REASON, archive_beyond_source_horizon

    async def viejo(c):
        r = await sql_viejo(c, "HORIZONTE_SQL", "ohlcv_1min", "binance", "perpetual", "BTCUSDT_PERP.A", "1min", T,
                            T + 10 * M, PROVIDER_HORIZON_REASON, T + 30 * M, T + 40 * M, 10)
        return int(r.rsplit(" ", 1)[-1]) if r.startswith("UPDATE ") else 0

    async def nuevo(c):
        return await archive_beyond_source_horizon(
            c, feed="ohlcv_1min", exchange="binance", market="perpetual", symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=T, window_end=T + 10 * M, control_start=T + 30 * M, control_end=T + 40 * M,
            control_returned_rows=10)

    return VENTANA, viejo, nuevo, ["HORIZONTE_SQL"]


def _caso_ausencia():
    from app.data_gaps import SOURCE_ABSENCE_REASON, archive_source_response_absence

    async def viejo(c):
        r = await sql_viejo(c, "AUSENCIA_SQL", "ohlcv_1min", "binance", "perpetual", "BTCUSDT_PERP.A", "1min", T,
                            T + 10 * M, SOURCE_ABSENCE_REASON, "det", T - M, T + 10 * M, 0, 12)
        return int(r.rsplit(" ", 1)[-1]) if r.startswith("UPDATE ") else 0

    async def nuevo(c):
        return await archive_source_response_absence(
            c, feed="ohlcv_1min", exchange="binance", market="perpetual", symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=T, window_end=T + 10 * M, response_first_bucket=T - M, response_last_bucket=T + 10 * M,
            window_returned_rows=0, response_returned_rows=12, proof_source="det")

    return VENTANA, viejo, nuevo, ["AUSENCIA_SQL"]


def _caso_partido():
    from app.data_gaps import PARTITION_DETECTION_SOURCE, PARTITION_REASON, close_partitioned_gap

    filas = [cad(T, T + 6 * M), cad(T, T + 2 * M, detection_source=PARTITION_DETECTION_SOURCE),
             cad(T + 2 * M, T + 4 * M, "recovered", detection_source=PARTITION_DETECTION_SOURCE),
             cad(T + 4 * M, T + 6 * M, detection_source=PARTITION_DETECTION_SOURCE)]

    async def viejo(c):
        await sql_viejo(c, "PARTIDO_SQL", 1, PARTITION_REASON, "prueba", PARTITION_DETECTION_SOURCE, 3)
        return "unrecoverable"

    async def nuevo(c):
        return await close_partitioned_gap(c, gap_id=1, proof_source="prueba")

    return filas, viejo, nuevo, ["PARTIDO_SQL"]


def _recupera(gap_id, adaptador=None):
    from app.data_gaps import recover_gap

    async def nuevo(c):
        return await recover_gap(c, gap_id, adaptador)

    return nuevo


def _caso_irrecuperable():
    filas = [liq(T, T + M, "unresolved", "BTCUSDT_PERP.A"), liq(T, T + M, "unresolved", "ETHUSDT_PERP.A")]

    async def viejo(c):
        await sql_viejo(c, "IRRECUPERABLE_SQL", 1, "no exact historical source available")
        return "unrecoverable"

    return filas, viejo, _recupera(1), ["IRRECUPERABLE_SQL"]


def _caso_fallo():
    from app.data_gaps import NO_CADENCE_ADAPTER_REASON

    filas = [cad(T, T + M), cad(T + M, T + 2 * M)]

    async def viejo(c):
        await sql_viejo(c, "FALLO_SQL", 2, NO_CADENCE_ADAPTER_REASON[:500])
        return "unresolved"

    return filas, viejo, _recupera(2), ["FALLO_SQL"]


class Adaptador:
    name, feed, exchange, market, granularity = "adaptador_de_prueba", "ohlcv_1min", "binance", "perpetual", "1min"

    async def fetch(self, gap):
        from app.data_gaps import RecoveryObservation

        return [RecoveryObservation(gap.start + i * M, f"k{i}", self.feed, self.exchange, self.market, gap.symbol,
                                    self.granularity, {}) for i in range(3)]

    async def persist(self, conn, observations):
        return None


def _caso_recuperado():
    filas = [cad(T, T + 3 * M), cad(T + 3 * M, T + 4 * M)]

    async def viejo(c):
        await sql_viejo(c, "RECUPERADO_SQL", 1, Adaptador.name[:120],
                        json.dumps({"observations": 3, "granularity": "1min"}))
        return "recovered"

    return filas, viejo, _recupera(1, Adaptador()), ["RECUPERADO_SQL"]


def _caso_libro():
    from app import libro

    s = int(T.timestamp())
    mercado, motivo = libro.VENUES["binance_usdm"].mercado, "m" * 600
    # contigua (se alarga), repetida (nada) y de otra evidencia (nueva)
    filas = [libro_(T, T + M, "disconnect"), libro_(T + 10 * M, T + 11 * M, "source_failure")]
    llamadas = [(s + 60, s + 120, "disconnect"), (s + 600, s + 660, "source_failure"),
                (s + 120, s + 180, "collector_outage")]

    async def viejo(c):
        for desde, hasta, ev in llamadas:
            await sql_viejo(c, "HUECO_LIBRO_SQL", "binance_usdm", mercado, "BTC", ev, libro._ts(desde),
                            libro._ts(hasta), motivo[:500])

    async def nuevo(c):
        for desde, hasta, ev in llamadas:
            await libro.declara_hueco(c, "binance_usdm", "BTC", desde, hasta, ev, motivo)

    return filas, viejo, nuevo, ["HUECO_LIBRO_SQL"] * 3


def _caso_orderflow():
    from app import orderflow

    s = int(T.timestamp())
    mercado, motivo = orderflow.MERCADOS["binance_usdm"].mercado, "o" * 600
    # collector_outage de varios minutos que se alarga; otro activo que abre fila
    filas = [of_(T, T + 5 * M, "collector_outage"), of_(T, T + 5 * M, "collector_outage", symbol="SOL")]
    llamadas = [(s + 300, s + 360, "collector_outage", "BTC"), (s, s + 60, "queue_full", "ETH")]

    async def viejo(c):
        for desde, hasta, ev, activo in llamadas:
            await sql_viejo(c, "HUECO_ORDERFLOW_SQL", "binance_usdm", mercado, activo, ev, orderflow._ts(desde),
                            orderflow._ts(hasta), motivo[:500])

    async def nuevo(c):
        for desde, hasta, ev, activo in llamadas:
            await orderflow.declara_hueco(c, "binance_usdm", activo, desde, hasta, ev, motivo)

    return filas, viejo, nuevo, ["HUECO_ORDERFLOW_SQL"] * 2


def _caso_silencio():
    import app.scalp_collector as scalp

    h = T + 30 * M
    # alarga una 'scalp_collector.startup' y una 'recovered' (sin guarda nueva); no toca otra evidencia ni otro venue
    filas = [liq(h - 10 * M, h, "unresolved", "BTCUSDT_PERP.A"),
             liq(h - 5 * M, h, "recovered", "ETHUSDT_PERP.A", fuente="scalp_collector.reconnect"),
             liq(h - 5 * M, h, "unresolved", "SOLUSDT_PERP.A", evidencia="disconnect"),
             liq(h - 5 * M, h, "unresolved", "BTCUSDT_PERP.A", exchange="bybit")]
    latido = (scalp.SETTINGS.COLLECTOR_SHARD_INDEX, scalp.SETTINGS.COLLECTOR_SHARD_COUNT, h)

    async def viejo(c):
        ahora = await c.fetchval("SELECT now()")
        n = await sql_viejo(c, "SILENCIO_LIQ_SQL", "binance", h, ahora, list(scalp.ACTIVE_SYMBOLS), metodo="fetchval")
        return int(n)

    async def nuevo(c):
        return await scalp.declare_liquidation_silence(c, "binance", "scalp_collector.reconnect")

    return (filas, latido), viejo, nuevo, ["SILENCIO_LIQ_SQL"]


def _caso_repone():
    import orderflow_repone as R

    # app.orderflow unrecoverable: una se completa, otra solo suma intentos; una recovered no se toca
    filas = [of_(T, T + 5 * M, "disconnect"), of_(T, T + 5 * M, "disconnect", symbol="ETH"),
             of_(T, T + 5 * M, "disconnect", symbol="SOL", status="recovered")]
    llamadas = [(1, json.dumps({"minutos": 5}), True), (2, json.dumps({"minutos": 5}), False),
                (3, json.dumps({"minutos": 5}), True)]

    async def viejo(c):
        return [await sql_viejo(c, "GAP_REPUESTO_SQL", g, k, completo, R.FUENTE, R.RAZON) for g, k, completo in llamadas]

    async def nuevo(c):
        return [await DG().repone(c, g, k, completo, R.FUENTE, R.RAZON) for g, k, completo in llamadas]

    return filas, viejo, nuevo, ["GAP_REPUESTO_SQL"] * 3


def _caso_suelto():
    import orderflow_repone as R

    # un minuto suelto nuevo y el mismo otra vez (ON CONFLICT DO NOTHING)
    filas = [of_(T, T + 5 * M, "disconnect")]
    meta = json.dumps({"minutos": 1, "repuestos": 1, "operaciones": 4})
    args = ("binance_usdm", "perp", "BTC", T + 10 * M, "orderflow: minuto parcial de binance_usdm repuesto",
            R.FUENTE, meta)

    async def viejo(c):
        return [await sql_viejo(c, "GAP_SUELTO_SQL", *args) for _ in range(2)]

    async def nuevo(c):
        return [await DG().repone_suelto(c, *args) for _ in range(2)]

    return filas, viejo, nuevo, ["GAP_SUELTO_SQL"] * 2


CASOS = {
    "REGISTRA_SQL": _caso_registra, "REABRE_SQL": _caso_reabre, "AUSENCIA_POR_ID_SQL": _caso_ausencia_por_id,
    "CADENCIA_SQL": _caso_cadencia, "HORIZONTE_SQL": _caso_horizonte, "AUSENCIA_SQL": _caso_ausencia,
    "PARTIDO_SQL": _caso_partido, "IRRECUPERABLE_SQL": _caso_irrecuperable, "FALLO_SQL": _caso_fallo,
    "RECUPERADO_SQL": _caso_recuperado, "HUECO_LIBRO_SQL": _caso_libro, "HUECO_ORDERFLOW_SQL": _caso_orderflow,
    "SILENCIO_LIQ_SQL": _caso_silencio, "GAP_REPUESTO_SQL": _caso_repone, "GAP_SUELTO_SQL": _caso_suelto,
}


def test_b_cubre_las_15():
    assert sorted(CASOS) == NOMBRES


async def _lado(dsn, filas, latido, correr):
    conn = await asyncpg.connect(dsn)
    try:
        await planta(conn, filas, latido)
        mira = Mira(conn)
        async with conn.transaction():
            retorno = await correr(mira)
            ahora = await conn.fetchval("SELECT now()")
        VIEJO.update({colapsa(getattr(DG(), n)): n for n in CAMBIADOS})
        escritas = [(s, f) for s, f in mira.sql if colapsa(s) in VIEJO]
        return await foto(conn, ahora), retorno, escritas, len(filas)
    finally:
        await conn.close()


@pytest.mark.parametrize("nombre", sorted(CASOS))
async def test_b_misma_tabla_y_mismos_retornos(bases, nombre):
    plantas, viejo, nuevo, orden = CASOS[nombre]()
    filas, latido = plantas if isinstance(plantas, tuple) else (plantas, None)
    foto_v, ret_v, escritas_v, n = await _lado(bases[0], filas, latido, viejo)
    foto_n, ret_n, escritas_n, _ = await _lado(bases[1], filas, latido, nuevo)
    assert n == len(filas) >= 1
    assert foto_n == foto_v
    assert ret_n == ret_v
    assert foto_v != await _plantadas(bases[0], filas, latido)  # la sentencia cambio algo: la igualdad no es vacia
    # el viejo lanzo los textos de 5c3a4305; el nuevo, los mismos y desde app/datos/data_gap.py
    assert [VIEJO[colapsa(s)] for s, _ in escritas_v] == orden
    assert [VIEJO[colapsa(s)] for s, _ in escritas_n] == orden
    assert {f for _, f in escritas_n} == {Path(DG().__file__).resolve()}


async def _plantadas(dsn, filas, latido):
    conn = await asyncpg.connect(dsn)
    try:
        await planta(conn, filas, latido)
        return await foto(conn, None)
    finally:
        await conn.close()
