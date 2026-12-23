"""L73-S-R · un mensaje que ya esta en la cola se lee sin plazo (app/escucha.py, Cola), y lo que daba el plazo sigue: la conexion callada
despierta a quien la mira, el mensaje a medias no lo para, la cancelacion lo para, y una cola llena no se queda con el bucle."""

from __future__ import annotations

import asyncio
import contextlib
import json
import random
import time
from collections import Counter, defaultdict
from decimal import Decimal as D

import pytest
from lg1_mundo import _Bucle
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedError

from app import escucha as oc
from app import libro as lb
from app import orderflow as of
from app import scalp_collector as sc


class _Llena:
    """Una conexion con `quedan` mensajes ya en la cola: recv() no suelta el bucle hasta que se acaban, como la de verdad."""

    def __init__(self, quedan: int, dice=str) -> None:
        self.quedan, self.dice, self.leidos, self.transport = quedan, dice, 0, self

    async def __aenter__(self) -> _Llena:
        return self

    async def __aexit__(self, *_a) -> bool:
        return False

    async def send(self, _x) -> None:
        pass

    async def ping(self):
        pong = asyncio.get_running_loop().create_future()
        pong.set_result(0.0)
        return pong

    async def recv(self) -> str:
        if self.leidos == self.quedan:
            await asyncio.sleep(10**6)
        self.leidos += 1
        return self.dice(self.leidos)


@contextlib.asynccontextmanager
async def _conexion(manda, **k):
    """Un websocket de verdad contra un venue que hace `manda(ws)`. Si la prueba falla a medias, el venue no se queda esperando."""
    venues = []

    async def atiende(ws) -> None:
        venues.append(asyncio.current_task())
        with contextlib.suppress(Exception):
            await manda(ws)
            await ws.wait_closed()
    async with serve(atiende, "127.0.0.1", 0, compression=None, close_timeout=0.2, ping_interval=None) as servidor:
        try:
            async with connect(f"ws://127.0.0.1:{servidor.sockets[0].getsockname()[1]}", close_timeout=0.2, **k) as ws:
                yield ws
        finally:
            for t in venues:
                t.cancel()


# ------------------------------------------------------------------------------------------- lo mismo que wait_for
def test_lo_que_ya_esta_en_la_cola_no_pone_temporizador_y_esperar_si():
    bucle, puestos = _Bucle(), []
    real = bucle.call_at

    def call_at(cuando, *a, **k):
        puestos.append(round(cuando - bucle.time(), 3))
        return real(cuando, *a, **k)

    async def lee() -> None:
        ws = _Llena(1_000)
        cola = oc.Cola(ws)
        bucle.call_at = call_at
        assert [await cola.recibe(5) for _ in range(1_000)] == [str(i) for i in range(1, 1_001)]
        assert puestos == []
        with pytest.raises(TimeoutError):
            await cola.recibe(5)
        assert bucle.time() == pytest.approx(5) and puestos == [1e6, 5.0]
    bucle.run_until_complete(lee())
    bucle.close()


@pytest.mark.parametrize("plazo", [0.002, 0.05, 5])
async def test_llega_todo_una_vez_y_en_orden_con_mensajes_partidos_y_plazos_que_vencen(plazo):
    """3.000 mensajes en tandas y con pausas: con 2 ms de plazo vence cientos de veces. Lo que se lee es lo que se mando. Uno de cada
    siete va en trozos sueltos, salvo con ese plazo: si vence en la misma vuelta en que llega el siguiente trozo, websockets 16.0 falla
    (AssertionError en SimpleQueue.reset), y con wait_for igual."""
    azar, textos = random.Random(73), [f"{i}:" + "x" * (i % 400) for i in range(3_000)]

    async def manda(ws) -> None:
        for i, x in enumerate(textos):
            if i % 7 or plazo == 0.002:
                await ws.send(x)
            else:
                async def trozos(x=x):
                    for a in (0, 1, 2):
                        yield x[a * len(x) // 3:(a + 1) * len(x) // 3]
                        if azar.random() < 0.3:
                            await asyncio.sleep(0.004)
                await ws.send(trozos())
            if azar.random() < 0.05:
                await asyncio.sleep(0.004)
    vistos, vencidos = [], 0
    async with asyncio.timeout(60), _conexion(manda) as ws:
        cola = oc.Cola(ws)
        while len(vistos) < len(textos):
            try:
                vistos.append(await cola.recibe(plazo))
            except TimeoutError:
                vencidos += 1
    assert vistos == textos
    assert vencidos > 50 if plazo == 0.002 else vencidos == 0 or plazo < 5


async def test_medio_mensaje_no_deja_a_nadie_esperando_sin_plazo():
    """Llega un trozo y el resto no: hay algo en la cola, pero no un mensaje. El plazo vence, y al llegar el resto sale entero."""
    sigue = asyncio.Event()

    async def manda(ws) -> None:
        async def trozos():
            yield "me"
            await sigue.wait()
            yield "dio"
        await ws.send(trozos())
    async with asyncio.timeout(10), _conexion(manda) as ws:
        cola = oc.Cola(ws)
        for _ in range(3):
            with pytest.raises(TimeoutError):
                await cola.recibe(0.05)
        sigue.set()
        assert await cola.recibe(5) == "medio"


@pytest.mark.parametrize("como", ["bien", "mal"])
async def test_la_conexion_cerrada_se_lee_hasta_el_final_y_luego_se_dice(como):
    async def manda(ws) -> None:
        for i in range(300):
            await ws.send(str(i))
        await ws.close(1000 if como == "bien" else 1008)
    async with asyncio.timeout(10), _conexion(manda) as ws:
        await asyncio.sleep(0.3)  # todo dentro, y cerrada, antes de leer el primero
        vistos = []
        if como == "bien":
            vistos = [m async for m in oc.mensajes(ws)]
        else:
            with pytest.raises(ConnectionClosedError):
                async for m in oc.mensajes(ws):
                    vistos.append(m)
    assert vistos == [str(i) for i in range(300)]


@pytest.mark.parametrize("lee", [oc.mensajes, lambda ws: ws])
async def test_si_la_cierra_otra_tarea_nuestra_acaba_como_async_for(lee):
    """Lo que hace corta_binance_mudo (LR10-S) con un canal callado: ws.close() mientras el bucle espera. Lo leido no cambia."""
    async def manda(ws) -> None:
        for i in range(300):
            await ws.send(str(i))
    async with asyncio.timeout(10), _conexion(manda) as ws:
        async def todo() -> list:
            return [m async for m in lee(ws)]
        tarea = asyncio.create_task(todo())
        await asyncio.sleep(0.3)
        assert not tarea.done()
        await ws.close()
        assert await tarea == [str(i) for i in range(300)]


# ------------------------------------------------------------------------------------------- la cancelacion
@pytest.mark.parametrize("espera", [True, False])
async def test_cancelar_acaba_y_no_se_lleva_ningun_mensaje(espera):
    """Esperando con la cola vacia, o a mitad de una cola de 20.000: en las dos la tarea acaba cancelada, y todo lo que salio de la
    cola llego a quien leia."""
    ws, vistos = _Llena(0 if espera else 20_000), []

    async def lee(cola) -> None:
        while True:
            vistos.append(await cola.recibe(5))
    tarea = asyncio.create_task(lee(oc.Cola(ws)))
    await asyncio.sleep(0)
    antes = ws.leidos
    tarea.cancel()
    async with asyncio.timeout(5):
        with pytest.raises(asyncio.CancelledError):
            await tarea
    assert tarea.cancelled() and ws.leidos - antes <= oc.SEGUIDOS and len(vistos) == ws.leidos


async def test_lo_que_llega_a_la_vez_que_la_cancelacion_lo_lee_el_siguiente():
    """El mensaje entra en la cola y en la misma vuelta se cancela a quien lo esperaba: no lo ha leido nadie, y sigue ahi."""
    puede = asyncio.Event()

    async def manda(ws) -> None:
        await puede.wait()
        await ws.send("uno")
        await ws.send("dos")
    async with asyncio.timeout(10), _conexion(manda) as ws:
        tarea = asyncio.create_task(oc.Cola(ws).recibe(5))
        await asyncio.sleep(0.05)
        puede.set()
        while not ws.recv_messages.frames.queue:
            await asyncio.sleep(0)
        tarea.cancel()
        leido = (await asyncio.gather(tarea, return_exceptions=True))[0]
        resto = [await oc.Cola(ws).recibe(5) for _ in range(1 if leido == "uno" else 2)]
    assert ([leido] if leido == "uno" else []) + resto == ["uno", "dos"]


# ------------------------------------------------------------------------------------------- nueve colas llenas
async def test_nueve_colas_llenas_pasan_por_turno_y_el_bucle_sigue():
    """Nadie lee mas de 128 seguidos: entre dos turnos de una bolsa pasan las otras ocho, y quien solo quiere el bucle (el escritor,
    el pulso) lo tiene en cada vuelta."""
    leidos, pulso = [], []

    async def lee(n: int) -> None:
        async for _ in oc.mensajes(_Llena(5_000)):
            leidos.append(n)

    async def late() -> None:
        while True:
            pulso.append(len(leidos))
            await asyncio.sleep(0)
    tareas = [asyncio.create_task(lee(n)) for n in range(9)] + [asyncio.create_task(late())]
    while len(leidos) < 9 * oc.SEGUIDOS * 20:
        await asyncio.sleep(0)
    for t in tareas:
        t.cancel()
    await asyncio.gather(*tareas, return_exceptions=True)
    turnos = [leidos[i] for i in range(0, 9 * oc.SEGUIDOS * 20, oc.SEGUIDOS)]
    assert turnos == list(range(9)) * 20 and leidos[:9 * oc.SEGUIDOS * 20] == [n for n in turnos for _ in range(oc.SEGUIDOS)]
    assert max(b - a for a, b in zip(pulso, pulso[1:], strict=False)) == 9 * oc.SEGUIDOS


def _op(_i: int) -> str:
    return json.dumps({"stream": "btcusdt@aggTrade", "data": {"e": "aggTrade", "s": "BTCUSDT", "a": _i, "p": "81000.1", "q": "0.5",
                                                              "T": int(time.time() * 1000), "m": False, "t": _i}})


def _paso(hondo: int):
    def dice(i: int) -> str:
        ms = int(time.time() * 1000)
        return json.dumps({"topic": f"orderbook.{hondo}.BTCUSDT", "type": "delta" if i > 1 else "snapshot", "ts": ms, "cts": ms, "data": {
            "s": "BTCUSDT", "b": [["81000.0", str(1 + i % 7)]], "a": [["81000.1", "1"]], "u": i, "seq": i}})
    return dice


@pytest.mark.parametrize("quien", ["orderflow", "libro", "binance", "binance_market", "bybit"])
async def test_ningun_colector_se_queda_con_el_bucle_y_con_la_cola_vacia_mira_si_sigue_viva(monkeypatch, quien):
    """Los bucles de verdad de los tres colectores con 2.000 mensajes en la cola: sueltan el bucle cada 128, los leen todos, y al
    callar la conexion siguen despertando (a los 5 s, o cada segundo el libro) para preguntarle."""
    ws, preguntas = _Llena(2_000, _paso(1000 if quien == "libro" else 50) if quien in ("libro", "bybit") else _op), []
    ping = ws.ping

    async def pregunta():
        preguntas.append(ws.leidos)
        return await ping()
    ws.ping = pregunta

    async def nada(*_a, **_k) -> bool:
        return True
    monkeypatch.setattr(sc, "persist_liquidation_feed_state", nada)
    monkeypatch.setattr(sc, "BOOK_STORE", type(sc.BOOK_STORE)())
    monkeypatch.setattr(sc, "TRADE_STORE", type(sc.TRADE_STORE)())
    monkeypatch.setattr(sc, "LIQ_WS", {})
    salud = {"ultimo": {}, **{k: Counter() for k in ("caidas", "mal_formados", "reconexiones")}}
    if quien == "orderflow":
        monkeypatch.setattr(of, "connect", lambda *_a, **_k: ws)
        alm = of.Almacen(dict.fromkeys(of.ACTIVOS, D(1)), dict.fromkeys(of.ACTIVOS, D(10**12)), time.time())
        corrutina = of.escucha("binance_usdm", alm, salud)
    elif quien == "libro":
        monkeypatch.setattr(lb, "connect", lambda *_a, **_k: ws)
        corrutina = lb.escucha(lb.VENUES["bybit_linear"], {a: lb.Libro("bybit_linear", a) for a in lb.ACTIVOS}, salud, None)
    else:
        monkeypatch.setattr(sc.websockets, "connect", lambda *_a, **_k: ws)
        corrutina = {"binance": sc.binance_loop, "binance_market": sc.binance_market_loop, "bybit": sc.bybit_loop}[quien]()
    tarea, vistos = asyncio.create_task(corrutina), defaultdict(int)
    async with asyncio.timeout(60):
        antes = 0
        while ws.leidos < 2_000:
            await asyncio.sleep(0)
            vistos[ws.leidos - antes] += 1
            antes = ws.leidos
        assert max(vistos) == oc.SEGUIDOS and preguntas == [], dict(vistos)
        while not preguntas:
            await asyncio.sleep(0.05)
    assert preguntas[0] == 2_000 and not tarea.done()
    tarea.cancel()
    await asyncio.wait([tarea], timeout=5)
    assert tarea.cancelled()
