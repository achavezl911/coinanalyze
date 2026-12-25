"""LR10-S · ningun minuto corto dice que esta entero: los colectores de contado y de futuros.

Las seis vias medidas (LR10-R y su auditoria), una bolsa falsa con la cinta conocida y 200 corridas al azar."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import random
import re
import time
from pathlib import Path

import asyncpg
import pytest
from lr10s_bolsa import SIMBOLOS, VIAS, Bolsa, Op, Tramo, cinta, cuenta, esperada, segundos
from websockets.exceptions import ConnectionClosedError, ConnectionClosedOK
from websockets.frames import Close

import app.scalp_collector as sc
import app.ws_collector as ws
from app import escucha as oido
from app.config import Settings
from app.escucha import Escucha

M = 1_798_000_020 // 60 * 60  # un minuto en punto
INF = math.inf


def _op(t: float, moneda: str = "BTC") -> Op:
    return Op(round(t * 1000), moneda, 100.0, 1.0, True)


async def _corre(monkeypatch, via, ops, tramos, **k):
    return await Bolsa(monkeypatch, via, sorted(ops, key=lambda o: o.ms), tramos, **k).corre()


def _dice(via, r, moneda="BTC", minuto=M):
    fila = r.filas.get((moneda, minuto))
    return None if fila is None else (cuenta(via, fila), segundos(via, fila))


# --- las seis vias, en los cuatro consumidores
@pytest.mark.parametrize("via", VIAS)
async def test_a_leyendo_con_retraso_el_minuto_acaba_en_lo_ultimo_que_se_leyo(via, monkeypatch):
    """Una por segundo desde el :00; leyendo con 19,9 s de retraso, la conexion cae en el :59,95 tras leer la del :40."""
    ops = [_op(M - 60 + s) for s in range(240)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 59.95, lambda _t: 19.9), Tramo(M + 62, M + 62, M + 200, para=True)])
    assert _dice(via, r) == (41, 40)
    assert _dice(via, r, minuto=M + 60) == (58, 58)


@pytest.mark.parametrize("via", VIAS)
async def test_b_la_vuelta_cuenta_desde_la_primera_operacion_y_no_al_abrir(via, monkeypatch):
    ops = [_op(M - 60 + s) for s in range(240)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M - 20), Tramo(M - 0.4, M + 27, M + 200, para=True)])
    assert _dice(via, r) == (33, 33)


@pytest.mark.parametrize("via", VIAS)
@pytest.mark.parametrize(("ultima", "primera", "dicen"), [
    (59.999, 62.0, (59, 58)),  # un milisegundo antes del borde
    (60.0, 62.0, (60, 58)),  # la ultima oida ya es del minuto siguiente: este esta entero
    (30.0, 30.2, (59, 60)),  # el corte mas corto
    (50.0, 60.0, (50, 59)),  # vuelve en el borde justo: en ese mismo milisegundo pudo haber otra antes
    (55.0, 59.999, (55, 59)),  # vuelve antes del borde, pero a menos de CRUCE_S: el siguiente lo prueba su primera operacion
])
async def test_c_siempre_por_debajo_y_un_corte_nunca_dice_60(via, ultima, primera, dicen, monkeypatch):
    ops = [_op(M - 60 + s / 2) for s in range(400)] + [_op(M + ultima), _op(M + primera)]
    ops = [o for o in ops if not ultima * 1000 < o.ms - M * 1000 < primera * 1000]
    r = await _corre(monkeypatch, via, ops, [
        Tramo(M - 61, M - 60, M + ultima + 0.06), Tramo(M + ultima + 0.07, M + primera, M + 130, para=True)])
    esperado = (dicen[0], 60 if dicen[1] == 59 and primera < 60 else dicen[1])
    assert (_dice(via, r)[1], _dice(via, r, minuto=M + 60)[1]) == esperado


@pytest.mark.parametrize("via", VIAS)
@pytest.mark.parametrize(("delante_ms", "entra"), [(1, True), (2000, True), (2001, False)])
async def test_d_la_hora_por_delante_de_nuestro_reloj(via, delante_ms, entra, monkeypatch, caplog):
    """Hasta 2 s se guarda en SU minuto (aqui, el siguiente al de nuestro reloj). Un milisegundo mas y se tira, se dice, y su minuto
    deja de decir 60."""
    caplog.set_level(logging.WARNING)
    ops = [_op(M - 62 + s) for s in range(59)] + [_op(M + 0.5)] + [_op(M + 5 + s) for s in range(120)]
    aqui = (M + 0.5 - delante_ms / 1000)
    r = await _corre(monkeypatch, via, ops, [
        Tramo(M - 63, M - 62, M + 124, lambda t: aqui - t if t == M + 0.5 else 0.0 if t < M else 0.05, para=True)])
    assert _dice(via, r) == ((56, 60) if entra else (55, 59))
    assert _dice(via, r, minuto=M - 60)[1] == 60
    assert ("operaciones_tiradas" in caplog.text) is not entra
    if not entra:
        hora = time.strftime("%H:%M", time.gmtime(M))
        assert f"venue={via.split('-')[1]} n=1 minutos=[BTC" in caplog.text and f" {hora} adelantada x1]" in caplog.text


@pytest.mark.parametrize("via", ["spot-bybit", "futuros-bybit"])
@pytest.mark.parametrize("n", [1000, 1001, 1005, 5000])
async def test_e_un_mensaje_con_muchas_operaciones_entra_entero(via, n, monkeypatch):
    ops = [_op(M - 60 + s) for s in range(90)] + [_op(M + 30.5)] * n + [_op(M + 31 + s) for s in range(100)]
    grupos = Bolsa._grupos
    monkeypatch.setattr(Bolsa, "_grupos", staticmethod(lambda o, _n: [
        [x for x in o if x.ms == t] for t in sorted({x.ms for x in o})] if _n == 7 else grupos(o, _n)))
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 125, para=True)], por_mensaje=7)
    assert _dice(via, r) == (59 + n, 60)


@pytest.mark.parametrize("via", VIAS)
async def test_f_el_primer_minuto_cuenta_desde_la_primera_operacion(via, monkeypatch):
    """El proceso arranca en el :09, conecta en el :10 y la primera que oye es la del :25."""
    r = await _corre(monkeypatch, via, [_op(M + s) for s in range(200)], [Tramo(M + 10, M + 25, M + 125, para=True)])
    assert _dice(via, r) == (35, 35)
    assert _dice(via, r, minuto=M + 60) == (60, 60)


# --- al azar
def _tramos(azar: random.Random, minutos: int) -> list[Tramo]:
    t, fin, out = M - azar.uniform(0, 30), M + minutos * 60, []
    while t < fin:
        dura = azar.uniform(20, 200)
        lento = azar.choice([0.0, 0.0, azar.uniform(0, 40)])
        base = azar.uniform(0.01, 0.2)
        out.append(Tramo(t, t + azar.choice([0.05, azar.uniform(0, 30)]), t + dura,
                         lambda h, a=t, b=lento, c=base: c + b * max(0.0, min(1.0, (h - a - 20) / 30)), para=azar.random() < 0.15))
        t += dura + azar.choice([azar.uniform(0.05, 1), azar.uniform(1, 40)])
    out[-1].para = True
    return out


@pytest.mark.parametrize("semilla", range(200))
async def test_200_cintas_con_cortes_retrasos_paradas_y_el_reloj_corrido(semilla, monkeypatch):
    """En ningun minuto se dicen mas segundos de los oidos, ninguno pierde mas de uno, y el que dice 60 trae toda su cinta."""
    azar, via = random.Random(semilla), VIAS[semilla % 4]
    ops = cinta(semilla, M - 60, 9 * 60)
    tramos = _tramos(azar, 7)
    r = await _corre(monkeypatch, via, ops, tramos, desfase=azar.uniform(-3, 3),
                     por_mensaje=azar.choice([1, 4]) if via.endswith("bybit") else 1)
    todas, enteros = esperada(via, ops), 0
    assert r.filas or r.tiradas
    for (moneda, minuto), fila in r.filas.items():
        dice, hubo = segundos(via, fila), r.oido(moneda, minuto)
        n_proceso = [i for i, t in enumerate(tramos) if t.para]
        if any(minuto < tramos[i].cae and tramos[i + 1].abre < minuto + 60 for i in n_proceso[:-1]):
            assert dice < 60, (moneda, minuto - M, dice)  # partido entre dos procesos: queda el trozo de uno
            continue
        assert dice <= hubo + 0.001, (moneda, minuto - M, dice, hubo)
        assert dice > hubo - 1.001, (moneda, minuto - M, dice, hubo)
        if dice == 60:
            enteros += 1
            cifras = tuple(fila[5:]) if via.startswith("spot") else tuple(fila[5:10])
            assert cifras[:len(todas[moneda, minuto])] == pytest.approx(todas[moneda, minuto]), (moneda, minuto - M)
    assert enteros or len(tramos) > 3 or r.tiradas


@pytest.mark.parametrize("via", VIAS)
async def test_una_hora_sin_cortes_todos_enteros_y_con_las_cifras_de_la_cinta(via, monkeypatch):
    ops = cinta(7, M - 30, 3700, 2.0)
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 31, M - 30, M + 3661, para=True)])
    todas = esperada(via, ops)
    for i in range(60):
        for moneda in ("BTC", "ETH", "SOL"):
            fila = r.filas[moneda, M + 60 * i]
            assert segundos(via, fila) == 60
            assert tuple(fila[5:14] if via.startswith("spot") else fila[5:10]) == todas[moneda, M + 60 * i]


@pytest.mark.parametrize("via", VIAS)
async def test_el_silencio_no_es_un_corte(via, monkeypatch):
    """ETH calla 100 s con BTC operando: sus dos minutos conservan los 60. Y al volver de un corte no se le regala nada."""
    ops = [_op(M - 60 + s) for s in range(300)] + [_op(M + t, "ETH") for t in (-50.5, 5.5, 105.5, 130.5)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 239, para=True)])
    assert [_dice(via, r, "ETH", M + d) for d in (0, 60, 120)] == [(1, 60), (1, 60), (1, 60)]


@pytest.mark.parametrize("via", VIAS)
@pytest.mark.parametrize(("btc", "eth", "dice"), [
    (60.3, 40.0, 59),  # haber leido una de BTC del :00,3 no prueba que no quedara una de ETH del :59,9
    (60.3, 60.1, 60),  # esta ya es de ETH y del minuto siguiente
    (61.0, 40.0, 60),  # CRUCE_S justo
    (60.999, 40.0, 59),
])
async def test_en_el_borde_cada_moneda_prueba_lo_suyo(via, btc, eth, dice, monkeypatch):
    ops = [_op(M - 60 + s) for s in range(120)] + [_op(M + 40.0, "ETH"), _op(M + eth, "ETH"), _op(M + btc)]
    ops += [_op(M + 80 + s) for s in range(60)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 65), Tramo(M + 66, M + 79, M + 130, para=True)])
    assert _dice(via, r)[1] == 60  # BTC lo prueba con lo suyo
    assert _dice(via, r, "ETH")[1] == dice


@pytest.mark.parametrize("via", VIAS)
async def test_si_se_va_leyendo_tan_tarde_que_el_minuto_se_escribe_antes_se_dice_hasta_donde(via, monkeypatch, caplog):
    """Mas de 120 s de retraso: lo que llega ya no se guarda. El minuto se escribe con lo oido y el resto se dice en el log."""
    caplog.set_level(logging.WARNING)
    ops = [_op(M - 60 + s) for s in range(600)]
    r = await _corre(monkeypatch, via, ops, [
        Tramo(M - 61, M - 60, M + 500, lambda t: 0.05 if t <= M + 20 else 150.0 if t < M + 200 else 0.05, para=True)])
    assert _dice(via, r) == (21, 20)
    assert "atrasada" in caplog.text and _dice(via, r, minuto=M + 60) is None


@pytest.mark.parametrize("via", ["spot-binance", "futuros-bybit"])
async def test_dos_bolsas_y_un_solo_corte(via, monkeypatch):
    modulo, venue = (ws, "binance") if via.startswith("spot") else (sc, "bybit")
    otro = modulo.ESCUCHA["bybit" if venue == "binance" else "binance"]
    ops = [_op(M - 60 + s) for s in range(240)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 20.06), Tramo(M + 25, M + 40, M + 170, para=True)])
    assert _dice(via, r) == (41, 40)
    otro.corte()
    for s in range(240):
        otro.oye("BTC", (M - 60 + s) * 1000)
    assert modulo.segundos_cubiertos(M, cortes=otro.cortes("BTC")) == 60


@pytest.mark.parametrize("via", VIAS)
async def test_una_parada_en_medio_no_pisa_ni_suma(via, monkeypatch):
    """El primer proceso se para en el :70,5 y vacia el minuto cerrado; el segundo arranca y no lo pisa con su resto."""
    ops = [_op(M - 60 + s / 2) for s in range(600)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 70.5, para=True), Tramo(M + 75, M + 80, M + 185, para=True)])
    assert _dice(via, r) == (120, 60)
    assert _dice(via, r, minuto=M + 60) == (80, 40)


@pytest.mark.parametrize("via", VIAS)
async def test_la_parada_justo_tras_el_borde_dice_hasta_la_ultima_oida(via, monkeypatch):
    ops = [_op(M - 60 + s) for s in range(119)] + [_op(M + 58.4), _op(M + 70)]
    r = await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M + 60.4, para=True)])
    assert _dice(via, r)[1] == 58


# --- lo que se tira
def _viva(*horas: float) -> Escucha:
    e = Escucha("x")
    e.corte()
    for h in horas:
        e.oye("BTC", round(h * 1000))
    return e


def _s(e: Escucha, moneda="BTC", minuto=M) -> int:
    return oido.segundos_cubiertos(minuto, 0.0, None, e.cortes(moneda))


def test_lo_que_no_se_puede_guardar_declara_su_minuto_y_solo_el_de_su_moneda(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: M + 100.0)
    for precio, cantidad, hora in (("nan", "1", (M + 30) * 1000), ("100", "-1", (M + 30) * 1000), (None, None, (M + 30) * 1000)):
        e = _viva(M - 5, M + 90)
        e.oye("ETH", (M + 90) * 1000)
        e.tira("BTC", precio, cantidad, hora)
        assert (_s(e), _s(e, "ETH"), _s(e, minuto=M + 60)) == (59, 60, 30)
        assert e.tiradas == {"ilegible": 1}
    e = _viva(M - 5, M + 90)
    e.tira(None, None, None, (M + 30) * 1000)  # ni de que moneda: todas
    assert (_s(e), _s(e, "ETH")) == (59, 59)


@pytest.mark.parametrize("hora", [None, "x", 0, (M + 86_400) * 1000])
def test_sin_una_hora_que_valga_cuenta_en_el_minuto_en_que_se_lee(hora, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: M + 30.0)
    e = _viva(M - 5, M + 90)
    e.tira("BTC", "100", "1", hora)
    assert _s(e) == 59


def test_la_que_no_trae_volumen_no_le_falta_a_nadie(monkeypatch):
    """Los futuros de Binance mandan por `trade` operaciones con precio y cantidad 0 (X=NA): no son volumen y no se cuentan."""
    monkeypatch.setattr(time, "time", lambda: M + 30.0)
    e = _viva(M - 5, M + 90)
    for precio, cantidad in (("0", "0"), ("100", "0"), ("0.00", "3")):
        e.tira("BTC", precio, cantidad, (M + 30) * 1000)
    assert _s(e) == 60 and not e.tiradas


def test_las_tiradas_seguidas_quitan_su_tramo_y_no_se_restan_dos_veces(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: M + 50.0)
    e = _viva(M - 5, M + 10)
    for s in (12, 11, 20, 30):  # la del 11, desordenada, queda antes de la primera tirada
        e.tira("BTC", "nan", "1", (M + s) * 1000)
    e.oye("BTC", (M + 31) * 1000)
    e.tira("BTC", "nan", "1", (M + 40) * 1000)
    e.oye("BTC", (M + 90) * 1000)
    assert _s(e) == 60 - (30 - 11)
    e = _viva(M - 5, M + 10)
    e.tira("BTC", "nan", "1", (M + 20) * 1000)
    e.tira("BTC", "nan", "1", (M + 30) * 1000)  # y nada mas: el tramo cae dentro de lo aun no oido
    assert _s(e) == 10


def test_las_tiradas_se_cuentan_todas_y_se_dicen_en_una_linea_por_minuto(monkeypatch, caplog):
    reloj = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: reloj[0])
    monkeypatch.setattr(time, "time", lambda: M + 30.0)
    caplog.set_level(logging.WARNING)
    e = _viva(M - 5)
    for i in range(500):
        reloj[0] = 1000 + i * 0.1  # 50 s
        e.tira("BTC", "nan", "1", (M + 30) * 1000)
    assert len(caplog.records) == 1
    reloj[0] = 1059.9
    e.oye("BTC", (M + 31) * 1000)
    assert len(caplog.records) == 1
    reloj[0] = 1060.0
    e.oye("BTC", (M + 32) * 1000)  # nada nuevo que tirar, y aun asi se dice lo pendiente
    assert [r.getMessage().split(" ")[2] for r in caplog.records] == ["n=1", "n=499"]
    e.tira("BTC", "nan", "1", (M + 30) * 1000)
    e.corte()  # al cortar o al parar no queda nada por decir
    assert len(caplog.records) == 3 and e.tiradas == {"ilegible": 501}


@pytest.mark.parametrize(("moneda", "horas"), [("BTC", 2), (None, -2)])
def test_una_hora_de_fechas_imposibles_no_ahoga_al_lector(moneda, horas, monkeypatch):
    """Los futuros de Binance traen unas 100 por segundo. Con la fecha a 2 h se tiran todas y se cuentan todas, pero se guarda una
    entrada por segundo: guardando una por operacion, pasada la hora costaba 18 ms cada una y el lector no podia con ellas."""
    reloj = [float(M)]
    monkeypatch.setattr(time, "time", lambda: reloj[0])
    monkeypatch.setattr(time, "monotonic", lambda: reloj[0])
    e = _viva(M - 5)

    def tira(cuantas: int) -> None:
        for _ in range(cuantas):
            reloj[0] += 0.01
            e.tira(moneda, "100", "1", int((reloj[0] + horas * 3600) * 1000))

    tira(361_000)
    antes = time.process_time()
    tira(1_000)  # diez segundos de cinta
    assert time.process_time() - antes < 0.2  # el 2 % de un nucleo
    assert sum(e.tiradas.values()) == 362_000
    assert len(e._tirados[moneda]) <= 3_602


def test_dos_sueltas_del_mismo_segundo_y_la_seguida_cuenta_desde_la_segunda(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: M + 50.0)
    e = _viva(M - 5, M + 10)
    e.tira("BTC", "nan", "1", M * 1000 + 20_100)
    e.oye("BTC", M * 1000 + 20_200)
    e.tira("BTC", "nan", "1", M * 1000 + 20_900)
    assert len(e._tirados["BTC"]) == 1
    e.tira("BTC", "nan", "1", M * 1000 + 30_900)
    e.oye("BTC", (M + 90) * 1000)
    assert _s(e) == 60 - 10


async def test_un_mensaje_de_bybit_que_no_se_entiende_declara_su_minuto(monkeypatch):
    """`data` que no es una lista, o una operacion que no es un objeto: hoy se callaba."""
    buena = json.loads
    marca = f'"T": {(M + 30) * 1000}'
    for rota in ({"x": 1}, ["x"]):
        monkeypatch.setattr(json, "loads", lambda raw, r=rota: (
            {"topic": "publicTrade.BTCUSDT", "ts": (M + 30) * 1000, "data": r} if marca in raw else buena(raw)))
        r = await _corre(monkeypatch, "spot-bybit", [_op(M - 62 + s) for s in range(200)], [Tramo(M - 63, M - 62, M + 125, para=True)])
        assert _dice("spot-bybit", r) == (59, 59)
        assert _dice("spot-bybit", r, minuto=M - 60)[1] == 60


def test_sin_estrenar_no_dice_nada_y_un_reintento_no_abre_otro_corte():
    e = Escucha()
    assert e.oye("BTC", M * 1000) is False and e.cortes("BTC") == ()
    assert ws.segundos_cubiertos(M, inicio=0.0, cortes=()) == 60
    e = _viva(M - 5, M + 10)
    e.corte()
    e.corte()
    assert e.oye("BTC", (M + 20) * 1000) is True and e.oye("BTC", (M + 21) * 1000) is False
    assert e.cortes() == ((-INF, M - 5), (M + 10, M + 20), (M + 21, None))


def test_un_corte_viejo_se_olvida_y_el_ultimo_nunca():
    e = _viva(M - 5, M)
    e.corte()
    e.oye("BTC", (M + 3595) * 1000)
    assert e.cortes() == ((M, M + 3595), (M + 3595, None))  # el del arranque acabo hace justo una hora: fuera
    e.corte()
    e.oye("BTC", (M + 9000) * 1000)
    assert e.cortes() == ((M + 3595, M + 9000), (M + 9000, None))


# --- las liquidaciones pasan por el mismo valid_trade
@pytest.mark.parametrize(("delante_ms", "entra"), [(2000, True), (2001, False)])
async def test_una_liquidacion_hasta_2_s_por_delante_tambien_se_guarda(delante_ms, entra, monkeypatch):
    llegan = []

    async def pon(x):
        llegan.append(x)

    monkeypatch.setattr(time, "time", lambda: float(M))
    monkeypatch.setattr(sc, "safe_liq_put", pon)
    ms = M * 1000 + delante_ms
    await sc.handle_binance({"stream": "btcusdt@forceOrder", "data": {"e": "forceOrder", "E": ms, "o": {
        "s": "BTCUSDT", "S": "SELL", "q": "1", "p": "100", "ap": "100", "T": ms}}})
    await sc.handle_bybit({"topic": "allLiquidation.BTCUSDT", "ts": ms, "data": [{"T": ms, "S": "Sell", "v": "1", "p": "100"}]})
    assert len(llegan) == (2 if entra else 0)
    assert not sc.ESCUCHA["binance"].tiradas and not sc.ESCUCHA["bybit"].tiradas  # no son operaciones: no tocan ningun minuto


# --- quien cerro
@pytest.mark.parametrize(("error", "dice"), [
    (ConnectionClosedError(Close(1008, "limite"), Close(1008, "limite"), True), "1008 cerro=bolsa motivo='limite'"),
    (ConnectionClosedOK(Close(1001, ""), Close(1001, ""), True), "1001 cerro=bolsa motivo=''"),
    (ConnectionClosedError(Close(1000, "adios"), Close(1011, "keepalive ping timeout"), False), "1011 cerro=nosotros motivo='keepalive"),
    (ConnectionClosedError(None, Close(1011, "keepalive ping timeout"), None), "1011 cerro=nosotros motivo='keepalive"),
    (ConnectionClosedError(Close(1013, "luego"), None, None), "1013 cerro=bolsa motivo='luego'"),
    (ConnectionClosedError(None, None, None), "1006 cerro=red motivo='sin trama de cierre'"),
    (TimeoutError(), "- cerro=nosotros motivo='plazo agotado'"),
    (OSError(104, "reset"), "104 cerro=red motivo='[Errno 104] reset'"),
    (ValueError("a\nb"), "- cerro=nosotros motivo='a\\nb'"),
])
def test_el_corte_dice_codigo_motivo_quien_y_cuanto_callaba(error, dice, monkeypatch):
    e = Escucha()
    assert e.cierre(error).startswith(dice) and e.cierre(error).endswith("sin_mensajes=nunca")
    e.mensaje()
    antes = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: antes + 12.34)
    assert e.cierre(error).endswith("sin_mensajes=12.3s")


@pytest.mark.parametrize("via", VIAS)
async def test_cada_corte_deja_una_linea_con_su_codigo(via, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    fin = ConnectionClosedError(Close(1008, "limite"), Close(1008, "limite"), True)
    ops = [_op(M - 60 + s) for s in range(200)]
    await _corre(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M, error=fin), Tramo(M + 1, M + 10, M + 100, para=True)])
    lineas = [r.getMessage() for r in caplog.records if "_disconnected error=" in r.getMessage()]
    assert len(lineas) == 1 and " code=1008 cerro=bolsa motivo='limite' sin_mensajes=" in lineas[0], lineas


@pytest.mark.parametrize("via", ["futuros-binance", "futuros-bybit"])
async def test_un_cierre_en_orden_tambien_se_dice(via, monkeypatch, caplog):
    """`async for` se calla el 1000 y el 1001: el corte no dejaba linea."""
    fin = ConnectionClosedOK(Close(1001, "mantenimiento"), Close(1001, ""), True)  # lo que lanza recv(), que es lo que lee mensajes (L73-S)
    ops = [_op(M - 60 + s) for s in range(200)]
    bolsa = Bolsa(monkeypatch, via, ops, [Tramo(M - 61, M - 60, M, error=fin), Tramo(M + 1, M + 10, M + 100, para=True)])
    conecta = bolsa._conecta

    def con_protocolo(conexiones):
        abre = conecta(conexiones)

        def connect(*a, **k):
            x = abre(*a, **k)
            x.protocol = type("P", (), {"close_exc": fin})
            return x
        return connect

    monkeypatch.setattr(bolsa, "_conecta", con_protocolo)
    r = await bolsa.corre()
    assert "_disconnected error=- code=1001 cerro=bolsa motivo='mantenimiento'" in caplog.text
    assert _dice(via, r)[1] == 50


# --- sin el corte de cada hora
def test_el_corte_por_reloj_es_de_23_h_y_dice_lo_mismo_en_los_tres_sitios():
    campo = "BINANCE_BOOK_FORCE_RECONNECT_SECONDS"
    raiz = Path(__file__).parents[1]
    assert Settings.model_fields[campo].default == 82_800
    for fichero in (".env.example", "scripts/configure_secrets.sh"):
        assert re.findall(rf"{campo}=(\d+)", (raiz / fichero).read_text(encoding="utf-8")) == ["82800"], fichero
    limites = {type(x).__name__: x for x in Settings.model_fields[campo].metadata}
    assert limites["Ge"].ge <= 3600 and limites["Le"].le == 86_400  # con el 3600 que ya este escrito en una maquina, arranca


class _Conexion:
    cerrada = 0

    async def close(self) -> None:
        self.cerrada += 1


@pytest.mark.parametrize(("callan", "hace", "corta"), [
    ([("SOLUSDT_PERP.A", "operaciones")], 301, "SOLUSDT_PERP.A:operaciones"),  # las otras dos y los tres libros siguen
    ([("BTCUSDT_PERP.A", "libro")], 301, "BTCUSDT_PERP.A:libro"),
    ([("SOLUSDT_PERP.A", "operaciones")], 300, None),
    ([], 0, None)])
async def test_un_canal_callado_en_una_conexion_viva_se_corta(callan, hace, corta, monkeypatch, caplog):
    """CAP-5: solo la conexion en la que calla; la otra sigue."""
    reloj = [5000.0]
    monkeypatch.setattr(time, "monotonic", lambda: reloj[0])
    abiertas = {"operaciones": _Conexion(), "libro": _Conexion()}
    monkeypatch.setattr(sc, "BINANCE_WS", dict(abiertas))
    monkeypatch.setattr(sc, "BINANCE_OIDO", {(m, c): 5000.0 for m in sc.ACTIVE_SYMBOLS for c in ("operaciones", "libro")})
    reloj[0] += hace
    for m in sc.ACTIVE_SYMBOLS:
        par = sc.FUTURES_PAIR_MAP[m]
        if (m, "operaciones") not in callan:
            await sc.handle_binance({"stream": f"{par.lower()}@aggTrade", "data": {"e": "aggTrade", "s": par, "p": "x", "q": "1", "T": 1}})
        if (m, "libro") not in callan:
            await sc.handle_binance({"stream": f"{par.lower()}@depth10@100ms", "data": {
                "e": "depthUpdate", "s": par, "E": sc.now_ms(), "b": [["99", "1"]], "a": [["101", "1"]]}})
    assert await sc.corta_binance_mudo() is (corta is not None)
    assert {c for c, w in abiertas.items() if w.cerrada} == ({corta.split(":")[1]} if corta else set())
    assert [r.getMessage() for r in caplog.records if "canal_mudo" in r.getMessage()] == (
        [f"binance_futures_canal_mudo canales={corta}"] if corta else [])


async def test_monitor_mira_los_canales_en_cada_vuelta_aunque_no_haya_base(monkeypatch):
    miradas, vueltas = [], iter(range(2))

    async def duerme(_s: float) -> None:
        if next(vueltas, None) is None:
            raise asyncio.CancelledError

    async def mira() -> None:
        miradas.append(1)

    async def nada(*_a) -> None: ...

    monkeypatch.setattr(asyncio, "sleep", duerme)
    monkeypatch.setattr(sc, "corta_binance_mudo", mira)
    monkeypatch.setattr(sc, "vigila_canal_mudo", nada)
    with pytest.raises(asyncio.CancelledError):
        await sc.monitor(None)
    assert len(miradas) == 2


async def test_las_tres_monedas_se_miran_desde_que_se_conecta_y_ninguna_tras_el_corte(monkeypatch):
    visto = {}
    vuelve = sc.mark_exchange_disconnected
    monkeypatch.setattr(sc, "BINANCE_WS", {})
    monkeypatch.setattr(sc, "BINANCE_OIDO", {})
    monkeypatch.setattr(sc, "mark_exchange_disconnected", lambda v: (visto.setdefault("al cortar", dict(sc.BINANCE_WS)), vuelve(v)))
    await _corre(monkeypatch, "futuros-binance", [_op(M - 60 + s) for s in range(200)], [
        Tramo(M - 61, M - 60, M), Tramo(M + 1, M + 10, M + 100, para=True)])
    assert visto == {"al cortar": {}} and set(sc.BINANCE_WS) == {"operaciones"}
    assert set(sc.BINANCE_OIDO) == {(m, "operaciones") for m in sc.ACTIVE_SYMBOLS}  # el libro, por la suya (test_cap5_dos_conexiones)


# --- el log que lee K52: la caida acaba cuando vuelve el dato
@pytest.mark.parametrize("venue", ["binance", "bybit"])
async def test_connected_se_dice_al_oir_la_primera_y_no_al_abrir(venue, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    cuando = []
    info = ws.LOGGER.info
    bolsa = Bolsa(monkeypatch, f"spot-{venue}", [_op(M - 60 + s) for s in range(200)], [
        Tramo(M - 61, M - 50, M - 0.5), Tramo(M + 1, M + 27, M + 100, para=True)])
    monkeypatch.setattr(ws.LOGGER, "info", lambda msg, *a: (cuando.append((msg, round(bolsa.reloj - M, 2))), info(msg, *a)))
    await bolsa.corre()
    assert cuando == [
        (f"{venue}_disconnected arranque", -61), (f"{venue}_socket_abierto", -61), (f"{venue}_connected", -49.95),
        (f"{venue}_socket_abierto", 1), (f"{venue}_connected", 27.05)]


def test_simbolos_de_la_bolsa_falsa_son_los_de_verdad():
    assert set(SIMBOLOS) <= set(ws.WS_SYMBOL_MAP) and set(SIMBOLOS) <= set(sc.ACTIVE_SYMBOLS)
    assert asyncio.iscoroutinefunction(ws.binance_consumer)


# --- en la tabla de verdad
@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = c.transaction()
    await tx.start()
    try:
        yield c
    finally:
        await tx.rollback()
        await c.close()


@pytest.mark.parametrize("via", ["spot-binance", "futuros-binance"])
async def test_en_la_tabla_la_combinada_lleva_los_segundos_del_peor(via, conn):
    """Las dos bolsas, un corte en una: la fila combinada dice los segundos de la que se corto; y otro proceso no la toca."""
    modulo, tabla = (ws, "spot_trades_agg") if via.startswith("spot") else (sc, "futures_trades_agg")
    simbolo = "BTC" if modulo is ws else "BTCUSDT_PERP.A"
    cubo = ws.Bucket if modulo is ws else sc.TradeBucket
    minuto = int(time.time()) // 60 * 60 - 600

    class Pool:
        def acquire(self):
            class C:
                async def __aenter__(self):
                    return conn

                async def __aexit__(self, *_a):
                    return False
            return C()

    async def escribe(n: int) -> None:
        fotos = [((simbolo, v, minuto), cubo(buy_vol_usd=float(n), trade_count=n)) for v in ("binance", "bybit")]
        if modulo is ws:
            assert await ws._write_minute(Pool(), None, fotos)
        else:
            await sc._write_trade_rows(conn, tabla, fotos, realtime=False)
            await sc._write_combined_minute(conn, fotos)

    async def hay() -> dict:
        return {f["exchange"]: (f["trade_count"], f["covered_seconds"]) for f in await conn.fetch(
            f"SELECT exchange, trade_count, covered_seconds FROM {tabla} WHERE ts = to_timestamp($1) AND symbol = $2", minuto, simbolo)}

    for v, e in modulo.ESCUCHA.items():
        e.corte()
        for s in range(-5, 80):
            if v == "bybit" and s == 21:
                e.corte()
            if not (v == "bybit" and 20 < s < 47):
                e.oye(simbolo, (minuto + s) * 1000)
    await escribe(9)
    assert await hay() == {"binance": (9, 60), "bybit": (9, 33), "combined": (18, 33)}
    for e in modulo.ESCUCHA.values():
        e.__init__()
        e.corte()
        e.oye(simbolo, (minuto + 50) * 1000)
    await escribe(3)
    assert await hay() == {"binance": (9, 60), "bybit": (9, 33), "combined": (18, 33)}
