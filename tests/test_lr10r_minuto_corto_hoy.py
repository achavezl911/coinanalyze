"""LR10-R, punto 7 · las cuatro vias por las que un minuto de contado decia 60 segundos y estaba corto.

LR10-R las dejo escritas como pasaban, con un 60 en cada una; LR10-S lo arreglo y aqui dicen lo que se oyo. Lo unico que cambia en
los casos, ademas del numero, es que hay una operacion de antes del minuto donde no la habia: el primero cuenta desde la primera que
se oye, y sin ella no se veria que segundos quita el corte.
"""
from __future__ import annotations

import asyncio
import json

import pytest
from test_escucha_cortes import SIMBOLO, _conecta, _sin_esperas, _ts, reloj  # noqa: F401 -- reloj es una fixture

from app import ws_collector as ws

ACTIVO = ws.WS_SYMBOL_MAP[SIMBOLO]
PAR = ws.SPOT_PAIR_MAP[ACTIVO]


def binance(t: float) -> str:
    return json.dumps({"data": {"s": PAR, "p": "100", "q": "1", "T": round(t * 1000), "m": False}})


def bybit(t: float) -> str:
    return json.dumps({"topic": f"publicTrade.{PAR}", "data": [{"s": PAR, "p": "100", "v": "1", "T": int(t * 1000), "S": "Buy"}]})


@pytest.fixture
def almacen(monkeypatch):
    monkeypatch.setattr(ws, "STORE", ws.BucketStore())
    _sin_esperas(monkeypatch)
    return ws.STORE


async def _oye(monkeypatch, reloj_: list[float], consumidor, conexiones: list) -> None:
    monkeypatch.setattr(ws, "connect", _conecta(reloj_, conexiones))
    with pytest.raises(asyncio.CancelledError):
        await consumidor((SIMBOLO,))


def _minuto(almacen, venue: str, ts: int) -> tuple[int, int]:
    """(operaciones guardadas, segundos que se escribirian)."""
    cubo = almacen.minute.get((ACTIVO, venue, ts))
    return cubo.trade_count if cubo else 0, ws.segundos_cubiertos(ts, inicio=0.0, cortes=ws._cortes(venue))


async def test_leyendo_con_retraso_el_corte_deja_en_el_socket_lo_que_faltaba(reloj, almacen, monkeypatch):  # noqa: F811
    """A las :59,9 se lee una operacion de las :40 y la conexion cae: las de :41 a :59 no llegan: 40 s, y no 60."""
    ts = _ts()
    await _oye(monkeypatch, reloj, ws.binance_consumer, [
        (ts - 30, [(ts - 5, binance(ts - 5.1)), (ts + 10, binance(ts + 9.9)), (ts + 59.9, binance(ts + 40)), (ts + 60.2, OSError("caida"))]),
        (ts + 63, [(ts + 64, binance(ts + 63.9)), (ts + 121, binance(ts + 120.9)), (ts + 130, asyncio.CancelledError())])])
    assert _minuto(almacen, "binance", ts) == (2, 40)
    assert _minuto(almacen, "binance", ts + 60)[1] == 56


async def test_la_vuelta_se_cuenta_al_abrir_y_no_cuando_el_canal_empieza_a_servir(reloj, almacen, monkeypatch):  # noqa: F811
    """La conexion abre antes del minuto y la primera operacion que sirve es la de las :26,9: 33 s, y no 60."""
    ts = _ts()
    await _oye(monkeypatch, reloj, ws.bybit_consumer, [
        (ts - 40, [(ts - 30, bybit(ts - 30.1)), (ts - 20, OSError("caida"))]),
        (ts - 0.4, [(ts + 0.1, '{"op": "subscribe", "success": true}'), (ts + 27, bybit(ts + 26.9)), (ts + 61, bybit(ts + 60.9)),
                    (ts + 70, asyncio.CancelledError())])])
    assert _minuto(almacen, "bybit", ts) == (1, 33)


@pytest.mark.parametrize("dura", [0.45, 0.55])
async def test_un_corte_de_menos_de_medio_segundo_no_dice_60(reloj, almacen, monkeypatch, dura):  # noqa: F811
    ts = _ts()
    await _oye(monkeypatch, reloj, ws.binance_consumer, [
        (ts - 30, [(ts - 5, binance(ts - 5.1)), (ts + 20, binance(ts + 19.9)), (ts + 20.1, OSError("caida"))]),
        (ts + 20.2, [(ts + 21, binance(ts + 19.9 + dura)), (ts + 61, binance(ts + 60.9)), (ts + 70, asyncio.CancelledError())])])
    assert _minuto(almacen, "binance", ts) == (2, 59)


@pytest.mark.parametrize(("delante_ms", "entra", "dice"), [(0, 1, 60), (1, 1, 60), (2000, 1, 60), (2001, 0, 59)])
async def test_la_que_llega_con_hora_por_delante_de_nuestro_reloj_entra_o_se_declara(  # noqa: F811
        reloj, almacen, monkeypatch, delante_ms, entra, dice):  # noqa: F811
    ts = _ts()
    await _oye(monkeypatch, reloj, ws.binance_consumer, [
        (ts - 30, [(ts - 5, binance(ts - 5.1)), (ts + 20, binance(ts + 20 + delante_ms / 1000)), (ts + 61, binance(ts + 60.9)),
                   (ts + 70, asyncio.CancelledError())])])
    assert _minuto(almacen, "binance", ts) == (entra, dice)
