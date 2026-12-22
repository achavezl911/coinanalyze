"""L76-A (MED-6, K83): cvd_matrix publica la razon MEDIDA de una ventana de futuros en null, no «insufficient_retention» siempre."""

from __future__ import annotations

import pytest
from sla_base import CONTADO, CORTE, MIN, SEG, cubos, mercado, minutos, perdida

from app.metrics import COBERTURA_MINIMA
from app.scalp_logic import cvd_matrix, futures_flow_windows

S = "BTCUSDT_PERP.A"
COSTURA = CORTE - 3 * MIN
HORA = 57  # minutos del agregado que pide la hora, detras de 3 de cola en vivo


async def _hora(c, sin=(), hasta=COSTURA) -> None:
    await minutos(c, CORTE - 65 * MIN, hasta, 100, 20, sin=sin)
    await cubos(c, COSTURA, CORTE, 10, 5)
    await minutos(c, CORTE - 65 * MIN, COSTURA, 50, 40, pata=CONTADO)
    await cubos(c, COSTURA, CORTE, 5, 4, pata=CONTADO)


async def _futuros(c, ventana: str = "1h") -> tuple:
    w = (await cvd_matrix(c, S, CORTE))["windows"][ventana]
    st = w["futures_status"]
    assert (w["futures"] is None) == (st["available"] is False) == (st["reason"] is not None)
    return w["futures"], st["reason"]


async def test_entera_no_lleva_razon():
    async with mercado() as c:
        await _hora(c)
        cifra, razon = await _futuros(c)
        assert cifra is not None and razon is None


async def test_minutos_ausentes_es_cobertura_y_no_retencion():
    async with mercado() as c:
        await _hora(c, sin=[CORTE - k * MIN for k in range(20, 30)])
        assert await _futuros(c) == (None, "agg_minutes_missing")
        assert (await futures_flow_windows(c, S, [("1h", 3600)], CORTE))["1h"]["combined"]["coverage_reason"] == "agg_minutes_missing"


async def test_minutos_cortos():
    async with mercado() as c:
        await _hora(c)
        await c.execute("UPDATE futures_trades_agg SET covered_seconds=50 WHERE ts >= $1", CORTE - 30 * MIN)
        assert await _futuros(c) == (None, "agg_minutes_short")


async def test_minutos_sin_medir():
    async with mercado() as c:
        await _hora(c)
        await c.execute("UPDATE futures_trades_agg SET covered_seconds=NULL WHERE ts >= $1", CORTE - 30 * MIN)
        assert await _futuros(c) == (None, "agg_coverage_unknown")


async def test_borde_del_umbral():
    """Un segundo a cada lado de COBERTURA_MINIMA: el minuto que la hora empieza a pedir es el de CORTE-60."""
    async with mercado() as c:
        await _hora(c)
        faltan = int(HORA * 60 * (1 - COBERTURA_MINIMA))  # los segundos que se pueden perder sin tumbar la ventana
        partes = [min(60, max(0, faltan - 60 * k)) for k in range(3)]
        for extra, razon in ((0, None), (1, "agg_minutes_short")):
            for k, n in enumerate(partes):
                await c.execute("UPDATE futures_trades_agg SET covered_seconds=$2 WHERE ts=$1", CORTE - (20 + k) * MIN,
                                60 - n - (extra if n < 60 and (k == 0 or partes[k - 1] == 60) else 0))
            assert (await _futuros(c))[1] == razon, extra


async def test_sin_una_sola_fila():
    async with mercado() as c:
        assert await _futuros(c) == (None, "no_rows")


async def test_la_cola_parada_llega_tarde():
    """El agregado entero y la cola en vivo parada hace 40 s: falta el final, no la retencion. Cuando llega, hay cifra."""
    async with mercado() as c:
        await minutos(c, CORTE - 65 * MIN, COSTURA, 100, 20)
        await cubos(c, COSTURA, CORTE - 40 * SEG, 10, 5)
        assert await _futuros(c) == (None, "span_incomplete")
        await cubos(c, CORTE - 40 * SEG, CORTE, 10, 5)
        cifra, razon = await _futuros(c)
        assert cifra is not None and razon is None


@pytest.mark.parametrize("al_reves", [False, True])
async def test_repetidos_y_en_desorden_no_cambian_la_razon(al_reves):
    async with mercado() as c:
        ausentes = [CORTE - k * MIN for k in range(20, 30)]
        if al_reves:
            await cubos(c, COSTURA, CORTE, 10, 5)
            await minutos(c, CORTE - 20 * MIN + MIN, COSTURA, 100, 20)
            await minutos(c, CORTE - 65 * MIN, CORTE - 29 * MIN, 100, 20)
        else:
            await _hora(c, sin=ausentes)
        await cubos(c, COSTURA, CORTE, 10, 5)
        assert await _futuros(c) == (None, "agg_minutes_missing")


async def test_una_perdida_declarada_manda_sobre_una_ventana_entera():
    async with mercado() as c:
        await _hora(c)
        await perdida(c, CORTE - 30 * MIN, CORTE - 29 * MIN)
        assert await _futuros(c) == (None, "data_gap")


async def test_la_lista_de_razones_las_nombra_todas():
    async with mercado() as c:
        lista = (await cvd_matrix(c, S, CORTE))["window_meta"]["null_reasons"]
    for razon in ("no_rows", "span_incomplete", "agg_minutes_missing", "agg_minutes_short", "agg_coverage_unknown",
                  "partial_coverage", "insufficient_retention", "missing_recent_bucket", "data_gap", "internal_gap"):
        assert razon in lista
