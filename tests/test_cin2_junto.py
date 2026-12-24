"""CIN-2 con COMB1, por los dos colectores de verdad con Postgres (tests/comb1_bolsas.py): lo que una bolsa salta, lo que llega y no se
entiende y lo que repite al volver de un corte nunca pasan por silencio suyo en el total de los dos mercados, ni por segundos oidos."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import comb1_bolsas
import pytest
import test_l73t_corte_tarde as l73t
from comb1_bolsas import Colector, Conexion, Mercado, Op, filas
from test_comb1_total import QUE, M, _latido, _por, base, conn  # noqa: F401 -- base y conn son fixtures
from test_orderflow import MUESTRAS

import app.escucha as oido
import app.orderflow as of
import app.scalp_collector as sc
import app.ws_collector as ws

OTRA = {"binance": "bybit", "bybit": "binance"}
ORIGINAL = comb1_bolsas.mensaje


async def _corre(monkeypatch, conn, que, mercados, fin, metidos=()) -> dict:  # noqa: F811
    """`metidos`: [(cuando se lee, mercado, mensaje en crudo)], ademas de la cinta. Devuelve (paso, moneda, ventana) -> sus filas."""
    c = Colector(monkeypatch, conn, que, mercados, fin)
    c.eventos = sorted([*c.eventos, *((t, 2, m, x) for t, m, x in metidos)], key=lambda e: e[:2])
    await c.corre()
    return {(paso, *k): f for paso in (5, 60) for k, f in (await filas(conn, que, paso)).items()}


def _numera(monkeypatch, *cintas) -> None:
    """Cada moneda de cada bolsa, de una en una sobre su cinta entera: lo que luego no se sirva deja su salto."""
    numero = {}
    for mercado, ops in cintas:
        for moneda in {o.moneda for o in ops}:
            numero |= {(mercado, moneda, o.ms): 7_000_000 + i for i, o in enumerate(sorted((o for o in ops if o.moneda == moneda), key=lambda o: o.ms))}

    def mensaje(mercado: str, o: Op) -> str:
        m, n = json.loads(ORIGINAL(mercado, o)), numero.get((mercado, o.moneda, o.ms))
        if n is not None and mercado == "binance":
            m["data"]["a"] = n
        elif n is not None:
            m["data"][0]["i"] = str(n)
        return json.dumps(m)

    monkeypatch.setattr(comb1_bolsas, "mensaje", mensaje)


# ------------------------------------------------------------------------------------------------- 1 · un salto no es silencio
@pytest.mark.parametrize("salta", [True, False])
@pytest.mark.parametrize("bolsa,moneda", [("binance", "ETH"), ("binance", "BTC"), ("bybit", "BTC")])
async def test_un_salto_de_4_s_en_una_bolsa_no_entra_como_cero(bolsa, moneda, salta, conn, monkeypatch):  # noqa: F811
    """A una bolsa le faltan las cinco de +0.5 a +4.5 con la conexion abierta, y la otra opera. Sin total en esa ventana y con el en las
    de al lado; si de verdad no opero nadie (los numeros siguen), cuenta como cero."""
    antes = _por(moneda, *(-69.9 + 0.25 * i for i in range(278)))  # 278 seguidas: la cuenta ya esta probada (RACHA_MIN)
    faltan = _por(moneda, 0.5, 1.5, 2.5, 3.5, 4.5)
    luego = _por(moneda, *(5.5 + i for i in range(80)))
    otra = _latido("SOL", -69.0, 90.0)
    _numera(monkeypatch, (bolsa, [*antes, *(faltan if salta else ()), *luego]))
    enfrente = [*_por(moneda, *(-8.0 + i for i in range(98))), *_latido("SOL", -69.0, 90.0)]
    hay = await _corre(monkeypatch, conn, "spot", {bolsa: Mercado([*antes, *luego, *otra], [Conexion(M - 70)]),
                                                  OTRA[bolsa]: Mercado(enfrente, [Conexion(M - 70)])}, M + 260)
    v = hay[5, moneda, M]
    assert bolsa not in v and ("combined" in v) is not salta
    assert salta or v["combined"][:3] == v[OTRA[bolsa]][:3]
    for t in (M - 5, M + 5, M + 10):  # al lado, las dos operaron
        assert hay[5, moneda, t]["combined"][2] == sum(hay[5, moneda, t][b][2] for b in OTRA)
    assert hay[60, moneda, M][bolsa][3] == (54 if salta else 60) == hay[60, moneda, M]["combined"][3]
    assert hay[60, "SOL", M][bolsa][3] == 60


# ------------------------------------------------------------------------------------------------- 2 · lo que llega y no se entiende
def _crudo(que: str, bolsa: str, forma: str) -> str:
    """Un mensaje del canal de operaciones de ETH, de +2 s, que no se puede leer."""
    ms = (M + 2) * 1000
    if bolsa == "binance":
        d = {"e": "trade", "p": "100", "q": "1", "T": ms, "m": True}
        d = {"nulo": None, "sin_s": d, "vacio": {}, "lista": [1]}[forma]
        return json.dumps({"stream": f"ethusdt@{'aggTrade' if que == 'spot' else 'trade'}", "data": d})
    m = {"topic": "publicTrade.ETHUSDT", "ts": ms, "data": None}
    if forma == "sin_s":
        m["data"] = [{"p": "100", "v": "1", "T": ms, "S": "Buy"}]
    elif forma == "vacio":
        m["data"] = {}
    elif forma == "sin_data":
        del m["data"]
    return json.dumps(m)


ROTOS = [("spot", "binance", "nulo"), ("spot", "binance", "sin_s"), ("spot", "binance", "vacio"), ("spot", "binance", "lista"),
         ("spot", "bybit", "nulo"), ("spot", "bybit", "sin_s"), ("spot", "bybit", "sin_data"),
         ("futuros", "bybit", "nulo"), ("futuros", "bybit", "vacio"), ("futuros", "bybit", "sin_data"), ("futuros", "binance", "vacio")]


@pytest.mark.parametrize("que,bolsa,forma", ROTOS)
async def test_lo_que_no_se_entiende_del_canal_de_una_moneda_no_es_silencio(que, bolsa, forma, conn, monkeypatch):  # noqa: F811
    """La unica de ETH en [0, 5) llega sin poder leerse: esa ventana no tiene total, su minuto no dice 60 y SOL no se entera."""
    suya = [*_por("ETH", -9.0, -4.0, 6.0, 12.0), *_latido("BTC", -20, 90), *_por("SOL", -6.0, 7.0, 13.0)]
    enfrente = [*_por("ETH", -8.0, 2.0, 8.0), *_por("SOL", -5.0, 2.5, 8.0), *_latido("BTC", -20, 90)]
    mercados = {bolsa: Mercado(suya, [Conexion(M - 21)]), OTRA[bolsa]: Mercado(enfrente, [Conexion(M - 21)])}
    hay = await _corre(monkeypatch, conn, que, mercados, M + 260, [(M + 2.05, bolsa, _crudo(que, bolsa, forma))])
    assert "combined" not in hay[5, "ETH", M] and hay[5, "SOL", M]["combined"][2] == 1
    assert (hay[60, "ETH", M][bolsa][3], hay[60, "SOL", M][bolsa][3]) == (59, 60)
    assert (ws if que == "spot" else sc).ESCUCHA[bolsa].tiradas.total() == 1


@pytest.mark.parametrize("que,bolsa,raw", [
    ("spot", "binance", '{"result":null,"id":1}'), ("spot", "binance", '{"stream":"xyzusdt@aggTrade","data":null}'), ("spot", "binance", "[1]"),
    ("spot", "bybit", '{"success":true,"ret_msg":"subscribe","op":"subscribe"}'), ("spot", "bybit", '{"topic":"publicTrade.ETHUSDT","ts":1,"data":[]}'),
    ("spot", "bybit", '{"topic":"publicTrade.XYZUSDT","ts":1,"data":[{"p":"1","v":"1","T":1}]}'),
    ("futuros", "binance", '{"result":null,"id":1}'), ("futuros", "binance", '{"stream":"ethusdt@forceOrder","data":{}}'),
    ("futuros", "bybit", '{"success":true,"ret_msg":"","op":"subscribe"}'), ("futuros", "bybit", '{"topic":"publicTrade.ETHUSDT","ts":1,"data":[]}')])
async def test_lo_que_no_es_una_operacion_nuestra_no_quita_nada(que, bolsa, raw, conn, monkeypatch):  # noqa: F811
    suya = [*_por("ETH", -9.0, -4.0, 6.0, 12.0), *_latido("BTC", -20, 90)]
    mercados = {bolsa: Mercado(suya, [Conexion(M - 21)]), OTRA[bolsa]: Mercado([*_por("ETH", -8.0, 2.0, 8.0), *_latido("BTC", -20, 90)], [Conexion(M - 21)])}
    hay = await _corre(monkeypatch, conn, que, mercados, M + 260, [(M + 2.05, bolsa, raw)])
    assert hay[5, "ETH", M]["combined"][2] == 1 and hay[60, "ETH", M][bolsa][3] == 60
    assert not (ws if que == "spot" else sc).ESCUCHA[bolsa].tiradas


# ------------------------------------------------------------------------------------------------- 3 · lo que repite al volver de un corte
@pytest.mark.parametrize("repite", [0, 1, 6])
@pytest.mark.parametrize("bolsa", ["binance", "bybit"])
@pytest.mark.parametrize("que", QUE)
async def test_lo_repetido_al_volver_no_cierra_el_corte(que, bolsa, repite, conn, monkeypatch):  # noqa: F811
    """La conexion cae en +10,2 y vuelve en +20; hasta +40 no sirve nada nuevo. Antes repite las ultimas `repite` de cada moneda. El corte va
    de lo ultimo oido a lo primero nuevo, igual que si no repitiera nada: ni un total con esa bolsa a cero, ni un segundo de mas."""
    viejas = [*_latido("BTC", -20, 11), *_por("ETH", *(-19.5 + i for i in range(30)))]
    suya = [*viejas, *_latido("BTC", 40, 100), *_por("ETH", *(55.5 + i for i in range(40)))]
    enfrente = [*_latido("BTC", -20, 100), *_por("ETH", *(-19.5 + i for i in range(118)))]
    metidos = [(M + 20.05 + i / 1000, bolsa, comb1_bolsas.mensaje(bolsa, o)) for a in ("BTC", "ETH")
               for i, o in enumerate([o for o in viejas if o.moneda == a and o.ms < (M + 10.2) * 1000][-repite:] if repite else [])]
    # y ETH repite una mas cuando BTC ya ha cerrado el corte: tampoco es la primera suya
    metidos += [(M + 41.0, bolsa, comb1_bolsas.mensaje(bolsa, Op((M + 9) * 1000 + 500, "ETH", 100.0, 1.0, True)))] if repite else []
    mercados = {bolsa: Mercado(suya, [Conexion(M - 21, M + 10.2), Conexion(M + 20)]), OTRA[bolsa]: Mercado(enfrente, [Conexion(M - 21)])}
    hay = await _corre(monkeypatch, conn, que, mercados, M + 260, metidos)
    ceros = {(a, t - M) for (paso, a, t), f in hay.items() if paso == 5 and "combined" in f and bolsa not in f}
    assert ceros == set()  # de +10 a +40 BTC, y a +55 ETH, no se sabe
    assert [hay[60, a, M][bolsa][3] for a in ("BTC", "ETH")] == [30, 30]
    assert {("combined" in hay[5, "ETH", M + s]) for s in (15, 25, 35, 45, 50)} == {False}


@pytest.mark.parametrize("que", QUE)
async def test_la_moneda_que_no_vuelve_a_operar_no_alarga_el_corte_de_las_otras(que, conn, monkeypatch):  # noqa: F811
    """Tras el corte ETH solo trae una repetida y calla para siempre: BTC conserva sus segundos y sus totales; ETH no tiene total desde el
    corte, y la conexion si le cuenta los segundos (que no opere no es no oirla)."""
    suya = [*_latido("BTC", -20, 11), *_por("ETH", -9.0, 9.0), *_latido("BTC", 20, 160)]
    enfrente = [*_latido("BTC", -20, 160), *_por("ETH", *(-19.5 + i for i in range(178)))]
    metidos = [(M + 21.5, "binance", comb1_bolsas.mensaje("binance", Op((M + 9) * 1000, "ETH", 100.0, 1.0, True)))]
    mercados = {"binance": Mercado(suya, [Conexion(M - 21, M + 10.2), Conexion(M + 19)]), "bybit": Mercado(enfrente, [Conexion(M - 21)])}
    hay = await _corre(monkeypatch, conn, que, mercados, M + 400, metidos)
    assert [hay[60, "BTC", M + t]["binance"][3] for t in (0, 60)] == [50, 60]
    assert all("combined" in hay[5, "BTC", M + t] for t in range(20, 155, 5))
    assert not any("combined" in hay[5, "ETH", M + t] for t in range(10, 155, 5)) and "combined" not in hay[60, "ETH", M + 60]


# ------------------------------------------------------------------------------------------------- 4 · que numero se cuenta
def test_el_numero_de_deribit_es_el_de_su_instrumento():
    """Con los mensajes grabados: `trade_id` lo comparte la divisa entera, y contarlo daria un salto detras de otro."""
    assert [(o.activo, o.numero, o.id) for m in MUESTRAS["deribit_perp"] for o in of.interpreta("deribit_perp", m)] == [
        ("ETH", 222884001, "ETH-313974869"), ("BTC", 306866904, "453275287"), ("SOL", 15213092, "USDC-79085511")]


# ------------------------------------------------------------------------------------------------- 5 · con el corte de L73-T
@pytest.mark.parametrize("bucle", l73t.BUCLES)
async def test_tras_el_corte_por_todo_tarde_lo_viejo_no_cierra_el_corte(bucle, monkeypatch, caplog):
    """La conexion que solo trae atrasadas se corta a los 10 s. La nueva empieza con cinco de hace mas de 120 s, que se tiran, y dos que se
    guardan y son de antes del corte (una, de la misma hora que la ultima oida): el corte va de esa hora a la primera nueva, +39,9."""
    caplog.set_level(logging.WARNING)
    nueva = [*l73t._tarde(20, 5), (30, 35, "BTC"), (31, 31, "BTC"), *((t, 0.1, "BTC") for t in range(40, 200, 2))]
    b = await l73t.Bolsa(monkeypatch, bucle, [[(0, 0, "BTC"), *l73t._tarde(1, 40)], nueva]).corre()
    assert len(l73t._cortes(caplog)) == 1 and len(b.abiertas) == 2 and b.leidas == [12, len(nueva)]
    assert [b.segundos(m) for m in (0, 1, 2)] == [20, 60, 60] and b.guardadas() == 1 + 2 + 80


@pytest.mark.parametrize("bucle", l73t.BUCLES)
@pytest.mark.parametrize("tarda", [0, 30])
async def test_una_repetida_que_se_guarda_vale_para_la_cuenta_de_solo_atrasadas(bucle, tarda, monkeypatch, caplog):
    """L73T-N2 no cambia: nueva o repetida, si se guarda la conexion trae algo. Vuelven los 10 s, y en medio de diez la cuenta empieza."""
    caplog.set_level(logging.WARNING)
    await l73t.Bolsa(monkeypatch, bucle, [[(0, 0, "BTC"), *l73t._tarde(1, 11)], [(20, tarda, "BTC"), *l73t._tarde(21, 11)], [(60, 0, "BTC")]]).corre()
    assert [x.split("motivo='")[1][:4] for x in l73t._cortes(caplog)] == ["10 s", "10 s"]
    caplog.clear()
    trozo = [(0, 0, "BTC"), *l73t._tarde(1, 9)]
    await l73t.Bolsa(monkeypatch, bucle, [trozo, [*l73t._tarde(20, 9), (28.5, tarda, "BTC"), *l73t._tarde(29, 9)], [(60, 0, "BTC")]]).corre()
    assert not l73t._cortes(caplog)


@pytest.mark.parametrize("bolsa", ["binance", "bybit"])
@pytest.mark.parametrize("que", QUE)
async def test_el_total_tras_el_corte_por_todo_tarde(que, bolsa, conn, monkeypatch, caplog):  # noqa: F811
    """Una bolsa se queda atras en +10: de +132 a +142 solo trae lo de hace 121 s y se corta. La conexion de +150 empieza por tres mas de
    esas; lo primero que se guarda es de +160 (BTC) y +170 (ETH). Hasta ahi ningun total la da por callada, y despues vuelven."""
    caplog.set_level(logging.WARNING)
    suya = [*_latido("BTC", -20, 10), *_por("ETH", *(-19.5 + i for i in range(30))), *_latido("BTC", 160, 300), *_por("ETH", *(170.5 + i for i in range(120)))]
    enfrente = [*_latido("BTC", -20, 300), *_por("ETH", *(-19.5 + i for i in range(310)))]
    viejas = [(M + t, bolsa, comb1_bolsas.mensaje(bolsa, Op(round((M + t - 121) * 1000), a, 100.0, 1.0, True)))
              for t, a in [*((132 + i, "BTC") for i in range(11)), (151, "BTC"), (152, "ETH"), (153, "BTC")]]
    mercados = {bolsa: Mercado(suya, [Conexion(M - 21, M + 143), Conexion(M + 150)]), OTRA[bolsa]: Mercado(enfrente, [Conexion(M - 21)])}
    c = Colector(monkeypatch, conn, que, mercados, M + 500)
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: c.reloj, monotonic=lambda: c.reloj - M + 1000))
    eventos = [e for e in c.eventos if not isinstance(e[3], OSError)]  # la corta el colector, y no la bolsa
    c.eventos = sorted([*eventos, *((t, 2, m, x) for t, m, x in viejas)], key=lambda e: e[:2])
    await c.corre()
    assert len(l73t._cortes(caplog)) == 1
    hay = {(paso, *k): f for paso in (5, 60) for k, f in (await filas(conn, que, paso)).items()}
    assert not [k for k, f in hay.items() if k[0] == 5 and "combined" in f and bolsa not in f]
    for a, vuelve in (("BTC", 165), ("ETH", 175)):
        assert not any("combined" in hay[5, a, M + t] for t in range(10, vuelve - 5, 5))
        assert all("combined" in hay[5, a, M + t] for t in range(vuelve, 285, 5))
    assert [hay[60, "BTC", M + t][bolsa][3] for t in (0, 120, 180)] == [9, 20, 60]
