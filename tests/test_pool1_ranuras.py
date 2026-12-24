"""POOL-1 · un reinicio de Postgres no deja a nadie esperando para siempre.

Contra un Postgres propio que se puede reiniciar, matar y callar (tests/pool1_carga.py): las plazas del pool vuelven todas,
pedir una conexion tiene limite, la API lo dice con un 503 y una frase, y un colector para a tiempo con la red muda.
"""

from __future__ import annotations

import ast
import asyncio
import collections
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import asyncpg
import pool1_carga as pc
import pytest
from test_l35p_parada import Intermediario

from app import conexiones, db, guardian, libro_lectura, ws_collector
from app.bot import servicio as bot_servicio
from tools.banco_carga.banco import BD, pg_bin

RAIZ = Path(__file__).resolve().parents[1]


def _hay_pg() -> bool:
    try:
        pg_bin()
    except RuntimeError:
        return False
    return True


con_pg = pytest.mark.skipif(not _hay_pg(), reason="sin binarios de postgres para el cluster del banco")


@pytest.fixture
def carpeta():
    """Corta: la ruta de un socket unix no pasa de 107 caracteres y tmp_path, con xdist, si."""
    with tempfile.TemporaryDirectory(prefix="p1-") as d:
        yield Path(d)


@pytest.fixture
def pon(monkeypatch):
    return lambda o, n, v: monkeypatch.setattr(o, n, v, raising=False)


# ------------------------------------------------------------------------------------------- un solo sitio
def test_un_solo_sitio_abre_los_pools():
    abren = []
    for carpeta in ("app", "scripts", "tools"):
        for f in (RAIZ / carpeta).rglob("*.py"):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Attribute) and n.attr == "create_pool" and getattr(n.value, "id", "") == "asyncpg":
                    abren.append(str(f.relative_to(RAIZ)))
    assert abren == []


def test_el_driver_instalado_es_el_del_lock_y_devuelve_las_plazas():
    """El 0.31.0 no devolvia la plaza de una conexion abortada; el lock no puede volver atras sin que esto lo diga."""
    lock = re.search(r"^asyncpg==(\S+)$", (RAIZ / "requirements.lock").read_text(encoding="utf-8"), re.M).group(1)
    assert f'"asyncpg=={lock}"' in (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    assert tuple(map(int, lock.split("."))) >= (0, 32, 0)
    assert asyncpg.__version__ == lock


def test_los_limites_caben_en_los_de_fuera():
    nginx = (RAIZ / "deploy/nginx/coinalyze.conf").read_text(encoding="utf-8")
    api = nginx[nginx.index("location /"):]
    corta = min(int(s) for s in re.findall(r"proxy_read_timeout (\d+)s", api))
    assert corta >= conexiones.ESPERA_API_S + 20  # statement_timeout = 20s
    assert conexiones.ESPERA_API_S < 20  # lo que espera el vigia a healthz (app/bot/vigia.py pregunta_api)
    # Lo peor de una parada, con la base muda: los dos plazos y 1 s para lo demas (medido: 28,5 s en total). Pasado
    # TimeoutStopSec, systemd mata el proceso.
    peor = conexiones.PARADA_S + db.CIERRE_CERROJO_S + 1
    for u in ("systemd/coinalyze-ws", "systemd/coinalyze-scalp", "systemd/coinalyze-ingest", "systemd/coinalyze-daily",
              "140/coinalyze-libro", "140/coinalyze-orderflow", "140/coinalyze-derivados"):
        para = int(re.search(r"^TimeoutStopSec=(\d+)", (RAIZ / f"deploy/{u}.service").read_text(encoding="utf-8"), re.M).group(1))
        assert peor < para, u
    # antes de que el guardian lo reinicie, un colector ha podido fallar y volver a probar varias veces
    assert min(guardian.vivo_s(s) for s in db.HEARTBEAT_MAX_AGES) > 3 * conexiones.ESPERA_COLECTOR_S


def test_todos_los_colectores_ponen_plazo_a_su_parada():
    """En el `finally` de los siete, antes de cancelar nada (delante solo va el instante en que se deja de escuchar)."""
    for f in ("ws_collector", "scalp_collector", "libro", "orderflow", "ingest", "derivados", "daily_agg"):
        arbol = ast.parse((RAIZ / f"app/{f}.py").read_text(encoding="utf-8"))
        corre = next(n for n in ast.walk(arbol) if isinstance(n, ast.AsyncFunctionDef) and n.name == "_corre")
        finales = [n.finalbody for n in corre.body if isinstance(n, ast.Try) and n.finalbody]
        principio = [ast.unparse(x) for x in finales[-1][:2]]
        assert "conexiones.empieza_la_parada(pool)" in principio, f
        assert principio[0].startswith(("conexiones.", "parando =")), f


# ------------------------------------------------------------------------------------------- las plazas vuelven
@con_pg
async def test_se_cierran_las_sesiones_con_carga(carpeta, pon):
    """Por servicio y por momento: nadie colgado, el pool entero otra vez y ni una sesion de mas en Postgres."""
    n = int(os.environ.get("POOL1_RONDAS", "2"))
    async with pc.Base(carpeta) as base:
        for quien in pc.SERVICIOS:
            en = collections.Counter()
            for momento in pc.MOMENTOS:
                r = await pc.rondas(base, quien, momento, n, pon=pon)
                assert (r["colgadas"], r["incompleto"], r["de_mas"]) == (0, 0, 0), (quien, momento, r)
                en.update(r["cortadas_en"])
                if momento == "clavadas":  # en cada ronda, una sesion en cada estado; en los otros momentos es donde las pille
                    assert all(r["cortadas_en"].get(e, 0) >= n for e in pc.ESTADOS), (quien, r)
            assert en["transaccion"] and sum(en.values()) > en["ociosa"], en  # se cerro con trabajo en curso
            assert await base.quedan(f"pool1-{quien}") == 0


@con_pg
async def test_reinicio_de_verdad_con_carga(carpeta, pon):
    async with pc.Base(carpeta) as base:
        for quien, modo in (("api", "fast"), ("ws", "immediate"), ("bot", "fast")):
            cuenta = collections.Counter()
            async with pc.servicio(quien, base.dsn(), pon) as (pool, fs):
                async with pc.carga(fs, cuenta, copias=2):
                    await asyncio.sleep(0.2)
                    await base.reinicia(modo)
                    await asyncio.sleep(0.2)
                assert cuenta["colgadas"] == 0 and await pc.entero(pool), (quien, cuenta)
            if quien == "api":
                assert cuenta["503"] and cuenta["200"], cuenta


@con_pg
async def test_red_muda_y_vuelve(carpeta, pon):
    """La red se traga los mensajes sin cerrar nada: cada peticion acaba con su limite y, al volver, el pool esta entero."""
    async with pc.Base(carpeta) as base:
        tubo = await pc.Tubo(f"{base.cl.raiz}/.s.PGSQL.{pc.PUERTO}", carpeta, 5600).abre()
        for quien in pc.SERVICIOS:
            cuenta = collections.Counter()
            async with pc.servicio(quien, base.dsn(carpeta, 5600), pon, espera_s=1.5, command_timeout=1.5) as (pool, fs):
                assert await pc.entero(pool)
                async with pc.carga(fs, cuenta, copias=3):
                    await asyncio.sleep(0.1)
                    tubo.mudo = True
                    await asyncio.sleep(3.5)
                    peor = time.monotonic()
                assert cuenta["colgadas"] == 0, (quien, cuenta)
                assert time.monotonic() - peor < 8, quien  # espera + consulta + su cancelacion, con holgura
                tubo.mudo = False
                assert await pc.entero(pool), quien
        tubo.servidor.close()


@con_pg
async def test_lo_retenido_se_escribe_al_volver(carpeta, monkeypatch):
    """Decision 5: con Postgres caido el colector guarda sus minutos, y al volver entran los mismos, enteros y una vez."""
    caida = float(os.environ.get("POOL1_CAIDA_S", "1"))
    async with pc.Base(carpeta) as base:
        async with pc.servicio("ws", base.dsn(), monkeypatch.setattr) as (pool, _):
            almacen = ws_collector.BucketStore()
            monkeypatch.setattr(ws_collector, "STORE", almacen)
            m0 = int(time.time()) // 60 * 60 - 600
            for i in range(5):
                for v in ("binance", "bybit"):
                    await almacen.add("BTC", v, (m0 + 60 * i + 5) * 1000, 100.0 + i, 2.0, True)
                    await almacen.add("BTC", v, (m0 + 60 * i + 7) * 1000, 100.0, 1.0, False)
            fotos = await almacen.minute_snapshot()
            espera = sorted((ts, v, b.buy_vol_usd, b.sell_vol_usd, b.trade_count) for (_, v, ts), b in fotos)
            await base.para("immediate")
            t0, fallos = time.monotonic(), 0
            while time.monotonic() - t0 < caida:
                assert not await ws_collector._write_minute(pool, None, await almacen.minute_snapshot())
                fallos += 1
                await asyncio.sleep(0.2)
            assert fallos and len(await almacen.minute_snapshot()) == 10
            await base.arranca()
            for _ in range(50):
                if await ws_collector._write_minute(pool, None, await almacen.minute_snapshot()):
                    break
                await asyncio.sleep(0.2)
            assert await almacen.minute_snapshot() == [] and almacen.dropped_buckets == 0
            filas = await base.pide("SELECT extract(epoch FROM ts)::int AS ts, exchange, buy_vol_usd::float8 AS b, sell_vol_usd::float8 "
                                    "AS s, trade_count FROM spot_trades_agg WHERE exchange <> 'combined' ORDER BY 1, 2")
            assert [tuple(f) for f in filas] == espera and len(espera) == 10


# ------------------------------------------------------------------------------------------- pedir tiene limite
@pytest.fixture
async def pool():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    p = await conexiones.abre(dsn, espera_s=0.4, timeout=30, min_size=1, max_size=1, server_settings={"application_name": "pool1-uno"})
    yield p
    p.terminate()


async def test_el_borde_de_la_espera(pool):
    """Un poco antes del limite la recibe; un poco despues, no, y lo dice. Vale con `async with` y con `await`."""
    una = await pool.acquire()
    asyncio.get_running_loop().call_later(0.3, lambda: asyncio.ensure_future(pool.release(una)))
    async with pool.acquire() as c:
        assert await c.fetchval("SELECT 1") == 1
        t0 = time.monotonic()
        with pytest.raises(conexiones.SinConexion, match=r"no dio una conexion en 0\.4 s"):
            await pool.acquire()
        assert 0.35 < time.monotonic() - t0 < 1.5
        with pytest.raises(conexiones.SinConexion, match=r"en 0\.1 s"):  # quien pide menos, espera menos
            async with pool.acquire(timeout=0.1):
                pass
        assert pool.plazas() == (1, 1)
    assert await pool.fetchval("SELECT 2") == 2


async def test_tomada_y_cerrada_no_cuenta_como_viva(pool):
    c = await pool.acquire()
    assert pool.plazas() == (1, 1)
    pid = c.get_server_pid()
    otra = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    await otra.execute("SELECT pg_terminate_backend($1, 5000)", pid)
    await otra.close()
    with pytest.raises((asyncpg.PostgresError, asyncpg.InterfaceError)):
        await c.fetchval("SELECT 1")
    pool._holders[0]._in_use, pool._holders[0]._con = asyncio.get_running_loop().create_future(), None  # como las perdia el 0.31.0
    assert pool.plazas() == (0, 1) and conexiones.plazas_dichas(pool) == "0 de 1"
    assert conexiones.plazas_dichas(object()) is None


async def test_sin_servidor_no_es_un_fallo_cualquiera(tmp_path):
    """La base parada rechaza al momento: SinConexion, con su causa, y para los `except OSError` que ya habia es lo mismo."""
    p = await conexiones.abre(f"postgresql:///nadie?host={tmp_path}", espera_s=5, min_size=0, max_size=1)
    with pytest.raises(conexiones.SinConexion, match="no da conexion") as e:
        await p.fetchval("SELECT 1")
    assert isinstance(e.value, OSError) and not isinstance(e.value, TimeoutError) and e.value.__cause__ is not None
    assert isinstance(e.value, guardian.ERRORES_DE_BASE) and bot_servicio.causa(e.value) == "BASE"
    await p.close()
    with pytest.raises(asyncpg.InterfaceError):  # un pool cerrado sigue diciendo que esta cerrado
        await p.acquire()


async def test_el_pool_del_bot_tiene_los_dos_limites(monkeypatch):
    visto = {}

    async def abre(dsn, **kw):
        visto.update(kw)
        raise RuntimeError("basta")

    monkeypatch.setattr(conexiones, "abre", abre)
    with pytest.raises(RuntimeError, match="basta"):
        await bot_servicio.principal()
    assert visto["espera_s"] == conexiones.ESPERA_BOT_S and visto["command_timeout"] == conexiones.CONSULTA_BOT_S
    assert (visto["min_size"], visto["max_size"]) == (1, 4)


# ------------------------------------------------------------------------------------------- la API lo dice
@con_pg
async def test_healthz_y_las_rutas_con_y_sin_base(carpeta, pon):
    import httpx

    from app import api

    async with pc.Base(carpeta) as base, pc.servicio("api", base.dsn(), pon, espera_s=2) as (pool, _):
        cab = {"X-Internal-Token": "t"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app, raise_app_exceptions=False),
                                     base_url="http://localhost", headers=cab) as c:
            h = (await c.get("/api/healthz")).json()
            [fila] = [s for s in h["services"] if s["service"] == "api"]
            assert (fila["status"], fila["detail"]) == ("ok", "plazas del pool vivas: 4 de 4")
            filas = await base.pide("SELECT service FROM pipeline_heartbeat")
            assert [f["service"] for f in filas] == ["api"]  # ninguna fila nueva: el release anterior las juzga todas

            cogidas = [await pool.acquire() for _ in range(4)]  # ninguna plaza libre
            for ruta in ("/api/healthz", "/api/daily?symbol=BTC"):
                t0 = time.monotonic()
                r = await c.get(ruta)
                assert (r.status_code, list(r.json())) == (503, ["error"]) and 1.9 < time.monotonic() - t0 < 6
                assert r.json()["error"].endswith("plazas del pool vivas: 4 de 4") and "no da conexion" in r.json()["error"]
                assert r.headers["Cache-Control"] == "no-store"
            for x in cogidas:
                await pool.release(x)
            assert (await c.get("/api/healthz")).status_code == 200

            await base.para()
            r = await c.get("/api/healthz")
            assert r.status_code == 503 and "status" not in r.json() and "postgresql" not in r.text.lower()
            await base.arranca()
            assert (await c.get("/api/healthz")).status_code == 200


async def test_el_libro_vivo_rechaza_con_frase():
    dicho = []

    class WS:
        query_params: dict = {}

        async def send_denial_response(self, r):
            dicho.append((r.status_code, json.loads(r.body)))

    class Caido:
        def acquire(self):
            raise conexiones.SinConexion("la base no da conexion")

    cliente = type("Cliente", (), {})()
    libro_lectura.RELEVO.clientes.add(cliente)
    try:
        await libro_lectura._atiende(WS(), Caido(), "", cliente)
        assert cliente not in libro_lectura.RELEVO.clientes  # la plaza del alta se devuelve
    finally:
        libro_lectura.RELEVO.clientes.discard(cliente)
    [(codigo, cuerpo)] = dicho
    assert codigo == 503 and "la base no da conexion" in json.dumps(cuerpo)


# ------------------------------------------------------------------------------------------- parar
@con_pg
async def test_la_parada_corta_lo_que_la_base_no_contesta(carpeta):
    async with pc.Base(carpeta) as base:
        tubo = await pc.Tubo(f"{base.cl.raiz}/.s.PGSQL.{pc.PUERTO}", carpeta, 5600).abre()
        p = await conexiones.abre(base.dsn(carpeta, 5600), espera_s=20, min_size=1, max_size=4, command_timeout=30)
        cerrojo = await asyncpg.connect(base.dsn(carpeta, 5600))
        own = db.ServiceOwnership(cerrojo, "ws", 0, 1, 1)

        async def escribe():
            async with p.acquire() as c, c.transaction():
                await c.execute("SELECT pg_sleep(0.05)")
                await c.execute("SELECT pg_sleep(20)")

        tareas = [asyncio.create_task(escribe()) for _ in range(5)]  # la quinta espera plaza
        await asyncio.sleep(0.5)
        tubo.mudo = True
        t0 = time.monotonic()
        conexiones.empieza_la_parada(p, 1.0)
        conexiones.empieza_la_parada(p, 50.0)  # el primer plazo manda
        for t in tareas:
            t.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
        with pytest.raises((conexiones.SinConexion, asyncpg.InterfaceError)):  # el ultimo volcado ya no puede
            async with p.acquire() as c:
                await c.fetchval("SELECT 1")
        await p.close()
        assert 0.9 < time.monotonic() - t0 < 2.5
        t0 = time.monotonic()
        await own.close()
        assert time.monotonic() - t0 < db.CIERRE_CERROJO_S + 1 and cerrojo.is_closed()
        tubo.servidor.close()


@con_pg
async def test_un_bucle_que_anota_y_sigue_tambien_para(carpeta):
    """El molde de los escritores: `while True`, transaccion y `except Exception`. Con la red muda, deshacer falla con otro
    error; si tapara la cancelacion, el bucle seguiria y la parada, que espera a todas las tareas, no acabaria."""
    async with pc.Base(carpeta) as base:
        tubo = await pc.Tubo(f"{base.cl.raiz}/.s.PGSQL.{pc.PUERTO}", carpeta, 5600).abre()
        p = await conexiones.abre(base.dsn(carpeta, 5600), espera_s=20, min_size=1, max_size=4, command_timeout=30)
        anotados = []

        async def bucle(espera, en_transaccion):
            while True:
                try:
                    async with p.acquire(timeout=espera) as c:
                        if en_transaccion:
                            async with c.transaction():
                                await c.execute("SELECT pg_sleep(20)")
                        else:
                            await c.execute("SELECT pg_sleep(20)")
                except Exception as e:  # noqa: BLE001 - como los colectores
                    anotados.append(type(e).__name__)
                    await asyncio.sleep(0.05)

        # con 0,3 s de limite, devolver la conexion se rinde antes que el plazo; con 20, la corta el plazo
        tareas = [asyncio.create_task(bucle(s, t)) for s in (0.3, 20) for t in (True, False)]
        await asyncio.sleep(0.4)
        tubo.mudo = True
        conexiones.empieza_la_parada(p, 1.0)
        for t in tareas:
            t.cancel()
        hechas, vivas = await asyncio.wait(tareas, timeout=4)
        for t in vivas:
            t.cancel()
        assert not vivas and all(t.cancelled() for t in hechas) and anotados == []
        tubo.servidor.close()


@con_pg
async def test_la_parada_sana_no_corta_nada(carpeta):
    async with pc.Base(carpeta) as base:
        p = await conexiones.abre(base.dsn(), espera_s=20, min_size=1, max_size=2, command_timeout=30)
        conexiones.empieza_la_parada(p, 5.0)
        async with p.acquire() as c, c.transaction():
            await c.execute("INSERT INTO copia_pool1 VALUES (7, 'ultimo volcado')")
        t0 = time.monotonic()
        await p.close()
        assert time.monotonic() - t0 < 1
        assert len(await base.pide("SELECT 1 FROM copia_pool1 WHERE a=7")) == 1


# El colector entero, con las dos bolsas en un puerto cerrado de esta maquina: con las suyas salia a la red en cada pasada de la CI.
COLECTOR = """
import asyncio, app.ws_collector as w
w.BINANCE_STREAM_BASE = w.BYBIT_URL = "ws://127.0.0.1:1/"
asyncio.run(w.run())
"""


@con_pg
@pytest.mark.parametrize("dano", ["ninguno", "muda", "reinicio"])
async def test_un_colector_de_verdad_para_a_tiempo(carpeta, dano):
    """`app.ws_collector` entero, en un turno sin simbolos: escribe su latido, pierde la base y se le manda parar."""
    async with pc.Base(carpeta) as base:
        medio = Intermediario(f"{base.cl.raiz}/.s.PGSQL.{pc.PUERTO}")
        registro = carpeta / "ws.log"
        entorno = {**os.environ, "PG_HOST": "127.0.0.1", "PG_PORT": str(medio.puerto), "PG_DB": BD, "PG_USER": BD, "PG_SSLMODE": "disable",
                   "COLLECTOR_SHARD_INDEX": "3", "COLLECTOR_SHARD_COUNT": "4", "PYTHONDONTWRITEBYTECODE": "1", "API_KEY": "x"}
        with registro.open("w") as salida:
            p = subprocess.Popen([sys.executable, "-c", COLECTOR], cwd=RAIZ, stdout=salida, stderr=subprocess.STDOUT, env=entorno)
        try:
            for _ in range(300):
                if await base.pide("SELECT 1 FROM pipeline_heartbeat WHERE service LIKE 'ws%'"):
                    break
                assert p.poll() is None, registro.read_text()[-3000:]
                await asyncio.sleep(0.2)
            else:
                pytest.fail(registro.read_text()[-3000:])
            if dano == "muda":
                medio.modo = "mudo"
                await asyncio.sleep(6)  # flush_minute mira la base cada 5 s: queda una consulta sin respuesta
            t0 = time.monotonic()
            if dano == "reinicio":  # la sesion del cerrojo cae con la base: el proceso sale solo y systemd lo levanta, como hoy
                await base.reinicia("immediate")
            else:
                p.send_signal(signal.SIGTERM)
            await asyncio.to_thread(p.wait, 40)
            # con la base muda se agotan los dos plazos; el tope es el de systemd (TimeoutStopSec)
            assert time.monotonic() - t0 < (30 if dano == "muda" else 20), registro.read_text()[-3000:]
            assert (p.returncode == 0) == (dano != "reinicio"), registro.read_text()[-3000:]
        finally:
            p.kill()
            p.wait()
            medio.oye.close()
