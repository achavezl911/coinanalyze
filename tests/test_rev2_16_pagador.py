"""REV-2 · quien paga el funding (hallazgo 16 de la revision externa del 2026-12-25): la media de lo redondeado le daba la
vuelta al signo.

Primero la prueba de la revision tal como llego, con su control: roja en 231b8870."""

from __future__ import annotations

import pytest
from slc_base import DIA, MIN, S, mercado

from app import carry
from app import scalp_logic as sl


async def _pagador(increment):
    async with mercado("daily_session_agg") as c:
        today = await c.fetchval("SELECT current_date")
        # A possible AVG(fr_close) of 288 five-minute readings, 120 one tick lower.
        for i, rate in enumerate([0.005, 0.005, -0.009999], 1):
            day = today - i * DIA
            n = (carry.session_bounds(day)[1] - carry.session_bounds(day)[0]) // (5 * MIN)
            await c.execute(
                """INSERT INTO daily_session_agg
                (symbol,session_date,fr_avg,session_coverage_version,session_expected_minutes,
                 session_expected_5m_samples,funding_5m_samples,futures_ohlcv_minutes,
                 spot_2v_minutes,cvd_fut_2v_minutes,oi_5m_samples)
                SELECT $1,$2,avg($3::float8 - CASE WHEN i<=120 THEN $4::float8 ELSE 0 END),
                       2,$5::int*5,$5,$5,0,0,0,0 FROM generate_series(1,$5) i""", S, day, rate, increment, n)
        actual = await c.fetchval("SELECT avg(fr_avg) FROM daily_session_agg")
        result = await carry.matriz_de_carry(c, list(sl.WS_SYMBOL_MAP), 4)
        cost = next(row for row in result["coste"] if row["symbol"] == S)
        assert cost["dias_promediados"] == 3
        assert cost["quien_paga"] == carry.quien_paga(actual), actual
        return cost


async def test_rev16_quien_paga_no_sale_de_lo_redondeado():
    # la base publicaba 0,0 con «pagan los largos»; pagaban los cortos, y tan poco que lo que se ensena es 0
    assert await _pagador(0.000001) == {
        "symbol": S, "por_8h": 0.0, "a_7d": 0.0, "a_30d": 0.0, "anual": 0.0, "dias_promediados": 3, "quien_paga": "no paga nadie"}


async def test_rev16_control_seis_decimales_exactos():
    cost = await _pagador(0)
    assert cost["quien_paga"] == ("pagan los largos" if cost["por_8h"] else "no paga nadie")


@pytest.mark.parametrize(("tasa", "sale", "paga"), [
    (4.9e-7, 0.0, "no paga nadie"), (-4.9e-7, 0.0, "no paga nadie"), (0.0, 0.0, "no paga nadie"),
    (5.1e-7, 1e-6, "pagan los largos"), (-5.1e-7, -1e-6, "pagan los cortos"), (None, None, "NO MEDIDO")])
def test_quien_paga_y_la_cifra_publicada_dicen_lo_mismo(tasa, sale, paga):
    por_8h = carry.coste_de_carry(tasa)["por_8h"]
    assert (por_8h, carry.quien_paga(tasa)) == (sale, paga)
    assert str(por_8h) != "-0.0"


async def test_la_media_es_la_de_lo_guardado_y_el_mapa_sigue_redondeado():
    async with mercado("daily_session_agg") as c:
        hoy = await c.fetchval("SELECT current_date")
        tasas = [0.0000014, 0.0000014, 0.0000014]  # redondeadas, 0.000001; su media, 0.0000014, tambien; a 30 dias ya no
        for i, tasa in enumerate(tasas, 1):
            await c.execute("INSERT INTO daily_session_agg(symbol,session_date,fr_avg,funding_5m_samples) VALUES($1,$2,$3,288)",
                            S, hoy - i * DIA, tasa)
        m = await carry.matriz_de_carry(c, [S], 5)
    assert m["coste"][0]["por_8h"] == 0.000001 and m["coste"][0]["a_30d"] == round(0.0000014 * 90, 4) == 0.0001
    assert m["coste"][0]["anual"] == 0.002  # con lo redondeado salia 0.001
    assert [f["valores"][S]["pct_8h"] for f in m["funding_por_dia"]] == [0.000001] * 3
