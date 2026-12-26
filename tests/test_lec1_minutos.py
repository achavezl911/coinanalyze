"""LEC-1 · TAB1-N17: el perfil y el VWAP de la sesion dicen con cuantos minutos salieron. PostgreSQL
de verdad."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sla_base import MIN, SEG, S, mercado

from app import scalp_logic as sl

CORTE = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)
DIA0, SEMANA0 = datetime(2026, 9, 2, tzinfo=UTC), datetime(2026, 8, 31, tzinfo=UTC)


async def _perfil(quita=0, dias_atras=0, repite=False, hora=1):
    """La semana entera, minuto a minuto, menos `quita` seguidos del dia que se diga, desde `hora`."""
    async with mercado() as c:
        desde = DIA0 - timedelta(days=dias_atras)
        fuera = {desde + (60 * hora + i) * MIN for i in range(quita)}
        filas = [(t, S, 100.0 + i % 9) for i in range((CORTE - SEMANA0) // MIN) if (t := SEMANA0 + i * MIN) not in fuera]
        for x in ((filas[::-1], filas) if repite else (filas,)):
            await c.executemany("INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                                " VALUES ($1,$2,'1min',$3,$3,$3,$3,10,5,1,1) ON CONFLICT DO NOTHING", x)
        resumen = sl.compute_scalp_summary(await sl.scalp_context(c, S, CORTE))
        return await sl.volume_profile(c, S, CORTE), resumen


@pytest.mark.parametrize(("quita", "dice"), [(0, "completo"), (19, "completo"), (20, "parcial"), (500, "parcial")])
async def test_el_borde_del_98_por_ciento_del_dia(quita, dice):
    v, _ = await _perfil(quita)  # 960 minutos hasta las 16:00: el 98 % son 940,8
    cuenta = {"minutes_found": 960 - quita, "minutes_expected": 960, "coverage_status": dice}
    assert {k: v.get(k) for k in cuenta} == cuenta
    assert v["session"]["poc"] is not None and v["vwap"]["utc_day"] is not None  # la cifra se queda


@pytest.mark.parametrize(("quita", "dice"), [(0, "completo"), (3, "completo"), (4, "parcial"), (100, "parcial")])
async def test_el_borde_del_98_por_ciento_de_la_sesion(quita, dice):
    _, resumen = await _perfil(quita, hora=14)  # la sesion empezo a las 13:30: 150 minutos, y el 98 % son 147
    assert resumen.get("session_vwap_coverage") == {"minutes_found": 150 - quita, "minutes_expected": 150, "coverage_status": dice}
    assert resumen["session_vwap"] is not None


async def test_un_hueco_de_ayer_es_de_la_semana_y_no_de_hoy():
    v, _ = await _perfil(200, dias_atras=1)
    assert v.get("coverage_status") == "completo"
    assert v["vwap"]["weekly_coverage"] == {"minutes_found": 2 * 1440 + 960 - 200, "minutes_expected": 2 * 1440 + 960, "coverage_status": "parcial"}


async def test_repetido_y_fuera_de_orden_da_lo_mismo():
    assert await _perfil(20) == await _perfil(20, repite=True)


async def test_sin_ninguna_vela():
    async with mercado() as c:
        v = await sl.volume_profile(c, S, CORTE)
    assert (v["available"], v.get("minutes_found"), v.get("minutes_expected"), v.get("coverage_status")) == (False, 0, 960, "parcial")


def test_recien_empezado_el_dia_no_se_juzga():
    from app import llegada
    assert llegada.minutos(DIA0, DIA0 - MIN, 0) == {"minutes_found": 0, "minutes_expected": 0, "coverage_status": None}
    assert llegada.minutos(DIA0, DIA0, 0) == {"minutes_found": 0, "minutes_expected": 1, "coverage_status": "parcial"}
    assert llegada.minutos(DIA0, DIA0, None)["coverage_status"] is None


def test_el_minuto_que_aun_no_ha_podido_llegar_no_se_echa_en_falta():
    from app import llegada
    corte = DIA0 + 10 * MIN
    assert llegada.tope_minutos(corte, corte) == DIA0 + 7 * MIN  # el de las 00:07 tiene hasta las 00:10
    assert llegada.tope_minutos(corte, corte - SEG) == DIA0 + 6 * MIN
    assert llegada.tope_minutos(corte, corte + timedelta(days=1)) == DIA0 + 9 * MIN  # un corte pasado: hasta su ultimo minuto cerrado
