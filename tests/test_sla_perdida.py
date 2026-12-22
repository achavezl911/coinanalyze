"""SL-A punto 1 (Z3-08): un delta anulado por una perdida declarada sigue anulado, lo sirva quien lo sirva.

La hora entera esta en las tablas (57 minutos del agregado y 3 de cubos en vivo): la cobertura es del 100 %. Lo unico
que cambia de un caso a otro es lo que dice data_gap.
"""

from __future__ import annotations

import pytest
from sla_base import CONTADO, CORTE, MIN, SEG, cubos, mercado, minutos, perdida

from app.scalp_logic import cvd_matrix, delta_matrix

HORA = [("1h", 3600)]
INICIO, COSTURA = CORTE - 60 * MIN, CORTE - 3 * MIN
ENTERA = 57 * (100 - 20) + 36 * (10 - 5)


async def _hora(c, sin=()) -> None:
    await minutos(c, INICIO - 5 * MIN, COSTURA, 100, 20, sin=sin)
    await cubos(c, COSTURA, CORTE, 10, 5)
    await minutos(c, INICIO - 5 * MIN, COSTURA, 50, 40, pata=CONTADO)
    await cubos(c, COSTURA, CORTE, 5, 4, pata=CONTADO)


async def _fila(c, ventana=HORA) -> dict:
    fila, = await delta_matrix(c, "BTCUSDT_PERP.A", ventana, as_of=CORTE)
    return fila


def _anulada(fila: dict) -> None:
    for campo in ("fut_delta", "fut_volume", "fut_trades", "fut_imbalance", "fut_net_rate_usd_per_min", "diff",
                  "imbalance_diff", "fut_delta_ratio"):
        assert fila[campo] is None, (campo, fila[campo])
    assert (fila["futures_coverage_status"], fila["coverage_status"]) == ("partial", "partial")
    assert fila["futures_coverage_reason"] == "data_gap"
    # la otra pata no pierde lo suyo
    assert fila["spot_delta"] is not None and fila["spot_coverage_status"] == "complete"


async def test_sin_perdida_declarada_la_hora_empalmada_se_publica_entera():
    async with mercado() as c:
        await _hora(c)
        fila = await _fila(c)
        assert (fila["fut_delta"], fila["futures_source"]) == (ENTERA, "agg_1min+realtime")
        assert (fila["futures_coverage_status"], fila["futures_coverage_reason"]) == ("complete", None)


@pytest.mark.parametrize("venue", ["binance", "bybit", "combined"])
@pytest.mark.parametrize(("desde", "hasta"), [
    pytest.param(CORTE - 30 * MIN, CORTE - 29 * MIN, id="historico"),
    pytest.param(CORTE - 2 * MIN, CORTE - 1 * MIN, id="vivo"),
    pytest.param(COSTURA - 30 * SEG, COSTURA + 30 * SEG, id="costura"),
    pytest.param(COSTURA - 1 * SEG, COSTURA, id="ultimo-segundo-historico"),
    pytest.param(COSTURA, COSTURA + 1 * SEG, id="primer-segundo-vivo"),
    pytest.param(INICIO - 10 * MIN, CORTE + 10 * MIN, id="mas-larga-que-la-ventana"),
])
async def test_una_perdida_declarada_anula_el_delta_aunque_la_cobertura_sea_del_cien(desde, hasta, venue):
    async with mercado() as c:
        await _hora(c)
        await perdida(c, desde, hasta, venue=venue)
        fila = await _fila(c)
        _anulada(fila)
        assert fila["futures_source"] == "agg_1min+realtime"  # quien la sirve se sigue diciendo
        # la otra matriz del mismo sobre ya lo hacia: las dos dicen lo mismo
        otra = (await cvd_matrix(c, "BTCUSDT_PERP.A", CORTE))["windows"]["1h"]
        assert (otra["futures"], otra["futures_status"]["reason"]) == (None, "data_gap")


@pytest.mark.parametrize(("desde", "hasta", "bloquea"), [
    pytest.param(INICIO - 5 * MIN, INICIO, False, id="acaba-al-abrir"),
    pytest.param(INICIO - 5 * MIN, INICIO + 1 * SEG, True, id="acaba-1s-dentro"),
    pytest.param(CORTE, CORTE + MIN, False, id="empieza-en-el-corte"),
    pytest.param(CORTE - 1 * SEG, CORTE + MIN, True, id="empieza-1s-antes"),
])
async def test_borde_exacto_de_la_ventana(desde, hasta, bloquea):
    async with mercado() as c:
        await _hora(c)
        await perdida(c, desde, hasta)
        fila = await _fila(c)
        if bloquea:
            _anulada(fila)
        else:
            assert (fila["fut_delta"], fila["futures_coverage_reason"]) == (ENTERA, None)


@pytest.mark.parametrize("ajeno", [
    {"simbolo": "ETHUSDT_PERP.A"}, {"feed": "liquidations"}, {"mercado": "spot"}, {"venue": "okx"},
    {"estado": "recovered"},
    {"estado": "unrecoverable", "metadatos": '{"method": "partitioned_by_source_coverage"}'},
], ids=lambda x: "-".join(f"{k}" for k in x))
async def test_lo_que_no_es_una_perdida_de_este_flujo_no_lo_toca(ajeno):
    async with mercado() as c:
        await _hora(c)
        await perdida(c, CORTE - 30 * MIN, CORTE - 29 * MIN, **ajeno)
        assert (await _fila(c))["fut_delta"] == ENTERA


async def test_tarde_repetida_y_en_desorden():
    async with mercado() as c:
        await _hora(c)
        assert (await _fila(c))["fut_delta"] == ENTERA
        # la perdida se declara DESPUES de haber servido la cifra, dos veces y la mas vieja al final
        ids = [await perdida(c, CORTE - 20 * MIN, CORTE - 19 * MIN)]
        una = await _fila(c)
        _anulada(una)
        ids.append(await perdida(c, CORTE - 21 * MIN, CORTE - 19 * MIN))
        ids.append(await perdida(c, CORTE - 40 * MIN, CORTE - 39 * MIN, venue="bybit"))
        assert await _fila(c) == una
        # con una sola pendiente sigue anulada; recuperadas todas, vuelve la misma cifra
        cierra = "UPDATE data_gap SET status='recovered',resolved_at=now(),recovered_at=now() WHERE id=ANY($1::bigint[])"
        await c.execute(cierra, ids[:2])
        assert await _fila(c) == una
        await c.execute(cierra, ids[2:])
        assert (await _fila(c))["fut_delta"] == ENTERA


async def test_cobertura_y_perdida_son_dos_controles():
    async with mercado() as c:
        # falta un minuto de 57 y NADIE lo declara: la cobertura lo tolera, como antes
        hueco = CORTE - 30 * MIN
        await _hora(c, sin=(hueco,))
        fila = await _fila(c)
        assert (fila["fut_delta"], fila["futures_coverage_status"]) == (ENTERA - 80, "complete")
        await perdida(c, hueco, hueco + MIN)
        _anulada(await _fila(c))


async def test_ventana_que_sirve_el_realtime_y_ventana_sin_filas():
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, CORTE, 10, 5)
        await perdida(c, CORTE - 2 * MIN, CORTE - 1 * MIN)
        fila = await _fila(c, [("5m", 300)])
        assert (fila["fut_delta"], fila["futures_source"]) == (None, "realtime")
        assert (fila["futures_coverage_status"], fila["futures_coverage_reason"]) == ("partial", "data_gap")
        await c.execute("DELETE FROM futures_trades_realtime")
        fila = await _fila(c, [("5m", 300)])
        assert (fila["fut_delta"], fila["fut_volume"]) == (None, None)  # sin dato, no cero
        assert (fila["futures_coverage_status"], fila["futures_coverage_reason"]) == ("unavailable", "data_gap")


async def test_solo_cae_la_ventana_que_toca_la_perdida():
    async with mercado() as c:
        await _hora(c)
        await perdida(c, CORTE - 30 * MIN, CORTE - 29 * MIN)
        larga, corta = await delta_matrix(c, "BTCUSDT_PERP.A", [("1h", 3600), ("18m", 1080)], as_of=CORTE)
        _anulada(larga)
        assert corta["fut_delta"] == 15 * 80 + 36 * 5
