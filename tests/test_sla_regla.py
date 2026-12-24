"""SL-A, la misma regla de Z3-27 en las otras lecturas de cubos de 5 s de scalp_logic: empalme, matriz CVD y estructura."""

from __future__ import annotations

import pytest
from sla_base import CONTADO, CORTE, FUTUROS, MIN, SEG, S, cubo, cubos, mercado, minutos, ms

from app.scalp_logic import (
    _cvd_fut_window,
    cvd_matrix,
    delta_matrix,
    futures_flow_windows,
    spot_flow_windows,
)

C = CORTE + 2 * SEG
BORDE = pytest.mark.parametrize(("evento", "entra"), [
    pytest.param(-1, True, id="1ms-antes"), pytest.param(0, True, id="en-el-corte"), pytest.param(1, False, id="1ms-despues"),
])
PATAS = pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "contado"])
LEE = {"futures": futures_flow_windows, "spot": spot_flow_windows}


@BORDE
@PATAS
async def test_ventana_que_sirve_el_realtime(pata, evento, entra):
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, CORTE, 20, 10, pata=pata)
        await cubo(c, CORTE, 0, 1000, ms(C) + evento, pata=pata)
        venues = (await LEE[pata[0]](c, pata[1], [("1m", 60)], C))["1m"]
        assert set(venues) == {"binance", "bybit", "combined"}
        for v in venues.values():
            assert (v["source"], v["complete"]) == ("realtime", True)
            assert (v["delta"], v["source_rows"]) == ((-890, 12) if entra else (110, 11))
            assert v["end_gap_seconds"] == (2.0 if entra else 7.0)


@BORDE
@PATAS
async def test_cola_del_empalme(pata, evento, entra):
    async with mercado() as c:
        await minutos(c, CORTE - 70 * MIN, CORTE - 3 * MIN, 100, 20, pata=pata)
        await cubos(c, CORTE - 3 * MIN, CORTE, 20, 10, pata=pata)
        await cubo(c, CORTE, 0, 1000, ms(C) + evento, pata=pata)
        v = (await LEE[pata[0]](c, pata[1], [("1h", 3600)], C))["1h"]["combined"]
        assert (v["source"], v["complete"]) == ("agg_1min+realtime", True)
        # la hora abre a las 15:00:02: 56 minutos enteros del agregado y 36 cubos
        assert v["delta"] == 56 * 80 + 36 * 10 - (1000 if entra else 0)


@BORDE
@PATAS
async def test_la_cola_posterior_no_prueba_que_el_feed_siguiera_vivo(pata, evento, entra):
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, CORTE - 40 * SEG, 20, 10, pata=pata)
        await cubo(c, CORTE, 0, 1000, ms(C) + evento, pata=pata)
        v = (await LEE[pata[0]](c, pata[1], [("5m", 300)], C))["5m"]["combined"]
        # CAP-3: ni aunque entre. Quedan 40 s sin una fila y nada prueba que fuera silencio: el umbral de antes salia de esta misma ventana.
        assert (v["source"], v["complete"], v["delta"] is None) == ("realtime_partial", False, False)
        assert v["end_gap_seconds"] == (2.0 if entra else 47.0)


@BORDE
async def test_las_dos_matrices_y_la_estructura_dicen_lo_mismo(evento, entra):
    async with mercado() as c:
        for pata in (FUTUROS, CONTADO):
            await cubos(c, CORTE - 10 * MIN, CORTE, 20, 10, pata=pata)
            await cubo(c, CORTE, 0, 1000, ms(C) + evento, pata=pata)
        esperado = -890 if entra else 110
        fila, = await delta_matrix(c, S, [("1m", 60)], as_of=C)
        cvd = (await cvd_matrix(c, S, C))["windows"]["1m"]
        assert (fila["spot_delta"], fila["fut_delta"]) == (esperado, esperado)
        assert (cvd["spot"], cvd["futures"]) == (esperado, esperado)
        assert {(v["spot"], v["futures"]) for v in cvd["by_venue"].values()} == {(esperado, esperado)}
        assert cvd["futures_status"]["end_gap_seconds"] == (2.0 if entra else 7.0)
        assert await _cvd_fut_window(c, S, 60, C) == esperado


async def test_ausente_tarde_y_repetido():
    async with mercado() as c:
        assert await _cvd_fut_window(c, S, 60, C) is None
        await cubo(c, CORTE, 0, 1000, ms(C) + 1)
        assert await _cvd_fut_window(c, S, 60, C) is None  # lo unico que hay es posterior: sin dato, no cero
        v = (await futures_flow_windows(c, S, [("1m", 60)], C))["1m"]["combined"]
        assert (v["delta"], v["source"], v["complete"]) == (None, "unavailable", False)
        await cubos(c, CORTE - 2 * MIN, CORTE, 20, 10)
        await cubo(c, CORTE, 7, 0, ms(C) - 500)
        assert await _cvd_fut_window(c, S, 60, C) == 117
        for _ in range(2):
            await cubo(c, CORTE, 7, 1000, ms(C) + 1500)
            assert await _cvd_fut_window(c, S, 60, C) == 110
