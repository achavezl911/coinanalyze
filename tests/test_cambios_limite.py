"""T52-A · el limite de tiempo de la pasada (app/cambios_pasada.py, con_limite), con un pool y Postgres de verdad y un tubo entre los dos que
se queda mudo: la conexion sigue abierta y no contesta. Lo que se escribe va en tablas aparte, porque aqui si se confirma."""

from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app import cambios as k
from app import cambios_pasada as P
from tests.test_cambios_pasada import BTC, ETH, MIN, RUTA, cliente, filas, llano, planta_oi  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL is required")
LECTURA, FALLANDO = b"orderflow_orden_hecha", "la pasada que mira los cambios está fallando"


class Tubo:
    """Entre asyncpg y Postgres. Al pasar `al_ver`, una vez, enmudece esa conexion hasta que el cliente la cierre; con `todas`, tambien las
    demas y las que se abran, hasta que la prueba devuelva el habla."""

    def __init__(self, destino):
        self.destino, self.al_ver, self.todas, self.habla = destino, None, False, asyncio.Event()
        self.habla.set()
        self.tareas, self.salidas = set(), []

    async def une(self, r, w):
        r2, w2 = await (asyncio.open_unix_connection(self.destino) if isinstance(self.destino, str) else asyncio.open_connection(*self.destino))
        self.salidas += [w, w2]
        sorda = asyncio.Event()
        self.tareas |= {asyncio.create_task(self.sube(r, w2, sorda)), asyncio.create_task(self.baja(r2, w, sorda))}

    async def sube(self, origen, fin, sorda):
        try:
            while dato := await origen.read(65536):
                if self.al_ver is not None and self.al_ver in dato:
                    if self.al_ver == b"COMMIT":  # le llega a la base; lo que se pierde es la respuesta
                        sorda.set()
                        fin.write(dato)
                    self.al_ver = None
                    if self.todas:
                        self.habla.clear()
                    else:
                        sorda.set()
                await self.habla.wait()
                if not sorda.is_set():
                    fin.write(dato)
                    await fin.drain()
        except ConnectionError:
            pass
        finally:
            fin.close()

    async def baja(self, origen, fin, sorda):
        try:
            while dato := await origen.read(65536):
                await self.habla.wait()
                if not sorda.is_set():
                    fin.write(dato)
                    await fin.drain()
        except ConnectionError:
            pass
        finally:
            fin.close()

    def cierra(self):
        for t in self.tareas:
            t.cancel()
        for w in self.salidas:
            w.close()


@pytest.fixture
async def base():
    """La conexion de la prueba, sin tubo, con las tablas que toca la pasada en un esquema suyo."""
    c, esquema = await asyncpg.connect(os.environ["TEST_DATABASE_URL"]), f"t52a_{uuid.uuid4().hex[:12]}"
    try:
        await c.execute(f"CREATE SCHEMA {esquema}; SET timezone = 'UTC'; SET search_path = {esquema}, public")
        for tabla in ("cambio", "cambio_estado", "derivados_vivo"):
            await c.execute(f"CREATE TABLE {esquema}.{tabla} (LIKE public.{tabla} INCLUDING ALL)")
        yield c
    finally:
        await c.execute(f"DROP SCHEMA IF EXISTS {esquema} CASCADE")
        await c.close()


@pytest.fixture
async def por_tubo(base, monkeypatch):
    """(tubo, pool): el pool llega a la base por el tubo. Los limites, cortos; una moneda sana tarda aqui menos de un segundo."""
    for nombre, segundos in (("MONEDA_S", 5.0), ("APUNTA_S", 1.0), ("CORTE_S", 2.0)):
        monkeypatch.setattr(P, nombre, segundos)
    fin = datetime.fromtimestamp(datetime.now(UTC).timestamp() // 300 * 300, UTC) + 15 * MIN  # sigue llegando mientras corre la prueba
    for activo in ("BTC", "ETH"):
        await planta_oi(base, llano(salto=5), activo=activo, fin=fin)
    with tempfile.TemporaryDirectory(prefix="tubo") as carpeta:
        tubo = Tubo(base._addr)
        servidor = await asyncio.start_unix_server(tubo.une, f"{carpeta}/.s.PGSQL.5432")
        pool = await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], host=carpeta, port=5432, min_size=1, max_size=2, command_timeout=30,
                                         server_settings={"search_path": await base.fetchval("SHOW search_path"), "timezone": "UTC",
                                                          "statement_timeout": "20s", "lock_timeout": "3s"})
        try:
            yield tubo, pool
        finally:
            pool.terminate()
            servidor.close()
            tubo.cierra()


async def pasa(p, pool, symbols=(BTC, ETH)):
    """Una vuelta. Devuelve lo que tardo, y mira que no deje ni conexion ocupada ni tarea suya viva."""
    t = asyncio.get_running_loop().time()
    await p.vuelta_segura(pool, SimpleNamespace(SYMBOLS=symbols))
    assert pool.get_size() == pool.get_idle_size() and "cambios-moneda" not in {x.get_name() for x in asyncio.all_tasks()}
    return asyncio.get_running_loop().time() - t


async def suelta(c):
    """Espera a que el servidor cierre la sesion cortada: hasta entonces tiene el cerrojo de su moneda."""
    for _ in range(200):
        if await c.fetchval("SELECT pg_try_advisory_lock(hashtext('cambio:' || $1))", BTC):
            await c.execute("SELECT pg_advisory_unlock(hashtext('cambio:' || $1))", BTC)
            return
        await asyncio.sleep(0.05)
    raise AssertionError("la sesion cortada sigue con el cerrojo")


async def de_ahora(cliente, symbol):  # noqa: F811
    """Lo que la ruta dice que no se mira ahora mismo: (desde, motivo) -> las clases."""
    out = {}
    for x in (await cliente.get(RUTA, params={"symbol": symbol})).json()["sin_mirar"]:
        if x["hasta"] is None:
            out.setdefault((x["desde"], x["motivo"]), set()).add(x["clase"])
    return out


async def saltos(c):
    return [(f["symbol"], f["a"], f["version"]) for f in await filas(c, "salto_oi")]


@pytest.mark.parametrize("al_ver", [LECTURA, b"COMMIT"])
async def test_una_lectura_colgada_acaba_lo_dice_y_la_siguiente_sigue(por_tubo, base, cliente, caplog, al_ver):  # noqa: F811
    """BTC se queda sin respuesta, al leer o al confirmar: vence su limite, ETH se mira igual, y la vuelta siguiente deja a BTC como si nada."""
    tubo, pool = por_tubo
    tubo.al_ver, p = al_ver, P.Pasada()
    assert 5 <= await pasa(p, pool) < 11
    assert "no acabo en 5 s" in caplog.text and "cambios_colgada" not in caplog.text and set(p.monedas) == {ETH}
    llego = al_ver == b"COMMIT"  # la fila estaba escrita cuando se perdio la respuesta
    assert await saltos(base) == [(s, "sube", 1) for s in ((BTC, ETH) if llego else (ETH,))]
    desde, fallo = await base.fetchrow("SELECT fallo_desde, fallo FROM cambio_estado WHERE symbol = $1", BTC)
    assert fallo == "TimeoutError" and datetime.now(UTC) - desde < timedelta(seconds=30)
    dice = await de_ahora(cliente, BTC)
    assert set().union(*dice.values()) == set(k.CLASES) and "salto_oi" in dice[k.iso(int(desde.timestamp())), FALLANDO]
    assert FALLANDO not in {por for _, por in await de_ahora(cliente, ETH)}
    await suelta(base)
    assert await pasa(p, pool) < 5 and set(p.monedas) == {BTC, ETH}
    assert await saltos(base) == [(BTC, "sube", 1), (ETH, "sube", 1)]
    dice = await de_ahora(cliente, BTC)
    assert FALLANDO not in {por for _, por in dice} and "salto_oi" not in set().union(*dice.values())


async def test_con_toda_la_base_muda_la_vuelta_acaba_y_al_volver_sigue(por_tubo, base, caplog):
    """Ni leer ni apuntar que fallo: la vuelta acaba igual, y la otra tambien. Al volver la base, lo que falto entra una vez, y si vuelve a
    fallar se dice desde el primer fallo."""
    tubo, pool = por_tubo
    tubo.al_ver, tubo.todas, p = LECTURA, True, P.Pasada()
    antes = datetime.now(UTC)
    for _ in range(2):
        assert 6 <= await pasa(p, pool, (BTC,)) < 11
    assert "cambios_sin_apuntar_el_fallo" in caplog.text and "cambios_colgada" not in caplog.text
    assert await saltos(base) == [] and await base.fetchval("SELECT count(*) FROM cambio_estado") == 0
    assert timedelta(0) < p.fallos[BTC] - antes < timedelta(seconds=9)  # el de la primera vuelta, no el de la segunda
    tubo.habla.set()
    await suelta(base)
    assert await pasa(p, pool, (BTC,)) < 5
    assert await saltos(base) == [(BTC, "sube", 1)] and p.fallos == {}


async def test_sin_conexion_libre_tambien_acaba(por_tubo, base):
    """El limite cuenta desde que se pide la conexion: con el pool entero ocupado no se espera para siempre."""
    _, pool = por_tubo
    p = P.Pasada()
    async with pool.acquire(), pool.acquire():
        t = asyncio.get_running_loop().time()
        await p.vuelta_segura(pool, SimpleNamespace(SYMBOLS=(BTC,)))
        assert 6 <= asyncio.get_running_loop().time() - t < 9 and BTC in p.fallos
    assert await pasa(p, pool, (BTC,)) < 5 and await saltos(base) == [(BTC, "sube", 1)]


async def test_al_parar_el_servicio_se_suelta_en_el_acto(por_tubo, base):
    """Cancelar la vuelta (daily se para) con la base muda no espera al limite ni deja la conexion ocupada."""
    tubo, pool = por_tubo
    tubo.al_ver, tubo.todas = LECTURA, True
    t = asyncio.create_task(P.Pasada().vuelta_segura(pool, SimpleNamespace(SYMBOLS=(BTC,))))
    while tubo.habla.is_set():
        await asyncio.sleep(0.02)
    t.cancel()
    hechas, _ = await asyncio.wait({t}, timeout=2)
    assert hechas and t.cancelled() and pool.get_size() == pool.get_idle_size()
