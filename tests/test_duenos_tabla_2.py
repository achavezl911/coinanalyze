"""T15c: las 9 tablas de colector + retencion con un solo modulo escritor (app/datos/<tabla>.py), sin cambiar ni una fila.

(a) K130: cada una la escribe solo app/datos/<tabla>.py y cae el sin_resolver de upsert_ohlc_metric. (b) por texto, dos
bases plantadas iguales: en una el SQL de 7da53970 (tests/fixtures/duenos_tabla_2_sql_7da53970.py) con los parametros de
su llamador, en la otra el llamador publico nuevo; mismas tablas, mismos retornos y mismo resultado por sentencia.
(c) cada texto que lanza app/datos/ es el de 7da53970, con el mismo metodo y argumentos. (d) el cierre de imports de
los cuatro servicios solo gana app/datos/. (e) ARQUITECTURA: los controles de spot_trades_agg y _write_minute miran el
modulo nuevo y cuadran; el de liquidations_realtime queda como en la base.
"""

from __future__ import annotations

import asyncio
import contextlib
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
import duenos_tabla_2_sql_7da53970 as F  # noqa: E402

BASE = "7da53970"
MAIN_LOTE_2 = "fdf4a79c"  # origin/main con los lotes 1 y 2, sobre el que se junta el lote 3
K130 = RAIZ / "harness/checks/K130-el-dueno-de-cada-tabla.sh"
LISTA = "harness/checks/K130-escritores.tsv"
GENERADORES = "harness/checks/K130-generadores-prueba.tsv"
TABLAS = ("ohlcv", "open_interest", "oi_bybit", "funding_rate", "predicted_funding_rate", "liquidations",
          "long_short_ratio", "spot_trades_agg", "metrics_snapshot")
NOMBRES = sorted(n for n in dir(F) if n.endswith("_SQL"))


def colapsa(sql: str) -> str:
    return " ".join(sql.split())


VIEJO = {colapsa(getattr(F, n)): n for n in NOMBRES}
# PR 16 (T10a): el barrido historico de rollup_5m lee por indice y su texto cambia A PROPOSITO. (c) lo compara con el
# de app/datos/ohlcv.py; (b) sigue comparando sus filas y su retorno con los del texto de 7da53970.
# L54 (Z2-19): los dos textos de rollup_5m leen solo marcas en punto de minuto; con marcas en punto, (b) da lo mismo.
CAMBIADOS = {"OHLCV_ROLLUP_SOLO_FALTAN_SQL": True, "OHLCV_ROLLUP_ACTUALIZA_SQL": False}  # nombre -> only_missing
# L30: el texto de spot_trades_agg cambia A PROPOSITO, y solo en esto: un minuto guardado no encoge (Z2-07) y la
# cobertura combinada es NULL si la de un venue lo es (Z2-24). (c) lo fija; (b) sigue comparando sus filas y su
# retorno con los del texto de 7da53970.
CAMBIADOS_L30 = {
    # CAP-7: y de dos procesos que oyeron cada uno un trozo del minuto, queda la fila del que oyo mas segundos.
    "SPOT_TRADES_AGG_MINUTO_SQL": lambda viejo: viejo + (
        " WHERE COALESCE(spot_trades_agg.covered_seconds,0) <= COALESCE(EXCLUDED.covered_seconds,0)"
        " AND (spot_trades_agg.covered_seconds < EXCLUDED.covered_seconds"
        " OR (spot_trades_agg.trade_count <= EXCLUDED.trade_count"
        " AND spot_trades_agg.buy_vol_usd <= EXCLUDED.buy_vol_usd"
        " AND spot_trades_agg.sell_vol_usd <= EXCLUDED.sell_vol_usd))"),
    # COMB1: y el venue sin fila que callaba cuenta como cero. Con $3 vacio, la regla es la de 7da53970, y (b) lo compara asi.
    "SPOT_TRADES_AGG_COMBINADA_SQL": lambda viejo: viejo.replace(
        "MIN(covered_seconds)", "CASE WHEN COUNT(covered_seconds)=COUNT(*) THEN MIN(covered_seconds) END").replace(
        "HAVING COUNT(DISTINCT exchange)=2", "HAVING COUNT(DISTINCT exchange)=2 OR array_agg(exchange) || $3::text[] @> ARRAY['binance','bybit']"),
    # VEL-1: una vela no se cambia por otra con menos volumen, ni la repuesta desde el fichero de la bolsa por la del proveedor.
    "OHLCV_UPSERT_SQL": lambda viejo: viejo + (
        " WHERE EXCLUDED.volume >= ohlcv.volume AND NOT EXISTS ("
        " -- lo que repuso tools/archivo/repone_velas.py desde el fichero de la bolsa se queda\n"
        " SELECT 1 FROM data_gap g WHERE g.feed = 'ohlcv_' || EXCLUDED.interval AND g.exchange = 'binance' AND g.market = 'perpetual'"
        " AND g.symbol = EXCLUDED.symbol AND g.granularity = EXCLUDED.interval AND g.start_ts > EXCLUDED.ts - interval '24 hours'"
        " AND g.start_ts <= EXCLUDED.ts AND g.end_ts > EXCLUDED.ts AND g.status = 'recovered'"
        " AND g.detection_source = 'tools.archivo.repone_velas')"),
}


def texto_de(nombre: str) -> str:
    if nombre in CAMBIADOS_L30:
        return CAMBIADOS_L30[nombre](getattr(F, nombre))
    if nombre not in CAMBIADOS:
        return getattr(F, nombre)
    g = Graba()
    with contextlib.suppress(StopIteration):  # Graba no espera nada: la corrutina acaba en el primer paso
        D("ohlcv").rollup_5m(g, [], 0, 0, CAMBIADOS[nombre]).send(None)
    return g.vistas[0][1]


def lanzados() -> dict[str, str]:
    return {**VIEJO, **{colapsa(texto_de(n)): n for n in (*CAMBIADOS, *CAMBIADOS_L30)}}


def tabla_de(nombre: str) -> str:
    return next(t for t in TABLAS if nombre.startswith(t.upper() + "_"))


def D(tabla):  # noqa: N802 -- dentro de cada prueba: en la base no existe y cada una falla por su cuenta
    return importlib.import_module(f"app.datos.{tabla}")


def test_fixture_21_textos():
    assert len(NOMBRES) == len(VIEJO) == 21
    assert {t: sum(tabla_de(n) == t for n in NOMBRES) for t in TABLAS} == {
        t: 4 if t == "ohlcv" else 3 if t == "spot_trades_agg" else 2 for t in TABLAS}


# ------------------------------------------------------------------------------------------------------------ (a)
def _k130(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run([K130], env={**os.environ, "REPO": str(repo)}, capture_output=True, text=True)


def test_a_k130_un_solo_escritor(tmp_path):
    p = _k130(RAIZ)
    assert p.returncode == 0, p.stdout + p.stderr
    # cuantas parejas y cuantos sitios los dice K130-escritores.tsv, que K130 acaba de comparar con el arbol: la linea que
    # se declara es la suya y aqui no se repite la cuenta
    pares = [x for x in (linea.split("\t") for linea in (RAIZ / LISTA).read_text().splitlines() if linea[:1] != "#")
             if x[0] != "sin_resolver" and x[1] != "excusa"]
    assert pares and f" pares={len(pares)} " in p.stdout, p.stdout
    # lote 5: sin las filas de los generadores de prueba declarados (K130 no los cuenta como dueno)
    generadores = {linea.split("\t")[0] for linea in (RAIZ / GENERADORES).read_text().splitlines()
                   if linea and not linea.startswith("#")}
    assert generadores == {"tools/dato_sintetico.py"}
    filas = [linea.split("\t") for linea in (RAIZ / LISTA).read_text().splitlines() if not linea.startswith("#")]
    filas = [f for f in filas if f[1] not in generadores]
    assert {t: [f[1] for f in filas if f[0] == t] for t in TABLAS} == {t: [f"app/datos/{t}.py"] for t in TABLAS}
    sin = [f for f in filas if f[0] == "sin_resolver"]
    # 3 en el lote 3: con tira_hija de app/partitioning.py (PR 6b)
    # LREP: +2, _carga y _pon de tools/archivo/repara_diario.py (la tabla sale de su lista cerrada) -> 5
    # CAP-6: +1, devuelve de app/minuto_entero.py (la tabla es la de su Mercado) -> 6
    assert len(sin) == 6 and not [f for f in sin if f[1] == "app/ingest.py"], sin

    for carpeta in ("app", "tools", "scripts", "deploy"):
        shutil.copytree(RAIZ / carpeta, tmp_path / carpeta, ignore=shutil.ignore_patterns("__pycache__"))
    for fichero in ("sql/schema.sql", LISTA, GENERADORES):
        (tmp_path / fichero).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAIZ / fichero, tmp_path / fichero)
    with (tmp_path / "app/daily_agg.py").open("a") as f:
        f.write('\nOTRO_SQL = "DELETE FROM ohlcv WHERE ts < now()"\n')
    p = _k130(tmp_path)
    assert p.returncode == 1, p.stdout
    assert "ROJO fuera de lista: ohlcv app/daily_agg.py:" in p.stdout, p.stdout
    assert "ROJO dos duenos: ohlcv app/daily_agg.py, app/datos/ohlcv.py\n" in p.stdout, p.stdout


# ------------------------------------------------------------------------------------------------------------ (c)
class Graba:
    """conn de mentira: guarda (metodo, sql, args)."""

    def __init__(self):
        self.vistas: list[tuple[str, str, tuple]] = []

    async def execute(self, sql, *a):
        self.vistas.append(("execute", sql, a))
        return "DELETE 0"

    async def executemany(self, sql, *a):
        self.vistas.append(("executemany", sql, a))

    async def fetchval(self, sql, *a):
        self.vistas.append(("fetchval", sql, a))
        return 0


async def test_c_textos_de_7da53970():
    t = datetime(2026, 12, 10, tzinfo=UTC)
    rec, sym = [(t, "BTCUSDT_PERP.A", "5min", 1.0, 2.0, 0.5, 1.5)], ["BTCUSDT_PERP.A"]
    minutos = [("BTC", t)]
    valores = tuple(range(34))
    llamadas = [  # (funcion, args, [(nombre del fixture, metodo de 7da53970, args que le llegaban)])
        (D("ohlcv").upsert, (rec,), [("OHLCV_UPSERT_SQL", "executemany", (rec,))]),
        (D("ohlcv").rollup_5m, (sym, 1, 2, False), [("OHLCV_ROLLUP_ACTUALIZA_SQL", "fetchval", (sym, 1, 2))]),
        (D("ohlcv").rollup_5m, (sym, 1, 2, True), [("OHLCV_ROLLUP_SOLO_FALTAN_SQL", "fetchval", (sym, 1, 2))]),
        (D("ohlcv").retencion, (3, 10), [("OHLCV_RETENCION_SQL", "execute", (3, 10))]),
    ]
    for tabla in TABLAS[1:7]:
        llamadas += [(D(tabla).upsert, (rec,), [(f"{tabla.upper()}_UPSERT_SQL", "executemany", (rec,))]),
                     (D(tabla).retencion, (3,), [(f"{tabla.upper()}_RETENCION_SQL", "execute", (3,))])]
    llamadas += [
        (D("spot_trades_agg").escribe_minuto, (rec, minutos),
         [("SPOT_TRADES_AGG_MINUTO_SQL", "executemany", (rec,)),
          ("SPOT_TRADES_AGG_COMBINADA_SQL", "executemany", ([(*m, []) for m in minutos],))]),
        (D("spot_trades_agg").retencion, (3,), [("SPOT_TRADES_AGG_RETENCION_SQL", "execute", (3,))]),
        (D("metrics_snapshot").inserta, valores, [("METRICS_SNAPSHOT_INSERTA_SQL", "execute", valores)]),
        (D("metrics_snapshot").retencion, (5,), [("METRICS_SNAPSHOT_RETENCION_SQL", "execute", (5,))]),
    ]
    conn = Graba()
    for funcion, args, _ in llamadas:
        await funcion(conn, *args)
    esperadas = [e for _, _, es in llamadas for e in es]
    assert len(conn.vistas) == len(esperadas) == 21 and sorted(e[0] for e in esperadas) == NOMBRES
    for (metodo, sql, a), (nombre, de_antes, args) in zip(conn.vistas, esperadas, strict=True):
        assert colapsa(sql) == colapsa(texto_de(nombre)), nombre
        assert (metodo, a) == (de_antes, args), nombre


async def test_lista_blanca_sigue_en_ingest():
    from app.ingest import upsert_ohlc_metric

    conn = Graba()
    payload = {"BTC": [{"t": 1, "o": 1, "h": 1, "l": 1, "c": 1}]}
    for tabla, prefijo in (("open_interest", "fr"), ("ohlcv", "oi"), ("funding_rate", "oi")):
        with pytest.raises(ValueError, match="invalid metric table"):
            await upsert_ohlc_metric(conn, tabla, prefijo, payload, {"BTC": "BTCUSDT_PERP.A"}, 0, 10)
    assert conn.vistas == []


# ------------------------------------------------------------------------------------------------------------ (d)
def _cierre(arbol: Path, modulo: str) -> set[str]:
    p = subprocess.run([sys.executable, "-I", str(RAIZ / "scripts/cierre_imports.py"), "closure", str(arbol), modulo],
                       capture_output=True, text=True, check=True)
    return set(p.stdout.split())


T15D = {"app/datos/market_feed_health.py"}  # PR 23: app.db escribe market_feed_health por ella
L67 = {"app/libro_reposicion.py"}  # lo importa app.libro (como libro_honda); escribe solo su tabla
LR3 = {"app/liq_escucha.py"}  # LR3: lo importa app.scalp_logic; no escribe en ninguna tabla
# Tren 7: app/orderflow.py paso de 2000 lineas y se partio; solo lo importan el y sus trozos, asi que el cierre es el de antes
PARTIDO = {"app/orderflow_cobertura.py", "app/orderflow_juicio.py", "app/orderflow_poda.py"}


def _arbol(commit: str, destino: Path) -> Path:
    p = subprocess.run(["git", "-C", str(RAIZ), "archive", "--format=tar", commit, "app"], capture_output=True)
    if p.returncode != 0:
        pytest.skip(f"{commit} no esta en este clon (la CI clona con profundidad 1)")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        tar.extractall(destino, filter="data")
    return destino


POOL1 = {"app/conexiones.py"}  # POOL-1: app.db abre el pool por aqui; no escribe nada
PAN2 = {"app/oi_monedas.py"}  # PAN-2: lo importa app/metrics.py (el cambio del OI en monedas); solo lee ohlcv
CAB2 = {"app/respuestas_venue.py"}  # N22: el freno de la bolsa, por app.libro; no toca la base
L73S = {"app/escucha.py"}  # L73-S: lo importa app/orderflow.py (si una conexion callada sigue viva); no toca la base
# PAN-1 y MOT-1: los importa app.scalp_logic; reciben filas y no leen la base
PAN1 = {"app/direccion.py", "app/medidas_precio.py", "app/divergencias.py"}  # REV-1: la ultima, solo lee
TAB1 = {"app/edad.py", "app/presion.py", "app/giros.py"}  # TAB-1: salieron de app.scalp_logic; solo leen
CAB1 = {"app/impacto.py", "app/razones_flujo.py", "app/sesiones_plaza.py", "app/ventana_corta.py"}  # CAB-1: los importa app.scalp_logic; la ultima lee el cubo de 5 s, las otras no tocan la base

LEC1 = {"app/llegada.py"}  # LEC-1: hasta que barra ya se ha podido escribir; lo importa app.scalp_logic y solo lee
VEL3 = {"app/vela_contraste.py"}  # VEL-3: la vela corta corregida sola; la importa app.ingest y escribe con app/datos/ohlcv.py y data_gap.py


def test_d_cierre_de_imports(tmp_path):
    base_arbol = _arbol(BASE, tmp_path / "base")
    # Lote 3: lo que esos cierres ya ganaban en main con los lotes 1 y 2 (sin PR 22) no es de esta rama.
    main_arbol = _arbol(MAIN_LOTE_2, tmp_path / "main")
    nuevos = {f"app/datos/{t}.py" for t in TABLAS}
    for modulo in ("app.daily_agg", "app.ingest", "app.ws_collector", "app.metrics"):
        base, rama, main = _cierre(base_arbol, modulo), _cierre(RAIZ, modulo), _cierre(main_arbol, modulo)
        assert f"{modulo.replace('.', '/')}.py" in base and not (base | main) & nuevos, modulo
        ganados = rama - base - main - {"app/flujo_ventana.py"}  # CAP-3: que ventana se puede sumar; solo lee
        if modulo == "app.ws_collector":  # L61 (Z2-11): declara el relevo entre repartos, o sea que escribe en data_gap
            l61 = {"app/relevo.py", "app/data_gaps.py", "app/datos/data_gap.py"}
            l61 |= {"app/minuto_entero.py"}  # CAP-4: rehace el minuto corto; lo escribe app/datos/spot_trades_agg.py
            assert l61 <= ganados
            ganados -= l61
        if modulo == "app.daily_agg":  # CAP-6: suma la sesion con las dos capturas; esa consulta solo lee
            assert "app/minuto_entero.py" in ganados
            ganados -= {"app/minuto_entero.py"}
        assert ganados and ganados <= nuevos | {"app/datos/__init__.py"} | T15D | LR3 | L67 | PARTIDO | POOL1 | L73S | PAN1 | PAN2 | TAB1 | CAB1 | CAB2 | LEC1 | VEL3, (modulo, ganados)
        assert base <= rama, modulo
    assert (_cierre(RAIZ, "app.daily_agg") - _cierre(base_arbol, "app.daily_agg")
            - _cierre(main_arbol, "app.daily_agg")) == nuevos | T15D | LR3 | L67 | PARTIDO | POOL1 | L73S | PAN1 | PAN2 | TAB1 | CAB1 | CAB2 | LEC1 | VEL3 | {"app/flujo_ventana.py"} | {"app/minuto_entero.py"}  # CAP-3 y CAP-6: solo leen


# ------------------------------------------------------------------------------------------------------------ (e)
def test_e_arquitectura_controles():
    derivada = json.loads((RAIZ / "ARQUITECTURA/derivada.json").read_text())
    # cuales son las lectoras de cada tabla lo fija la foto de hechos (tests/duenos_hechos.py), no una cuenta de aqui
    c = derivada["controles"]
    spot = c["spot_trades_agg"]
    assert spot["cuadra"] is True
    assert len(set(spot["escritores"])) == 8  # 3 + las tres de LR10 (reponer un minuto y devolver lo que habia) + las dos de LR10-R
    assert all(" app/datos/spot_trades_agg.py:" in e for e in spot["escritores"]), spot
    k0 = c["write_minute_k0"]
    assert k0["cuadra"] is True and "/api/cvd/spot" in k0["por_tabla_k0"]
    assert k0["por_tabla_k0"] == k0["rutas_que_leen_spot_trades_agg"] == sorted(
        r["camino"] for r in derivada["rutas"] if "spot_trades_agg" in r["tablas_lee"])
    # la cota k<=2 sigue siendo la de _write_minute, y MAYOR que k=0
    assert k0["por_tabla_k2_cota"] > len(k0["por_tabla_k0"])
    funciones = derivada["impacto"]["funciones"]
    impacto = funciones["app.datos.spot_trades_agg.escribe_minuto"]
    assert impacto["por_tabla_k0"] == k0["por_tabla_k0"] and impacto["tablas_k0"] == ["spot_trades_agg"]
    assert "app.ws_collector._write_minute" in impacto["llamadores_hasta_k"]
    # lo que escribe escribe_minuto con su conn cuenta como k=0 de _write_minute, como antes del movimiento
    assert funciones["app.ws_collector._write_minute"]["tablas_k0"] == ["spot_trades_agg"]
    assert funciones["app.ws_collector._write_minute"]["por_tabla_k0"] == k0["por_tabla_k0"]
    # desde PR 23 (T15d) sus escritores viven en app/datos/liquidations_realtime.py
    lr = c["liquidations_realtime"]
    assert lr["rutas_lectoras"] == sum("liquidations_realtime" in r["tablas_lee"] for r in derivada["rutas"]) > 0
    assert lr["cuadra"] is True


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
    viejo, nuevo = f"dt2_viejo_{marca}", f"dt2_nuevo_{marca}"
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
    """pool de una sola conexion, para _write_minute."""

    def __init__(self, conn):
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


T = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
M = timedelta(minutes=1)
BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
MAPA = {"BTCUSDT_PERP.A": BTC, "ETHUSDT_PERP.A": ETH}
PREFIJO = {"open_interest": "oi", "oi_bybit": "oi", "funding_rate": "fr", "predicted_funding_rate": "pfr"}


def s(t: datetime) -> int:
    return int(t.timestamp())


async def planta(conn, plantas):
    await conn.execute(f"TRUNCATE {', '.join(TABLAS)}")
    for tabla, filas in plantas.items():
        for f in filas:
            columnas = list(f)
            await conn.execute(f"INSERT INTO {tabla}({','.join(columnas)}) "
                               f"VALUES ({','.join(f'${i}' for i in range(1, len(columnas) + 1))})",
                               *[f[c] for c in columnas])


async def foto(conn, desde):
    """Todas las filas de las 9 tablas. El ts de metrics_snapshot que escribe el reloj durante la prueba, nulo o no."""
    out = {}
    for tabla in TABLAS:
        filas = []
        for r in await conn.fetch(f"SELECT * FROM {tabla}"):
            d = dict(r)
            if tabla == "metrics_snapshot" and desde is not None and d["ts"] >= desde:
                d["ts"] = "RELOJ"
            filas.append(d)
        out[tabla] = sorted(filas, key=repr)
    return out


async def viejo_sql(conn, nombre, *args, metodo="execute"):
    return await getattr(conn, metodo)(getattr(F, nombre), *args)


# ---------------------------------------------------------------------------------------------------------- ohlcv
def vela(t, base, **k):
    return {"t": s(t), "o": base, "h": base + 2, "l": base - 1, "c": base + 1, "v": 10.0, "bv": 4.0, "tx": 7, "btx": 3,
            **k}


def fila_vela(t, symbol, interval, base, **k):
    return {"ts": t, "symbol": symbol, "interval": interval, "open": base, "high": base + 2, "low": base - 1,
            "close": base + 1, "volume": 10.0, "buy_volume": 4.0, "tx": 7, "btx": 3, **k}


def rec_vela(symbol, interval, v):
    return (datetime.fromtimestamp(v["t"], UTC), symbol, interval, float(v["o"]), float(v["h"]), float(v["l"]),
            float(v["c"]), float(v["v"]), float(v["bv"]), int(v["tx"]), int(v["btx"]))


def _caso_ohlcv_upsert():
    from app.ingest import upsert_ohlcv

    # ya existe T (DO UPDATE); T+1, T+2 nuevas; una incoherente (high < low) y un simbolo sin mapa no llegan
    plantas = {"ohlcv": [fila_vela(T, BTC, "1min", 100.0), fila_vela(T - M, BTC, "1min", 90.0)]}
    primera = {"BTCUSDT_PERP.A": [vela(T, 101.0), vela(T + M, 102.0), vela(T + 2 * M, 103.0, h=50.0)],
               "ETHUSDT_PERP.A": [vela(T, 10.0, v=20.0, bv=5.0)], "XRP": [vela(T, 1.0)]}
    segunda = {"BTCUSDT_PERP.A": [vela(T + M, 104.0, tx=9, btx=9)]}
    llamadas = [(primera, "1min"), (segunda, "1min"), ({"BTCUSDT_PERP.A": [vela(T - 180 * M, 105.0)]}, "4hour")]  # 00:00Z: una de 4 h empieza en su rejilla (L54)

    def recs(payload, interval):
        return [rec_vela(MAPA[k], interval, v) for k, filas in payload.items() if k in MAPA for v in filas
                if v["h"] >= max(v["o"], v["c"], v["l"])]

    async def viejo(c):
        out = []
        for payload, interval in llamadas:
            r = recs(payload, interval)
            await viejo_sql(c, "OHLCV_UPSERT_SQL", r, metodo="executemany")
            out.append(len(r))
        return out

    async def nuevo(c):
        return [await upsert_ohlcv(c, payload, MAPA, s(T) - 60, s(T) + 600, interval) for payload, interval in llamadas]

    return plantas, viejo, nuevo, ["OHLCV_UPSERT_SQL"] * 3


def _caso_rollup(only_missing):
    from app.ingest import rollup_ohlcv_5m

    filas = []
    for i in range(5):  # bucket T: 5 de 5, BTC y ETH
        filas += [fila_vela(T + i * M, BTC, "1min", 100.0 + i), fila_vela(T + i * M, ETH, "1min", 10.0 + i)]
    filas += [fila_vela(T + (5 + i) * M, BTC, "1min", 110.0 + i) for i in range(4)]  # bucket T+5: 4 de 5, no se escribe
    filas += [fila_vela(T + (10 + i) * M, BTC, "1min", 120.0 + i, tx=10 + i) for i in range(5)]  # T+10: ya existe
    filas += [fila_vela(T + 10 * M, BTC, "5min", 5.0, volume=1.0, buy_volume=1.0, tx=1, btx=1)]
    filas += [fila_vela(T + (20 + i) * M, BTC, "1min", 130.0 + i) for i in range(5)]  # fuera de la ventana
    nombre = "OHLCV_ROLLUP_SOLO_FALTAN_SQL" if only_missing else "OHLCV_ROLLUP_ACTUALIZA_SQL"
    simbolos, desde, hasta = (BTC, ETH), s(T), s(T + 15 * M)

    async def viejo(c):
        count = await viejo_sql(c, nombre, list(simbolos), desde, hasta, metodo="fetchval")
        return int(count or 0)

    async def nuevo(c):
        return await rollup_ohlcv_5m(c, simbolos, desde, hasta, only_missing=only_missing)

    return {"ohlcv": filas}, viejo, nuevo, [nombre]


# ------------------------------------------------------------------------------------------------- 4 metricas OHLC
def _caso_metrica(tabla):
    from app.ingest import upsert_ohlc_metric

    p = PREFIJO[tabla]

    def fila(t, symbol, base):
        return {"ts": t, "symbol": symbol, "interval": "5min", f"{p}_open": base, f"{p}_high": base + 2,
                f"{p}_low": base - 1, f"{p}_close": base + 1}

    def punto(t, base, **k):
        return {"t": s(t), "o": base, "h": base + 2, "l": base - 1, "c": base + 1, **k}

    plantas = {tabla: [fila(T, BTC, 100.0), fila(T - 5 * M, BTC, 90.0)]}
    llamadas = [
        {"BTCUSDT_PERP.A": [punto(T, 101.0), punto(T + 5 * M, 102.0), punto(T + 10 * M, 103.0, l=200.0)],
         "ETHUSDT_PERP.A": [punto(T, 10.0)], "XRP": [punto(T, 1.0)]},
        {"BTCUSDT_PERP.A": [punto(T + 5 * M, 104.0)]},
    ]

    def recs(payload):
        return [(datetime.fromtimestamp(v["t"], UTC), MAPA[k], "5min", float(v["o"]), float(v["h"]), float(v["l"]),
                 float(v["c"])) for k, filas in payload.items() if k in MAPA for v in filas
                if v["l"] <= min(v["o"], v["c"], v["h"])]

    async def viejo(c):
        out = []
        for payload in llamadas:
            r = recs(payload)
            await viejo_sql(c, f"{tabla.upper()}_UPSERT_SQL", r, metodo="executemany")
            out.append(len(r))
        return out

    async def nuevo(c):
        return [await upsert_ohlc_metric(c, tabla, p, payload, MAPA, s(T) - 60, s(T) + 900) for payload in llamadas]

    return plantas, viejo, nuevo, [f"{tabla.upper()}_UPSERT_SQL"] * 2


def _caso_liquidaciones():
    from app.ingest import upsert_liquidations

    plantas = {"liquidations": [{"ts": T, "symbol": BTC, "interval": "5min", "long_liq": 5.0, "short_liq": 6.0}]}
    llamadas = [{"BTCUSDT_PERP.A": [{"t": s(T), "l": 7.0, "s": 0}, {"t": s(T + 5 * M), "l": 1.5, "s": 2.5},
                                    {"t": s(T + 10 * M), "l": -1.0, "s": 2.0}],
                 "ETHUSDT_PERP.A": [{"t": s(T), "l": 0, "s": 0}]},
                {"BTCUSDT_PERP.A": [{"t": s(T + 5 * M), "l": 3.0, "s": 4.0}]}]

    def recs(payload):
        return [(datetime.fromtimestamp(v["t"], UTC), MAPA[k], "5min", float(v["l"]), float(v["s"]))
                for k, filas in payload.items() for v in filas if v["l"] >= 0 and v["s"] >= 0]

    async def viejo(c):
        out = []
        for payload in llamadas:
            r = recs(payload)
            await viejo_sql(c, "LIQUIDATIONS_UPSERT_SQL", r, metodo="executemany")
            out.append(len(r))
        return out

    async def nuevo(c):
        return [await upsert_liquidations(c, payload, MAPA, s(T) - 60, s(T) + 900) for payload in llamadas]

    return plantas, viejo, nuevo, ["LIQUIDATIONS_UPSERT_SQL"] * 2


def _caso_long_short():
    from app.ingest import upsert_long_short

    plantas = {"long_short_ratio": [{"ts": T, "symbol": BTC, "interval": "5min", "long_pct": 50.0, "short_pct": 50.0,
                                     "ratio": 1.0}]}
    llamadas = [{"BTCUSDT_PERP.A": [{"t": s(T), "l": 60.0, "s": 40.0, "r": 1.5},
                                    {"t": s(T + 5 * M), "l": 70.0, "s": 20.0, "r": 3.5}],  # no suma 100
                 "ETHUSDT_PERP.A": [{"t": s(T), "l": 61.03, "s": 38.97, "r": 1.5661}]},
                {"BTCUSDT_PERP.A": [{"t": s(T), "l": 64.9, "s": 35.1, "r": 1.849}]}]

    def recs(payload):
        return [(datetime.fromtimestamp(v["t"], UTC), MAPA[k], "5min", float(v["l"]), float(v["s"]), float(v["r"]))
                for k, filas in payload.items() for v in filas if abs(v["l"] + v["s"] - 100) <= 1.0]

    async def viejo(c):
        out = []
        for payload in llamadas:
            r = recs(payload)
            await viejo_sql(c, "LONG_SHORT_RATIO_UPSERT_SQL", r, metodo="executemany")
            out.append(len(r))
        return out

    async def nuevo(c):
        return [await upsert_long_short(c, payload, MAPA, s(T) - 60, s(T) + 900) for payload in llamadas]

    return plantas, viejo, nuevo, ["LONG_SHORT_RATIO_UPSERT_SQL"] * 2


# ------------------------------------------------------------------------------------------------- spot_trades_agg
def _caso_spot():
    import app.ws_collector as ws

    def cubo(base, n):
        return ws.Bucket(buy_vol_usd=base, sell_vol_usd=base / 2, inst_buy_usd=base / 10, inst_sell_usd=base / 20,
                         mid_buy_usd=base / 5, mid_sell_usd=base / 10, retail_buy_usd=base / 2,
                         retail_sell_usd=base / 4, trade_count=n)

    m1 = s(T)
    plantas = {"spot_trades_agg": [{
        "ts": T - M, "symbol": "BTC", "exchange": "binance", "venue_count": 1, "interval": "1min",
        "buy_vol_usd": 1.0, "sell_vol_usd": 1.0, "inst_buy_usd": 0.0, "inst_sell_usd": 0.0, "mid_buy_usd": 0.0,
        "mid_sell_usd": 0.0, "retail_buy_usd": 1.0, "retail_sell_usd": 1.0, "trade_count": 2, "covered_seconds": 60}]}
    # 1: BTC binance+bybit (combinada) y ETH solo binance (sin ella). 2: llega ETH bybit (aparece la suya) y BTC
    # binance se reescribe (la combinada se actualiza).
    llamadas = [[(("BTC", "binance", m1), cubo(1000.0, 10)), (("BTC", "bybit", m1), cubo(500.0, 4)),
                 (("ETH", "binance", m1), cubo(300.0, 3))],
                [(("ETH", "bybit", m1), cubo(200.0, 2)), (("BTC", "binance", m1), cubo(1200.0, 12))]]

    async def viejo(c):
        out = []
        for snaps in llamadas:
            records = [(datetime.fromtimestamp(ts, UTC), sym, ex, 1, "1min", b.buy_vol_usd, b.sell_vol_usd,
                        b.inst_buy_usd, b.inst_sell_usd, b.mid_buy_usd, b.mid_sell_usd, b.retail_buy_usd,
                        b.retail_sell_usd, b.trade_count, ws.segundos_cubiertos(ts, fin=None, cortes=ws._cortes(ex)))
                       for (sym, ex, ts), b in snaps]
            tocados = {(sym, ts) for (sym, _, ts), _ in snaps}
            await viejo_sql(c, "SPOT_TRADES_AGG_MINUTO_SQL", records, metodo="executemany")
            await viejo_sql(c, "SPOT_TRADES_AGG_COMBINADA_SQL",
                            [(sym, datetime.fromtimestamp(ts, UTC)) for sym, ts in tocados], metodo="executemany")
            out.append(True)
        return out

    async def nuevo(c):
        return [await ws._write_minute(Piscina(c), None, snaps) for snaps in llamadas]

    return plantas, viejo, nuevo, ["SPOT_TRADES_AGG_MINUTO_SQL", "SPOT_TRADES_AGG_COMBINADA_SQL"] * 2


# ------------------------------------------------------------------------------------------------ metrics_snapshot
ORDEN_SNAP = [c.strip() for c in F.METRICS_SNAPSHOT_INSERTA_SQL.split("(", 1)[1].split(")", 1)[0].split(",")][1:]


def _caso_snapshot():
    from app.metrics import insert_snapshot

    assert len(ORDEN_SNAP) == 34
    completa = {"symbol": BTC, "price": 46458.6, "oi": 5257432450.28, "oi_chg_24h_pct": 1.94, "oi_vol_24h_ratio": 0.28,
                "vol_24h": 18650305591.1, "delta_3min": -5960521.1, "cvd_session": 58992805.4,
                "cvd_nyse_session": 61338480.9, "cvd_spot_24h": -215012933.8, "cvd_spot_session": -215111943.1,
                "oi_bybit": 3406061195.0, "liq_ratio_24h": 0.71, "cvd_diff_24h": -274005739.3,
                "cvd_diff_ses": -276450424.1, "fr_avg": -0.009, "pfr_avg": -0.002, "long_liq_24h": 2154818.5,
                "short_liq_24h": 63769.8, "whale_intensity": 0.2, "whale_label": "compra", "regime_score": 12.5,
                "regime_label": "alcista", "price_dir_1h": 1, "btr_15m": 0.5, "btr_1h": 0.52, "btr_24h": 0.49,
                "pfr_fr_div": 0.007, "price_cutoff_at": T, "metrics_cutoff_at": T - 5 * M, "spot_vol_24h": 1.0e9,
                "cvd_spot_imbalance_24h": -0.1, "cvd_fut_imbalance_24h": 0.05, "regime_logic_version": 3}
    huecos = {**{k: None for k in ORDEN_SNAP}, "symbol": ETH, "whale_label": "Sin datos",
              "regime_label": "Sin datos suficientes", "price_dir_1h": 0}
    plantas = {"metrics_snapshot": [{"ts": T, "symbol": BTC, "whale_label": "x", "regime_label": "y",
                                     "price_dir_1h": -1, "regime_score": 1.0, "whale_intensity": 0.0}]}

    async def viejo(c):
        for snap in (completa, huecos):
            await viejo_sql(c, "METRICS_SNAPSHOT_INSERTA_SQL", *[snap[k] for k in ORDEN_SNAP])
        return [None, None]

    async def nuevo(c):
        return [await insert_snapshot(c, dict(snap)) for snap in (completa, huecos)]

    return plantas, viejo, nuevo, ["METRICS_SNAPSHOT_INSERTA_SQL"] * 2


# ------------------------------------------------------------------------------------------------------- retencion
RETENCION = [f"{t.upper()}_RETENCION_SQL" for t in TABLAS]
HARD, HTF, SNAP = 3, 10, 5


def _caso_retencion():
    from app.daily_agg import apply_retention

    ahora = datetime.now(UTC).replace(second=0, microsecond=0)
    h = timedelta(hours=1)
    dia = timedelta(days=1)
    plantas = {t: [] for t in TABLAS}
    # cada corte con una fila a cada lado; 5min y 4hour a htf_days; daily nunca
    for interval, dias in (("1min", HARD), ("5min", HTF), ("4hour", HTF)):
        plantas["ohlcv"] += [fila_vela(ahora - dias * dia - h, BTC, interval, 100.0),
                             fila_vela(ahora - dias * dia + h, BTC, interval, 101.0)]
    plantas["ohlcv"] += [fila_vela(ahora - 5 * dia, BTC, "1min", 102.0), fila_vela(ahora - 5 * dia, BTC, "5min", 103.0),
                         fila_vela(ahora - 400 * dia, BTC, "daily", 104.0)]
    for t, p in PREFIJO.items():
        plantas[t] = [{"ts": ahora - HARD * dia + d, "symbol": BTC, "interval": "5min", f"{p}_open": 1.0,
                       f"{p}_high": 2.0, f"{p}_low": 0.5, f"{p}_close": 1.5} for d in (-h, h)]
    plantas["liquidations"] = [{"ts": ahora - HARD * dia + d, "symbol": BTC, "interval": "5min", "long_liq": 1.0,
                                "short_liq": 2.0} for d in (-h, h)]
    plantas["long_short_ratio"] = [{"ts": ahora - HARD * dia + d, "symbol": BTC, "interval": "5min",
                                    "long_pct": 60.0, "short_pct": 40.0, "ratio": 1.5} for d in (-h, h)]
    plantas["spot_trades_agg"] = [{
        "ts": ahora - HARD * dia + d, "symbol": "BTC", "exchange": "binance", "venue_count": 1, "interval": "1min",
        "buy_vol_usd": 1.0, "sell_vol_usd": 1.0, "inst_buy_usd": 0.0, "inst_sell_usd": 0.0, "mid_buy_usd": 0.0,
        "mid_sell_usd": 0.0, "retail_buy_usd": 1.0, "retail_sell_usd": 1.0, "trade_count": 2, "covered_seconds": 60}
        for d in (-h, h)]
    plantas["metrics_snapshot"] = [{"ts": ahora - SNAP * dia + d, "symbol": BTC, "whale_label": "x",
                                    "regime_label": "y", "price_dir_1h": 0} for d in (-h, h)]

    async def viejo(c):
        await viejo_sql(c, "OHLCV_RETENCION_SQL", HARD, HTF)
        for nombre in RETENCION[1:-1]:
            await viejo_sql(c, nombre, HARD)
        await viejo_sql(c, "METRICS_SNAPSHOT_RETENCION_SQL", SNAP)

    async def nuevo(c):
        return await apply_retention(c, HARD, HTF, SNAP, 2, 0)

    return plantas, viejo, nuevo, RETENCION


CASOS = {
    "ohlcv_upsert": _caso_ohlcv_upsert,
    "ohlcv_rollup_actualiza": lambda: _caso_rollup(False),
    "ohlcv_rollup_solo_faltan": lambda: _caso_rollup(True),
    **{f"{t}_upsert": (lambda t=t: _caso_metrica(t)) for t in PREFIJO},
    "liquidations_upsert": _caso_liquidaciones,
    "long_short_ratio_upsert": _caso_long_short,
    "spot_trades_agg_minuto": _caso_spot,
    "metrics_snapshot_inserta": _caso_snapshot,
    "retencion": _caso_retencion,
}


def test_b_cubre_los_21():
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
        textos = lanzados()
        escritas = [(textos[colapsa(s)], f, r) for s, f, r in mira.sql if colapsa(s) in textos]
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
    # el viejo lanzo los textos de 7da53970; el nuevo, los mismos, con el mismo resultado y desde app/datos/<tabla>.py
    assert [n for n, _, _ in escritas_v] == [n for n, _, _ in escritas_n] == orden
    assert [r for _, _, r in escritas_n] == [r for _, _, r in escritas_v]
    assert all(f == Path(D(tabla_de(n)).__file__).resolve() for n, f, _ in escritas_n), escritas_n
