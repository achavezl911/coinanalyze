"""HAL-2 · LR6-N3: un minuto que perdio cinta por los topes y se acorta DESPUES de cerrado baja sus segundos en la tabla.

Se quedaba con sus 60 s porque su hueco (orderflow_tope) los afirma, y seis lectores lo tomaban por entero. Con el almacen, el
volcado y Postgres de verdad, y K04 entero juzgando lo que queda.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import timedelta
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest
import test_lr6_borde as borde
from l76a_base import ayer, esquema, k04, nombre  # noqa: F401 -- las fixtures

from app import orderflow as of
from app import orderflow_lectura as lec
from scripts import orderflow_repone as R

V, MIN = "bybit_linear", timedelta(minutes=1)
SIN, TOPE = "orderflow_sin_cobertura", "orderflow_tope"


@pytest.fixture(autouse=True)
def _hora(monkeypatch):
    monkeypatch.setattr(borde, "M", ayer() + 8 * 3600, raising=False)
    monkeypatch.setattr(of, "CINTA_TOPE", 5)


def _t(m: float):
    return of._ts(borde.M) + m * MIN


async def _huecos(c, activo: str) -> list[tuple]:
    return [((f["start_ts"] - _t(0)) / MIN, (f["end_ts"] - _t(0)) / MIN, f["evidence_type"], f["metodo"]) for f in await c.fetch(
        "SELECT start_ts, end_ts, evidence_type, recovery_metadata->>'method' AS metodo FROM data_gap WHERE exchange=$1 AND symbol=$2 "
        "ORDER BY evidence_type, start_ts", V, activo)]


async def _minutos(c, activo: str) -> dict[int, int]:
    return {int((f["ts"] - _t(0)) / MIN): f["segundos"] for f in await c.fetch(
        "SELECT ts, segundos FROM orderflow_cobertura WHERE venue=$1 AND symbol=$2 AND definitivo ORDER BY ts", V, activo)}


async def _calla(c, hasta: int = 115):
    """Se lee 40 s tarde y ETH calla en +`hasta`: su minuto se cierra con 60 s antes de que se sepa (test_6 de test_lr6_borde),
    y ademas la cinta no cabe."""
    alm = borde._almacen()
    borde._conexion(alm, V, -5, range(-5, hasta), tarde=40)
    borde._conexion(alm, V, 0, range(hasta, 151), ("BTC", "SOL"), tarde=40)
    await borde._pg(c, alm, borde.M + 191, borde.M - 300)
    return alm


async def _se_sabe(c, alm) -> None:
    borde._conexion(alm, V, 0, range(151, 176), ("BTC", "SOL"), tarde=40)
    await borde._pg(c, alm, borde.M + 215, borde.M - 300)


async def test_el_minuto_que_perdio_cinta_y_se_acorta_baja_y_nadie_lo_da_por_entero(esquema, k04, monkeypatch):  # noqa: F811
    _, c = esquema
    alm = await _calla(c)
    # CER-1: el 0 comprobo que sus celdas estan enteras (el 1 tambien se oyo entero) y el 1 no (el 2 aun no lo esta): cada uno en su fila
    assert (await _minutos(c, "ETH"))[1] == 60 and {(0, 1, "queue_full", TOPE), (1, 2, "queue_full", TOPE)} <= set(await _huecos(c, "ETH"))
    assert k04()[0] == 0
    await _se_sabe(c, alm)
    assert (await _minutos(c, "ETH"))[1] == 54
    # los que leen la columna, sin tocar ninguno
    d = await lec.cobertura(c, symbol="ETH", desde=lec.iso(_t(1)), hasta=lec.iso(_t(2)), venues=V)
    [v] = d["venues"]
    assert (v["completos"], v["segundos"]) == (0, 54), v
    for sql, args in ((lec.COBERTURA_SQL.format(vela="0"), ()), (lec.COBERTURA_PERIODO_SQL.format(minutos=1), ([_t(1)], [_t(1) + 24 * 60 * MIN]))):
        f = await c.fetchrow(sql, "ETH", [V], _t(1), _t(2), *args)
        assert (f["completos"], f["segundos"]) == (0, 54)
    assert _t(1) not in [f["ts"] for f in await c.fetch(R.PREVIOS_SQL, V, "ETH", _t(2), 10)]
    f = {x["venue"]: x for x in await c.fetch(of.JUICIO_TAMANO_SQL, "ETH", _t(1).replace(hour=0, minute=0), "ETHUSDT_PERP.A", [V])}[V]
    # con el minuto 0 entero y el 1 con 54: 1440 - 2 minutos sin fila y 6 segundos de este
    assert f["sin_vela"] % 60 == 6
    carga = SourceFileLoader("puerta72_hal2", str(Path(__file__).resolve().parents[1] / "harness/bin/puerta72"))
    p72 = importlib.util.module_from_spec(importlib.util.spec_from_loader("puerta72_hal2", carga))
    monkeypatch.setitem(sys.modules, p72.__name__, p72)
    carga.exec_module(p72)
    consulta = p72.q_cobertura("orderflow", int(borde.M) + 60, int(borde.M) + 120)[0].replace("$$", "'")
    assert (V, "ETH", 54) in [(x["venue"], x["symbol"], x["s"]) for x in await c.fetch(consulta)]
    # el hueco dice lo que habria dicho de saberse al cerrar, y K04 lo sostiene
    assert sorted(await _huecos(c, "ETH")) == [(0, 1, "queue_full", TOPE), (1, 2, "disconnect", SIN), (1, 2, "queue_full", SIN)]
    rc, texto = k04()
    assert rc == 0 and texto.startswith("VERDE"), texto
    # los otros activos, con sus 60 s y su cinta perdida: como estaban
    assert (await _minutos(c, "BTC"))[1] == 60 and {h[3] for h in await _huecos(c, "BTC")} == {TOPE}


async def test_repetido_y_despues_no_cambia_nada_mas(esquema, k04):  # noqa: F811
    _, c = esquema
    alm = await _calla(c)
    await _se_sabe(c, alm)
    antes = [tuple(f) for f in await c.fetch("SELECT * FROM data_gap ORDER BY id")], await _minutos(c, "ETH")
    for mas in (1, 2):
        await borde._pg(c, alm, borde.M + 215 + mas, borde.M - 300)
    assert ([tuple(f) for f in await c.fetch("SELECT * FROM data_gap ORDER BY id")], await _minutos(c, "ETH")) == antes
    # el minuto siguiente que pierda cinta con sus 60 s abre su fila: la que cambio ya no dice lo mismo
    await of.declara_hueco(c, V, "ETH", borde.M + 120, borde.M + 180, "queue_full",
                           "orderflow: 3 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras", of.TOPE)
    assert (2, 3, "queue_full", TOPE) in await _huecos(c, "ETH")


@pytest.mark.parametrize(("antes", "ahora", "queda"), [(60, 59, 59), (60, 60, 60), (59, 58, 60)])
async def test_el_borde_de_un_segundo_y_el_minuto_de_al_lado(esquema, k04, antes, ahora, queda):  # noqa: F811
    """Solo baja, solo si sigue con lo que se le escribio, y solo su hueco: el de los minutos de al lado no cambia."""
    _, c = esquema
    for m in range(4):
        await c.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,9,true)",
                        _t(m), V)
    for m in (0, 1, 3):
        await of.declara_hueco(c, V, "BTC", borde.M + 60 * m, borde.M + 60 * m + 60, "queue_full",
                               "orderflow: 3 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras", of.TOPE)
    hecho = await of.rebaja_minuto(c, V, "BTC", borde.M + 60, antes, ahora, "disconnect", "prueba")
    assert hecho is (queda < 60) and await _minutos(c, "BTC") == {0: 60, 1: queda, 2: 60, 3: 60}
    metodos = {h[0]: h[3] for h in await _huecos(c, "BTC") if h[2] == "queue_full"}
    assert metodos == {0: SIN if hecho else TOPE, 3: TOPE}
    assert k04()[0] == 0


async def test_el_hueco_que_acaba_donde_empieza_el_minuto_sigue_afirmando_sus_60(esquema, k04):  # noqa: F811
    _, c = esquema
    for m in range(3):
        await c.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,9,true)",
                        _t(m), V)
    for m in (0, 2):
        await of.declara_hueco(c, V, "BTC", borde.M + 60 * m, borde.M + 60 * m + 60, "queue_full",
                               "orderflow: 3 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras", of.TOPE)
    assert await of.rebaja_minuto(c, V, "BTC", borde.M + 60, 60, 20, "disconnect", "prueba")
    assert await _minutos(c, "BTC") == {0: 60, 1: 20, 2: 60}
    assert {h[0]: h[3] for h in await _huecos(c, "BTC") if h[2] == "queue_full"} == {0: TOPE, 2: TOPE} and k04()[0] == 0
