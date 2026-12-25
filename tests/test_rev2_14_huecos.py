"""REV-2 · los topes de las listas de huecos (hallazgo 14 de la revision externa del 2026-12-25): uno para todas las bolsas dejaba
a unas sin los suyos, y nada decia que la lista estaba cortada.

Primero la prueba de la revision tal como llego, con su control: roja en 231b8870."""

from __future__ import annotations

import pytest
from slc_base import CIERRE as T
from slc_base import MIN, S, mercado

from app import libro, libro_lectura
from app import orderflow_lectura as of


async def _huecos_del_libro(cuantos: dict[str, int], pedidos: str, minutos: int = 401) -> dict:
    async with mercado("libro_cobertura", "data_gap") as c:
        for venue, n in cuantos.items():
            for i in range(n):
                start = int((T + 2 * i * MIN).timestamp())
                await libro.declara_hueco(c, venue, "BTC", start, start + 60, "disconnect", "disconnect")
        return await libro_lectura.cobertura(c, symbol="BTC", desde=T.isoformat(), hasta=(T + minutos * MIN).isoformat(), venues=pedidos)


async def test_rev14_los_huecos_de_un_venue_no_tapan_los_de_otro():
    out = await _huecos_del_libro({"bybit_spot": 1, "binance_spot": 201}, "bybit_spot,binance_spot")
    sizes = {v["venue"]: len(v["huecos_declarados"]) for v in out["venues"]}
    assert sizes["bybit_spot"] == 1, sizes
    assert max(sizes.values()) <= out["tope_huecos"]


async def test_rev14_control_un_venue_solo():
    out = await _huecos_del_libro({"bybit_spot": 1, "binance_spot": 201}, "bybit_spot")
    assert [len(v["huecos_declarados"]) for v in out["venues"]] == [1]


@pytest.mark.parametrize("al_reves", [False, True])
@pytest.mark.parametrize("n", [0, 200, 201])
async def test_el_tope_de_huecos_del_libro_es_de_cada_venue(n, al_reves):
    muchos, pocos = ("okx_swap", "binance_spot") if al_reves else ("binance_spot", "okx_swap")
    out = await _huecos_del_libro({muchos: n, pocos: 3}, f"{muchos},{pocos}")
    de = {v["venue"]: v for v in out["venues"]}
    assert (len(de[muchos]["huecos_declarados"]), len(de[pocos]["huecos_declarados"])) == (min(n, 200), 3)
    assert de[muchos].get("huecos_truncados") is (True if n > 200 else None) and "huecos_truncados" not in de[pocos]
    assert [h["desde"] for h in de[muchos]["huecos_declarados"]] == [of.iso(T + 2 * i * MIN) for i in range(min(n, 200))]


async def test_la_lista_cortada_trae_los_primeros_huecos_y_no_los_ultimos():
    out = await _huecos_del_libro({"binance_spot": 250, "okx_swap": 1}, "okx_swap,binance_spot", 501)
    de = {v["venue"]: v for v in out["venues"]}
    assert [h["desde"] for h in de["binance_spot"]["huecos_declarados"]] == [of.iso(T + 2 * i * MIN) for i in range(200)]
    assert de["binance_spot"]["huecos_truncados"] is True and len(de["okx_swap"]["huecos_declarados"]) == 1


@pytest.mark.parametrize("muchos", ["binance", "bybit"])
@pytest.mark.parametrize("n", [200, 201])
async def test_el_tope_de_huecos_de_las_liquidaciones_es_de_cada_bolsa(n, muchos):
    """El hermano: `sueltas.huecos` de /api/orderflow/indicadores cortaba a 200 los de las dos bolsas juntas y sin decirlo."""
    otra = {"binance": "bybit", "bybit": "binance"}[muchos]
    async with mercado("pipeline_heartbeat", "data_gap", "liquidations_realtime", "orderflow_cinta", *(r[1] for r in of.SERIES_5M)) as c:
        for venue, cuantos, desde in ((muchos, n, 0), (otra, 1, 2 * n)):  # el de la otra, el ultimo
            for i in range(cuantos):
                m = T + (desde + 2 * i) * MIN
                await c.execute(
                    "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,"
                    "detection_reason,detection_source) VALUES ('liquidations','event_stream',$1,'perpetual',$2,'event',$3,$4,"
                    "'disconnect','x','prueba')", venue, S, m, m + MIN)
        d = await of.indicadores(c, symbol="BTC", desde=T.isoformat(), hasta=(T + 415 * MIN).isoformat(), marco="5m")
    huecos = d["sueltas"]["huecos"]
    assert [sum(h["exchange"] == v for h in huecos) for v in (muchos, otra)] == [200, 1]
    assert d["sueltas"].get("huecos_truncados") is (True if n > 200 else None)
    assert [h["desde"] for h in huecos] == sorted(h["desde"] for h in huecos) and "turno" not in huecos[0]
