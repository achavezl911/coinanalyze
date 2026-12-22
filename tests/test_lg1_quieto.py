"""LG1 · punto 4: un activo sin operaciones no esta mudo si su conexion entrega otra cosa de el. En Deribit, ticker.agg2: uno
por segundo y activo. Los mensajes tienen la forma capturada el 2026-12-22 (scripts-lg1/deribit_vivo.py)."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from decimal import Decimal as D

import pytest
from lg1_mundo import Venue, corre

from app import orderflow as of

M = 1_797_929_820
INST = of.MERCADOS["deribit_perp"].instrumentos
TICKER = ('{"jsonrpc":"2.0","method":"subscription","params":{"channel":"ticker.SOL_USDC-PERPETUAL.agg2","data":{'
          '"timestamp":1797929844226,"state":"open","stats":{"high":58.282,"low":56.429,"volume":14520265.35400001,'
          '"price_change":-0.7362,"volume_usd":834450887.35,"volume_notional":834571967.470731},"index_price":57.5726,'
          '"instrument_name":"SOL_USDC-PERPETUAL","last_price":57.574,"settlement_price":56.9522,"min_price":56.42,'
          '"max_price":58.724,"open_interest":418539.675,"mark_price":57.5721,"interest_value":0.0,"best_ask_price":57.574,'
          '"best_bid_price":57.573,"current_funding":0.0,"estimated_delivery_price":57.5726,"funding_8h":2.0e-8,'
          '"best_ask_amount":1368.958,"best_bid_amount":48.766}}}')


class Deribit(Venue):
    """trades.<inst>.100ms y ticker.<inst>.agg2. `opera(activo, t)`, `avisa(activo, t)` y `precio(activo, t)` los pone la
    prueba; el pong de public/test llega siempre."""

    def __init__(self, reloj, opera, avisa, precio) -> None:
        super().__init__(reloj)
        self.opera, self.avisa, self.precio, self.n = opera, avisa, precio, 0

    async def abre(self, c) -> None:
        await super().abre(c)
        c.canales = set()

    async def recibe(self, c, texto) -> None:
        m = json.loads(texto)
        if m["method"] == "public/subscribe":
            c.canales |= set(m["params"]["channels"])
            c.manda({"jsonrpc": "2.0", "id": m["id"], "result": m["params"]["channels"], "testnet": False})
        else:
            c.manda({"jsonrpc": "2.0", "id": m["id"], "result": {"version": "1.2.26"}, "testnet": False})

    async def late(self) -> None:
        while True:
            t, c = self.reloj.time(), self.viva
            for a, i in INST.items() if c else ():
                p = self.precio(a, t)
                if f"trades.{i}.100ms" in c.canales and self.opera(a, t):
                    self.n += 1
                    c.manda({"jsonrpc": "2.0", "method": "subscription", "params": {"channel": f"trades.{i}.100ms", "data": [
                        {"timestamp": int(t * 1000), "price": p, "direction": "sell", "index_price": p,
                         "instrument_name": i, "trade_seq": self.n, "amount": 1.0, "mark_price": p, "tick_direction": 2,
                         "trade_id": f"{a}-{self.n}", "contracts": 1.0}]}})
                if f"ticker.{i}.agg2" in c.canales and self.avisa(a, t):
                    c.manda(TICKER.replace("SOL_USDC-PERPETUAL", i).replace('"last_price":57.574', f'"last_price":{p}'))
            await asyncio.sleep(1)


def _corre(monkeypatch, dura: float, opera, avisa=lambda _a, _t: True, precio=lambda a, _t: {"BTC": 88000.5}.get(a, 57.5)):
    fuera = {}

    async def principal(reloj):
        venue = Deribit(reloj, opera, avisa, precio)
        monkeypatch.setattr(of, "connect", venue.connect)
        alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), M)
        salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
        fuera.update(alm=alm, v=venue, salud=salud)
        tareas = [asyncio.create_task(x) for x in (  # noqa: F841 -- que no se las lleve el recolector
            of.escucha("deribit_perp", alm, salud), venue.late())]
        await asyncio.sleep(dura)

    corre(of, monkeypatch, M, principal)
    alm = fuera["alm"]
    return lambda a: [alm.segundos("deribit_perp", a, M + 60 * k, M + dura) for k in range(1, int(dura) // 60)], fuera


def _calla(activo: str, desde: float, hasta: float):
    return lambda a, t: a != activo or not M + desde <= t < M + hasta


def test_eth_de_deribit_quieto_tres_minutos_no_es_un_hueco(monkeypatch):
    seg, f = _corre(monkeypatch, 420, _calla("ETH", 70, 260))
    assert seg("ETH") == [60] * 6 == seg("BTC") and not f["salud"]["caidas"] and not f["salud"]["mal_formados"]
    assert f["alm"].minutos[("deribit_perp", "ETH", M + 60)].ops == 10  # y sus operaciones, las que hubo


def test_si_la_conexion_tampoco_entrega_su_aviso_esta_mudo_como_antes(monkeypatch):
    """Solo llegan las otras dos monedas y los pongs: desde su ultimo mensaje no se le oye."""
    calla = _calla("ETH", 70, 260)
    seg, _ = _corre(monkeypatch, 420, calla, calla)
    assert seg("ETH") == [9, 0, 0, 40, 60, 60] and seg("BTC") == [60] * 6


def test_si_el_aviso_dice_que_se_opero_y_aqui_no_llego_nada_esta_mudo(monkeypatch):
    """A3: el venue deja de mandar las operaciones de UN activo. Su ticker sigue, pero con otro ultimo precio."""
    seg, _ = _corre(monkeypatch, 420, _calla("ETH", 70, 260),
                    precio=lambda a, t: 2900.0 + (int(t - M) // 5 if a == "ETH" else 0))
    assert seg("ETH")[1:3] == [0, 0] and seg("ETH")[4:] == [60, 60] and seg("SOL") == [60] * 6


def test_los_tres_quietos_con_avisos_no_tumban_la_conexion_y_sin_avisos_si(monkeypatch):
    def quietos(_a, t):
        return not M + 70 <= t < M + 200
    seg, f = _corre(monkeypatch, 300, quietos)
    assert seg("SOL") == [60] * 4 and not f["salud"]["caidas"]
    _, f = _corre(monkeypatch, 300, quietos, quietos)
    assert f["salud"]["caidas"]["deribit_perp"] >= 1


@pytest.mark.parametrize(("hueco", "mudo"), [(59, False), (60, False), (61, True)])
def test_el_borde_de_los_60_s_sin_operaciones_ni_avisos(monkeypatch, hueco, mudo):
    calla = _calla("ETH", 71, 70 + hueco)  # la ultima, en +70; la siguiente, `hueco` s despues
    seg, _ = _corre(monkeypatch, 300, calla, calla)
    assert (sum(seg("ETH")) < 240) is mudo


def test_un_aviso_tarde_repetido_o_que_no_es_de_los_tres_no_estropea_nada():
    m = of.MERCADOS["deribit_perp"]
    assert of.senal_de_vida(m, TICKER) == ("SOL", D("57.574"))
    assert of.interpreta("deribit_perp", TICKER) == []
    assert of.senal_de_vida(m, TICKER.replace("SOL_USDC-", "XRP_USDC-")) is None
    assert of.senal_de_vida(m, TICKER.replace('"last_price":57.574', '"last_price":null')) is None
    assert of.senal_de_vida(m, '{"jsonrpc":"2.0","id":3,"result":["ticker.ETH-PERPETUAL.agg2"]}') is None
    assert of.senal_de_vida(m, b"pong") is None
    alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), M)
    alm.coberturas["deribit_perp"].abre(M)
    for t in (30, 30, 80, 80, 130, 175):
        alm.vive("deribit_perp", "ETH", M + t)
    assert alm.segundos("deribit_perp", "ETH", M + 60, M + 180) == 60 and not alm.mudos and not alm.minutos


def test_el_reloj_atras_con_avisos_no_da_segundos_de_mas_ni_negativos():
    alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), M)
    alm.coberturas["deribit_perp"].abre(M)
    for t in (*range(200), *range(100, 300)):
        alm.vive("deribit_perp", "ETH", M + t)
    seg = [alm.segundos("deribit_perp", "ETH", M + 60 * k, M + 300) for k in range(5)]
    assert seg == [60] * 5


def test_solo_deribit_pide_avisos_y_van_aparte_de_las_operaciones():
    con = {v for v, m in of.MERCADOS.items() if m.vida}
    assert con == {"deribit_perp"}
    pide = json.loads(of.MERCADOS["deribit_perp"].vida)
    assert pide["params"]["channels"] == [f"ticker.{i}.agg2" for i in INST.values()]
    assert "ticker" not in of.MERCADOS["deribit_perp"].suscribir
