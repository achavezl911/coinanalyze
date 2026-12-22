"""L35 (Z4-20) · la parada no pierde el lote que espera una conexion (app/rutas_marcadas.py).

La cancelacion cae antes, durante y despues de conseguir la conexion; en todos los casos cada llamada anotada acaba
escrita UNA vez o, si no se pudo, dicha en el log. Una transaccion que pudo confirmarse no se repite.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from reloj_fijo import RelojFijo

from app import rutas_marcadas as rm

RUTA, OTRA = "/api/baselines", "/api/" + "volatility"  # partida: K88 cuenta un literal como llamada
UNIDAD = Path(__file__).resolve().parents[1] / "deploy" / "systemd" / "coinalyze-api.service"


@pytest.fixture(autouse=True)
def contador(monkeypatch):
    monkeypatch.setattr(rm, "_cuenta", {})
    monkeypatch.setattr(rm, "VOLCADO_CADA_S", 0)


@pytest.fixture
async def pool():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    p = await asyncpg.create_pool(dsn, min_size=1, max_size=3)
    await p.execute("DELETE FROM rutas_marcadas_uso")
    yield p
    await p.execute("DELETE FROM rutas_marcadas_uso")
    await p.close()


async def escritas(pool) -> int:
    return int(await pool.fetchval("SELECT coalesce(sum(llamadas),0) FROM rutas_marcadas_uso"))


class Compuerta:
    """Un pool cuya conexion no llega hasta abrir `paso`."""

    def __init__(self, pool):
        self._pool, self.pedida, self.paso = pool, asyncio.Event(), asyncio.Event()

    @asynccontextmanager
    async def acquire(self):
        self.pedida.set()
        await self.paso.wait()
        async with self._pool.acquire() as conn:
            yield conn


class ConexionFalsa:
    """Apunta los volcados; `cuelga` dice donde se para hasta `suelta`: 'envio', 'commit' o en ningun sitio."""

    def __init__(self, cuelga=None):
        self.cuelga, self.enviados, self.confirmados = cuelga, [], []
        self.en_ello, self.suelta = asyncio.Event(), asyncio.Event()

    async def _quiza(self, donde):
        if self.cuelga == donde:
            self.en_ello.set()
            await self.suelta.wait()

    @asynccontextmanager
    async def transaction(self):
        antes = len(self.enviados)
        yield
        await self._quiza("commit")
        self.confirmados += self.enviados[antes:]

    async def executemany(self, _sql, filas):
        await self._quiza("envio")
        self.enviados.append(list(filas))

    @asynccontextmanager
    async def acquire(self):
        yield self


async def para(tarea, tope: float = 5.0) -> float:
    """Lo que hace la parada de app/api.py: cancelar y esperar. Devuelve lo que tardo."""
    t = time.monotonic()
    tarea.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(tarea, tope)
    return time.monotonic() - t


def avisos(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == rm.__name__]


# ---- antes ----------------------------------------------------------------------------------------------------------
async def test_antes_cancelada_mientras_duerme_escribe_lo_contado(pool, monkeypatch):
    monkeypatch.setattr(rm, "VOLCADO_CADA_S", 60)
    tarea = asyncio.create_task(rm.vigila(pool))
    await asyncio.sleep(0.01)
    for _ in range(3):
        rm.anota(RUTA, "curl/8")
    await para(tarea)
    assert await escritas(pool) == 3 and rm._cuenta == {}


async def test_antes_sin_nada_contado_no_pide_conexion(monkeypatch):
    monkeypatch.setattr(rm, "VOLCADO_CADA_S", 60)
    tarea = asyncio.create_task(rm.vigila(SimpleNamespace(acquire=lambda: pytest.fail("no habia nada que volcar"))))
    await asyncio.sleep(0.01)
    await para(tarea)


# ---- durante --------------------------------------------------------------------------------------------------------
async def test_durante_la_espera_de_conexion_no_se_pierde_ni_se_repite(pool):
    c = Compuerta(pool)
    rm.anota(RUTA, "Mozilla/5.0")
    tarea = asyncio.create_task(rm.vigila(c))
    await asyncio.wait_for(c.pedida.wait(), 2)
    rm.anota(RUTA, "Mozilla/5.0")  # la misma clave y otra, con el lote ya fuera del contador
    rm.anota(OTRA, None)
    tarea.cancel()
    await asyncio.sleep(0.05)
    assert not tarea.done()  # la parada espera al volcado en curso
    c.paso.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(tarea, 5)
    assert await escritas(pool) == 3 and rm._cuenta == {}


async def test_durante_la_conexion_no_llega_la_espera_tiene_tope_y_se_dice(monkeypatch, caplog):
    monkeypatch.setattr(rm, "PARADA_S", 0.2)
    c = Compuerta(None)
    rm.anota(RUTA, "curl/8")
    tarea = asyncio.create_task(rm.vigila(c))
    await asyncio.wait_for(c.pedida.wait(), 2)
    rm.anota(OTRA, "curl/8")
    with caplog.at_level(logging.WARNING, logger=rm.__name__):
        tardo = await para(tarea)
    assert 0.15 <= tardo < 0.2 + rm.CORTE_S
    (aviso,) = avisos(caplog)
    assert aviso.startswith("rutas_marcadas: volcado perdido (2 llamadas en 2 filas)") and "0.2 s" in aviso


@pytest.mark.parametrize(("llega", "escritas_"), [(0.2, 1), (0.6, 0)], ids=["justo_antes", "justo_despues"])
async def test_borde_la_conexion_llega_a_un_lado_u_otro_del_tope(llega, escritas_, pool, monkeypatch, caplog):
    monkeypatch.setattr(rm, "PARADA_S", 0.4)
    c = Compuerta(pool)
    rm.anota(RUTA, "curl/8")
    tarea = asyncio.create_task(rm.vigila(c))
    await asyncio.wait_for(c.pedida.wait(), 2)
    asyncio.get_running_loop().call_later(llega, c.paso.set)
    await para(tarea)
    await asyncio.sleep(max(0.0, llega - 0.4) + 0.1)  # tampoco escribe tarde lo que ya se dio por perdido
    assert await escritas(pool) == escritas_
    assert [("perdido" in a) for a in avisos(caplog)] == [True] * (1 - escritas_)


@pytest.mark.parametrize("salto", [1, -2], ids=["reloj_adelante", "reloj_atras"])
async def test_vuelca_cancelado_esperando_conexion_devuelve_el_lote_sumado(pool, monkeypatch, salto):
    """El lote que vuelve conserva el primer y el ultimo instante, tambien si el reloj retrocede mientras espera. El reloj de
    la prueba avanza (a mediodia: el dia va en la clave de la cuenta); parado, los dos instantes serian el mismo."""
    reloj = RelojFijo(monkeypatch, datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0))
    c, t = Compuerta(pool), reloj.instante
    rm.anota(RUTA, "curl/8")
    reloj.avanza(1)
    rm.anota(RUTA, "curl/8")
    (clave, cuenta), = rm._cuenta.items()
    assert cuenta == [2, t, reloj.instante]
    volcado = asyncio.create_task(rm.vuelca(c))
    await asyncio.wait_for(c.pedida.wait(), 2)
    reloj.avanza(salto)
    rm.anota(RUTA, "curl/8")
    primera, ultima = min(t, reloj.instante), max(t + timedelta(seconds=1), reloj.instante)
    assert len({t, t + timedelta(seconds=1), reloj.instante}) == 3
    await para(volcado)
    assert rm._cuenta == {clave: [3, primera, ultima]}
    assert await rm.vuelca(pool) == 3 and await escritas(pool) == 3
    assert await rm.vuelca(pool) == 0 and await escritas(pool) == 3
    assert tuple(await pool.fetchrow("SELECT primera_ts, ultima_ts FROM rutas_marcadas_uso")) == (primera, ultima)


# ---- despues ---------------------------------------------------------------------------------------------------------
@pytest.mark.usefixtures("reloj")  # dos dias son dos filas: la segunda no esperaria el candado de la primera
async def test_despues_con_las_filas_esperando_un_candado_se_escribe_una_vez(pool):
    rm.anota(RUTA, "curl/8")
    assert await rm.vuelca(pool) == 1
    rm.anota(RUTA, "curl/8")
    async with pool.acquire() as otro:
        tr = otro.transaction()
        await tr.start()
        await otro.execute("UPDATE rutas_marcadas_uso SET llamadas = llamadas")  # la fila, tomada por otro proceso
        tarea = asyncio.create_task(rm.vigila(pool))
        await asyncio.sleep(0.2)
        tarea.cancel()
        await asyncio.sleep(0.2)
        assert not tarea.done()
        await tr.commit()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(tarea, 5)
    assert await escritas(pool) == 2


@pytest.mark.usefixtures("reloj")  # lo mismo: con el dia cambiado no habria nada que cortar
async def test_despues_cortado_antes_del_commit_se_deshace_y_vuelve(pool):
    rm.anota(RUTA, "curl/8")
    assert await rm.vuelca(pool) == 1
    rm.anota(RUTA, "curl/8")
    async with pool.acquire() as otro:
        tr = otro.transaction()
        await tr.start()
        await otro.execute("UPDATE rutas_marcadas_uso SET llamadas = llamadas")
        volcado = asyncio.create_task(rm.vuelca(pool))
        await asyncio.sleep(0.2)
        await para(volcado)
        await tr.commit()
    assert [v[0] for v in rm._cuenta.values()] == [1] and await escritas(pool) == 1
    assert await rm.vuelca(pool) == 1 and await escritas(pool) == 2


@pytest.mark.parametrize("donde", ["envio", "commit"])
async def test_despues_la_parada_deja_acabar_el_volcado_en_curso(donde, caplog):
    """Ni lo corta ni lo empieza otra vez: un solo envio, confirmado, y nada que avisar."""
    con = ConexionFalsa(donde)
    rm.anota(RUTA, "curl/8")
    tarea = asyncio.create_task(rm.vigila(con))
    await asyncio.wait_for(con.en_ello.wait(), 2)
    asyncio.get_running_loop().call_later(0.05, con.suelta.set)
    await para(tarea)
    assert len(con.enviados) == len(con.confirmados) == 1 and avisos(caplog) == []


async def test_despues_con_el_commit_pedido_no_se_repite(monkeypatch, caplog):
    monkeypatch.setattr(rm, "PARADA_S", 0.1)
    con = ConexionFalsa("commit")
    rm.anota(RUTA, "curl/8")
    tarea = asyncio.create_task(rm.vigila(con))
    await asyncio.wait_for(con.en_ello.wait(), 2)
    with caplog.at_level(logging.WARNING, logger=rm.__name__):
        await para(tarea)
    assert len(con.enviados) == 1 and rm._cuenta == {}
    (aviso,) = avisos(caplog)
    assert "no se sabe si quedo escrito y no se repite" in aviso and "1 llamadas" in aviso


async def test_despues_confirmado_la_parada_no_lo_vuelve_a_mandar(monkeypatch):
    con = ConexionFalsa()
    rm.anota(RUTA, "curl/8")
    tarea = asyncio.create_task(rm.vigila(con))
    while not con.confirmados:
        await asyncio.sleep(0)
    await para(tarea)
    assert len(con.enviados) == len(con.confirmados) == 1


async def test_repetidos_muchos_volcados_y_una_parada_en_cualquier_punto(pool, monkeypatch):
    """La suma escrita es la anotada, caiga la cancelacion donde caiga."""
    monkeypatch.setattr(rm, "VOLCADO_CADA_S", 0.001)
    anotadas = 0
    for vuelta in range(25):
        tarea = asyncio.create_task(rm.vigila(pool))
        for k in range(20):
            rm.anota((RUTA, OTRA)[k % 2], "curl/8")
            anotadas += 1
            await asyncio.sleep(0.0003 * (vuelta % 7))
        await para(tarea)
    assert await escritas(pool) == anotadas and rm._cuenta == {}


def test_el_tope_cabe_en_la_parada_del_servicio():
    texto = UNIDAD.read_text(encoding="utf-8")
    gracia = int(re.search(r"--timeout-graceful-shutdown (\d+)", texto)[1])
    corte = int(re.search(r"^TimeoutStopSec=(\d+)s$", texto, re.M)[1])
    assert (rm.PARADA_S, rm.CORTE_S) == (5.0, 1.0) and corte - gracia > rm.PARADA_S + rm.CORTE_S
