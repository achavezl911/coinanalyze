"""REV-2 · los flujos de ETF a 5 y 20 sesiones (hallazgo 11 de la revision externa del 2026-12-25): un solo dia salia como la
suma de cinco y la de veinte.

Primero la prueba de la revision tal como llego, con su control: roja en 231b8870."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from slc_base import CIERRE as T
from slc_base import DIA, mercado

from app import external_macro as em


async def _etf(n):
    async with mercado("external_macro_observation", "macro_event", "daily_session_agg") as c:
        dates = [T - i * DIA for i in range(35) if (T - i * DIA).weekday() < 5][:n]
        rows = em.parse_coinglass_etf(json.dumps(
            {"code": 0, "data": [{"timestamp": int(t.timestamp() * 1000), "flow_usd": 150000000} for t in dates]}))
        await c.executemany(
            "INSERT INTO external_macro_observation(series,observed_on,value,source) VALUES($1,$2,$3,$4)", rows)
        out = await em.external_macro_context(c, etf_configured=True)
        flows = out["institutional_flows"]
        assert flows["flow_1d_usd"] == 150000000
        longer = (flows["flow_5d_usd"], flows["flow_20d_usd"])
        assert longer == ((750000000, 3000000000) if n == 20 else (None, None)), flows["interpretation"]
        return out


async def test_rev11_un_dia_de_etf_no_es_la_suma_de_cinco():
    out = await _etf(1)
    flujos = out["institutional_flows"]
    assert (flujos["flow_5d_observaciones"], flujos["flow_20d_observaciones"]) == (1, 1)
    assert flujos["interpretation"] == "Flujo ETF incompleto: hay 1 de las 5 observaciones que hacen falta para sumarlo, y no se lee."
    assert "Flujos ETF sin suma por falta de observaciones: 1 de 5, 1 de 20 sesiones de bolsa." in out["limitations"]


async def test_rev11_control_veinte_dias():
    out = await _etf(20)
    assert (out["institutional_flows"]["flow_5d_observaciones"], out["institutional_flows"]["flow_20d_observaciones"]) == (5, 20)
    assert not [x for x in out["limitations"] if "sin suma" in x]


FESTIVOS = {  # los que publico la bolsa de Nueva York
    2022: "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26", 2023: "01-02 01-16 02-20 04-07 05-29 06-19 07-04 09-04 11-23 12-25",
    2024: "01-01 01-15 02-19 03-29 05-27 06-19 07-04 09-02 11-28 12-25", 2025: "01-01 01-20 02-17 04-18 05-26 06-19 07-04 09-01 11-27 12-25",
    2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25", 2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24"}


@pytest.mark.parametrize("anio", FESTIVOS)
def test_los_festivos_de_la_bolsa(anio):
    assert " ".join(f"{d:%m-%d}" for d in sorted(em.festivos_bolsa(anio))) == FESTIVOS[anio]


def _flujos(dias: list[date], ahora: datetime, valor: float = 40e6) -> dict:
    filas = [{"series": "btc_etf_flow_usd", "observed_on": d, "value": valor, "source": "x"} for d in dias]
    return em.build_external_macro_context(filas, [], [], now=ahora, etf_configured=True)["institutional_flows"]


JUEVES = datetime(2026, 12, 31, 22, tzinfo=UTC)  # el 25 es festivo; el 26 y el 27, fin de semana


def _habiles(n: int) -> list[date]:
    dias = [JUEVES.date() - timedelta(days=i) for i in range(3 * n)]
    return [d for d in dias if d.weekday() < 5 and d != date(2026, 12, 25) and d != date(2026, 11, 26)][:n]


def test_un_festivo_no_es_un_hueco():
    d = _flujos(_habiles(5), JUEVES)
    assert _habiles(5)[-1] == date(2026, 12, 24)
    assert (d["flow_5d_usd"], d["flow_5d_observaciones"], d["flow_20d_usd"], d["flow_20d_observaciones"]) == (200e6, 5, None, 5)


def test_un_cierre_que_ninguna_regla_da_tampoco_es_un_hueco():
    dias = [date(2025, 1, d) for d in (6, 7, 8, 10, 13)]  # el jueves 9 fue duelo nacional
    d = _flujos(dias, datetime(2025, 1, 13, 22, tzinfo=UTC))
    assert (d["flow_5d_usd"], d["flow_5d_observaciones"]) == (200e6, 5)


@pytest.mark.parametrize("falta", [1, 2, 4])
def test_una_sesion_ausente_quita_la_suma_aunque_haya_mas_dias_detras(falta):
    dias = _habiles(30)
    del dias[falta]
    d = _flujos(dias, JUEVES)
    assert (d["flow_5d_usd"], d["flow_5d_observaciones"]) == (None, 4) and (d["flow_20d_usd"], d["flow_20d_observaciones"]) == (None, 19)
    assert "cinco sesiones" not in d["interpretation"]


def test_el_borde_de_la_ventana_y_el_orden():
    dias = _habiles(30)
    entera = _flujos(dias, JUEVES)
    assert (entera["flow_5d_usd"], entera["flow_20d_usd"]) == (200e6, 800e6)
    sin_la_sexta = [*dias[:5], *dias[6:]]
    assert _flujos(sin_la_sexta, JUEVES)["flow_5d_usd"] == 200e6 and _flujos(sin_la_sexta, JUEVES)["flow_20d_usd"] is None
    sin_la_21 = [*dias[:20], *dias[21:]]
    assert _flujos(sin_la_21, JUEVES)["flow_20d_usd"] == 800e6
    assert _flujos(dias[::-1], JUEVES) == entera


def test_una_fila_de_un_dia_sin_bolsa_no_hace_de_sesion():
    dias = [d for d in _habiles(5) if d != date(2026, 12, 28)] + [date(2026, 12, 25), date(2026, 12, 26)]
    assert _flujos(dias, JUEVES)["flow_5d_usd"] is None
    con_ceros = [{"series": "btc_etf_flow_usd", "observed_on": d, "value": 40e6 if em.es_sesion_de_bolsa(d) else 0, "source": "x"}
                 for d in (*_habiles(5), date(2026, 12, 25))]
    assert em.build_external_macro_context(con_ceros, [], [], now=JUEVES)["institutional_flows"]["flow_5d_usd"] == 200e6
    solo = _flujos([date(2026, 12, 26)], JUEVES)
    assert (solo["flow_1d_usd"], solo["flow_5d_usd"], solo["flow_5d_observaciones"]) == (40e6, None, 0)


def test_lo_material_se_mide_con_sumas_enteras():
    # 8 sesiones de 60 M: las cuatro ventanas enteras suman 300 M. Con las cortas del principio (60, 120, 180, 240) la mediana era 270
    assert _flujos(_habiles(8), JUEVES, 60e6)["materiality_threshold_usd"] == 300e6
