"""CAP-1 · los totales de 5 s y de un minuto de futuros y contado cuando falta una operacion o una moneda llega tarde.

CIN2-N4: los futuros de Binance miran el numero de cada operacion. CIN2-N5: el silencio de una moneda numerada lo prueba su siguiente.
CIN2-N7: un mensaje con varias desordenadas. L73T-N5: una moneda tarde ella sola no esta callada. L73T-N6: la fila de 5 s se completa con
lo que llega tarde. L73T-N7: el latido dice de cuando es lo ultimo leido.

Las bolsas son las de COMB1 (tests/comb1_bolsas.py): los dos consumidores de verdad, sus volcados y Postgres. Aqui numeran: `t` en el trade
de futuros de Binance, `a` en su aggTrade, `i` seguido solo en BTC del contado de Bybit y un uuid en el lineal, que es lo que mandan."""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import uuid
from pathlib import Path
from types import SimpleNamespace

import comb1_bolsas
import pytest
from comb1_bolsas import MERCADOS, Colector, Conexion, Mercado, Op, filas
from test_cin2_saltos import VARIAS, Dado, ritmo, suelto
from test_cin2_saltos import M as M_CIN2
from test_comb1_total import QUE, M, _latido, _por, base, conn  # noqa: F401 -- base y conn son fixtures
from test_l30_ventana_tardia import Banco, _w0, banco, colector  # noqa: F401 -- banco y colector son fixtures
from test_l73t_libro_tarde import _latido as latido_futuros

import app.escucha as oido
import app.scalp_collector as sc
import app.ws_collector as ws

ORIGINAL = comb1_bolsas.mensaje
OTRA = {"binance": "bybit", "bybit": "binance"}
FIXTURE = Path(__file__).with_name("fixtures") / "binance_usdm_20261219_btc.json.gz"
BTC = "BTCUSDT_PERP.A"


def numera(monkeypatch, cintas: dict[str, list[Op]]) -> None:
    """Cada moneda de cada bolsa, de una en una sobre su cinta ENTERA: lo que luego no se sirva deja su salto."""
    numero, va = {}, {}
    for mercado, ops in cintas.items():
        for o in sorted(ops, key=lambda o: o.ms):
            va[mercado, o.moneda] = numero[mercado, o] = va.get((mercado, o.moneda), 7_000_000) + 1

    def mensaje(mercado: str, o: Op) -> str:
        m, n = json.loads(ORIGINAL(mercado, o)), numero.get((mercado, o))
        if mercado == "binance":
            m["data"] |= {"a": n, "t": n}
        else:
            m["data"][0]["i"] = str(n) if n is not None and o.moneda == "BTC" and CONTADO[0] else str(uuid.UUID(int=n or 0))
        return json.dumps(m)

    monkeypatch.setattr(comb1_bolsas, "mensaje", mensaje)


CONTADO = [False]


async def corre(monkeypatch, conn, que, mercados, fin, **k) -> tuple[Colector, dict]:  # noqa: F811
    CONTADO[0] = que == "spot"
    c = Colector(monkeypatch, conn, que, mercados, fin, **k)
    await c.corre()
    return c, {(paso, *k): f for paso in (5, 60) for k, f in (await filas(conn, que, paso)).items()}


def juzga(c: Colector, hay: dict, moneda: str, paso: int = 5) -> dict[str, list[int]]:
    """Los totales de una moneda contra la cinta entera, sin mirar nada del colector: enteros, con un cero falso o cortos."""
    cuenta: dict[str, list[int]] = {"entero": [], "cero falso": [], "corto": [], "sin total": []}
    for t, f in c.cinta(moneda, paso).items():
        fila = hay.get((paso, moneda, t), {})
        total, de = fila.get("combined"), sum(f[m][2] for m in MERCADOS)
        falso = total is not None and any(m not in fila and f[m][2] for m in MERCADOS)
        cuenta["sin total" if total is None else "cero falso" if falso else "entero" if total[2] == de else "corto"].append(t)
    return cuenta


# ------------------------------------------------------------------------------------------- las escenas (tambien las usa el banco de medidas)
def tarde_ella_sola(o: Op, moneda="ETH", desde=0.0, hasta=600.0, tarda=60.0) -> float:
    """`moneda` empieza a salir `tarda` s tarde; al acabar llega de golpe lo que quedaba y vuelve a su hora. Las otras, a la suya."""
    t = o.ms / 1000 - M
    if o.moneda != moneda or not desde <= t < hasta + tarda:
        return 0.05
    return tarda if t < hasta else max(0.05, hasta + tarda - t)


def escena_n5(monkeypatch, bolsa: str, corte: float | None = None, dura: float = 700.0) -> dict[str, Mercado]:
    ops = {m: _latido("BTC", -110, dura + 60, 0.5) + _latido("ETH", -110, dura + 60, 0.5) for m in MERCADOS}
    # un silencio de verdad de ETH en esa bolsa, mientras llega tarde: ahi el cero es bueno
    ops[bolsa] = [o for o in ops[bolsa] if o.moneda != "ETH" or not M + 300 <= o.ms / 1000 < M + 320]
    numera(monkeypatch, ops)
    con = [Conexion(M - 111)] if corte is None else [Conexion(M - 111, M + corte), Conexion(M + corte + 3)]
    cruce = tarde_ella_sola if corte is None else lambda o: tarde_ella_sola(o) if o.ms / 1000 < M + corte else 0.05
    return {bolsa: Mercado(ops[bolsa], con, cruce=cruce), OTRA[bolsa]: Mercado(ops[OTRA[bolsa]], [Conexion(M - 111)])}


def escena_n6(monkeypatch, cada: float = 20.0) -> dict[str, Mercado]:
    """Entre 13 y 17 s de retraso doce minutos: `cada` s en subir y otros tantos en bajar."""
    def va_y_viene(o: Op) -> float:
        t = o.ms / 1000 - M
        return 13 + 4 * abs((t / cada) % 2 - 1) if 0 <= t < 720 else 0.05

    ops = {m: _latido("BTC", -110, 800, 0.4) for m in MERCADOS}
    numera(monkeypatch, ops)
    return {"binance": Mercado(ops["binance"], [Conexion(M - 111)], va_y_viene), "bybit": Mercado(ops["bybit"], [Conexion(M - 111)])}


# ------------------------------------------------------------------------------------------- CIN2-N4 · los futuros miran los numeros
def _real() -> tuple[int, int, list[dict]]:
    """El fichero publico de Binance deshecho en sus operaciones, cada una con su numero; la que no tiene fila es la de X=NA."""
    d = json.loads(gzip.decompress(FIXTURE.read_bytes()))
    m, ops = d["minuto_ms"], []
    for de, a, precio, cantidad, ms, vende in d["filas"]:
        if ops and de > ops[-1]["t"] + 1:
            ops.append({"t": d["sin_fila"], "p": "0", "q": "0", "X": "NA", "T": ms + m, "m": True})
        ops += [{"t": n, "p": precio, "q": cantidad, "X": "MARKET", "T": ms + m, "m": vende} for n in range(de, a + 1)]
    return m // 1000, d["sin_fila"], ops


@pytest.mark.parametrize(("quita", "entero"), [
    ("nada", True), ("una", False), ("la NA", False), ("una y vuelve", True), ("la NA y vuelve", True), ("una y vuelve sin precio", False)])
async def test_n4_la_cinta_real_de_binance_con_una_operacion_menos(quita, entero, monkeypatch, caplog):
    m, sin_fila, ops = _real()
    assert [o["t"] for o in ops] == list(range(ops[0]["t"], ops[-1]["t"] + 1)) and sum(o["X"] == "NA" for o in ops) == 1
    quien = sin_fila if "NA" in quita else next(o["t"] for o in ops if o["T"] >= (m + 40) * 1000)
    if quita != "nada":
        i = next(i for i, o in enumerate(ops) if o["t"] == quien)
        suya = ops.pop(i)
        if "vuelve" in quita:  # llega treinta detras
            ops.insert(i + 30, suya | ({"T": None} if "sin precio" in quita else {}))
    reloj = [0.0]
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: reloj[0], monotonic=lambda: reloj[0]))
    monkeypatch.setattr(sc, "now_ms", lambda: int(reloj[0] * 1000))
    monkeypatch.setattr(sc, "time", SimpleNamespace(time=lambda: reloj[0], monotonic=lambda: reloj[0]))
    monkeypatch.setattr(sc, "TRADE_STORE", sc.TradeStore())
    escucha = oido.Escucha("binance")
    escucha.corte()
    monkeypatch.setitem(sc.ESCUCHA, "binance", escucha)
    with caplog.at_level(logging.WARNING):
        for o in ops:
            reloj[0] = (o["T"] or reloj[0] * 1000) / 1000 + 0.05
            await sc.handle_binance({"stream": "btcusdt@aggTrade", "data": {"e": "aggTrade", "E": o["T"], "s": "BTCUSDT", **o, "a": o["t"]}})
        segundos = [oido.segundos_cubiertos(m, 0, cortes=escucha.cortes(x)) for x in (BTC, "ETHUSDT_PERP.A")]
        reloj[0] += 121
        for i in (1, 2, 70):
            await sc.handle_binance({"stream": "btcusdt@aggTrade", "data": {
                "e": "aggTrade", "s": "BTCUSDT", "a": ops[-1]["t"] + i, "p": "1", "q": "1", "T": int((reloj[0] + i) * 1000 - 100), "m": True}})
            reloj[0] += i
    if quita != "una y vuelve sin precio":  # esa, ilegible, marca su minuto por si misma
        assert segundos == [60 if entero else 59, 60]
    else:
        assert segundos[0] < 60
    dichas = [x.split("minutos=")[1].split(" desde_el")[0] for x in caplog.messages if "saltada" in x]
    assert len(dichas) == (0 if entero else 1) and (entero or f"{BTC} " in dichas[0] and dichas[0].count("saltada x1") == 1)
    assert escucha.tiradas["saltada"] == (0 if entero else 1)


@pytest.mark.parametrize("cuantas", [1, 5])
async def test_n4_por_el_bucle_de_verdad_una_o_varias(cuantas, conn, monkeypatch, caplog):  # noqa: F811
    """A Binance le faltan `cuantas` de ETH con la conexion abierta, y otras tantas del borde del minuto siguiente: cada minuto dice menos de
    60 y el total de los dos, igual; BTC no se entera. A Bybit lineal le faltan las mismas y nadie puede saberlo: no las numera."""
    ops = {m: _latido("BTC", -110, 200, 0.5) + _latido("ETH", -110, 200, 0.5) for m in MERCADOS}
    numera(monkeypatch, ops)
    faltan = {round((M + s + i * 0.5) * 1000) for s in (30, 60) for i in range(cuantas)}
    sirve = {m: [o for o in x if o.moneda != "ETH" or o.ms not in faltan] for m, x in ops.items()}
    with caplog.at_level(logging.WARNING):
        _, hay = await corre(monkeypatch, conn, "futuros", {m: Mercado(x, [Conexion(M - 111)]) for m, x in sirve.items()}, M + 330)
    # de la de antes a la de despues, y el milisegundo de esta; de las del borde, medio segundo cae en el minuto de antes
    assert hay[60, "ETH", M]["binance"][3] == hay[60, "ETH", M]["combined"][3] == int(60 - (cuantas + 1) * 0.5 - 0.001 - 0.5)
    assert hay[60, "ETH", M + 60]["binance"][3] == hay[60, "ETH", M + 60]["combined"][3] == int(60 - cuantas * 0.5 - 0.001)
    assert {hay[60, "BTC", t][m][3] for t in (M, M + 60) for m in (*MERCADOS, "combined")} == {60} == {hay[60, "ETH", M]["bybit"][3]}
    texto = " ".join(x for x in caplog.messages if "saltada" in x)
    assert texto.count("ETHUSDT_PERP.A") == texto.count("saltada x") > 0 and "BTCUSDT_PERP.A" not in texto


async def test_n4_una_conexion_nueva_que_empieza_por_otro_numero_no_es_un_salto(conn, monkeypatch, caplog):  # noqa: F811
    """El corte de 30 a 33 s quita sus segundos y ninguno mas, aunque la cuenta vuelva 5.000 numeros mas alla."""
    ops = {m: _latido("BTC", -110, 200, 0.25) for m in MERCADOS}
    numera(monkeypatch, ops)
    con_numero = comb1_bolsas.mensaje

    def lejos(mercado, o):
        m = json.loads(con_numero(mercado, o))
        if mercado == "binance" and o.ms > (M + 31) * 1000:
            m["data"]["t"] += 5_000
        return json.dumps(m)

    monkeypatch.setattr(comb1_bolsas, "mensaje", lejos)
    con = {"binance": [Conexion(M - 111, M + 30), Conexion(M + 33)], "bybit": [Conexion(M - 111)]}
    with caplog.at_level(logging.WARNING):
        c, hay = await corre(monkeypatch, conn, "futuros", {m: Mercado(ops[m], con[m]) for m in MERCADOS}, M + 330)
    assert hay[60, "BTC", M]["binance"][3] == 56 and hay[60, "BTC", M + 60]["binance"][3] == 60
    assert not [x for x in caplog.messages if "saltada" in x] and not c.modulo.ESCUCHA["binance"]._numeros[BTC].faltan


# ------------------------------------------------------------------------------------------- CIN2-N5 · el silencio lo prueba la siguiente
@pytest.mark.parametrize("que,bolsa", [("spot", "binance"), ("spot", "bybit"), ("futuros", "binance")])
@pytest.mark.parametrize("salta", [True, False])
async def test_n5_el_total_espera_a_la_siguiente_de_la_moneda_numerada(que, bolsa, salta, conn, monkeypatch):  # noqa: F811
    """BTC de una bolsa calla de 0 a 20 s, y ETH habla por la misma conexion. Si faltaban cinco, el numero de la siguiente lo dice y no
    hay total; si no, los cuatro ceros son buenos y salen cuando llega."""
    faltan = _por("BTC", 0.5, 1.5, 2.5, 3.5, 4.5) if salta else []
    suya = _latido("BTC", -110, 0, 0.5) + _latido("BTC", 20.5, 90, 0.5)
    otras = _latido("ETH", -110, 90, 0.5)
    enfrente = _latido("BTC", -110, 90, 0.5) + otras
    numera(monkeypatch, {bolsa: [*suya, *faltan, *otras], OTRA[bolsa]: enfrente})
    escritos = []

    def al_escribir(sql, registros):
        if "_realtime" in sql and "'combined'" in sql:
            escritos.extend((sc.time.time(), int(r[1].timestamp()), bool(r[2])) for r in registros if r[0].startswith("BTC"))

    c, hay = await corre(monkeypatch, conn, que, {bolsa: Mercado([*suya, *otras], [Conexion(M - 111)]),
                                                 OTRA[bolsa]: Mercado(enfrente, [Conexion(M - 111)])}, M + 260, al_escribir=al_escribir)
    con_total = [t for t in range(M, M + 20, 5) if "combined" in hay[5, "BTC", t]]
    ceros = {t: x for x, t, cero in reversed(escritos) if cero}
    assert con_total == ([] if salta else [M, M + 5, M + 10, M + 15]) and set(ceros) == set(con_total)
    assert all(M + 20.5 <= x <= M + 23 for x in ceros.values())
    assert not juzga(c, hay, "ETH")["cero falso"]


@pytest.mark.parametrize(("seguidas", "espera"), [(0, False), (1, False), (oido.RACHA_MIN - 1, False), (oido.RACHA_MIN, True)])
def test_n5_solo_espera_a_la_que_ha_probado_que_va_de_una_en_una(seguidas, espera, monkeypatch):
    """Con menos de RACHA_MIN seguidas, un salto no probaria nada: vale la regla de siempre, 180 s, y el total no espera."""
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 10.0, monotonic=lambda: 0.0))
    e = oido.Escucha("binance")
    e.corte()
    e.oye("ETH", (M - 21) * 1000, "")
    for i in range(seguidas):
        e.oye("ETH", (M - 20) * 1000 + 90 * i, 7_000 + i)
    e.oye("BTC", (M + 9) * 1000, "")
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH")) is not espera
    e.oye("ETH", (M + 9) * 1000, 7_000 + seguidas)
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH"))


def test_n5_la_cuenta_que_se_apago_no_prueba_nada_aunque_luego_vaya_seguida(monkeypatch):
    """Apagada (saltaba sin que faltara nada) ya no mira sus saltos: por muy seguida que vaya despues, su siguiente no dice si falta alguna,
    y el total no la espera."""
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 10.0, monotonic=lambda: 0.0))
    monkeypatch.setattr(oido, "SALTOS_TOPE", 3)
    e = oido.Escucha("binance")
    e.corte()
    numeros = [7_000 + 10 * i for i in range(5)] + [7_041 + i for i in range(oido.RACHA_MIN + 5)]
    for i, n in enumerate(numeros):
        e.oye("ETH", (M - 21) * 1000 + 90 * i, n)
    cuenta = e._numeros["ETH"]
    assert cuenta.apagada and cuenta._racha() >= oido.RACHA_MIN and not cuenta.prueba()
    e.oye("BTC", (M + 9) * 1000, "")
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH"))


# ------------------------------------------------------------------------------------------- CIN2-N7 · varias en un mensaje, revueltas
@pytest.mark.parametrize("venue", VARIAS)
@pytest.mark.parametrize("orden", [(0, 1, 2), (1, 2, 0), (2, 1, 0), (1, 1, 2, 0)])
def test_n7_un_mensaje_revuelto_no_deja_un_tramo_que_no_falta(monkeypatch, venue, orden):
    f = ritmo()
    i = next(i for i, (t, _) in enumerate(f["BTC"]) if t >= M_CIN2 + 70)
    juntas = f["BTC"][i:i + 3]
    resto = [x for x in suelto(f) if x[1] != "BTC" or x[2][0] not in juntas]
    w = Dado(monkeypatch, venue, [*resto, (juntas[-1][0], "BTC", [juntas[k] for k in orden])], inicio=M_CIN2 - 26)
    assert w.seg("BTC", M_CIN2 + 60) == 60 and not w.alm.numeros[venue, "BTC"].perdidas


@pytest.mark.parametrize("orden", [(0, 1, 2), (1, 2, 0), (2, 0, 1)])
def test_n7_y_en_el_contado_de_bybit_tampoco(orden, monkeypatch):
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 60.0, monotonic=lambda: 60.0))
    e = oido.Escucha("bybit")
    e.corte()
    for i in range(400):
        e.oye("BTC", (M - 60) * 1000 + i * 200, 1000 + i)
    for k in orden:
        e.oye("BTC", (M + 20) * 1000 + k, 1400 + k)
    e.oye("BTC", (M + 61) * 1000, 1403)
    assert oido.segundos_cubiertos(M, 0, cortes=e.cortes("BTC")) == 60


# ------------------------------------------------------------------------------------------- L73T-N5 · una moneda tarde ella sola
@pytest.mark.parametrize("que,bolsa", [(q, b) for q in QUE for b in MERCADOS])
async def test_n5t_diez_minutos_tarde_ella_sola_sin_un_cero_falso(que, bolsa, conn, monkeypatch):  # noqa: F811
    """ETH sale 60 s tarde y BTC a su hora por la misma conexion. Ni un cero falso, tampoco en los del principio; BTC, como si nada."""
    c, hay = await corre(monkeypatch, conn, que, escena_n5(monkeypatch, bolsa), M + 900)
    eth, btc = (juzga(c, hay, m) for m in ("ETH", "BTC"))
    assert eth["cero falso"] == [] == eth["corto"] == btc["corto"] == btc["cero falso"]
    assert [t for t in btc["sin total"] if M - 100 <= t < M + 740] == []
    assert not {M - 5, M + 660, M + 700} & set(eth["sin total"])  # antes y despues, su total
    if (que, bolsa) != ("spot", "bybit") and bolsa == "binance":  # la numerada: su silencio de verdad se sabe aunque llegue tarde
        assert set(range(M + 300, M + 320, 5)) <= set(eth["entero"])
    minutos = juzga(c, hay, "ETH", 60)
    assert minutos["cero falso"] == minutos["corto"] == [] and set(range(M, M + 660, 60)) <= set(minutos["entero"])


@pytest.mark.parametrize("que,bolsa", [(q, b) for q in QUE for b in MERCADOS])
async def test_n5t_un_corte_en_medio_de_la_duda_la_cierra_en_el_corte(que, bolsa, conn, monkeypatch):  # noqa: F811
    """Se corta con ETH 60 s tarde y vuelve a su hora: lo que quedo en el socket no es silencio, ni cuando ETH ya habla."""
    corte = 400.0
    c, hay = await corre(monkeypatch, conn, que, escena_n5(monkeypatch, bolsa, corte), M + 900)
    eth = juzga(c, hay, "ETH")
    assert eth["cero falso"] == []
    assert {t for t in range(M + 345, M + 400, 5)} <= set(eth["sin total"])
    assert {t for t in range(M + 410, M + 700, 5)} <= set(eth["entero"])
    e = c.modulo.ESCUCHA[bolsa]
    simbolo = "ETH" if que == "spot" else "ETHUSDT_PERP.A"
    assert e._tarde == {} and [set(x.tarde) for x in e._cortes[-1:]] == [{simbolo}]


@pytest.mark.parametrize("que", QUE)
@pytest.mark.parametrize("bolsa", MERCADOS)
async def test_n5t_con_la_bolsa_entera_tarde_la_callada_sigue_contando_cero(que, bolsa, conn, monkeypatch):  # noqa: F811
    """La bolsa entera 100 s tarde y SOL callada en ella un minuto: ninguna va tarde contra su conexion, y el minuto tiene su total."""
    ops = {m: _latido("BTC", -110, 260, 0.5) + _latido("SOL", -110, 260, 0.5) for m in MERCADOS}
    ops[bolsa] = [o for o in ops[bolsa] if o.moneda != "SOL" or not M - 2 <= o.ms / 1000 < M + 61]
    numera(monkeypatch, ops)
    c, hay = await corre(monkeypatch, conn, que, {bolsa: Mercado(ops[bolsa], [Conexion(M - 111)], lambda _o: 100.0),
                                                 OTRA[bolsa]: Mercado(ops[OTRA[bolsa]], [Conexion(M - 111)])}, M + 460)
    assert set(hay[60, "SOL", M]) == {OTRA[bolsa], "combined"} and hay[60, "SOL", M]["combined"] == hay[60, "SOL", M][OTRA[bolsa]]
    assert not getattr(c.modulo.ESCUCHA[bolsa], "_tarde", None)


@pytest.mark.parametrize(("tarda", "callada"), [(0.0, True), (1.0, True), (1.001, False), (60.0, False)])
@pytest.mark.parametrize("nuestro", [0.0, 100.0])
def test_n5t_el_borde_y_contra_su_conexion_y_no_contra_nuestro_reloj(tarda, callada, nuestro, monkeypatch):
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 10.0 + nuestro, monotonic=lambda: 0.0))
    e = oido.Escucha("bybit")
    e.corte()
    e.oye("ETH", (M - 70) * 1000)
    e.oye("BTC", (M - 1) * 1000)
    e.oye("ETH", round((M - 1 - tarda) * 1000))
    e.oye("BTC", (M + 9) * 1000)
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH")) is callada
    # una repetida, o una de antes que la ultima suya, no dice que ahora vaya tarde ni que ya no vaya
    e.oye("ETH", (M - 65) * 1000)
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH")) is callada
    e.oye("ETH", (M + 9) * 1000)  # llega una a su hora: entre medias no habia ninguna
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH"))


def test_n5t_tarde_de_mas_de_dos_minutos_tambien_lo_dice_la_que_se_tira(monkeypatch):
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 10.0, monotonic=lambda: 0.0))
    e = oido.Escucha("bybit")
    e.corte()
    for moneda in ("ETH", "SOL"):
        e.oye(moneda, (M - 100) * 1000)
    e.oye("BTC", (M - 50) * 1000)
    e.oye("SOL", (M - 50) * 1000)
    e.oye("BTC", (M + 9) * 1000)
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH")) and oido.se_oyo_entero(M, M + 5, e.dudas("SOL"))
    e.tira("ETH", "100", "1", (M - 115) * 1000)
    e.tira("SOL", "0", "0", (M - 115) * 1000)  # sin volumen no dice nada
    assert not oido.se_oyo_entero(M, M + 5, e.dudas("ETH")) and oido.se_oyo_entero(M, M + 5, e.dudas("SOL"))
    assert oido.se_oyo_entero(M - 110, M - 105, e.dudas("ETH")) is oido.se_oyo_entero(M - 110, M - 105, e.dudas("SOL"))


# ------------------------------------------------------------------------------------------- L73T-N6 · la fila de 5 s que salio corta
@pytest.mark.parametrize("cada", [5.0, 20.0])
@pytest.mark.parametrize("que", QUE)
async def test_n6_doce_minutos_entre_13_y_17_s_y_ningun_total_corto(que, cada, conn, monkeypatch):  # noqa: F811
    c, hay = await corre(monkeypatch, conn, que, escena_n6(monkeypatch, cada), M + 1000)
    cuenta = juzga(c, hay, "BTC")
    assert cuenta["corto"] == cuenta["cero falso"] == []
    # sin total, solo las ventanas de las que ninguna llego dentro de los 15 s
    for t in cuenta["sin total"]:
        dentro = [r for o, r, _ in c.leido["binance"][0].ops if o.moneda == "BTC" and t <= o.ms / 1000 < t + 5]
        assert not dentro or min(dentro) > 15 or t < M - 100 or t > M + 750, t - M
    assert len(cuenta["entero"]) > 100


async def test_n6_los_bordes_de_los_15_s_y_de_los_2_min(banco: Banco) -> None:  # noqa: F811
    """La ventana sale con que una llegue a 15.000 ms; las demas entran hasta 120 s despues y su fila se rehace. Con todas a 15.001, no sale."""
    w = _w0()
    for venue in MERCADOS:
        await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100, venue=venue)
    await banco.vuelca((w + 9) * 1000)
    assert (await banco.fila(w, "combined"))[:2] == (2, 200.0)
    await banco.llega((w + 4) * 1000 + 15_001, (w + 4) * 1000, 7)
    await banco.vuelca((w + 21) * 1000)
    assert (await banco.fila(w))[:2] == (2, 107.0) and (await banco.fila(w, "combined"))[:2] == (3, 207.0)
    await banco.llega((w + 124) * 1000, (w + 4) * 1000, 5)
    await banco.vuelca((w + 125) * 1000)
    assert (await banco.fila(w))[:2] == (3, 112.0) and (await banco.fila(w, "combined"))[:2] == (4, 212.0)
    clave = (banco.c.simbolo, "binance", w)
    assert banco.almacen.realtime == {} and clave in banco.almacen._aparte
    await banco.vuelca((w + 5 + 140) * 1000 - 1)
    assert clave in banco.almacen._aparte  # los 15 s del plazo y los 125 de gracia de los minutos
    await banco.vuelca((w + 5 + 140) * 1000)
    assert banco.almacen._aparte == {}
    x = w + 200
    await banco.llega((x + 1) * 1000 + 15_001, (x + 1) * 1000, 100)
    await banco.vuelca((x + 18) * 1000)
    assert await banco.fila(x) is None
    await banco.llega((x + 4) * 1000 + 15_000, (x + 4) * 1000, 30)  # y ahora una a tiempo: sale con las dos
    await banco.vuelca((x + 21) * 1000)
    assert (await banco.fila(x))[:2] == (2, 130.0)


async def test_n6_un_cero_ya_escrito_se_corrige_si_despues_llega_lo_suyo(banco: Banco, monkeypatch) -> None:  # noqa: F811
    """El total salio con Bybit a cero, y 60 s despues llega una suya de esa ventana: su fila sale y el total es la suma. La de al lado,
    que nadie dio por cero, sigue sin fila."""
    w, s = _w0(), banco.c.simbolo
    escuchas = {m: oido.Escucha(m) for m in MERCADOS}
    monkeypatch.setattr(oido, "time", banco.reloj)
    monkeypatch.setattr(banco.c.mod, "ESCUCHA", escuchas)
    for e in escuchas.values():
        e.corte()
        e.oye(s, (w - 10) * 1000)
        e.oye("otra", (w - 10) * 1000)
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)
    escuchas["binance"].oye(s, (w + 1) * 1000)
    escuchas["bybit"].oye("otra", (w + 7) * 1000)
    await banco.vuelca((w + 9) * 1000)
    assert (await banco.fila(w, "combined"))[:2] == (1, 100.0) and await banco.fila(w, "bybit") is None
    await banco.llega((w + 62) * 1000, (w + 2) * 1000, 40, venue="bybit")
    await banco.llega((w + 67) * 1000, (w + 7) * 1000, 40, venue="bybit")
    await banco.vuelca((w + 69) * 1000)
    assert (await banco.fila(w, "bybit"))[:2] == (1, 40.0) and (await banco.fila(w, "combined"))[:2] == (2, 140.0)
    assert await banco.fila(w + 5, "bybit") is None and await banco.fila(w + 5, "combined") is None


# ------------------------------------------------------------------------------------------- L73T-N7 · de cuando es lo ultimo leido
def _pone(mod, monkeypatch, reloj):
    hora = SimpleNamespace(time=lambda: reloj[0], monotonic=lambda: reloj[0])
    for x in (mod, oido):
        monkeypatch.setattr(x, "time", hora)


@pytest.mark.parametrize("mercado", MERCADOS)
@pytest.mark.parametrize(("tardan", "dice"), [
    ([0.1], 0), ([60.0], 60), ([119.0], 119), ([0.2, 60.0], 0), ([60.0, 60.0], 60), ([-1.9], 0), ([15.0, 14.0], 14)])
async def test_n7t_futuros(mercado, tardan, dice, monkeypatch):
    """Tambien la que viene por delante de nuestro reloj (0 s y no -1, que es «nunca») y la de antes que la ultima (no hace mas vieja a la
    ultima)."""
    reloj = [float(M)]
    _pone(sc, monkeypatch, reloj)
    monkeypatch.setattr(sc, "now_ms", lambda: int(reloj[0] * 1000))
    monkeypatch.setattr(sc, "TRADE_STORE", sc.TradeStore())
    monkeypatch.setattr(sc, "LAST_TRADE_EVENT", dict.fromkeys(sc.LAST_TRADE_EVENT, 0.0))
    for tarda in tardan:
        o = json.loads(ORIGINAL(mercado, Op(round((M - tarda) * 1000), "BTC", 100.0, 1.0, True)))
        await (sc.handle_binance if mercado == "binance" else sc.handle_bybit)(o)
    visto = sc.LAST_TRADE_EVENT
    assert int(reloj[0] - visto[BTC, mercado]) == dice and sum(v > 0 for v in visto.values()) == 1


@pytest.mark.parametrize("mercado", MERCADOS)
@pytest.mark.parametrize(("tarda", "dice"), [(0.05, 0), (60.0, 60), (100.0, 100)])
async def test_n7t_contado(mercado, tarda, dice, conn, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ws, "LAST_EVENT_MONOTONIC", {"binance": 0.0, "bybit": 0.0})
    vistos = []
    ops = {m: _latido("BTC", -110, 100, 0.5) + _latido("ETH", -110, 100, 0.5) for m in MERCADOS}
    numera(monkeypatch, ops)

    def al_escribir(*_a):
        vistos.append(c.reloj - ws.LAST_EVENT_MONOTONIC[mercado])

    CONTADO[0] = True
    c = Colector(monkeypatch, conn, "spot", {m: Mercado(ops[m], [Conexion(M - 111)], (lambda _o: tarda) if m == mercado else (lambda _o: 0.05))
                                             for m in MERCADOS}, M + 99, al_escribir=al_escribir)
    for x in (oido, ws):
        monkeypatch.setattr(x, "time", SimpleNamespace(time=lambda: c.reloj, monotonic=lambda: c.reloj))
    await c.corre()
    assert dice <= vistos[-1] < dice + 1.1


@pytest.mark.parametrize(("atras", "estado"), [(0.1, "ok"), (35.0, "ok"), (60.0, "ok"), (89.9, "ok"), (90.0, "degraded"), (119.0, "degraded")])
async def test_n7t_una_moneda_con_pocas_operaciones_no_enciende_nada(atras, estado, monkeypatch):
    """El plazo es el de siempre, 90 s: una moneda que lleva 35 s sin operar -lo mas que se ha medido en futuros- sigue «ok»."""
    reloj = [float(M)]
    monkeypatch.setattr(sc, "time", SimpleNamespace(time=lambda: reloj[0], monotonic=lambda: reloj[0]))

    async def libros():
        return {k: 0 for k in sc.LAST_TRADE_EVENT}

    monkeypatch.setattr(sc.BOOK_STORE, "symbol_exchange_lags", libros)
    monkeypatch.setattr(sc.asyncio, "sleep", asyncio.sleep)
    dicho, detalle = await latido_futuros(monkeypatch, reloj[0], atras)
    assert dicho == estado and f"trade_binance_BTC:{int(atras)}s" in detalle


async def test_n6_la_que_llega_mientras_se_escribe_su_cero_tambien_lo_corrige(banco: Banco, monkeypatch) -> None:  # noqa: F811
    """El total sale con Bybit a cero, y la unica suya de esa ventana llega con la base a medio escribirlo: el volcado siguiente lo rehace."""
    w, s = _w0(), banco.c.simbolo
    escuchas = {m: oido.Escucha(m) for m in MERCADOS}
    monkeypatch.setattr(oido, "time", banco.reloj)
    monkeypatch.setattr(banco.c.mod, "ESCUCHA", escuchas)
    for e in escuchas.values():
        e.corte()
        e.oye(s, (w - 10) * 1000)
        e.oye("otra", (w - 10) * 1000)
    await banco.llega((w + 1) * 1000, (w + 1) * 1000, 100)
    escuchas["binance"].oye(s, (w + 1) * 1000)
    await banco.vuelca((w + 9) * 1000)
    assert await banco.fila(w, "combined") is None  # de Bybit aun no hay prueba
    escuchas["bybit"].oye("otra", (w + 7) * 1000)
    llegadas = []

    async def a_medias():
        if not llegadas:
            llegadas.append(1)
            await banco.llega((w + 30) * 1000, (w + 2) * 1000, 40, venue="bybit")

    banco.conn.despues = a_medias
    await banco.vuelca((w + 30) * 1000)
    assert llegadas and (await banco.fila(w, "combined"))[:2] == (1, 100.0) and await banco.fila(w, "bybit") is None
    await banco.vuelca((w + 32) * 1000)
    assert (await banco.fila(w, "bybit"))[:2] == (1, 40.0) and (await banco.fila(w, "combined"))[:2] == (2, 140.0)


# ------------------------------------------------------------------------------------------- CAP1-N3 · se corta antes de leer la primera tardia
@pytest.mark.parametrize("que,bolsa,numerada", [("spot", "binance", "ETH"), ("spot", "bybit", "BTC"), ("futuros", "binance", "ETH")])
async def test_n3_cortada_antes_de_la_primera_tardia_la_numerada_no_deja_ceros(que, bolsa, numerada, conn, monkeypatch):  # noqa: F811
    """La moneda se retrasa 60 s y a los 40 se corta, sin haber leido ninguna suya tarde. Los numeros no llegaron a decir que callara: sin
    total desde lo ultimo suyo hasta el corte, y todos los demas, buenos."""
    otra = "SOL"
    ops = {m: _latido(numerada, -110, 200, 0.5) + _latido(otra, -110, 200, 0.5) for m in MERCADOS}
    numera(monkeypatch, ops)
    con = {bolsa: [Conexion(M - 111, M + 40), Conexion(M + 43)], OTRA[bolsa]: [Conexion(M - 111)]}
    tarda = {bolsa: lambda o: 60.0 if o.moneda == numerada and M <= o.ms / 1000 < M + 40 else 0.05, OTRA[bolsa]: lambda _o: 0.05}
    c, hay = await corre(monkeypatch, conn, que, {m: Mercado(ops[m], con[m], cruce=tarda[m]) for m in MERCADOS}, M + 400)
    suya = juzga(c, hay, numerada)
    assert suya["cero falso"] == [] and {t for t in suya["sin total"] if M - 100 <= t < M + 180} == set(range(M, M + 40, 5))
    assert {t for t in range(M - 100, M + 180, 5)} - {M + 40} <= set(juzga(c, hay, otra)["entero"])


@pytest.mark.parametrize(("seguidas", "callada"), [(0, True), (oido.RACHA_MIN - 1, True), (oido.RACHA_MIN, False)])
def test_n3_el_corte_no_da_por_callada_a_la_numerada(seguidas, callada, monkeypatch):
    """La que no se numera, o aun no ha probado que va de una en una, sigue con la regla de siempre (180 s)."""
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 60.0, monotonic=lambda: 0.0))
    e = oido.Escucha("binance")
    e.corte()
    e.oye("ETH", (M - 40) * 1000, "")
    e.oye("ETH", (M - 21) * 1000, "")
    for i in range(seguidas):
        e.oye("ETH", (M - 20) * 1000 + 90 * i, 7_000 + i)
    suya = e._suyas["ETH"]
    e.oye("BTC", (M + 30) * 1000, "")
    e.corte()
    e.oye("BTC", (M + 33) * 1000, "")
    e.oye("ETH", (M + 34) * 1000, 9_000)
    e.oye("BTC", (M + 50) * 1000, "")
    e.oye("ETH", (M + 50) * 1000, 9_001)
    assert oido.se_oyo_entero(M, M + 5, e.dudas("ETH")) is callada
    assert oido.se_oyo_entero(suya - 1, suya - 0.5, e.dudas("ETH")) and oido.se_oyo_entero(M + 40, M + 45, e.dudas("ETH"))
