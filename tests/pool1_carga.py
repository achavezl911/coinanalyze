"""POOL-1 · la carga de tests/test_pool1_ranuras.py: un Postgres propio, tres servicios (la API entera, el colector ws y el bot)
sobre su pool de verdad, y las cuatro formas de quedarse sin base. No es una prueba: `python tests/pool1_carga.py 20` corre las
360 rondas (3 servicios x 6 momentos x 20) y despues los reinicios y la fuga de conexiones.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import random
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app import api, conexiones, db, ws_collector  # noqa: E402
from app.bot.servicio import Bot  # noqa: E402
from tools.banco_carga.banco import BD, Cluster  # noqa: E402

PUERTO = 5599
SERVICIOS = ("api", "ws", "bot")
MOMENTOS = ("consulta", "transaccion", "copy", "acquire", "reset", "clavadas")
ESTADOS = ("transaccion", "consulta", "ociosa")  # en los que el momento «clavadas» tiene una sesion de cada cuando llega el corte
TOPE_S = 30.0  # nadie sigue colgado pasado esto
RUTAS = ("/api/healthz", "/api/ohlcv?symbol=BTC", "/api/daily?symbol=BTC", "/api/cvd?symbol=BTC", "/api/scalp/liquidations?symbol=BTC")


class Tubo:
    """Un proxy de socket unix a socket unix. `mudo`: se traga lo que llega por los dos lados y no cierra nada."""

    def __init__(self, destino: str, carpeta: Path, puerto: int) -> None:
        self.destino, self.ruta, self.puerto, self.mudo = destino, carpeta / f".s.PGSQL.{puerto}", puerto, False

    async def abre(self) -> Tubo:
        self.servidor = await asyncio.start_unix_server(self._uno, str(self.ruta))
        return self

    async def _uno(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        if self.mudo:
            with contextlib.suppress(Exception):
                await r.read()
            return
        r2, w2 = await asyncio.open_unix_connection(self.destino)

        async def pasa(de, a) -> None:
            with contextlib.suppress(Exception):
                while datos := await de.read(65536):
                    if not self.mudo:
                        a.write(datos)
                        await a.drain()
            with contextlib.suppress(Exception):
                a.close()

        await asyncio.gather(pasa(r, w2), pasa(r2, w))


class Base:
    """El cluster del banco de carga con el esquema puesto, y como se le hace dano."""

    def __init__(self, padre: Path) -> None:
        self.cl = Cluster(padre, PUERTO)

    async def __aenter__(self) -> Base:
        await asyncio.to_thread(self.cl.arranca)
        pool = await self.cl.prepara()
        await pool.execute("CREATE UNLOGGED TABLE copia_pool1(a int, b text)")
        await pool.close()
        return self

    async def __aexit__(self, *_: object) -> None:
        await asyncio.to_thread(self.cl.para)

    def dsn(self, host: Path | None = None, puerto: int = PUERTO) -> str:
        return f"postgresql://{BD}@/{BD}?host={host or self.cl.raiz}&port={puerto}"

    async def pide(self, sql: str, *args: object):
        c = await asyncpg.connect(self.dsn(), timeout=TOPE_S)  # quien mira no es lo que se prueba: con la maquina llena, 5 s no bastan
        try:
            return await c.fetch(sql, *args)
        finally:
            await c.close()

    async def corta(self, nombre: str) -> collections.Counter:
        """Cierra las sesiones de ese pool y dice en que estaba cada una."""
        filas = await self.pide(
            "SELECT CASE WHEN state='idle in transaction' THEN 'transaccion' WHEN query ILIKE 'COPY%' THEN 'copy' "
            "WHEN state='active' THEN 'consulta' ELSE 'ociosa' END AS en, pg_terminate_backend(pid) "
            "FROM pg_stat_activity WHERE application_name=$1", nombre)
        return collections.Counter(f["en"] for f in filas)

    async def conexiones(self, nombre: str) -> int:
        return (await self.pide("SELECT count(*) AS n FROM pg_stat_activity WHERE application_name=$1", nombre))[0]["n"]

    async def quedan(self, nombre: str, tope: int = 0, plazo_s: float = 2.0) -> int:
        """Cuantas sesiones pasan de `tope` cuando acaba el plazo. Postgres tarda en despedir a la que se corta (26 ms lo mas
        medido, con el servidor cargado): se mira hasta que se van, y la que siga alli a los `plazo_s` es una fuga."""
        hasta = time.monotonic() + plazo_s
        while (sobran := max(0, await self.conexiones(nombre) - tope)) and time.monotonic() < hasta:
            await asyncio.sleep(0.01)
        return sobran

    async def _ctl(self, *args: str) -> None:
        await asyncio.to_thread(self.cl._pg, "pg_ctl", "-D", str(self.cl.datos), "-l", str(self.cl.raiz / "pg.log"), "-w", *args)

    async def reinicia(self, modo: str = "fast") -> None:
        await self._ctl("-m", modo, "restart")

    async def para(self, modo: str = "fast") -> None:
        await self._ctl("-m", modo, "stop")

    async def arranca(self) -> None:
        await self._ctl("start")


@contextlib.asynccontextmanager
async def servicio(quien: str, dsn: str, pon=setattr, **pool_kw):
    """(pool, [funciones de una vuelta de trabajo normal]) de ese servicio. `pon`: monkeypatch.setattr en las pruebas."""
    nombre = f"pool1-{quien}"
    espera = {"api": conexiones.ESPERA_API_S, "ws": conexiones.ESPERA_COLECTOR_S, "bot": conexiones.ESPERA_BOT_S}[quien]
    if quien == "bot" or pool_kw:
        kw = {"espera_s": espera, "command_timeout": conexiones.CONSULTA_BOT_S if quien == "bot" else 30, **pool_kw}
        pool = await conexiones.abre(dsn, min_size=1, max_size=4, server_settings={"application_name": nombre}, **kw)
    else:
        pool = await db.create_pool(SimpleNamespace(pg_dsn=dsn, PG_DB=BD, PG_POOL_MIN=1, PG_POOL_MAX=4),
                                    application_name=nombre, espera_s=espera)
    try:
        if quien == "api":
            pon(api.app.state, "pool", pool)
            pon(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app, raise_app_exceptions=False),
                                         base_url="http://localhost", headers={"X-Internal-Token": "t"}, timeout=120) as c:
                yield pool, [lambda r=r: pide(c, r) for r in RUTAS]
        elif quien == "ws":
            minuto = int(time.time()) // 60 * 60 - 120
            foto = [(("BTC", v, minuto), ws_collector.Bucket(buy_vol_usd=5.0, trade_count=3)) for v in ("binance", "bybit")]
            pon(ws_collector, "STORE", SimpleNamespace(ack_minute=_nada))

            async def escribe() -> str:
                return "escrito" if await ws_collector._write_minute(pool, None, foto) else "retenido"

            async def mira() -> str:
                return "contesta" if await ws_collector._base_contesta(pool) else "no contesta"
            yield pool, [escribe, mira, escribe]
        else:
            bot = Bot({}, pool, None)

            async def reserva() -> str:
                async with bot._reserva_cierre("BTCUSDT:Buy:1") as c:
                    await c.fetchval("SELECT count(*) FROM bot_evaluacion")
                return "reserva"

            async def late() -> str:
                await bot.latido()
                return "latido"
            yield pool, [reserva, late, bot.alertas_24h]
    finally:
        pool.terminate()


async def _nada(*_: object) -> None:
    return None


async def pide(c: httpx.AsyncClient, ruta: str) -> str:
    r = await c.get(ruta)
    if r.status_code == 503:
        assert "no da conexion" in r.json()["error"], r.text
    return str(r.status_code)


def _del_momento(momento: str, pool: conexiones.Pool, g: random.Random):
    async def copia() -> str:
        async with pool.acquire() as c:
            await c.copy_records_to_table("copia_pool1", records=[(i, "x" * 200) for i in range(400)])
        return "copy"

    async def transaccion() -> str:
        async with pool.acquire() as c, c.transaction():
            for _ in range(20):
                await c.fetchval("SELECT 1")
                await asyncio.sleep(0)
        return "transaccion"

    async def coge() -> str:
        async with pool.acquire():
            pass
        await asyncio.sleep(g.random() / 200)
        return "acquire"

    async def suelta() -> str:
        async with pool.acquire() as c:
            await c.execute("SET work_mem='1MB'")
        return "reset"

    async def consulta() -> str:
        async with pool.acquire() as c:
            await c.fetchval("SELECT count(*) FROM pg_class")
        return "consulta"

    return {"copy": copia, "transaccion": transaccion, "acquire": coge, "reset": suelta, "consulta": consulta}[momento]


class Clavadas:
    """Tres plazas quietas a proposito hasta que las corten, una en cada estado de ESTADOS: con la transaccion abierta y nada en
    curso, con una consulta que espera un cerrojo que tiene otra sesion, y tomada sin pedir nada. Son funciones de carga() como
    las demas: despues del corte dan vueltas normales, y la que no vuelva cuenta como colgada."""

    VISTAS = ("SELECT count(*) FILTER (WHERE pid=$1 AND state='idle in transaction') "
              "+ count(*) FILTER (WHERE pid=$2 AND state='active' AND wait_event_type='Lock') "
              "+ count(*) FILTER (WHERE pid=$3 AND state='idle') AS n FROM pg_stat_activity")

    def __init__(self, base: Base, pool: conexiones.Pool) -> None:
        self.base, self.pool, self.suelta, self.pids = base, pool, asyncio.Event(), {}

    async def __aenter__(self) -> Clavadas:
        self.otra = await asyncpg.connect(self.base.dsn(), timeout=TOPE_S)
        await self.otra.execute("SELECT pg_advisory_lock(1)")
        return self

    async def __aexit__(self, *_: object) -> None:
        self.suelta.set()
        await self.otra.close()  # y con ella su cerrojo

    async def transaccion(self) -> str:
        async with self.pool.acquire() as c, c.transaction():
            await c.fetchval("SELECT 1")
            self.pids["transaccion"] = c.get_server_pid()
            await self.suelta.wait()
        return "clavada"

    async def consulta(self) -> str:
        async with self.pool.acquire() as c:
            await c.execute("SET lock_timeout=0")  # el pool pone 3 s
            self.pids["consulta"] = c.get_server_pid()
            await c.execute("SELECT pg_advisory_xact_lock(1)")
        return "clavada"

    async def ociosa(self) -> str:
        async with self.pool.acquire() as c:
            await c.fetchval("SELECT 1")
            self.pids["ociosa"] = c.get_server_pid()
            await self.suelta.wait()
        return "clavada"

    async def en_su_sitio(self) -> None:
        """Vuelve cuando Postgres ve a las tres como se dice; desde ahi no se mueven solas."""
        async with asyncio.timeout(TOPE_S):
            while len(self.pids) < 3 or await self.otra.fetchval(self.VISTAS, *(self.pids[e] for e in ESTADOS)) < 3:
                await asyncio.sleep(0.005)


@contextlib.asynccontextmanager
async def carga(fs: list, cuenta: collections.Counter, copias: int = 1):
    """Cada funcion da vueltas en su tarea; un fallo se cuenta y se sigue, como los bucles de los servicios. Al salir espera a
    que la vuelta de cada una acabe: la que siga a los TOPE_S esta colgada."""
    parar = asyncio.Event()

    async def bucle(f) -> None:
        while not parar.is_set():
            try:
                cuenta[str(await f())[:12]] += 1
            except AssertionError:
                raise
            except Exception as e:  # noqa: BLE001 - los servicios hacen lo mismo: lo anotan y siguen
                cuenta[type(e).__name__] += 1
                await asyncio.sleep(0.005)
            await asyncio.sleep(0)

    tareas = [asyncio.create_task(bucle(f)) for f in fs for _ in range(copias)]
    try:
        yield
    finally:
        parar.set()
        hechas, colgadas = await asyncio.wait(tareas, timeout=TOPE_S)
        cuenta["colgadas"] += len(colgadas)
        for t in colgadas:
            t.cancel()
    for t in hechas:
        t.result()


async def entero(pool: conexiones.Pool) -> bool:
    """El pool vuelve a dar todas sus plazas A LA VEZ, y cada una contesta."""
    async with asyncio.timeout(TOPE_S):
        cs = [await pool.acquire() for _ in range(pool.get_max_size())]
        try:
            await asyncio.gather(*(c.fetchval("SELECT 1") for c in cs))
        finally:
            for c in cs:
                await pool.release(c)
    return pool.plazas() == (pool.get_max_size(),) * 2


async def rondas(base: Base, quien: str, momento: str, n: int, semilla: int = 1, pon=setattr) -> dict:
    """n rondas: la carga normal del servicio mas la del momento, y a mitad se cierran sus sesiones: en los cinco primeros momentos
    donde las pille; en «clavadas», cuando hay una en cada estado."""
    g = random.Random(f"{quien}{momento}{semilla}")
    cuenta, en, mal, sobran = collections.Counter(), collections.Counter(), 0, 0
    async with servicio(quien, base.dsn(), pon) as (pool, fs):
        for _ in range(n):
            if momento == "clavadas":
                tres = Clavadas(base, pool)
                async with carga([*fs, tres.transaccion, tres.consulta, tres.ociosa], cuenta), tres:
                    await tres.en_su_sitio()
                    en += await base.corta(f"pool1-{quien}")
            else:
                async with carga([*fs, *[_del_momento(momento, pool, g)] * 4], cuenta):
                    await asyncio.sleep(0.01 + 0.05 * g.random())
                    en += await base.corta(f"pool1-{quien}")
                    await asyncio.sleep(0.02)
            mal += not await entero(pool)
            sobran = max(sobran, await base.quedan(f"pool1-{quien}", tope=4))
    return {"rondas": n, "colgadas": cuenta.pop("colgadas"), "incompleto": mal, "de_mas": sobran, "cortadas_en": dict(en),
            "salidas": dict(cuenta)}


async def _principal(n: int) -> None:
    padre = Path(tempfile.mkdtemp(prefix="pool1-", dir=Path.home()))
    async with Base(padre) as base:
        print("asyncpg", asyncpg.__version__, datetime.now(UTC).isoformat())
        for quien in SERVICIOS:
            for momento in MOMENTOS:
                print(quien, momento, await rondas(base, quien, momento, n), flush=True)
        for quien in SERVICIOS:  # cinco reinicios de verdad con la carga puesta
            cuenta: collections.Counter = collections.Counter()
            async with servicio(quien, base.dsn()) as (pool, fs):
                async with carga(fs, cuenta, copias=2):
                    for modo in ("fast", "immediate", "fast", "immediate", "fast"):
                        await asyncio.sleep(0.3)
                        await base.reinicia(modo)
                print("5 reinicios", quien, "entero:", await entero(pool), dict(cuenta), flush=True)
        r = await rondas(base, "ws", "transaccion", 1000, semilla=2)
        print("1000 rondas:", r, "sesiones al cerrar:", await base.quedan("pool1-ws"))
    padre.rmdir()


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    asyncio.run(_principal(int(sys.argv[1])))
