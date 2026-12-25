"""LEC-1 · REV1-N4: trend_matrix y passive_flow no llaman actual a un precio viejo. PostgreSQL de verdad, con la lectura en un corte fijo."""

from __future__ import annotations

import pytest
from sla_base import CORTE, FUTUROS, MIN, SEG, S, cubos, mercado, minutos
from slc_base import vela

from app.scalp_logic import passive_flow, trend_matrix

HORAS = 20
MARCOS = ("15m", "1h", "4h", "8h")


def _precio(i: int) -> float:
    return 100 + (i % 40 if i % 40 < 20 else 40 - i % 40) + i / 100


async def _lee(ultima=60 * SEG, mas=()):
    """Velas de 1 min sin huecos desde HORAS antes, la ultima a `ultima` del corte; y lo que ponga `mas`."""
    n = HORAS * 60
    async with mercado() as c:
        await c.executemany(
            "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,'1min',$3,$4,$5,$3,10,5,1,1)",
            [(CORTE - ultima - i * MIN, S, _precio(n - i), _precio(n - i) + 1, _precio(n - i) - 1) for i in range(n)])
        for f in mas:
            await f(c)
        return await trend_matrix(c, S, CORTE), await passive_flow(c, S, CORTE)


def _momentum(t) -> list:
    return [t["timeframes"][m]["momentum_pct"] for m in MARCOS]


@pytest.mark.parametrize(("hace", "hay"), [(60, True), (179, True), (180, True), (181, False), (240, False), (7200, False)])
async def test_el_borde_de_los_tres_minutos(hace, hay):
    t, p = await _lee(hace * SEG)
    assert (p["price"] is not None) is hay and (p["location"] != "s/d") is hay
    assert [m is not None for m in _momentum(t)] == [hay] * len(MARCOS)
    assert [h["price_move_pct"] is not None for h in p["horizons"].values()] == [hay] * len(p["horizons"])
    for motivo in (t.get("price_reason"), p.get("price_reason")):
        assert (motivo is None) is hay
        assert hay or f"{CORTE - hace * SEG:%Y-%m-%d %H:%M}Z" in motivo


async def test_lo_que_no_sale_del_precio_se_sigue_sirviendo():
    sana, _ = await _lee()
    t, p = await _lee(240 * SEG)
    assert p["price"] is None and p["value_area"]["poc"] is not None
    assert [bool(t["timeframes"][m]["structure"]) for m in MARCOS] == [bool(sana["timeframes"][m]["structure"]) for m in MARCOS]
    assert any(t["timeframes"][m]["structure"] for m in MARCOS)
    assert all(h["reading"] is None and h["absorption"] is None for h in p["horizons"].values())  # sin precio no hay lectura, ni «ninguna»


async def test_sin_ninguna_vela_lo_dice():
    async with mercado() as c:
        t, p = await trend_matrix(c, S, CORTE), await passive_flow(c, S, CORTE)
    assert p["price"] is None and _momentum(t) == [None] * len(MARCOS)
    assert t.get("price_reason") == p.get("price_reason") == "sin precio actual: no hay ninguna vela de 1 minuto cerrada"


async def test_la_vela_que_se_llena_y_las_de_despues_no_cuentan():
    async def futuras(c):  # llegan antes que las de delante, y una dos veces
        for i in (3, 1, 0, 0):
            await vela(c, CORTE + i * MIN, 999)
    assert await _lee(mas=(futuras,)) == await _lee()
    # y con las de antes paradas, una vela posterior al corte tampoco hace de actual
    assert (await _lee(600 * SEG, mas=(futuras,)))[1]["price"] is None


async def test_la_que_llega_tarde_devuelve_el_precio():
    async def tarde(c):
        await vela(c, CORTE - 2 * MIN, 150)
    t, p = await _lee(600 * SEG, mas=(tarde,))
    assert p["price"] == 150 and t.get("price_reason") is None and None not in _momentum(t)


async def test_la_absorcion_se_calla_con_el_precio():
    """Venta agresiva sostenida: con precio hay lectura; con el mismo flujo y un precio de hace una hora, ninguna."""
    async def flujo(c):
        await cubos(c, CORTE - 70 * MIN, CORTE, 10, 90)
        await cubos(c, CORTE - 70 * MIN, CORTE, 50, 50, pata=("spot", "BTC", "inst"))
        await minutos(c, CORTE - 180 * MIN, CORTE, 10, 90, pata=FUTUROS)
    _, sana = await _lee(mas=(flujo,))
    _, vieja = await _lee(3600 * SEG, mas=(flujo,))
    medidas = [m for m, h in sana["horizons"].items() if h["reading"] is not None]
    assert medidas and all(vieja["horizons"][m]["reading"] is None for m in medidas)
    assert [vieja["horizons"][m]["fut_delta_usd"] for m in medidas] == [sana["horizons"][m]["fut_delta_usd"] for m in medidas]
