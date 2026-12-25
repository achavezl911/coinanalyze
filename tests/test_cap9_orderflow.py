"""CAP-9 · 5: el order-flow lee operacion a operacion: la ilegible calla a su moneda en su segundo y las demas del lote se guardan. Y la cuenta de
las que llegaron tarde (`fuera`) no se suma dos veces por un COMMIT sin respuesta. PostgreSQL de verdad donde se escribe."""

from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from cap9_util import Base, Corte
from lg1_mundo import corre
from test_lg1_corte import _alm
from test_ojo8_08 import LOTE, Bybit

from app import orderflow as of
from app.orderflow_cobertura import por_piezas

T = 1_797_000_030_000
LOTES = [v for v in of.MERCADOS if v not in ("binance_spot", "binance_usdm", "coinbase_spot")]


def _mensaje(venue: str, n: int = 1, activo: str = "BTC", rota: dict | None = None) -> dict:
    """Un mensaje con la forma de cada bolsa y `n` operaciones; `rota` pisa campos de la ultima."""
    inst, ops, rota = of.MERCADOS[venue].instrumentos[activo], [], rota or {}
    for i in range(1, n + 1):
        if venue.startswith("binance"):
            x = {"e": "aggTrade", "s": inst, "a": i, "p": "81000.1", "q": "0.5", "T": T + i, "m": False}
        elif venue.startswith("bybit"):
            x = {"T": T + i, "s": inst, "S": "Buy", "v": "0.5", "p": "81000.1", "i": str(i)}
        elif venue.startswith("okx"):
            x = {"instId": inst, "tradeId": str(i), "px": "81000.1", "sz": "0.5", "side": "buy", "ts": str(T + i), "count": "1"}
        elif venue == "coinbase_spot":
            x = {"type": "match", "trade_id": i, "side": "sell", "size": "0.5", "price": "81000.1", "product_id": inst,
                 "time": datetime.fromtimestamp((T + i) / 1000, UTC).isoformat().replace("+00:00", "Z")}
        elif venue == "bitget_usdt":
            x = {"ts": str(T + i), "price": "81000.1", "size": "0.5", "side": "buy", "tradeId": str(i)}
        else:
            x = {"instrument_name": inst, "price": 81000.1, "amount": 100, "direction": "buy", "trade_id": str(i), "trade_seq": i, "timestamp": T + i}
        ops.append(x)
    ops[-1] = {k: v for k, v in {**ops[-1], **rota}.items() if v != "QUITA"}
    if venue.startswith("binance"):
        return {"stream": f"{inst.lower()}@aggTrade", "data": ops[0]}
    if venue.startswith("bybit"):
        return {"topic": f"publicTrade.{inst}", "type": "snapshot", "ts": T, "data": ops}
    if venue.startswith("okx"):
        return {"arg": {"channel": "trades", "instId": inst}, "data": ops}
    if venue == "coinbase_spot":
        return ops[0]
    if venue == "bitget_usdt":
        return {"action": "update", "arg": {"instType": "USDT-FUTURES", "channel": "trade", "instId": inst}, "data": ops}
    return {"jsonrpc": "2.0", "method": "subscription", "params": {"channel": f"trades.{inst}.100ms", "data": ops}}


def _precio(venue: str) -> str:
    return "p" if venue.startswith(("binance", "bybit")) else "px" if venue.startswith("okx") else "price"


def _simbolo(venue: str) -> str:
    return "s" if venue.startswith(("binance", "bybit")) else {"o": "instId", "c": "product_id", "d": "instrument_name"}.get(venue[0], "")


def _piezas(venue: str, msg) -> tuple[list, list]:
    return por_piezas(of.interpreta, venue, msg if isinstance(msg, (str, bytes)) else json.dumps(msg), of.ACTIVO_DE[venue])


@pytest.mark.parametrize("venue", of.MERCADOS)
def test_a_trozos_un_mensaje_bueno_da_lo_mismo(venue):
    crudo = json.dumps(_mensaje(venue, 1 if venue not in LOTES else LOTE, "ETH"))
    buenas, malas = _piezas(venue, crudo)
    assert repr(buenas) == repr(of.interpreta(venue, crudo)) and malas == [] and buenas


@pytest.mark.parametrize("venue", LOTES)
def test_una_de_cuarenta_no_se_lleva_a_las_otras(venue):
    msg = _mensaje(venue, LOTE, "ETH", {_precio(venue): ""})
    with pytest.raises(Exception):  # noqa: B017 - cada bolsa el suyo
        of.interpreta(venue, json.dumps(msg))
    buenas, malas = _piezas(venue, msg)
    assert [o.id for o in buenas] == [str(i) for i in range(1, LOTE)] and malas == [(["ETH"], (T + LOTE) / 1000)]


@pytest.mark.parametrize("venue", of.MERCADOS)
def test_si_no_dice_de_que_moneda_es_la_dice_el_mensaje_o_son_todas(venue):
    """Antes una operacion sin simbolo pasaba por ser de otra moneda: ni se guardaba, ni se contaba, ni fallaba nada."""
    s = _simbolo(venue)
    if venue == "bitget_usdt":
        msg = _mensaje(venue)
        del msg["arg"]["instId"]
    else:
        msg = _mensaje(venue, 1, "SOL" if "SOL" in of.MERCADOS[venue].instrumentos else "ETH", {s: "QUITA"})
    with pytest.raises(ValueError, match="no dice de que instrumento"):
        of.interpreta(venue, json.dumps(msg))
    buenas, ((activos, hora),) = _piezas(venue, msg)
    canal = venue not in ("coinbase_spot", "bitget_usdt")
    assert buenas == [] and (len(activos) == 1 if canal else sorted(activos) == sorted(of.MERCADOS[venue].instrumentos))
    assert hora == (0.0 if venue == "coinbase_spot" else (T + 1) / 1000)


@pytest.mark.parametrize("venue", of.MERCADOS)
def test_la_de_otra_moneda_que_si_lo_dice_no_calla_a_nadie(venue):
    msg = _mensaje(venue, 1, "BTC", {} if venue == "bitget_usdt" else {_simbolo(venue): "DOGEUSDT"})
    if venue == "bitget_usdt":
        msg["arg"]["instId"] = "DOGEUSDT"
    assert of.interpreta(venue, json.dumps(msg)) == []


@pytest.mark.parametrize("crudo", ["{", "", b"\xff\xfe", '{"topic": "publicTrade.BTCUSDT", "data": '])
def test_lo_que_no_es_json_calla_a_todas(crudo):
    assert _piezas("bybit_linear", crudo) == ([], [(list(of.MERCADOS["bybit_linear"].instrumentos), 0.0)])


@pytest.mark.parametrize(("data", "de"), [(None, ["BTC"]), (["x"], ["BTC"]), ([None, {"s": "ETHUSDT"}], ["BTC", "ETH"])])
def test_un_mensaje_sin_operaciones_dentro_calla_la_suya(data, de):
    buenas, malas = _piezas("bybit_linear", {"topic": "publicTrade.BTCUSDT", "data": data})
    assert buenas == [] and [a for a, _ in malas] == [[a] for a in de]


class Lote(Bybit):
    """El segundo 30 del minuto 1 lleva el mensaje de la prueba en vez del suyo."""

    def __init__(self, reloj, cuando, rompe) -> None:
        super().__init__(reloj, cuando, "0.500")
        self.rompe = rompe

    async def late(self) -> None:
        manda = None
        while True:
            for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
                if self.viva:
                    ops = [self._op(s, "0.010")]
                    m = {"topic": f"publicTrade.{s}", "type": "snapshot", "ts": int(self.reloj.time() * 1000), "data": ops}
                    if s == "BTCUSDT" and self.reloj.time() >= self.cuando and not manda:
                        manda = self.rompe(m, [self._op(s, "0.500") for _ in range(LOTE)], self.cuando)
                        m = manda
                    self.viva.manda(m)
            await asyncio.sleep(1)


def _corre_lote(monkeypatch, rompe) -> tuple[dict, dict, dict, list]:
    m = int(time.time()) // 60 * 60 - 3600
    inicio, fuera = float(m - 60), {}

    async def principal(reloj):
        venue, alm = Lote(reloj, m + 30.0, rompe), _alm(inicio)
        monkeypatch.setattr(of, "connect", venue.connect)
        salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
        fuera.update(alm=alm, salud=salud)
        tareas = [asyncio.create_task(x) for x in (of.escucha("bybit_linear", alm, salud), venue.late())]
        await asyncio.sleep(260)
        assert not any(t.done() for t in tareas)

    corre(of, monkeypatch, inicio, principal)
    monkeypatch.undo()
    alm, salud = fuera["alm"], fuera["salud"]
    for v in [v for v in alm.coberturas if v != "bybit_linear"]:
        del alm.coberturas[v]

    async def escribe():
        async with Base() as base:
            pool = await base.pool()
            assert await of.vuelca(pool, None, alm, m + 199.0, m - 60.0)
            c = base.conn
            seg = {(f["symbol"], int(f["ts"].timestamp() - m) // 60): f["segundos"] for f in await c.fetch("SELECT * FROM orderflow_cobertura")}
            usd = {f[0]: f[1] for f in await c.fetch("SELECT symbol, sum(compra_usd) FROM orderflow_celda WHERE ts = to_timestamp($1) GROUP BY 1", m)}
            huecos = [(f["symbol"], int(f["start_ts"].timestamp() - m)) for f in await c.fetch(
                "SELECT * FROM data_gap WHERE feed='orderflow' AND end_ts > to_timestamp($1) ORDER BY 1, 2", m)]
            cinta = await c.fetchval("SELECT count(*) FROM orderflow_cinta WHERE symbol='BTC' AND ts >= to_timestamp($1) AND ts < to_timestamp($1 + 60)", m)
            await pool.close()
            return seg, usd, huecos, cinta

    seg, usd, huecos, cinta = asyncio.run(escribe())
    return {"seg": seg, "usd": usd, "huecos": huecos, "cinta": cinta, "salud": dict(salud["mal_formados"]), "caidas": dict(salud["caidas"])}


def _con(ops, *, hora=None, **campos):
    return [*ops[:-1], {**ops[-1], **campos, **({"T": int(hora * 1000)} if hora else {})}]


@pytest.mark.parametrize("caso", ["buena", "una", "todas", "sin_simbolo", "sin_mensaje", "de_hace_un_minuto", "hora_absurda"])
def test_la_bolsa_entera_hasta_la_tabla(monkeypatch, caso):
    """Con escucha() y vuelca() de verdad. Solo BTC deja de estar entero, solo en su minuto, y con su hueco."""
    def rompe(m, ops, cuando):
        ops = {"buena": ops, "una": _con(ops, v=""), "todas": [{**x, "v": ""} for x in ops],
               "sin_simbolo": [{k: v for k, v in x.items() if k != "s"} for x in ops], "sin_mensaje": ops,
               "de_hace_un_minuto": _con(ops, v="", hora=cuando - 60), "hora_absurda": _con(ops, v="", T=1)}[caso]
        return {**m, "topic": "publicTrade.", "data": [{"v": "1"}]} if caso == "sin_mensaje" else {**m, "data": ops}

    r = _corre_lote(monkeypatch, rompe)
    otros = {k: v for k, v in r["seg"].items() if k[1] >= 0 and v != 60}
    esperado = {"buena": {}, "sin_mensaje": {(a, 0): 59 for a in ("BTC", "ETH", "SOL")}, "de_hace_un_minuto": {}}.get(caso, {("BTC", 0): 59})
    assert otros == esperado, r
    assert [h for h in r["huecos"] if h[1] >= 0] == [(a, 0) for a, _ in esperado]
    assert r["salud"].get("bybit_linear", 0) == (caso != "buena") and not r["caidas"].get("bybit_linear")
    if caso == "de_hace_un_minuto":
        assert r["seg"]["BTC", -1] < r["seg"]["ETH", -1]
    guardadas = {"buena": 40, "una": 39, "todas": 0, "sin_simbolo": 0, "sin_mensaje": 0}.get(caso, 39)
    assert r["cinta"] == 59 + guardadas
    assert r["usd"]["BTC"] == (59 * D("0.010") + guardadas * D("0.500")) * D("81000.10")


def _alm_corto() -> tuple[of.Almacen, int]:
    m = int(time.time()) // 60 * 60 - 3600
    return _alm(float(m - 60)), m


def _op(ts: float, i: int, base: str = "0.5", precio: str = "81000", usd: str | None = None) -> of.Op:
    return of.Op("BTC", int(ts * 1000), D(precio), D(base), D(usd) if usd else D(precio) * D(base), True, str(i))


def _oye(alm, op: of.Op, ahora: float) -> None:
    alm.anade("bybit_linear", [op], ahora, alm.lee("bybit_linear", [op], ahora))


@pytest.mark.parametrize(("op", "seg"), [({}, 60), ({"base": "0", "usd": "0"}, 60), ({"precio": "0", "usd": "0"}, 60), ({"usd": "NaN"}, 59),
                                         ({"base": "-1"}, 59), ({"usd": "Infinity"}, 59)])
def test_la_que_no_cabe_en_las_celdas_calla_salvo_que_no_lleve_volumen(op, seg):
    """Sospecha 2 de la revision, probada: precio, cantidad o importe imposibles se tiraban con el minuto a 60 s."""
    alm, m = _alm_corto()
    alm.abre("bybit_linear", m - 30.0, m - 30.0)
    for s in range(-30, 90):
        _oye(alm, _op(m + s, s), m + s + 0.1)
    _oye(alm, _op(m + 30.5, 999, **op), m + 90.0)
    assert alm.segundos("bybit_linear", "BTC", m, m + 90.0) == seg and alm.descartadas == (op != {})


@pytest.mark.parametrize("como", ["antes", "despues"])
async def test_ningun_commit_cortado_cambia_lo_que_queda(como):
    """Cada COMMIT de vuelca(), uno a uno: celdas, cobertura (con su `fuera`) y grandes son las de siempre. La cinta, que no se repite, lo dice."""
    async def corrida(como, salta, m):
        async with Base() as base, Corte() as cable:
            pool = await cable.pool(base)
            alm = _alm(float(m - 60))
            alm.umbral["BTC"] = D(1)
            alm.abre("bybit_linear", m - 30.0, m - 30.0)
            for v in [v for v in alm.coberturas if v != "bybit_linear"]:
                del alm.coberturas[v]
            for s in range(-30, 200):
                _oye(alm, _op(m + s, s), m + s + 0.1)
            assert await of.vuelca(pool, None, alm, m + 199.0, m - 60.0)
            alm.anade("bybit_linear", [_op(m + 5, 5000), _op(m + 6, 5001)], m + 199.5, m + 199.5)  # tarde: su minuto ya se cerro
            alm.anade("bybit_linear", [_op(m + 199, 5002)], m + 199.6, m + 199.6)
            cable.arma(como, salta)
            for k in (0, 1, 2, 3, 3):
                await of.vuelca(pool, None, alm, m + 260.0 + 60 * k, m - 60.0)
            c, out = base.conn, {}
            for tabla, campos in (("celda", "ts, nivel, compra_base, compra_usd, compras"), ("cobertura", "ts, segundos, operaciones, definitivo, fuera"),
                                  ("grande", "ts, id, usd"), ("cinta", "ts, id")):
                out[tabla] = [tuple(f) for f in await c.fetch(f"SELECT {campos} FROM orderflow_{tabla} WHERE symbol='BTC' ORDER BY 1, 2")]
            out["huecos"] = [tuple(f) for f in await c.fetch("SELECT start_ts, end_ts, evidence_type, detection_reason FROM data_gap WHERE symbol='BTC' "
                                                             "ORDER BY 1, 3")]
            await pool.close()
            return out, cable.cortados

    m = int(time.time()) // 60 * 60 - 3600
    bueno, _ = await corrida(None, 0, m)
    assert sum(f[4] for f in bueno["cobertura"]) == 2
    probados = 0
    for salta in range(12):
        r, cortados = await corrida(como, salta, m)
        if not cortados:
            break
        probados += 1
        assert {k: r[k] for k in ("celda", "cobertura", "grande")} == {k: bueno[k] for k in ("celda", "cobertura", "grande")}, salta
        assert r["cinta"] == bueno["cinta"] or len(r["huecos"]) > len(bueno["huecos"]), salta
    assert probados >= 4
