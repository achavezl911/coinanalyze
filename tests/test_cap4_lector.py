"""CAP-4 · el contado de Binance y Bybit (app/ws_collector.py) se lee como los demas: un lector que va tarde no corta su propia
conexion, un socket muerto se corta a los 20 s, un canal mudo a los 60, y un cierre en orden deja su linea."""

from __future__ import annotations

import asyncio
import json
import logging
import time

import pytest
from lg1_mundo import _Bucle
from test_l73s_viva import RELLENO, _Callada, _venue

from app import escucha as oc
from app import ws_collector as ws

QUIENES = ("binance", "bybit")


@pytest.fixture(autouse=True)
def _limpio(monkeypatch):
    monkeypatch.setattr(ws, "STORE", type(ws.STORE)())
    monkeypatch.setattr(ws, "ESCUCHA", {v: type(e)(v) for v, e in ws.ESCUCHA.items()})
    monkeypatch.setattr(ws, "LAST_EVENT_MONOTONIC", dict(ws.LAST_EVENT_MONOTONIC))


def _en_su_reloj(principal) -> None:
    """`principal()` en un bucle cuyas esperas no tardan."""
    bucle = _Bucle()
    try:
        bucle.run_until_complete(principal())
    finally:
        pendientes = asyncio.all_tasks(bucle)
        for t in pendientes:
            t.cancel()
        if pendientes:
            bucle.run_until_complete(asyncio.gather(*pendientes, return_exceptions=True))
        bucle.close()


def _consumidor(quien: str):
    return {"binance": ws.binance_consumer, "bybit": ws.bybit_consumer}[quien](("BTCUSDT_PERP.A",))


def _op(quien: str, i: int) -> str:
    ms = int(time.time() * 1000) - 5
    if quien == "binance":
        return json.dumps({"stream": "btcusdt@aggTrade", "x": RELLENO, "data": {
            "e": "aggTrade", "s": "BTCUSDT", "p": "81000.1", "q": "0.5", "T": ms, "m": False, "a": i}})
    return json.dumps({"topic": "publicTrade.BTCUSDT", "type": "snapshot", "ts": ms, "x": RELLENO, "data": [
        {"T": ms, "s": "BTCUSDT", "S": "Buy", "v": "0.5", "p": "81000.1", "i": str(i), "seq": i}]})


# ------------------------------------------------------------------------------------------- callado, muerto y mudo
@pytest.mark.parametrize(("pong", "corta"), [(None, 20), (14.4, 60), (0.0, 60), (15.1, 20)])
@pytest.mark.parametrize("quien", QUIENES)
def test_el_socket_muerto_se_corta_a_los_20_s_y_el_canal_mudo_a_los_60(monkeypatch, quien, pong, corta):
    conexiones = []

    def connect(*_a, **k):
        assert k["ping_interval"] == 20
        conexiones.append((_Callada(pong), asyncio.get_running_loop().time()))
        return conexiones[-1][0]

    async def principal() -> None:
        monkeypatch.setattr(ws, "connect", connect)
        tarea = asyncio.create_task(_consumidor(quien))
        await asyncio.sleep(corta - 1)
        assert len(conexiones) == 1 and conexiones[0][0].cortada is None
        await asyncio.sleep(8)
        assert len(conexiones) == 2 and corta - 0.1 <= conexiones[1][1] <= corta + 6
        assert not tarea.done()
        tarea.cancel()
    _en_su_reloj(principal)


@pytest.mark.parametrize(("llegan", "acaba"), [
    ((), 60), ((59.9,), 119.9), ((60.1,), 60), ((4.0, 30.0), 90.0)])
def test_el_plazo_del_canal_mudo_cuenta_desde_el_ultimo_mensaje(monkeypatch, llegan, acaba):
    class _A_ratos(_Callada):
        async def recv(self) -> str:
            ahora = asyncio.get_running_loop().time()
            quedan = [t for t in llegan if t > ahora]
            if not quedan:
                return await super().recv()
            await asyncio.sleep(quedan[0] - ahora)
            return "x"

    async def principal() -> None:
        async def lee() -> None:
            async for _ in oc.mensajes(_A_ratos(0.0), 60.0):
                pass
        with pytest.raises(TimeoutError):
            await lee()
        assert asyncio.get_running_loop().time() == pytest.approx(acaba, abs=0.2)
    _en_su_reloj(principal)


async def test_un_paron_nuestro_no_es_silencio_de_la_bolsa(monkeypatch):
    """Doce esperas acabadas, y no 60 s de reloj: parados 3 plazos de una vez, solo cuenta la espera que estaba en marcha."""
    monkeypatch.setattr(oc, "PLAZO_S", 0.05)
    t0, veces = time.monotonic(), []

    async def frena() -> None:
        await asyncio.sleep(0.02)
        time.sleep(0.4)
        veces.append(time.monotonic() - t0)
    freno = asyncio.create_task(frena())
    with pytest.raises(TimeoutError):
        async for _ in oc.mensajes(_Callada(0.0), 0.5):
            pass
    await freno
    assert veces[0] >= 0.4 and time.monotonic() - t0 >= veces[0] + 9 * 0.05 * 0.9  # contando reloj acabaria al volver del paron


async def test_sin_plazo_un_canal_callado_no_se_corta(monkeypatch):
    """Los que ya la usaban (scalp_collector) no lo piden: su canal mudo lo juzga otro."""
    monkeypatch.setattr(oc, "PLAZO_S", 0.01)

    async def lee() -> None:
        async for _ in oc.mensajes(_Callada(0.0)):
            pass
    tarea = asyncio.create_task(lee())
    await asyncio.sleep(0.4)
    assert not tarea.done()
    tarea.cancel()


# ------------------------------------------------------------------------------------------- el lector que va tarde
N = 4_000


@pytest.mark.parametrize("quien", QUIENES)
async def test_un_lector_que_va_tarde_no_corta_su_propia_conexion(monkeypatch, quien):
    """4 s de lectura con los plazos entre 20: 80 s de retraso. En la base la conexion se cierra sola (keepalive ping timeout) y lo
    que quedaba en el socket se pierde."""
    real, leidos, fin, otra = ws.valid_trade, [], asyncio.Event(), asyncio.Event()

    def despacio(*a, **k):
        time.sleep(0.001)
        leidos.append(1)
        if len(leidos) >= N:
            fin.set()
        return real(*a, **k)
    monkeypatch.setattr(ws, "valid_trade", despacio)

    async def manda(conexion, n) -> None:
        if n == 1:
            for i in range(N):
                await conexion.send(_op(quien, i))
        else:
            otra.set()
        await conexion.wait_closed()
    async with _venue(ws.connect, manda) as (connect, veces):
        monkeypatch.setattr(ws, "connect", connect)
        tarea = asyncio.create_task(_consumidor(quien))
        esperas = [asyncio.create_task(e.wait()) for e in (fin, otra)]
        await asyncio.wait(esperas, timeout=60, return_when=asyncio.FIRST_COMPLETED)
        n = len(leidos)
        await asyncio.sleep(0.2)
        for t in (tarea, *esperas):
            t.cancel()
        await asyncio.gather(tarea, *esperas, return_exceptions=True)
    assert (n, len(veces)) == (N, 1)
    assert sum(b.trade_count for (_s, v, _t), b in ws.STORE.minute.items() if v == quien) == N  # y ni una dos veces


@pytest.mark.parametrize("quien", QUIENES)
async def test_un_cierre_en_orden_deja_su_linea_y_se_vuelve_a_abrir(monkeypatch, quien, caplog):
    """K52 y K85 leen esa linea: sin ella la caida no consta. En la base la escribia el except; ahora `mensajes` acaba sin lanzar."""
    otra = asyncio.Event()

    async def manda(conexion, n) -> None:
        if n > 1:
            otra.set()
            await conexion.wait_closed()
            return
        await conexion.send(_op(quien, 1))
        await conexion.close(1000)
    caplog.set_level(logging.INFO, logger=ws.LOGGER.name)
    async with _venue(ws.connect, manda) as (connect, veces):
        monkeypatch.setattr(ws, "connect", connect)
        tarea = asyncio.create_task(_consumidor(quien))
        await asyncio.wait_for(otra.wait(), 20)
        tarea.cancel()
        await asyncio.gather(tarea, return_exceptions=True)
    lineas = [r.getMessage() for r in caplog.records if r.getMessage().startswith(f"{quien}_disconnected error=")]
    assert len(lineas) == 1 and "code=1000" in lineas[0] and " retry=" in lineas[0]
