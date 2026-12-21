"""L40 · /api/wyckoff: «cerro de vuelta dentro del rango» exige cerrar entre los DOS bordes.

Z3-24: el spring solo pedia cierre >= soporte y el upthrust solo cierre <= resistencia, asi que una vela
que cruza los dos bordes y cierra fuera por el otro lado se publicaba como regreso al rango.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.wyckoff import _events, wyckoff_auto_read

SOPORTE, RESISTENCIA = 100, 110


def _barras(**ultima):
    """120 velas entre 100 y 110; la ultima, la que se diga."""
    inicio = date(2026, 1, 1)
    barras = [{"date": inicio + timedelta(days=i), "open": 105, "high": 110, "low": 100,
               "close": 108 if i % 2 else 102, "volume": 100, "buy_volume": 50} for i in range(120)]
    barras[-1].update(ultima)
    return barras


def _tipos(**ultima):
    return [e["type"] for e in _events(_barras(**ultima), SOPORTE, RESISTENCIA)]


def test_no_se_declara_reingreso_si_el_cierre_supera_el_otro_extremo():
    """La prueba 24 del hallazgo, y su espejo bajo el soporte."""
    for ultima, estado in (({"low": 97, "high": 112, "close": 111}, "prueba_spring"),
                           ({"low": 98, "high": 113, "close": 99}, "prueba_upthrust")):
        r = wyckoff_auto_read(_barras(**ultima))
        assert r["available"]
        assert (r["range"]["low"], r["range"]["high"]) == (SOPORTE, RESISTENCIA)
        assert not SOPORTE <= r["current"]["price"] <= RESISTENCIA
        assert r["phase"]["state"] != estado, r["events"]
        assert r["events"] == []
        componente = next(c for c in r["bias"]["components"] if c["key"] == "spring_upthrust")
        assert componente["value"] == 0


# La vela cruza los dos bordes; lo que cambia es donde cierra.
@pytest.mark.parametrize(("cierre", "esperado"), [
    (110.01, []),          # sobre la resistencia
    (110, ["spring"]),     # justo en ella: dentro
    (109, ["spring"]),
    (100, ["upthrust"]),   # justo en el soporte: dentro; cierra abajo, asi que es la otra lectura
])
def test_spring_con_una_vela_que_cruza_los_dos_bordes(cierre, esperado):
    assert _tipos(low=97, high=112, close=cierre) == esperado


@pytest.mark.parametrize(("cierre", "esperado"), [
    (99.99, []),           # bajo el soporte
    (100, ["upthrust"]),   # justo en el: dentro
    (101, ["upthrust"]),
    (110, ["spring"]),     # justo en la resistencia: dentro; cierra arriba, asi que es la otra lectura
])
def test_upthrust_con_una_vela_que_cruza_los_dos_bordes(cierre, esperado):
    assert _tipos(low=98, high=113, close=cierre) == esperado


@pytest.mark.parametrize(("cierre", "esperado"), [(99.99, []), (100, ["spring"]), (100.01, ["spring"])])
def test_spring_en_el_borde_que_perforo(cierre, esperado):
    """Una vela que solo perfora el soporte: como antes, el cierre en el borde vale y por debajo no."""
    assert _tipos(low=97, high=101, close=cierre) == esperado


@pytest.mark.parametrize(("cierre", "esperado"), [(110.01, []), (110, ["upthrust"]), (109.99, ["upthrust"])])
def test_upthrust_en_el_borde_que_perforo(cierre, esperado):
    assert _tipos(low=109, high=113, close=cierre) == esperado
