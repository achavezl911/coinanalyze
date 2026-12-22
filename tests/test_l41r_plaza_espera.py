"""L41-R (resto de L36) · la plaza del libro vivo mientras se espera a la base: ESPERA_BASE_S como mucho, y el cliente que se va
esperando la devuelve en el acto. Los bordes de tiempo, con un reloj virtual; lo demas, con uvicorn y asyncpg de verdad."""

from __future__ import annotations

import asyncio
import json
import os
import random
import selectors
from contextlib import asynccontextmanager
from decimal import Decimal

import asyncpg
import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute

from app import libro_lectura as lec

TOPE = lec.TOPE_CLIENTES
SIN_PLAZA = f"ya hay {TOPE} clientes del libro vivo"
SIN_BASE = "la base no contesto en 5 s: el libro vivo no se pudo abrir"


def corre(prueba) -> None:
    """Corre prueba() en un bucle cuyo reloj salta al siguiente plazo en vez de esperarlo."""
    reloj = [0.0]

    class Selector(selectors.DefaultSelector):
        def select(self, timeout=None):
            listos = super().select(0)
            assert listos or timeout is not None, "nada pendiente y nadie termina: una espera sin limite"
            reloj[0] += timeout or 0
            return listos

    def bucle():
        b = asyncio.SelectorEventLoop(Selector())
        b.time = lambda: reloj[0]
        return b
    with asyncio.Runner(loop_factory=bucle) as r:
        r.run(prueba())


@pytest.fixture
def relevo(monkeypatch):
    r = lec.Relevo()
    monkeypatch.setattr(r, "arranca", lambda _dsn: None)
    monkeypatch.setattr(lec, "RELEVO", r)

    async def pasos(_conn):
        return {"BTC": Decimal(1)}
    monkeypatch.setattr(lec, "pasos", pasos)
    return r


class Pool:
    """Da la conexion a los `tarda` segundos (None: nunca). `esperan`: cuantos siguen en la cola."""

    def __init__(self, tarda: float | None = None, falla: Exception | None = None):
        self.tarda, self.falla, self.esperan = tarda, falla, 0

    @asynccontextmanager
    async def acquire(self):
        self.esperan += 1
        try:
            await (asyncio.sleep(self.tarda) if self.tarda is not None else asyncio.Event().wait())
        finally:
            self.esperan -= 1
        if self.falla:
            raise self.falla
        yield None


class Ws:
    """Un websocket de mentira: dice a que hora le contestan; `corta()` es el cliente que se va."""

    def __init__(self, symbol: str = "BTC", rechazo_lento: float = 0):
        self.query_params, self.lento = {"symbol": symbol}, rechazo_lento
        self.cola: asyncio.Queue = asyncio.Queue()
        self.cola.put_nowait({"type": "websocket.connect"})
        self.dentro = self.rechazo = None

    def corta(self):
        self.cola.put_nowait({"type": "websocket.disconnect", "code": 1006})

    async def receive(self):
        return await self.cola.get()

    async def accept(self):
        self.dentro = asyncio.get_running_loop().time()

    async def send_denial_response(self, r):
        self.rechazo = (round(asyncio.get_running_loop().time(), 3), r.status_code, json.loads(r.body)["detail"])
        await asyncio.sleep(self.lento)

    async def send_json(self, _d):
        while (await self.receive())["type"] != "websocket.disconnect":
            pass
        raise lec.WebSocketDisconnect()


def alta(ws, pool):
    return asyncio.create_task(lec.vivo(ws, pool, "", None))


def test_el_limite_es_de_cinco_segundos():
    assert lec.ESPERA_BASE_S == 5.0


@pytest.mark.parametrize(("tarda", "entra"), [(0, True), (0.05, True), (0.5, True), (4.999, True), (5.001, False), (25, False),
                                               (None, False)])
def test_borde_de_los_cinco_segundos(relevo, tarda, entra):
    async def prueba():
        ws, pool = Ws(), Pool(tarda)
        tarea = alta(ws, pool)
        await asyncio.sleep(min(tarda or 0, 4.9) / 2)
        assert len(relevo.clientes) == 1
        await asyncio.sleep(6)
        if entra:
            assert ws.dentro == pytest.approx(tarda, abs=1e-6) and ws.rechazo is None and len(relevo.clientes) == 1
            ws.corta()
        else:
            assert ws.dentro is None and ws.rechazo == (5.0, 503, SIN_BASE)
        await tarea
        assert not relevo.clientes and pool.esperan == 0
    corre(prueba)


def test_la_plaza_se_devuelve_antes_de_que_acabe_el_rechazo(relevo):
    async def prueba():
        tarea = alta(Ws(rechazo_lento=60), Pool())
        await asyncio.sleep(4.99)
        assert len(relevo.clientes) == 1
        await asyncio.sleep(0.02)
        assert not relevo.clientes and not tarea.done()
        await tarea
    corre(prueba)


def test_cuarenta_a_la_vez_con_el_pool_parado(relevo):
    async def prueba():
        pool, wss = Pool(), [Ws() for _ in range(40)]
        tareas = [alta(w, pool) for w in wss]
        await asyncio.sleep(4.99)
        assert len(relevo.clientes) == TOPE and pool.esperan == 40 and not any(w.rechazo for w in wss)
        await asyncio.gather(*tareas)
        assert [w.rechazo for w in wss] == [(5.0, 503, SIN_BASE)] * TOPE + [(5.0, 503, SIN_PLAZA)] * (40 - TOPE)
        assert not relevo.clientes and pool.esperan == 0
        # y el libro sigue abriendose
        ws = Ws()
        tarea = alta(ws, Pool(0))
        await asyncio.sleep(1)
        assert ws.dentro is not None and len(relevo.clientes) == 1
        ws.corta()
        await tarea
    corre(prueba)


@pytest.mark.parametrize("cuando", [0, 0.05, 0.1, 0.101, 1, 4.999])
def test_quien_se_va_esperando_deja_su_plaza_a_otro(relevo, cuando):
    """Diez se van con el pool parado: como mucho AVISO_IDA_S despues ya no tienen plaza, y no se les contesta nada."""
    async def prueba():
        pool, wss = Pool(), [Ws() for _ in range(TOPE)]
        tareas = [alta(w, pool) for w in wss]
        await asyncio.sleep(cuando)
        assert len(relevo.clientes) == TOPE
        for w in wss:
            w.corta()
        await asyncio.sleep(max(lec.AVISO_IDA_S - cuando, 0) + 0.0005)
        assert not relevo.clientes
        ws = Ws()
        otro = alta(ws, Pool(0.5))
        await asyncio.sleep(0.6)
        assert ws.dentro is not None and pool.esperan == 0
        ws.corta()
        await asyncio.gather(*tareas, otro)
        assert all(w.rechazo is None and w.dentro is None for w in wss)
    corre(prueba)


def test_los_parametros_malos_y_un_fallo_de_la_base_salen_como_salian(relevo):
    async def prueba():
        for tarda in (0, 2):
            ws = Ws("DOGE")
            await alta(ws, Pool(tarda))
            assert ws.rechazo[1] == 422 and not relevo.clientes
            for fallo in (OSError("sin base"), TimeoutError("la conexion")):
                ws = Ws()
                with pytest.raises(type(fallo)):
                    await alta(ws, Pool(tarda, fallo))
                assert ws.rechazo is None and not relevo.clientes
    corre(prueba)


def test_una_cancelacion_esperando_devuelve_la_plaza_y_suelta_la_cola(relevo):
    async def prueba():
        for cuando in (0.05, 3):
            pool = Pool()
            tarea = alta(Ws(), pool)
            await asyncio.sleep(cuando)
            assert len(relevo.clientes) == 1
            tarea.cancel()
            with pytest.raises(asyncio.CancelledError):
                await tarea
            assert not relevo.clientes
            await asyncio.sleep(0.001)
            assert pool.esperan == 0
    corre(prueba)


@pytest.mark.parametrize("semilla", range(10))
def test_altas_idas_y_paradas_del_pool_al_azar(relevo, semilla):
    """Nunca mas del tope, ninguna plaza guarda mas de ESPERA_BASE_S sin entrar, y al final ninguna."""
    async def prueba():
        azar, tareas, wss = random.Random(semilla), [], []

        async def uno():
            await asyncio.sleep(azar.random() * 20)
            ws = Ws()
            wss.append(ws)
            tareas.append(alta(ws, Pool(azar.choice([0, 0.09, 0.2, 3, 4.9, 6, None]))))
            await asyncio.sleep(azar.choice([0, 0.1, 1, 4, 8]))
            ws.corta()
        llegan = [asyncio.create_task(uno()) for _ in range(60)]
        for _ in range(400):
            await asyncio.sleep(0.1)
            assert len(relevo.clientes) <= TOPE
        await asyncio.gather(*llegan)
        await asyncio.gather(*tareas)
        assert not relevo.clientes and any(w.dentro is not None for w in wss) and any(w.rechazo for w in wss)
    corre(prueba)


# --------------------------------------------------------------------------------------- con uvicorn y con asyncpg
async def _hasta(condicion, s: float = 60) -> None:
    for _ in range(int(s / 0.02)):
        if condicion():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("no llego a pasar")


@pytest.mark.parametrize("protocolo", ["websockets", "websockets-sansio"])
async def test_uvicorn_avisa_del_cliente_que_corta_antes_del_apreton(relevo, monkeypatch, protocolo):
    """El corte de TCP a mitad del alta llega como websocket.disconnect: con un limite de 10 min, solo eso libera."""
    monkeypatch.setattr(lec, "ESPERA_BASE_S", 600.0)
    pool = Pool()

    async def ruta(ws):
        await lec.vivo(ws, pool, "", None)
    servidor = uvicorn.Server(uvicorn.Config(Starlette(routes=[WebSocketRoute("/v", ruta)]), port=0, ws=protocolo,
                                             lifespan="off", log_level="critical"))
    tarea = asyncio.create_task(servidor.serve())
    await _hasta(lambda: servidor.started)
    puerto = servidor.servers[0].sockets[0].getsockname()[1]
    clientes = []
    for _ in range(TOPE):
        _, w = await asyncio.open_connection("127.0.0.1", puerto)
        w.write(b"GET /v?symbol=BTC HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
        clientes.append(w)
    await _hasta(lambda: len(relevo.clientes) == TOPE)
    for w in clientes:
        w.close()
    await _hasta(lambda: not relevo.clientes)
    servidor.should_exit = True
    await tarea


async def test_con_un_pool_de_asyncpg_parado_nadie_se_queda_su_conexion(relevo, monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    monkeypatch.setattr(lec, "ESPERA_BASE_S", 0.5)
    async with asyncpg.create_pool(dsn, min_size=1, max_size=1) as pool:
        async with pool.acquire():
            wss = [Ws() for _ in range(40)]
            await asyncio.gather(*(alta(w, pool) for w in wss))
            assert [w.rechazo[1] for w in wss] == [503] * 40 and not relevo.clientes
        monkeypatch.setattr(lec, "ESPERA_BASE_S", 60.0)
        ws = Ws()
        tarea = alta(ws, pool)
        await _hasta(lambda: ws.dentro is not None)
        assert pool.get_idle_size() == pool.get_size() == 1
        ws.corta()
        await tarea
