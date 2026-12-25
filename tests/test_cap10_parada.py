"""CAP-10 · c: al pararse no se esperan los 5 s del cierre de una bolsa que no lo devuelve.

Las bolsas de mentira hablan websockets de verdad en 127.0.0.1."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import Counter, defaultdict

import pytest
from test_l73r_colgar import V, _alm, _msj
from websockets.asyncio.server import serve

from app import libro as lb
from app import orderflow as of

OPS = 5


@contextlib.asynccontextmanager
async def _venue(monkeypatch, modulo, contesta: bool, manda):
    """Una bolsa que manda lo suyo y, si no `contesta`, deja de leer del socket: el cierre del cliente no tiene vuelta."""
    lista, abiertas = asyncio.Event(), []

    async def atiende(ws):
        abiertas.append(ws)
        with contextlib.suppress(Exception):
            await manda(ws)
            if not contesta:
                ws.transport.pause_reading()
            lista.set()
            await ws.wait_closed()
    async with serve(atiende, "127.0.0.1", 0, compression=None, close_timeout=0.2, ping_interval=None) as servidor:
        puerto, real = servidor.sockets[0].getsockname()[1], modulo.connect
        monkeypatch.setattr(modulo, "connect", lambda _u, **k: real(f"ws://127.0.0.1:{puerto}", **k))
        try:
            yield lista
        finally:
            for ws in abiertas:
                ws.transport.abort()


async def _apaga(tarea) -> float:
    antes = time.monotonic()
    tarea.cancel()
    await asyncio.wait([tarea], timeout=20)
    assert tarea.cancelled()
    return time.monotonic() - antes


async def _order_flow(monkeypatch, contesta: bool):
    async def manda(ws):
        for i in range(OPS):
            await ws.send(_msj(i))
    alm, salud = _alm(time.time()), {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
    async with _venue(monkeypatch, of, contesta, manda) as lista:
        tarea = asyncio.create_task(of.escucha(V, alm, salud))
        async with asyncio.timeout(10):
            await lista.wait()
            while len(alm.cinta) < OPS:
                await asyncio.sleep(0.01)
        return await _apaga(tarea), alm


async def test_c_la_bolsa_que_no_devuelve_el_cierre_no_retiene_la_parada(monkeypatch):
    """En la base, 5 s: mas que APAGA_TAREAS_S, y «tareas no acabo en 3.0 s» en las 10 paradas de 140 desde el 12-22."""
    tarda, alm = await _order_flow(monkeypatch, contesta=False)
    assert tarda < of.APAGA_TAREAS_S - 1, tarda
    assert [alm.cinta[i][7] for i in range(OPS)] == [str(i) for i in range(OPS)]  # nada de lo oido se pierde


async def test_c_control_la_que_lo_devuelve_se_cierra_al_momento(monkeypatch):
    tarda, alm = await _order_flow(monkeypatch, contesta=True)
    assert tarda < 0.4 and len(alm.cinta) == OPS


async def test_c_varias_a_la_vez_caben_en_el_plazo_y_no_se_avisa(monkeypatch, caplog):
    """Las nueve se cierran a la vez, como en _corre: el plazo de la parada no es la suma."""
    van = []

    async def manda(ws):
        van.append(1)
        await ws.send(_msj(len(van)))
    alm, salud = _alm(time.time()), {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
    async with _venue(monkeypatch, of, False, manda):
        tareas = [asyncio.create_task(of.escucha(V, alm, salud)) for _ in range(9)]
        async with asyncio.timeout(10):
            while len(alm.cinta) < 9:
                await asyncio.sleep(0.01)
        for t in tareas:
            t.cancel()
        assert await of._acota(asyncio.gather(*tareas, return_exceptions=True), of.APAGA_TAREAS_S, "tareas")
    assert "no acabo en" not in caplog.text


@pytest.mark.parametrize("contesta", [False, True])
async def test_c_el_libro_tampoco_espera(monkeypatch, contesta):
    """Su hermano: _corre espera a las tareas sin plazo, y el ultimo minuto se escribia 5 s despues."""
    async def manda(ws):
        await ws.recv()
    salud = {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": defaultdict(int), "recibido": {}}
    libros = {a: lb.Libro("okx_swap", a) for a in lb.ACTIVOS}
    async with _venue(monkeypatch, lb, contesta, manda) as lista:
        tarea = asyncio.create_task(lb.escucha(lb.VENUES["okx_swap"], libros, salud, None))
        async with asyncio.timeout(10):
            await lista.wait()
            await asyncio.sleep(0.1)
        assert await _apaga(tarea) < of.APAGA_TAREAS_S - 1
