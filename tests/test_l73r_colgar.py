"""L73-R: una rafaga no hace que nuestro propio cliente cuelgue. Venues de mentira con websockets de verdad en 127.0.0.1 y el
`escucha` de verdad: el lector que va tarde, el socket muerto y la conexion callada pero viva."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections import defaultdict
from decimal import Decimal as D

import pytest
from lg1_mundo import _Bucle
from websockets.asyncio.server import serve

from app import escucha as oc
from app import orderflow as of

V = "binance_usdm"


def _alm(inicio: float) -> of.Almacen:
    return of.Almacen({"BTC": D(1), "ETH": D("0.1"), "SOL": D("0.01")}, dict.fromkeys(of.ACTIVOS, D(10**12)), inicio)


def _msj(i: int, relleno: int = 0) -> str:
    return json.dumps({"data": {"e": "aggTrade", "s": "BTCUSDT", "a": i, "p": "100.10", "q": "0.500", "T": int(time.time() * 1000),
                                "m": False, "x": "x" * relleno}})


@contextlib.asynccontextmanager
async def _con_venue(monkeypatch, manda):
    """`escucha` contra un venue de mentira. `manda(ws, n)`: lo que hace en su conexion n (1, 2...)."""
    veces, abiertas = [], []

    async def atiende(ws):
        veces.append(time.time())
        abiertas.append(ws)
        with contextlib.suppress(Exception):
            await manda(ws, len(veces))
    async with serve(atiende, "127.0.0.1", 0, compression=None, close_timeout=0.2, ping_interval=None) as servidor:
        puerto = servidor.sockets[0].getsockname()[1]
        real = of.connect
        monkeypatch.setattr(of, "connect", lambda _u, **k: real(f"ws://127.0.0.1:{puerto}", **k))
        monkeypatch.setattr(of.random, "uniform", lambda _a, _b: 0.0)
        alm = _alm(time.time())
        salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
        tarea = asyncio.create_task(of.escucha(V, alm, salud))
        try:
            yield alm, salud, veces
        finally:
            tarea.cancel()
            await asyncio.gather(tarea, return_exceptions=True)
            for ws in abiertas:
                ws.transport.abort()


def _recv_vence(monkeypatch, a_los: float) -> None:
    """El plazo de 5 s de cada lectura, mas corto. Lo pone Cola (L73-S-R); antes era un asyncio.wait_for."""
    real = oc.Cola.recibe

    async def recibe(self, plazo):
        return await real(self, a_los if plazo == 5 else plazo)
    monkeypatch.setattr(oc.Cola, "recibe", recibe)


async def test_un_lector_que_va_tarde_no_cuelga_su_propia_conexion(monkeypatch):
    """El lector tarda 4 s en leer lo que el venue mando de golpe, y el pong llega detras: con los plazos entre 20, son 80 s de
    retraso. En la base cierra el mismo a la mitad (1011, keepalive ping timeout) y lo que quedaba en el socket se pierde."""
    total, conecta, leido = 4_000, of.connect, of.interpreta
    monkeypatch.setattr(of, "connect", lambda url, **k: conecta(
        url, **{**k, **{x: k[x] / 20 for x in ("ping_interval", "ping_timeout") if k.get(x)}}))

    def despacio(venue, raw):
        time.sleep(0.001)
        return leido(venue, raw)
    monkeypatch.setattr(of, "interpreta", despacio)

    async def manda(ws, n):
        if n == 1:
            for i in range(total):
                await ws.send(_msj(i, 3_000))
        await ws.wait_closed()
    async with _con_venue(monkeypatch, manda) as (alm, salud, veces):
        async with asyncio.timeout(60):
            while len(alm.cinta) < total and not salud["caidas"][V]:
                await asyncio.sleep(0.05)
        assert (len(alm.cinta), salud["caidas"][V], len(veces)) == (total, 0, 1)
        assert [alm.cinta[i][7] for i in (0, total - 1)] == ["0", str(total - 1)]


class _Muerta:
    """Un websocket del que ya no sale nada: `pong` dice cuando contesta al ping (None: nunca). Apunta cuando se la corta."""

    def __init__(self, pong: float | None) -> None:
        self.pong, self.pings, self.cortada, self.transport = pong, [], None, self

    async def ping(self):
        bucle = asyncio.get_running_loop()
        espera = bucle.create_future()
        self.pings.append(round(bucle.time()))
        if self.pong is not None:
            bucle.call_later(self.pong, espera.set_result, 0.0)
        return espera

    def abort(self) -> None:
        self.cortada = round(asyncio.get_running_loop().time())


@pytest.mark.parametrize(("pong", "corta"), [(None, True), (0.0, False), (14.9, False), (15.1, True)])
def test_el_borde_de_la_conexion_muerta(pong, corta):
    """recv() vence cada 5 s. La primera vez se pregunta; a los 15 s sin contestacion, y no antes, se corta: 20 s desde lo ultimo
    que llego, lo menos que tardaba antes."""
    ws, bucle = _Muerta(pong), _Bucle()

    async def callada():
        sonda = None
        for _ in range(4):
            await asyncio.sleep(5)
            assert ws.cortada is None
            sonda = await oc.sondea(ws, sonda)
    bucle.run_until_complete(callada())
    bucle.close()
    assert ws.pings[0] == 5 and ws.cortada == (20 if corta else None)


async def test_un_socket_muerto_se_nota_y_se_vuelve_a_conectar(monkeypatch):
    """El venue deja de mandar y de contestar sin cerrar nada (su proceso, parado). Con los plazos entre 10: 2 s; antes, de 2 a 4."""
    monkeypatch.setattr(oc, "MUERTA_S", oc.MUERTA_S / 10)
    _recv_vence(monkeypatch, 0.5)
    calla = []

    async def manda(ws, n):
        await ws.send(_msj(n))
        if n == 1:
            calla.append(time.time())
            ws.transport.pause_reading()  # ni lee el ping ni contesta
        await ws.wait_closed()
    async with _con_venue(monkeypatch, manda) as (alm, salud, veces):
        async with asyncio.timeout(10):
            while len(alm.cinta) < 2:
                await asyncio.sleep(0.02)
        assert 1.9 <= veces[1] - calla[0] <= 3.5 and salud["caidas"][V] == 1
    desde, hasta = alm.coberturas[V].tramos[0]
    assert hasta - desde < 1  # lo oido acaba en la ultima operacion, no cuando se corta


async def test_callada_pero_viva_no_se_corta(monkeypatch):
    """El venue contesta a los pings y no manda nada: de eso se ocupa SILENCIO_S, no el socket."""
    monkeypatch.setattr(oc, "MUERTA_S", 0.05)
    _recv_vence(monkeypatch, 0.1)

    async def manda(ws, _n):
        await ws.send(_msj(1))
        await ws.wait_closed()
    async with _con_venue(monkeypatch, manda) as (_alm_, salud, veces):
        await asyncio.sleep(1.5)
        assert (salud["caidas"][V], len(veces)) == (0, 1)
