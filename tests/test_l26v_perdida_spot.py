"""L26-V punto 5 (AUD-SLA N2 y N3): una perdida declarada en `spot_trades` anula la pata spot, la lea quien la lea.

Es la regla que SL-A puso a los futuros (test_sla_perdida.py), en el sitio unico del que beben las dos matrices, el
flujo pasivo y la matriz de tendencia. La hora entera esta en las tablas: lo unico que cambia de un caso a otro es lo
que dice data_gap.
"""

from __future__ import annotations

import pytest
from sla_base import CONTADO, CORTE, MIN, SEG, W, cubos, mercado, minutos, perdida

from app.scalp_logic import _realtime_flow, cvd_matrix, delta_matrix, passive_flow, trend_matrix

BTC = "BTCUSDT_PERP.A"
HORA = [("1h", 3600)]
INICIO, COSTURA = CORTE - 60 * MIN, CORTE - 3 * MIN
FUTURO, SPOT = 57 * (100 - 20) + 36 * (10 - 5), 57 * (50 - 40) + 36 * (5 - 4)
DEL_SPOT = {"feed": "spot_trades", "mercado": "spot", "simbolo": W}


async def _hora(c, sin=()) -> None:
    await minutos(c, INICIO - 5 * MIN, COSTURA, 100, 20)
    await cubos(c, COSTURA, CORTE, 10, 5)
    await minutos(c, INICIO - 5 * MIN, COSTURA, 50, 40, pata=CONTADO, sin=sin)
    await cubos(c, COSTURA, CORTE, 5, 4, pata=CONTADO)


async def _pierde(c, desde, hasta, **otra) -> int:
    return await perdida(c, desde, hasta, **{**DEL_SPOT, **otra})


async def _fila(c, ventana=HORA) -> dict:
    fila, = await delta_matrix(c, BTC, ventana, as_of=CORTE)
    return fila


async def _cvd(c) -> dict:
    return (await cvd_matrix(c, BTC, CORTE))["windows"]["1h"]


def _anulada(fila: dict) -> None:
    for campo in ("spot_delta", "spot_volume", "spot_trades", "spot_imbalance", "spot_net_rate_usd_per_min", "diff",
                  "imbalance_diff"):
        assert fila[campo] is None, (campo, fila[campo])  # null, ni 0 ni un lado
    assert (fila["spot_coverage_status"], fila["coverage_status"]) == ("partial", "partial")
    assert fila["spot_coverage_reason"] == "data_gap"
    assert (fila["fut_delta"], fila["futures_coverage_status"]) == (FUTURO, "complete")  # la otra pata sigue


async def test_sin_perdida_declarada_la_hora_se_publica_entera():
    async with mercado() as c:
        await _hora(c)
        fila, cvd = await _fila(c), await _cvd(c)
        assert (fila["spot_delta"], fila["spot_coverage_status"], fila["spot_coverage_reason"]) == (
            SPOT, "complete", None)
        assert (cvd["spot"], cvd["spot_status"]["reason"], cvd["diff_spot_futures"]) == (SPOT, None, SPOT - FUTURO)
        assert [cvd["by_venue"][v]["spot"] for v in ("binance", "bybit")] == [SPOT, SPOT]


@pytest.mark.parametrize("venue", ["binance", "bybit", "combined"])
@pytest.mark.parametrize(("desde", "hasta"), [
    pytest.param(CORTE - 30 * MIN, CORTE - 29 * MIN, id="historico"),
    pytest.param(CORTE - 2 * MIN, CORTE - 1 * MIN, id="vivo"),
    pytest.param(COSTURA - 30 * SEG, COSTURA + 30 * SEG, id="costura"),
    pytest.param(INICIO - 10 * MIN, CORTE + 10 * MIN, id="mas-larga-que-la-ventana"),
])
async def test_una_perdida_declarada_anula_el_spot_en_las_dos_matrices(desde, hasta, venue):
    async with mercado() as c:
        await _hora(c)
        await _pierde(c, desde, hasta, venue=venue)
        fila, cvd = await _fila(c), await _cvd(c)
        _anulada(fila)
        assert fila["spot_source"] == "agg_1min+realtime"  # quien la sirve se sigue diciendo
        assert (cvd["spot"], cvd["spot_imbalance"], cvd["diff_spot_futures"]) == (None, None, None)
        assert (cvd["spot_status"]["available"], cvd["spot_status"]["reason"]) == (False, "data_gap")
        assert (cvd["futures"], cvd["futures_status"]["reason"]) == (FUTURO, None)
        # Por venue, solo pierde la cifra el que perdio flujo: lo mismo que hace la pata de futuros.
        assert {v: cvd["by_venue"][v]["spot"] for v in ("binance", "bybit")} == {
            v: None if v == venue else SPOT for v in ("binance", "bybit")}


@pytest.mark.parametrize(("desde", "hasta", "bloquea"), [
    pytest.param(INICIO - 5 * MIN, INICIO, False, id="acaba-al-abrir"),
    pytest.param(INICIO - 5 * MIN, INICIO + 1 * SEG, True, id="acaba-1s-dentro"),
    pytest.param(CORTE, CORTE + MIN, False, id="empieza-en-el-corte"),
    pytest.param(CORTE - 1 * SEG, CORTE + MIN, True, id="empieza-1s-antes"),
])
async def test_borde_exacto_de_la_ventana(desde, hasta, bloquea):
    async with mercado() as c:
        await _hora(c)
        await _pierde(c, desde, hasta)
        fila = await _fila(c)
        if bloquea:
            _anulada(fila)
        else:
            assert (fila["spot_delta"], fila["spot_coverage_reason"]) == (SPOT, None)


@pytest.mark.parametrize("ajeno", [
    {"simbolo": "ETH"}, {"simbolo": BTC}, {"feed": "futures_trades"}, {"mercado": "perpetual"}, {"venue": "okx"},
    {"estado": "recovered"},
    {"estado": "unrecoverable", "metadatos": '{"method": "partitioned_by_source_coverage"}'},
], ids=lambda x: "-".join(f"{k}-{str(v)[:10]}" for k, v in x.items()))
async def test_lo_que_no_es_una_perdida_del_spot_no_lo_toca(ajeno):
    async with mercado() as c:
        await _hora(c)
        await _pierde(c, CORTE - 30 * MIN, CORTE - 29 * MIN, **ajeno)
        fila = await _fila(c)
        assert (fila["spot_delta"], fila["fut_delta"]) == (SPOT, FUTURO)


async def test_tarde_repetida_y_en_desorden():
    async with mercado() as c:
        await _hora(c)
        assert (await _fila(c))["spot_delta"] == SPOT
        ids = [await _pierde(c, CORTE - 20 * MIN, CORTE - 19 * MIN)]  # se declara despues de haber servido la cifra
        una = await _fila(c)
        _anulada(una)
        ids.append(await _pierde(c, CORTE - 21 * MIN, CORTE - 19 * MIN))
        ids.append(await _pierde(c, CORTE - 40 * MIN, CORTE - 39 * MIN, venue="bybit"))
        assert await _fila(c) == una
        cierra = "UPDATE data_gap SET status='recovered',resolved_at=now(),recovered_at=now() WHERE id=ANY($1::bigint[])"
        await c.execute(cierra, ids[:2])
        assert await _fila(c) == una  # con una sola pendiente sigue anulada
        await c.execute(cierra, ids[2:])
        assert (await _fila(c))["spot_delta"] == SPOT


async def test_ventana_del_realtime_y_ventana_sin_filas():
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, CORTE, 5, 4, pata=CONTADO)
        await minutos(c, CORTE - 10 * MIN, CORTE - 1 * MIN, 60, 48, pata=CONTADO)
        await _pierde(c, CORTE - 2 * MIN, CORTE - 1 * MIN)
        fila = await _fila(c, [("5m", 300)])
        assert (fila["spot_delta"], fila["spot_source"]) == (None, "realtime")
        assert (fila["spot_coverage_status"], fila["spot_coverage_reason"]) == ("partial", "data_gap")
        await c.execute("DELETE FROM spot_trades_realtime")
        await c.execute("DELETE FROM spot_trades_agg")
        fila = await _fila(c, [("5m", 300)])
        assert (fila["spot_delta"], fila["spot_volume"]) == (None, None)
        assert (fila["spot_coverage_status"], fila["spot_coverage_reason"]) == ("unavailable", "data_gap")


async def test_solo_cae_la_ventana_que_toca_la_perdida():
    async with mercado() as c:
        await _hora(c)
        await _pierde(c, CORTE - 30 * MIN, CORTE - 29 * MIN)
        larga, corta = await delta_matrix(c, BTC, [("1h", 3600), ("18m", 1080)], as_of=CORTE)
        _anulada(larga)
        assert corta["spot_delta"] == 15 * 10 + 36


async def test_el_veredicto_tampoco_lee_un_spot_con_perdida_declarada():
    """flujo pasivo y matriz de tendencia, que son lo que pesa en swing_score."""
    async with mercado() as c:
        await _hora(c)
        for antes in (True, False):
            pasivo = (await passive_flow(c, BTC, CORTE))["horizons"]["1h"]
            marco = (await trend_matrix(c, BTC, CORTE))["timeframes"]["1h"]
            esperado = SPOT if antes else None
            assert (pasivo["spot_delta_usd"], marco["spot_delta_usd"]) == (esperado, esperado)
            if antes:
                await _pierde(c, CORTE - 30 * MIN, CORTE - 29 * MIN)
        assert (pasivo["coverage_status"], pasivo["flow_state"], pasivo["legs_agree"]) == ("partial", "sin_datos", None)
        assert (marco["flow_status"], marco["flow_state"], marco["cvd_diff"]) == ("partial", "sin_datos", None)


# --- nota N3: la pata de futuros que delta_matrix tapa y las otras dos lecturas no ----------------------------

async def _futuros_en_vivo(c) -> None:
    await cubos(c, CORTE - 61 * MIN, CORTE, 10, 5)


async def test_n3_realtime_flow_con_perdida_no_es_completo_ni_guarda_el_delta():
    async with mercado() as c:
        await _futuros_en_vivo(c)
        sana = await _realtime_flow(c, "futures_trades_realtime", BTC, 3600, CORTE)
        assert (sana["complete"], sana["delta"], sana["coverage_status"]) == (True, 720 * 5, "complete")
        await perdida(c, CORTE - 30 * MIN, CORTE - 29 * MIN)
        rota = await _realtime_flow(c, "futures_trades_realtime", BTC, 3600, CORTE)
        assert rota["complete"] is False and rota["coverage_status"] == "partial"
        assert (rota["delta"], rota["volume"], rota["trades"], rota["gap_reason"]) == (None, None, None, "data_gap")


async def test_n3_flujo_pasivo_y_tendencia_no_publican_un_futuro_con_perdida():
    async with mercado() as c:
        await _futuros_en_vivo(c)
        for antes in (True, False):
            pasivo = (await passive_flow(c, BTC, CORTE))["horizons"]["1h"]
            marco = (await trend_matrix(c, BTC, CORTE))["timeframes"]["1h"]
            esperado = 720 * 5 if antes else None
            assert (pasivo["fut_delta_usd"], marco["fut_delta_usd"]) == (esperado, esperado)
            if antes:
                await perdida(c, CORTE - 30 * MIN, CORTE - 29 * MIN)
