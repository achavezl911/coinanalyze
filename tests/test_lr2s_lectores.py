"""LR2-S, punto 1 (AUD-LR2R, B1) · la fuente deja fuera las ultimas operaciones de la ventana que se le pide.

Bitget lo hace a veces (9 de 20 peticiones iguales) y el ultimo minuto de cada trozo de 10 se certificaba corto, con salida 0.
Los dobles de aqui sirven cada fuente con su paginacion y SIEMPRE se callan las `n` mas nuevas de la ventana."""
from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_orderflow_repone import (
    M0,
    M1,
    MUESTRAS,
    TS,
    Base,
    R,
    RedMuestra,
    RedOkx,
    _okx,
    es_vela,
    ms,
)

MIN = timedelta(minutes=1)
INI, FIN = ms(TS), ms(TS + 25 * MIN)                      # dos trozos de 10 minutos y uno de 5


class Calla:
    """La fuente de siempre, sin las `n` ultimas operaciones de cada ventana pedida (lo pedido por id, entero)."""

    def __init__(self, venue: str, filas: list[dict], n: int):
        self.venue, self.filas, self.n, self.pedidos = venue, filas, n, []

    def lineas(self, url):
        raise AssertionError("esta fuente no tiene ficheros")

    def json(self, url, params, pausa=0):
        if es_vela(url):
            return RedMuestra(self.venue, self.filas).json(url, params)
        self.pedidos.append(dict(params))
        hora = {"binance_spot": "T", "binance_usdm": "T", "deribit_perp": "timestamp"}.get(self.venue, "ts")
        fin = {"bitget_usdt": "endTime", "binance_spot": "endTime", "binance_usdm": "endTime", "deribit_perp": "end_timestamp"}
        if self.venue.startswith("okx"):
            limite = int(params["after"]) - 1 if int(params["type"]) == 2 else None
        else:
            limite = params.get(fin[self.venue])
        filas = self.filas
        if limite is not None:
            dentro = [x for x in filas if int(x[hora]) <= limite]
            filas = dentro[:len(dentro) - self.n]
        if self.venue.startswith("okx"):
            return RedOkx(filas, limite=100).json(url, params)
        return RedMuestra(self.venue, filas).json(url, params)


def filas_de(venue: str, horas: list[int]) -> list[dict]:
    """Una operacion en cada ms de `horas`, con el formato de cada fuente (BTC)."""
    if venue == "bitget_usdt":
        return [{"tradeId": str(10**6 + i), "price": "100000", "size": "1", "side": "Buy", "ts": str(t), "symbol": "BTCUSDT"}
                for i, t in enumerate(horas)]
    if venue.startswith("binance"):
        return [{"a": 100 + i, "p": "100000", "q": "1", "f": i, "l": i, "T": t, "m": False} for i, t in enumerate(horas)]
    if venue.startswith("okx"):
        inst = R.OF.MERCADOS[venue].instrumentos["BTC"]
        return [_okx(500 + i, t, "100000", "1", "buy", inst) for i, t in enumerate(horas)]
    if venue == "deribit_perp":
        return [{"timestamp": t, "_crudo": json.dumps({
            "timestamp": t, "price": 100000.0, "direction": "buy", "instrument_name": "BTC-PERPETUAL", "trade_seq": i, "amount": 10.0,
            "trade_id": str(9000 + i), "contracts": 1.0})} for i, t in enumerate(horas)]
    raise AssertionError(venue)


def lee(venue: str, red, ini: int = INI, fin: int = FIN) -> list[int]:
    return [op.ts_ms for op in R.FUENTES[venue](red, venue, "BTC", ini, fin) if not isinstance(op, R.Nota)]


CON_VENTANA = ["bitget_usdt", "binance_spot", "binance_usdm", "okx_spot", "okx_swap"]       # deribit_perp cuenta: aparte, abajo
CADA_SEGUNDO = [t for t in range(INI - 120_000, FIN + 300_000, 1000)]
SUYAS = [t for t in CADA_SEGUNDO if INI <= t < FIN]


@pytest.mark.parametrize("v", CON_VENTANA)
@pytest.mark.parametrize("n", [0, 1, 5, 59, 60, 61])
def test_1_las_ultimas_de_la_ventana_no_se_pierden(v, n):
    """Una operacion por segundo: en los 60 s de mas caben 60. Se puede callar hasta esas 60; con 61 ya falta la ultima.
    Binance no: la ventana solo le da la primera pagina, y las demas las pide por numero desde la ultima que llego.
    OKX (LR8-B) no da un minuto corto: si no ve ninguna de despues, no sabe si faltan las ultimas y queda pendiente."""
    if v.startswith("okx") and n >= 60:
        with pytest.raises(R.Pendiente, match="no se sabe si faltan"):
            lee(v, Calla(v, filas_de(v, CADA_SEGUNDO), n))
        return
    dadas = lee(v, Calla(v, filas_de(v, CADA_SEGUNDO), n))
    assert dadas == sorted(dadas) and len(dadas) == len(set(dadas))                  # en orden y ninguna repetida
    if n <= 60 or v.startswith("binance"):
        assert dadas == SUYAS
    else:
        assert set(dadas) < set(SUYAS) and FIN - 1000 not in dadas


@pytest.mark.parametrize("v", CON_VENTANA)
@pytest.mark.parametrize("n", [0, 1])
def test_1_los_dos_bordes_de_la_ventana_al_ms(v, n):
    """El ms anterior al final entra y el del final no, tambien entre dos trozos: ni una de menos, ni una dos veces."""
    corte = INI + R.TROZO_MS
    horas = [INI - 1, INI, corte - 1, corte, corte + 1, corte + R.TROZO_MS + 1, FIN - 1, FIN, FIN + 1]
    if n:                                                                           # la que se calla, siempre fuera de lo pedido
        horas = sorted([*horas, corte + 50_000, corte + R.TROZO_MS + 50_000, FIN + 50_000])
    assert lee(v, Calla(v, filas_de(v, horas), n)) == [t for t in horas if INI <= t < FIN]


@pytest.mark.parametrize("v", CON_VENTANA)
def test_1_en_un_tramo_de_un_minuto_con_todo_en_su_final(v):
    """Las tres operaciones del minuto son las ultimas de su ventana: antes el minuto salia con cero."""
    fin = INI + 60_000
    horas = [INI - 5_000, fin - 300, fin - 200, fin - 100, *range(fin, fin + 60_000, 10_000)]        # la de antes: sin ella Binance no cuenta
    assert lee(v, Calla(v, filas_de(v, horas), 3), INI, fin) == horas[1:4]


@pytest.mark.parametrize("v", CON_VENTANA)
def test_1_sin_ninguna_operacion_ni_despues(v):
    """Ausente: una ventana vacia sigue siendo ninguna operacion, y lo que solo hay despues del final no entra. En Binance un cero hay que
    probarlo con el numero de la de antes y el de la de despues (LR8-D). En OKX
    (LR8-B), sin una de antes y otra de despues no se sabe si estaba quieto: pendiente."""
    if v.startswith("okx"):
        for horas in ([], [FIN, FIN + 1, FIN + 59_999]):
            with pytest.raises(R.Pendiente, match="se acaba antes"):
                lee(v, Calla(v, filas_de(v, horas), 0))
        assert lee(v, Calla(v, filas_de(v, [INI - 1, FIN]), 0), FIN - 60_000, FIN) == []
        return
    if v.startswith("binance"):
        with pytest.raises(R.Pendiente, match="ninguna operacion hasta 6 h despues"):
            lee(v, Calla(v, [], 3))
        with pytest.raises(R.Pendiente, match="no da la operacion de antes del hueco, que empieza en la 100"):
            lee(v, Calla(v, filas_de(v, [FIN, FIN + 1, FIN + 59_999]), 0))
        assert lee(v, Calla(v, filas_de(v, [INI - 1, FIN, FIN + 1]), 0)) == []
        return
    assert lee(v, Calla(v, [], 3)) == []
    assert lee(v, Calla(v, filas_de(v, [FIN, FIN + 1, FIN + 59_999]), 0)) == []


@pytest.mark.parametrize("v", CON_VENTANA)
def test_1_con_mas_de_una_pagina(v):
    """Mas de 1000 (o de 100, en OKX) por ventana: las de mas no descolocan la paginacion."""
    horas = list(range(INI - 5_000, INI + 700_000, 137))
    assert lee(v, Calla(v, filas_de(v, horas), 40), INI, INI + 610_000) == [t for t in horas if INI <= t < INI + 610_000]


@pytest.mark.parametrize("n", [0, 1, 5, 59, 60, 61, 299, 300])
def test_1_deribit_da_las_suyas_o_lo_dice(n):
    """Cuenta los trade_seq hasta pasado el final (LR8-C: tambien lo de hoy): no depende de cuanto se calle la ventana."""
    v = "deribit_perp"
    red = Calla(v, filas_de(v, CADA_SEGUNDO), n)
    if n < 299:                                                                      # queda una de 1 s despues del final, o mas
        assert lee(v, red) == SUYAS
    else:
        with pytest.raises(R.Pendiente, match="se acaba en la operacion|ninguna operacion en las 6 h"):
            lee(v, red)
    for filas in ([], filas_de(v, [FIN, FIN + 1, FIN + 59_999])):                    # sin ninguna de antes no se certifica un cero
        with pytest.raises(R.Pendiente, match="ninguna operacion en las 6 h de antes"):
            lee(v, Calla(v, filas, 0))


def _minuto(ops: int) -> dict:
    return {D(100000): [D(ops), D(0), D(100000 * ops), D(0), ops, 0]}


async def test_1_de_punta_a_punta_el_ultimo_minuto_no_queda_corto():
    """La reposicion entera de Bitget: cada minuto del hueco con sus 60 operaciones, tambien los que cierran un trozo."""
    v, b = "bitget_usdt", Base()
    for i in range(1, 6):
        b.cob[v, "BTC", TS - i * MIN] = [60, 60, True]
        b.celdas[v, "BTC", TS - i * MIN] = _minuto(60)
    b.gaps.append({"id": 1, "venue": v, "symbol": "BTC", "start_ts": TS, "end_ts": TS + 25 * MIN, "status": "unrecoverable",
                   "recovery_metadata": {}, "evidence_type": "disconnect"})
    horas = [t for t in range(ms(TS - 10 * MIN), FIN + 300_000, 1000)]
    inf = await R.repone(b, Calla(v, filas_de(v, horas), 5), (v,), TS - MIN, TS + 30 * MIN, contraste_n=5, escribe=True,
                         ahora=TS + timedelta(days=1), log=lambda x: None)
    assert [m["operaciones"] for m in inf["minutos"]] == [60] * 25 and R.codigo(inf) == 0
    assert all(b.celdas[v, "BTC", TS + i * MIN] == _minuto(60) for i in range(25))


def test_1_coinbase_no_pide_hasta_una_hora():
    """Coinbase pide por numero de operacion: no hay un final de ventana que se quede corto. (Bybit tampoco: baja el dia entero
    y un fichero que acaba antes de tiempo tiene su propia regla, tests/test_l53r_ficheros.py.)"""
    activo, red, vivo = MUESTRAS["coinbase_spot"]
    pedidos: list[dict] = []

    class Apunta:
        def json(self, url, params, pausa=0):
            pedidos.append(dict(params))
            return red.json(url, params, pausa)

    assert [op.id for op in R.FUENTES["coinbase_spot"](Apunta(), "coinbase_spot", activo, M0, M1)] == [str(vivo["trade_id"])]
    assert pedidos and all(p.keys() <= {"limit", "after"} for p in pedidos)
