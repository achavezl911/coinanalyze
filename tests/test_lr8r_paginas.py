"""LR8-R · las paginas de verdad de history.deribit.com: el corte en medio de un ms, el orden dentro de el y los numeros que retroceden.

El doble (test_lr8_deribit_historico.Deribit) se mide primero contra 10 paginas grabadas del servidor. Lo que tiene que salir lo cuenta
`a_mano`, que no usa nada de la herramienta."""
from __future__ import annotations

import gzip
import json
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
