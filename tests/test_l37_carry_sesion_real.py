"""Z3-25 · La matriz de carry mide la cobertura contra lo que dura CADA sesion: 23, 24 o 25 h."""

from datetime import date, timedelta

import pytest

from app.carry import matriz_de_carry
from app.daily_agg import _coverage_complete, _expected_session_samples
from app.metrics import session_bounds

S = "BTCUSDT_PERP.A"
CORTA, NORMAL, LARGA = date(2026, 3, 8), date(2026, 3, 9), date(2026, 11, 1)


class _Conn:
    def __init__(self, filas, hoy):
        self.filas, self.hoy = filas, hoy

    async def fetch(self, *_a):
        return self.filas

    async def fetchval(self, *_a):
        return self.hoy


def _fila(fecha, n_fr, n_oi=None, **otros):
    return {"symbol": S, "session_date": fecha, "fr_avg": 0.01, "funding_5m_samples": n_fr,
            "oi_close": 101.0, "price_close": 10.0,
            "vispera": fecha - timedelta(days=1), "oi_vispera": 100.0, "precio_vispera": 10.0,  # PAN-2: el cambio es contra la vispera
            "oi_5m_samples": n_fr if n_oi is None else n_oi, **otros}


async def _completas(*filas):
    m = await matriz_de_carry(_Conn(list(filas), filas[-1]["session_date"]), [S], 15)
    return [[d["valores"][S]["completo"] for d in m[k]] for k in ("funding_por_dia", "oi_por_dia")]


# (sesion, muestras que dura, la primera cuenta que llega al 95 %)
SESIONES = [(CORTA, 276, 263), (NORMAL, 288, 274), (LARGA, 300, 285)]


@pytest.mark.parametrize("fecha,esperadas,minimo", SESIONES, ids=["23h", "24h", "25h"])
async def test_una_muestra_a_cada_lado_del_umbral(fecha, esperadas, minimo):
    assert _expected_session_samples(*session_bounds(fecha), 300) == esperadas
    assert await _completas(_fila(fecha, minimo)) == [[True], [True]]
    assert await _completas(_fila(fecha, minimo - 1)) == [[False], [False]]
    # cada pata con su cuenta
    assert await _completas(_fila(fecha, minimo, minimo - 1)) == [[True], [False]]


async def test_la_matriz_y_el_agregador_dicen_lo_mismo_para_toda_cuenta():
    for fecha, esperadas, _ in SESIONES:
        for n in range(255, esperadas + 1):
            assert await _completas(_fila(fecha, n)) == [[_coverage_complete(n, esperadas)]] * 2, (fecha, n)


async def test_cada_dia_de_la_matriz_lleva_su_propio_denominador():
    assert await _completas(_fila(CORTA, 270), _fila(NORMAL, 270)) == [[True, False]] * 2


@pytest.mark.parametrize("fecha,esperadas,_minimo", SESIONES, ids=["23h", "24h", "25h"])
async def test_el_hueco_dice_de_cuantas_y_sigue_siendo_nulo(fecha, esperadas, _minimo):
    fila = _fila(fecha, 200, fr_avg=None, oi_close=None)
    m = await matriz_de_carry(_Conn([fila], fecha), [S], 15)
    assert m["funding_por_dia"][0]["valores"][S] is None and m["oi_por_dia"][0]["valores"][S] is None
    assert [x["por_que"].startswith(f"tenia 200 de {esperadas} muestras") for x in m["sin_dato"]] == [True, True]
