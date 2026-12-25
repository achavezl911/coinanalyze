"""CAP-10 · e: un fallo sin texto (TimeoutError, KeyError) dice de que tipo es, en la foto honda y en sus hermanos del libro."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import Counter, defaultdict

import pytest
from test_cap10_parada import _apaga, _venue

from app import libro as lb
from app import libro_honda as lh
from app import libro_lectura as ll


def _dice(caplog, que: str) -> str:
    return next(r.getMessage() for r in caplog.records if r.getMessage().startswith(que))


class _Basta(BaseException):
    pass


@pytest.mark.parametrize(("fallo", "texto"), [(TimeoutError(), "error=TimeoutError: "), (ValueError("sin bids"), "error=ValueError: sin bids")])
async def test_e_la_foto_honda_que_falla_dice_el_tipo(monkeypatch, caplog, fallo, texto):
    veces = []

    async def una(*_):
        veces.append(1)
        if len(veces) > 1:
            raise _Basta
        raise fallo

    async def ya(_s):
        return None
    monkeypatch.setattr(lh, "una", una)
    monkeypatch.setattr(lh.asyncio, "sleep", ya)
    with pytest.raises(_Basta):
        await lh.honda(defaultdict(lambda: defaultdict(lambda: None)), None, None, None)
    assert _dice(caplog, "libro_honda_fallo").endswith(texto)


async def test_e_la_foto_rest_del_libro_que_falla_dice_el_tipo(monkeypatch, caplog):
    class Cliente:
        async def get(self, *_a, **_k):
            raise TimeoutError

    async def ya(_s):
        return None
    monkeypatch.setattr(lb.asyncio, "sleep", ya)
    await lb._foto_rest(Cliente(), lb.VENUES["binance_spot"], lb.Libro("binance_spot", "BTC"), False)
    assert "error=TimeoutError: buffer=" in _dice(caplog, "libro_foto_rest_fallo").replace(":  buffer", ": buffer")


async def test_e_el_mensaje_que_no_se_entiende_dice_el_tipo_en_el_log_y_en_el_hueco(monkeypatch, caplog):
    async def manda(ws):
        await ws.recv()
        await ws.send(json.dumps({"x": 1}))

    def roto(*_):
        raise KeyError
    monkeypatch.setattr(lb, "procesa", roto)
    salud = {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": defaultdict(int), "recibido": {}}
    lib = lb.Libro("okx_swap", "BTC")
    lib.valida(time.time())
    async with _venue(monkeypatch, lb, True, manda):
        tarea = asyncio.create_task(lb.escucha(lb.VENUES["okx_swap"], {"BTC": lib}, salud, None))
        async with asyncio.timeout(10):
            while not salud["mal_formados"]["okx_swap"]:
                await asyncio.sleep(0.01)
        await _apaga(tarea)
    assert _dice(caplog, "libro_mal_formado").rstrip().endswith("error=KeyError:")
    assert lib.motivo.startswith("mensaje que no se entiende: KeyError")


async def test_e_el_relevo_que_no_conecta_dice_el_tipo(monkeypatch, caplog):
    async def nada(**_):
        raise TimeoutError

    async def basta(_s):
        raise _Basta
    monkeypatch.setattr(ll.asyncpg, "connect", nada)
    monkeypatch.setattr(ll.asyncio, "sleep", basta)
    with caplog.at_level(logging.WARNING), pytest.raises(_Basta):
        await ll.Relevo()._escucha("postgresql://nada")
    assert _dice(caplog, "libro_relevo_caido").rstrip().endswith("error=TimeoutError:")
