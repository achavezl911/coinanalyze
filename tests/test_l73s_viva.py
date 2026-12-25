"""L73-S · nuestro propio ping no corta el libro ni los futuros del scalp: el lector que va tarde sigue leyendo, el socket muerto se
corta a los 20 s, y un salto de la numeracion del libro se ve igual por muy tarde que se lea.

Los bucles de verdad de los dos colectores: con el reloj de la prueba (lg1_mundo) para los plazos, y contra websockets de verdad en
127.0.0.1 para el retraso."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections import Counter

import pytest
from lg1_mundo import _Bucle, corre
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedError

from app import escucha as oc
from app import libro as lb
from app import scalp_collector as sc

CONECTAN = ("libro", "binance", "binance_market", "bybit")


@pytest.fixture(autouse=True)
def _sin_base(monkeypatch):
    """Los bucles de scalp sin Postgres, con su libro y sus operaciones vacios y sin esperar para volver a conectar."""
    async def nada(*_a, **_k) -> bool:
        return True
    monkeypatch.setattr(sc, "persist_liquidation_feed_state", nada)
    monkeypatch.setattr(sc, "BOOK_STORE", type(sc.BOOK_STORE)())
    monkeypatch.setattr(sc, "TRADE_STORE", type(sc.TRADE_STORE)())
    monkeypatch.setattr(sc, "LIQ_WS", {})


def _lanza(monkeypatch, quien: str, connect, venue: str = "bybit_linear") -> tuple:
    """(corrutina del bucle de `quien` con ese connect, sus libros y su salud si es el libro)."""
    if quien == "libro":
        monkeypatch.setattr(lb, "connect", connect)
        libros = {a: lb.Libro(venue, a) for a in lb.ACTIVOS}
        salud = {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": Counter()}
        return lb.escucha(lb.VENUES[venue], libros, salud, None), libros, salud
    monkeypatch.setattr(sc.websockets, "connect", connect)
    return {"binance": sc.binance_loop, "binance_market": sc.binance_market_loop, "bybit": sc.bybit_loop}[quien](), None, None


# ------------------------------------------------------------------------------------------- el socket muerto
class _Callada:
    """Una conexion que no trae nada. `pong`: cuanto tarda en contestar al ping (None: nunca). Apunta cuando se la corta."""

    def __init__(self, pong: float | None) -> None:
        self.pong, self.pings, self.cortada, self.transport, self.fin = pong, [], None, self, None

    async def __aenter__(self) -> _Callada:
        return self

    async def __aexit__(self, *_a) -> bool:
        return False

    async def send(self, _x) -> None:
        pass

    async def recv(self) -> str:
        self.fin = asyncio.get_running_loop().create_future()
        return await self.fin

    async def ping(self):
        bucle = asyncio.get_running_loop()
        espera = bucle.create_future()
        self.pings.append(round(bucle.time(), 1))
        if self.pong is not None:
            bucle.call_later(self.pong, lambda: espera.done() or espera.set_result(0.0))
        return espera

    def abort(self) -> None:
        self.cortada = self.cortada or asyncio.get_running_loop().time()

        def acaba() -> None:
            if self.fin is not None and not self.fin.done():
                self.fin.set_exception(ConnectionClosedError(None, None))
        asyncio.get_running_loop().call_soon(lambda: asyncio.get_running_loop().call_soon(acaba))


@pytest.mark.parametrize(("pong", "corta"), [(None, True), (0.0, False), (14.4, False), (15.1, True)])
@pytest.mark.parametrize("quien", CONECTAN)
def test_un_socket_muerto_se_corta_a_los_20_s_y_uno_vivo_no(monkeypatch, quien, pong, corta):
    conexiones = []

    def connect(*_a, **k):
        assert k["ping_interval"] == 20 and k["ping_timeout"] is None  # el ping de websockets sigue saliendo; su plazo no corta
        conexiones.append((_Callada(pong), asyncio.get_running_loop().time()))
        return conexiones[-1][0]

    async def principal(_reloj) -> None:
        tarea = asyncio.create_task(_lanza(monkeypatch, quien, connect)[0])
        await asyncio.sleep(28)  # la siguiente conexion del scalp, a los 5 s del corte
        assert not tarea.done()
        ws = conexiones[0][0]
        if corta:
            assert ws.cortada is not None and 19.9 <= ws.cortada <= 21
            assert len(conexiones) == 2 and ws.cortada < conexiones[1][1] <= ws.cortada + 5.1
        else:
            assert ws.cortada is None and len(conexiones) == 1
        assert ws.pings[0] == pytest.approx(5, abs=0.1) and len([p for p in ws.pings if p <= 20]) <= (16 if quien == "libro" else 4)
    corre(lb, monkeypatch, 1_792_000_000.0, principal)


@pytest.mark.parametrize(("miradas", "corta"), [
    ([5, 10, 15, 20], 20),  # nadie se paro
    ([5, 10, 20], 20), ([5, 10, 20.1, 25, 30], None), ([5, 10, 20.1, 25, 30, 35], 35),  # el borde, y el plazo empieza de nuevo
    ([5, 30, 34], None), ([5, 30, 55, 80], None),  # 25 s parados, y otra vez: lo que llego espera en el socket
])
def test_un_paron_nuestro_no_da_por_muerta_a_la_bolsa(miradas, corta):
    ws, bucle = _Callada(None), _Bucle()

    async def mira() -> None:
        sonda = None
        for t in miradas:
            await asyncio.sleep(t - bucle.time())
            sonda = await oc.sondea(ws, sonda)
    bucle.run_until_complete(mira())
    bucle.close()
    assert ws.cortada == (pytest.approx(corta) if corta else None)


# ------------------------------------------------------------------------------------------- el lector que va tarde
@contextlib.asynccontextmanager
async def _venue(conecta, manda):
    """Un venue de verdad: `manda(ws, n)` es lo que hace en su conexion n. Da (connect, horas de cada conexion). Los plazos de nuestro
    cliente, entre 20: 4 s de lectura son 80 de retraso."""
    veces, abiertas = [], []

    async def atiende(ws) -> None:
        veces.append(time.time())
        abiertas.append(ws)
        with contextlib.suppress(Exception):
            await manda(ws, len(veces))
    async with serve(atiende, "127.0.0.1", 0, compression=None, close_timeout=0.2, ping_interval=None) as servidor:
        puerto = servidor.sockets[0].getsockname()[1]
        yield lambda _u, **k: conecta(f"ws://127.0.0.1:{puerto}", **{**k, **{
            x: k[x] / 20 for x in ("ping_interval", "ping_timeout") if k.get(x)}}), veces
        for ws in abiertas:
            ws.transport.abort()


RELLENO = "x" * 3_000


def _libro_bybit(u: int, tipo: str, hondo: int, par: str = "BTCUSDT") -> str:
    ms = int(time.time() * 1000)
    return json.dumps({"topic": f"orderbook.{hondo}.{par}", "type": tipo, "ts": ms, "cts": ms, "x": RELLENO, "data": {
        "s": par, "b": [["81000.0", str(1 + u % 7)]], "a": [["81000.1", "1"]], "u": u, "seq": u}})


def _op_binance(i: int) -> str:
    return json.dumps({"stream": "btcusdt@aggTrade", "x": RELLENO, "data": {
        "e": "aggTrade", "s": "BTCUSDT", "p": "81000.1", "q": "0.5", "T": int(time.time() * 1000), "m": False, "a": i}})


async def _lee_tarde(monkeypatch, quien: str, mensajes: list[str]) -> tuple:
    """Todo de golpe a un lector que tarda 1 ms con cada uno. Devuelve (cuantos leyo la primera conexion, conexiones, libros, salud)."""
    modulo, nombre = (lb, "procesa") if quien == "libro" else (sc, f"handle_{quien}")
    real, leidos, fin = getattr(modulo, nombre), [], asyncio.Event()

    def cuenta(*a):
        time.sleep(0.001)
        leidos.append(1)
        if len(leidos) >= len(mensajes):
            fin.set()
        return real(*a)
    monkeypatch.setattr(modulo, nombre, cuenta)
    monkeypatch.setattr(sc, "WS_RECONNECT_INITIAL_SECONDS", 0.01)
    monkeypatch.setattr(lb.random, "uniform", lambda *_a: 0.0)
    otra = asyncio.Event()

    async def manda(ws, n) -> None:
        if n == 1:
            for m in mensajes:
                await ws.send(m)
        else:
            otra.set()
        await ws.wait_closed()
    conecta = lb.connect if quien == "libro" else sc.websockets.connect
    async with _venue(conecta, manda) as (connect, veces):
        corrutina, libros, salud = _lanza(monkeypatch, quien, connect)
        tarea = asyncio.create_task(corrutina)
        esperas = [asyncio.create_task(e.wait()) for e in (fin, otra)]
        await asyncio.wait(esperas, timeout=60, return_when=asyncio.FIRST_COMPLETED)
        n = len(leidos)
        await asyncio.sleep(0.3)
        foto = {a: (x.valido, sum(x.saltos.values())) for a, x in libros.items()} if libros else dict(sc.BOOK_STORE.books)
        for t in (tarea, *esperas):
            t.cancel()
        await asyncio.gather(tarea, *esperas, return_exceptions=True)
    return n, len(veces), foto, salud


N = 4_000


@pytest.mark.parametrize("quien", ["libro", "binance", "bybit"])
async def test_un_lector_que_va_tarde_no_corta_su_propia_conexion(monkeypatch, quien):
    """80 s de retraso en la escala de la prueba. En la base la conexion se cierra sola a la mitad (keepalive ping timeout) y lo que
    quedaba en el socket se pierde. El libro sigue valido: ningun paso de su numeracion falto."""
    hondo = 1000 if quien == "libro" else 50
    mensajes = [_op_binance(i) for i in range(N)] if quien == "binance" else [
        _libro_bybit(100 + i, "delta" if i else "snapshot", hondo) for i in range(N)]
    leidos, conexiones, foto, _ = await _lee_tarde(monkeypatch, quien, mensajes)
    assert (leidos, conexiones) == (N, 1)
    if quien == "libro":
        assert foto["BTC"] == (True, 0)
    elif quien == "bybit":
        assert [b.update_id for b in foto.values()] == [100 + N - 1]
    else:
        assert sum(b.trade_count for b in sc.TRADE_STORE.minute.values()) == N


@pytest.mark.parametrize("quien", ["libro", "bybit"])
@pytest.mark.parametrize("como", ["falta", "repetido", "cruzado"])
async def test_leyendo_tarde_un_salto_del_libro_se_ve(monkeypatch, quien, como):
    """Con la mitad por leer y ya fuera del plazo de antes: falta un paso, llega dos veces el mismo o llegan dos cambiados. El libro
    deja de valer y se pide otra vez, como siempre: suscribiendose de nuevo en libro.py, reconectando en el scalp."""
    hondo, u = (1000 if quien == "libro" else 50), [100 + i for i in range(N)]
    corte = 3_000
    if como == "falta":
        del u[corte]
    elif como == "repetido":
        u.insert(corte, u[corte - 1])
    else:
        u[corte], u[corte + 1] = u[corte + 1], u[corte]
    mensajes = [_libro_bybit(x, "delta" if i else "snapshot", hondo) for i, x in enumerate(u)]
    leidos, conexiones, foto, salud = await _lee_tarde(monkeypatch, quien, mensajes)
    if quien == "libro":
        assert (leidos, conexiones, salud["caidas"]["bybit_linear"]) == (len(mensajes), 1, 0)
        assert foto["BTC"] == (False, 1)
    else:
        assert (leidos, conexiones, foto) == (corte + 1, 2, {})  # leyo hasta el salto y ni uno mas de aquella conexion


# ------------------------------------------------------------------------------------------- mensajes() es async for
@pytest.mark.parametrize("como", ["cierra bien", "cierra mal", "en seco"])
async def test_mensajes_acaba_como_acababa_async_for(como):
    from websockets.asyncio.client import connect

    async def manda(ws, _n) -> None:
        for i in range(50):
            await ws.send(str(i))
        if como == "en seco":
            await asyncio.sleep(0.1)
            ws.transport.abort()
        else:
            await ws.close(1000 if como == "cierra bien" else 1008)

    async def lee(iterar) -> tuple:
        async with _venue(connect, manda) as (conecta, _):
            async with conecta("", ping_interval=20, ping_timeout=None) as ws:
                vistos = []
                try:
                    async for m in iterar(ws):
                        vistos.append(m)
                except ConnectionClosedError as exc:
                    return vistos, type(exc).__name__, exc.rcvd.code if exc.rcvd else None
                return vistos, None, None
    esperado = ([str(i) for i in range(50)], *{"cierra bien": (None, None), "cierra mal": ("ConnectionClosedError", 1008),
                                               "en seco": ("ConnectionClosedError", None)}[como])
    assert await lee(oc.mensajes) == await lee(lambda ws: ws) == esperado
