"""LR8-R · las paginas de verdad de history.deribit.com: el corte en medio de un ms, el orden dentro de el y los numeros que retroceden.

El doble (test_lr8_deribit_historico.Deribit) se mide primero contra 10 paginas grabadas del servidor. Lo que tiene que salir lo cuenta
`a_mano`, que no usa nada de la herramienta."""
from __future__ import annotations

import gzip
import json
import random
import re
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from test_lr2_copia import base, copias, deshace, todo  # noqa: F401 -- base es una fixture
from test_lr8_deribit_historico import (
    INST,
    Deribit,
    V,
    a_mano,
    corre,
    hueco,
    huecos,
    igual_que_la_verdad,
    mercado,
    op,
)
from test_orderflow_repone_pg import DIA, MIN, M, R, bd, dsn, ms  # noqa: F401 -- bd y dsn son fixtures

GRABADO = Path(__file__).with_name("fixtures") / "deribit_historico_20261219.json.gz"
LUEGO = M + timedelta(hours=72)
COLUMNAS = ("trade_seq", "trade_id", "timestamp", "price", "amount", "direction")


def lee(red, desde: datetime, minutos: int) -> tuple[dict[datetime, tuple], str | None]:
    """Los minutos que la herramienta daria por enteros, cada uno con sus celdas y su cuenta, y el motivo si se para."""
    out: dict[datetime, tuple] = {}
    try:
        for m, acc in R.reconstruye(red, V, "BTC", [desde + i * MIN for i in range(minutos)], D(1), D(10**9), R.deribit_historico):
            out[m] = (acc.celdas, acc.ops)
    except R.Pendiente as p:
        return out, str(p)
    return out, None


def verdad(ops: list[dict], desde: datetime, minutos: int) -> dict[datetime, tuple]:
    out = {}
    for t in (desde + i * MIN for i in range(minutos)):
        c = a_mano(ops, t)
        out[t] = (c, sum(x[4] + x[5] for x in c.values()))
    return out


# ------------------------------------------------------------------------------------------------ las 10 paginas grabadas
@pytest.fixture(scope="module")
def paginas() -> list[dict]:
    paginas = json.loads(gzip.decompress(GRABADO.read_bytes()))["paginas"]
    return [{"has_more": p["has_more"], "trades": [
        {**dict(zip(COLUMNAS, f, strict=True)), "price": D(f[3]), "amount": D(f[4]), "instrument_name": INST}
        for f in zip(*(p[c] for c in COLUMNAS), strict=True)]} for p in paginas]


@pytest.fixture(scope="module")
def reales(paginas) -> list[dict]:
    """Sus operaciones, una vez cada una y en el orden del servidor, con la primera del segundo minuto entero en M."""
    ops = list({x["trade_id"]: x for p in paginas for x in p["trades"]}.values())
    mueve = ms(M) - (ops[0]["timestamp"] // 60_000 + 2) * 60_000
    return [{**x, "timestamp": x["timestamp"] + mueve} for x in ops]


def test_1_lo_grabado_y_el_doble_contesta_igual(paginas):
    """Diez paginas de 1000, por hora pero sin orden dentro del ms; la mayoria acaba en medio de uno. El doble da esas mismas."""
    ops = list({x["trade_id"]: x for p in paginas for x in p["trades"]}.values())
    red, t, partidos = Deribit(ops, LUEGO, revuelve=False), paginas[0]["trades"][0]["timestamp"], 0
    for i, p in enumerate(paginas):
        horas, numeros = [x["timestamp"] for x in p["trades"]], [x["trade_seq"] for x in p["trades"]]
        assert len(horas) == 1000 and p["has_more"] and horas == sorted(horas) and numeros != sorted(numeros)
        r = red.json(R.URL_DERIBIT_HIST, {"instrument_name": INST, "start_timestamp": t, "end_timestamp": horas[-1] + 10**7,
                                          "count": 1000, "sorting": "asc"}, 0.1)["result"]
        assert r["trades"] == p["trades"] and r["has_more"] == (i < 9)
        partidos += len(set(numeros)) != max(numeros) - min(numeros) + 1
        t = horas[-1]
    todas = [x["trade_seq"] for x in ops if x["timestamp"] < t]
    assert partidos == 6 and len(todas) == max(todas) - min(todas) + 1      # a 6 paginas les falta algo por dentro; al conjunto, nada


def test_1_las_paginas_de_verdad_salen_enteras(reales):
    n = (max(x["timestamp"] for x in reales) - R.DESORDEN_MS - ms(M)) // 60_000
    red = Deribit(reales, LUEGO, revuelve=False)
    assert n == 21 and lee(red, M, n) == (verdad(reales, M, n), None)
    assert len(red.pedidos) == 10                                           # la de antes del hueco y nueve paginas


@pytest.mark.parametrize("tope", [40, 97, 250, 999])
def test_1_y_cortadas_por_cualquier_sitio(reales, tope):
    assert lee(Deribit(reales, LUEGO, tope, revuelve=False), M, 5) == (verdad(reales, M, 5), None)


async def test_1_de_punta_a_punta_en_la_base(base, reales, tmp_path):  # noqa: F811
    """El hueco repuesto con esas paginas, minuto a minuto; repetir no hace nada y deshacer lo devuelve."""
    desde = M + 5 * MIN
    suyos = await hueco(base, reales, desde, 12)
    antes = await todo(base)
    inf, _ = await corre(base, Deribit(reales, LUEGO, revuelve=False), LUEGO, tmp_path)
    assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, reales, suyos) == set(suyos)
    puesto = await todo(base)
    inf, _ = await corre(base, Deribit(reales, LUEGO, revuelve=False), LUEGO)
    assert inf["elegidos"] == {} and await todo(base) == puesto
    (c,) = copias(tmp_path)
    assert (await deshace(base, c))[0] == 12 and await todo(base) == antes


# ------------------------------------------------------------------------------------------------ el corte de pagina
def _numera(horas: list[int], seq: int = 700) -> list[dict]:
    """Operaciones con esas horas (ms desde M), numeradas en el orden en que se dan."""
    return [op(seq + i, M, h, f"{100_000 + i % 5}.5", 10 + i, i % 3 != 0) for i, h in enumerate(horas)]


# Numeros que retroceden 1, 2 y 3 ms, y rafagas de un ms: dentro de un minuto, en el borde de dos y en las 00:00
RETROCEDE = [-90_000, -30_000, -29_999, -10_000, 5_000, 5_003, 5_000, 5_000, 5_010, 5_010, 5_010, 30_000, 30_002, 30_001, 59_990, 60_001,
             59_999, 60_001, 90_000, 119_999, 119_999, 120_002, 119_999, 120_002, 150_000, 175_000, 180_000, 181_000, 181_001, 200_000]


@pytest.mark.parametrize("tope", range(4, 32))
def test_2_una_pagina_que_acaba_en_un_retroceso(tope):
    """Con todos los cortes: tambien justo entre el numero alto y el que retrocede, y entre dos minutos."""
    ops = _numera(RETROCEDE)
    assert lee(Deribit(ops, LUEGO, tope), M, 3) == (verdad(ops, M, 3), None)


@pytest.mark.parametrize("a_las_00", [False, True])
@pytest.mark.parametrize("tope", [4, 5, 7, 11, 1000])
def test_2_un_agujero_en_cualquier_sitio_no_certifica_su_minuto(tope, a_las_00):
    """Cada operacion que falta, una a una, con paginas cortas: en el borde de la pagina, del minuto y de las 00:00Z."""
    ops, desde = _numera(RETROCEDE), M
    if a_las_00:
        ops, desde = [{**x, "timestamp": x["timestamp"] - ms(M) + ms(DIA - MIN)} for x in ops], DIA - MIN
    bien = verdad(ops, desde, 3)
    for falta in ops:
        dados, motivo = lee(Deribit([x for x in ops if x is not falta], LUEGO, tope), desde, 3)
        suyo = desde + (falta["timestamp"] - ms(desde)) // 60_000 * MIN
        if ms(desde) - R.DESORDEN_MS <= falta["timestamp"] < ms(desde, 180_000):
            assert f"la {falta['trade_seq']} no viene" in motivo and suyo not in dados
        assert dados == {t: bien[t] for t in dados}


@pytest.mark.parametrize("retrocede", [R.DESORDEN_MS - 1, R.DESORDEN_MS, R.DESORDEN_MS + 1])
def test_2_el_borde_del_margen(retrocede):
    """La 5 llega antes que la 4: hasta DESORDEN_MS se la espera; un ms mas, y se dice que no viene. Nunca un minuto sin ella."""
    ops = _numera([-90_000, -80_000, 10_000, 20_000, 30_000 + retrocede, 30_000, 30_000 + retrocede + 1, 61_500, 90_000], 1)
    dados, motivo = lee(Deribit(ops, LUEGO, 5), M, 1)
    if retrocede <= R.DESORDEN_MS:
        assert (dados, motivo) == (verdad(ops, M, 1), None)
    else:
        assert not dados and "la 5 no viene y la 6 si" in motivo


# ------------------------------------------------------------------------------------------------ mil en un milisegundo
@pytest.mark.parametrize(("n", "vale"), [(999, True), (1000, False), (1001, False), (2500, False)])
def test_3_mil_operaciones_en_un_milisegundo(n, vale):
    """999 caben con la que las cierra. Con mil no se puede saber si son todas: pendiente, con su motivo y sin dar vueltas."""
    ops = _numera([-90_000, -5, 10_000, 62_000, 65_000, *[70_000] * n, 80_000, 125_000, 200_000])
    red = Deribit(ops, LUEGO)
    dados, motivo = lee(red, M, 2)
    bien = verdad(ops, M, 2)
    if vale:
        assert (dados, motivo) == (bien, None)
    else:
        assert dados == {M: bien[M]} and "una pagina de 1000 operaciones, y dice que hay mas, no pasa de las 2026-10-10T09:01:10.000" in motivo
    assert len(red.pedidos) <= 4


@pytest.mark.parametrize(("n", "vale"), [(4, True), (5, False), (9, False)])
async def test_3_en_el_servidor_normal_tampoco_para_la_corrida(base, n, vale):  # noqa: F811
    """El mismo ms que llena la pagina, dentro de las 24 h: antes era un RuntimeError y se quedaban sin hacer los demas activos."""
    ops = [x for x in mercado(M - 10 * MIN, 30) if x["timestamp"] != ms(M, 20_000)]
    ops = _numera(sorted([x["timestamp"] - ms(M) for x in ops] + [20_000] * n))
    suyos = await hueco(base, ops)
    inf, log = await corre(base, Deribit(ops, M + timedelta(hours=2), 5), M + timedelta(hours=2))
    llenos = await igual_que_la_verdad(base, ops, suyos)
    assert (R.codigo(inf), len(llenos)) == ((0, 4) if vale else (2, 0))
    assert vale or "no pasa de las 2026-10-10T09:00:20.000" in log


# ------------------------------------------------------------------------------------------------ los numeros en el borde del hueco
FIN = 4 * 60_000


@pytest.mark.parametrize(("horas", "donde"), [
    ([0, -1], "principio"), ([2, -1], "principio"), ([0, -3, 0], "principio"), ([0, -1, -1, 5], "principio"),
    ([-1, 0], None), ([1, 0], None), ([0, 0], None), ([-1, -2], None), ([-1, -1, 0], None),
    ([FIN, FIN - 1], "final"), ([FIN + 2, FIN - 1], "final"), ([FIN, FIN - 3, FIN], "final"),
    ([FIN - 1, FIN], None), ([FIN + 1, FIN], None), ([FIN, FIN], None), ([FIN - 1, FIN - 2], None)])
async def test_3_una_operacion_desordenada_justo_en_el_borde(base, horas, donde):  # noqa: F811
    """Un ms a cada lado. En el borde no se escribe nada y se dice; dentro o fuera no estorba."""
    resto = [x["timestamp"] - ms(M) for x in mercado(M - 10 * MIN, 30)]
    corte = min(horas) - 5
    ops = _numera([h for h in resto if h < corte] + horas + [h for h in resto if h > max(horas) + 5])
    suyos = await hueco(base, ops)
    antes = await todo(base)
    inf, log = await corre(base, Deribit(ops, LUEGO), LUEGO)
    if donde is None:
        assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)
    else:
        assert R.codigo(inf) == 2 and inf["cuenta"]["pendientes"] == 4 and await todo(base) == antes
        assert "del hueco las operaciones no siguen el orden de su numero" in log and "PENDIENTE" in log
        _, motivo = lee(Deribit(ops, LUEGO), M, 4)
        assert f"en el {donde} del hueco" in motivo


@pytest.mark.parametrize(("horas", "donde"), [([-1], None), ([0, -1], "principio"), ([-1, 0], None), ([3, -2], "principio")])
def test_3_si_lo_unico_de_antes_esta_pegado_al_hueco(horas, donde):
    """Sin nada mas en 6 h se parte de esa, y la guarda es lo unico que ve la de dentro con el numero menor."""
    ops = _numera([*horas, 30_000, 61_500])
    dados, motivo = lee(Deribit(ops, LUEGO), M, 1)
    if donde:
        assert not dados and f"en el {donde} del hueco" in motivo
    else:
        assert (dados, motivo) == (verdad(ops, M, 1), None)


# ------------------------------------------------------------------------------------------------ 2000 huecos al azar
AVERIAS = ("falta", "cortada", "corta y dice que no hay mas", "vacia", "repetida", "desordenada", "doblada", "la de antes", "error")


class Averiado(Deribit):
    """El servidor de siempre, con una averia de vez en cuando. Apunta todo lo que llego a dar."""

    def __init__(self, ops, tope, rnd, cada):
        super().__init__(ops, LUEGO, tope)
        self.rnd, self.cada, self.dadas, self.ultima, self.hubo = rnd, cada, set(), None, []

    def json(self, url, params, pausa=0.0):
        r, rnd = super().json(url, params, pausa), self.rnd
        x = r["result"]
        if rnd.random() < self.cada:
            que = rnd.choice(AVERIAS)
            self.hubo.append(que)
            n = len(x["trades"])
            if que == "falta" and n:
                quita = {rnd.randrange(n) for _ in range(rnd.choice((1, 1, 3)))}
                x["trades"] = [y for i, y in enumerate(x["trades"]) if i not in quita]
            elif que.startswith("corta"):
                x["trades"] = x["trades"][:rnd.randrange(n + 1)]
                x["has_more"] = que == "cortada"
            elif que == "vacia":
                x["trades"], x["has_more"] = [], rnd.random() < 0.5
            elif que == "repetida" and self.ultima:
                x = r["result"] = dict(self.ultima)
            elif que == "desordenada":
                x["trades"] = rnd.sample(x["trades"], n)
            elif que == "doblada":
                x["trades"] = [z for y in x["trades"] for z in (y, dict(y))]
            elif que == "la de antes":
                x["trades"] = [y for y in self.ops if y["timestamp"] < params["start_timestamp"]][-5:]
            elif que == "error":
                r = {"jsonrpc": "2.0", "error": {"code": 10028, "message": "too_many_requests"}}
        self.ultima = r.get("result")
        if self.ultima and params["sorting"] == "asc":                       # lo que cuenta: sin el ultimo ms, si hay mas
            x, corte = self.ultima, max((y["timestamp"] for y in self.ultima["trades"]), default=0) + (not self.ultima["has_more"])
            self.dadas |= {y["trade_seq"] for y in x["trades"] if y["timestamp"] < corte}
        return r


def _al_azar(rnd: random.Random, minutos: int) -> list[dict]:
    """De 3 minutos antes a 3 despues: calma, rafagas de un ms y numeros que retroceden 1-3 ms, muchos justo en los bordes."""
    horas: list[int] = []
    t, fin = -180_000, (minutos + 3) * 60_000
    while t < fin:
        horas += [t] * rnd.choice((1, 1, 1, 2, 5))
        if rnd.random() < 0.25:
            horas += [t - rnd.randint(1, 3)] * rnd.choice((1, 2)) + [t]
        t += rnd.choice((1, 2, 40, 900, 7_000, 25_000, 70_000))
        borde = -(-t // 60_000) * 60_000
        if rnd.random() < 0.2:
            t = borde + rnd.randint(-1, 2)
    return _numera(horas)


def _cierto(motivo: str, red: Averiado, ops: list[dict], ini: int, fin: int) -> bool:
    """Si lo que se dice de por que no se pudo es lo que paso."""
    u = red.ultima
    if x := re.search(r"la (\d+) no viene y la (\d+) si", motivo):
        return int(x[1]) not in red.dadas and int(x[2]) in red.dadas
    if x := re.search(r"una pagina de (\d+) operaciones, y dice que hay mas, no pasa de", motivo):
        return u["has_more"] and len(u["trades"]) == int(x[1]) and max((y["timestamp"] for y in u["trades"]), default=0) <= \
            red.pedidos[-1][1]["start_timestamp"]
    if "se acaba en la operacion" in motivo:
        return not u["has_more"]
    if "ninguna operacion en las 6 h" in motivo:
        return not u["trades"] and len(red.pedidos) == 2
    if x := re.search(r"en el (principio|final) del hueco", motivo):
        borde = ini if x[1] == "principio" else fin
        dentro_o_despues = [y["trade_seq"] for y in ops if y["timestamp"] >= borde]
        return min(dentro_o_despues) < max(y["trade_seq"] for y in ops if y["timestamp"] < borde)
    return "contesta" in motivo and u is None


@pytest.mark.parametrize("tanda", range(8))
def test_4_dos_mil_huecos_al_azar_con_averias(tanda):
    rnd = random.Random(8_000 + tanda)
    enteros = parados = limpios = 0
    for _ in range(250):
        minutos = rnd.randint(1, 5)
        ops = _al_azar(rnd, minutos)
        red = Averiado(ops, rnd.choice((8, 9, 13, 20, 40, 1000)), rnd, rnd.choice((0, 0.1, 0.3)))
        dados, motivo = lee(red, M, minutos)
        bien = verdad(ops, M, minutos)
        assert dados == {t: bien[t] for t in dados}                          # ni un minuto falso
        if motivo is None:
            assert dados == bien
            enteros += 1
        else:
            assert _cierto(motivo, red, ops, ms(M), ms(M) + minutos * 60_000), (motivo, red.hubo)
            parados += 1
        if not red.hubo:                                                     # sin averia solo para lo que se decidio parar
            limpios += 1
            assert motivo is None or "del hueco las operaciones no siguen" in motivo or "no pasa de" in motivo, motivo
    assert enteros > 60 and parados > 40 and limpios > 60


# ------------------------------------------------------------------------------------------------ que fuente, segun la hora
@pytest.mark.parametrize("venue", sorted(R.FUENTES))
def test_6_la_fuente_de_una_hora(venue):
    """Un microsegundo a cada lado de lo que guarda cada servidor. Los demas venues tienen una sola."""
    dias, us = R.DiasUsdm(), timedelta(microseconds=1)
    guarda, otra = {"deribit_perp": (R.API_DERIBIT, R.deribit_historico), "binance_usdm": (R.API_USDM, dias.ops)}.get(
        venue, (timedelta(days=20), R.FUENTES[venue]))
    for hace in (timedelta(0), guarda - us, guarda):
        assert R.fuente_de(venue, LUEGO - hace, LUEGO, dias) is R.FUENTES[venue]
    for hace in (guarda + us, timedelta(days=30)):
        assert R.fuente_de(venue, LUEGO - hace, LUEGO, dias) == otra


def test_6_un_minuto_suelto_y_viejo_sale_igual_que_en_la_corrida():
    """Como lo pide quien compara un minuto guardado (scripts/orderflow_bordes.py): la fuente, y ese minuto solo."""
    ops = mercado(M - 10 * MIN, 30)
    red = Deribit(ops, LUEGO)
    lee_uno = R.fuente_de(V, M, LUEGO, R.DiasUsdm())
    ((_, acc),) = R.por_minuto(lee_uno(red, V, "BTC", ms(M), ms(M + MIN)), ms(M) // 1000, ms(M) // 1000 + 60, D(1), D(10**9), V)
    assert (acc.celdas, acc.ops) == verdad(ops, M, 1)[M] and red.hosts() == {"history.deribit.com"}
    assert list(R.FUENTES[V](red, V, "BTC", ms(M), ms(M + MIN))) == []       # el normal ya no lo tiene: sin error, y vacio


# ------------------------------------------------------------------------------------------------ pararse a medias
@pytest.mark.parametrize("hasta", [5, 11, 13])
async def test_5_el_limite_a_mitad_y_la_misma_orden_otra_vez(base, tmp_path, hasta):  # noqa: F811
    """429 en la peticion `hasta`: lo escrito es exacto, otra corrida deja las mismas filas que una de un tiron, y se deshace."""
    ops = mercado(M - 10 * MIN, 30)
    suyos = await hueco(base, ops, minutos=8)
    antes = await todo(base)
    filas = """SELECT (SELECT array_agg(x::text ORDER BY x::text) FROM orderflow_celda x),
                      (SELECT array_agg((ts, precio, base, usd, compra, id)::text ORDER BY id) FROM orderflow_grande),
                      (SELECT array_agg((ts, segundos, operaciones, definitivo)::text ORDER BY ts) FROM orderflow_cobertura)"""
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir(), (tmp_path / "c").mkdir()
    await corre(base, Deribit(ops, LUEGO, 9), LUEGO, tmp_path / "a")
    del_tiron, ((_, marca),) = await base.fetchrow(filas), await huecos(base)
    await deshace(base, copias(tmp_path / "a")[0])
    assert await todo(base) == antes

    def frena(host, p, r):
        if len(red.pedidos) >= hasta:
            raise R.Pendiente("HTTP 429")
        return r

    red = Deribit(ops, LUEGO, 9, frena)
    inf, _ = await corre(base, red, LUEGO, tmp_path / "b")
    llenos = await igual_que_la_verdad(base, ops, suyos)
    assert R.codigo(inf) == 2 and inf["cuenta"]["hechos"] == len(llenos) and (0 < len(llenos) < 8) == (hasta > 5)
    inf, _ = await corre(base, Deribit(ops, LUEGO, 9), LUEGO, tmp_path / "c")
    assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)
    ((estado, k),) = await huecos(base)
    assert await base.fetchrow(filas) == del_tiron and len(del_tiron[1]) == 3
    assert estado == "recovered" and {**k, "ultimo": 0} == {**marca, "ultimo": 0}
    for c in (*copias(tmp_path / "c"), *copias(tmp_path / "b")):
        await deshace(base, c)
    assert await todo(base) == antes
