"""Rango y micro rango: la definicion a mano y que nada de lo confirmado hasta T cambia al cortar los datos en T."""

import numpy as np
import pytest
from conftest import VEINTE, con_datos
from rango import confirma, entradas, etiquetas, salida, vueltas
from t39 import acierto
from test_a import serie


def test_vueltas_a_mano():
    # tercios de [0, 3]: abajo < 1, arriba > 2
    assert vueltas(np.array([0.5, 1.5, 2.5, 2.9, 0.1, np.nan, 2.2]), 0.0, 3.0) == 3
    assert vueltas(np.array([0.5, 1.5, 0.7, 1.9]), 0.0, 3.0) == 0


def test_salida_con_su_margen():
    c = np.zeros(400)
    c[50:] = 0.0105  # borde 0,01 y margen 0,10 x 0,02 = 0,002: aun dentro
    s = serie(c)
    assert salida(s, 10, -0.01, 0.01, 1) == (310, 0)  # limite 5 x 1 h
    s.c[200] = 0.0125
    assert salida(s, 10, -0.01, 0.01, 1) == (201, 1)  # se conoce al cerrar ese minuto
    s.c[100] = -0.0125
    assert salida(s, 10, -0.01, 0.01, 1) == (101, -1)


def test_confirma_en_la_hora_que_toca():
    # onda de +-0,01 con periodo de 8 h durante 30 h, y luego se va; sigma 0,04: 1,2 s = 0,048
    t = np.arange(30 * 60)
    c = np.r_[0.01 * np.sin(2 * np.pi * t / 480), np.full(20 * 60, 0.05)]
    r = confirma(serie(c), 24)
    assert (r[0]["t"], r[0]["sale"], r[0]["fin"]) == (24 * 60, 1, 30 * 60 + 1)
    assert r[0]["hi"] == pytest.approx(0.01, abs=1e-5) and r[0]["lo"] == pytest.approx(-0.01, abs=1e-5)
    assert len(r) == 1  # el siguiente no puede usar datos de antes de la salida, y lo que queda es plano


def test_el_rango_no_se_fecha_antes_de_tener_sus_bordes():
    """El maximo que hace de borde llega en el ultimo minuto de la hora 34: el rango no puede llevar una hora anterior."""
    t = np.arange(24 * 60)
    c = np.r_[np.full(10 * 60, 0.5), 0.01 * np.sin(2 * np.pi * t / 480), np.full(20 * 60, 0.05)]
    fin = 34 * 60
    c[fin - 1] = 0.012
    r = confirma(serie(c), 24)
    assert [x["t"] for x in r] == [fin]  # antes de la hora 34, las 24 h previas aun incluyen el tramo de 0,5
    assert r[0]["hi"] == c[fin - 24 * 60:fin].max() == 0.012 and r[0]["lo"] == c[fin - 24 * 60:fin].min()
    assert r[0]["x"] == pytest.approx(1.0) and (r[0]["fin"], r[0]["sale"]) == (fin + 1, 1)


def test_acierto_menos_vecinos():
    rs = [{"x": i / 30, "sale": 1 if i >= 15 else -1, "ret": 10.0 if i >= 15 else -10.0, "E": 1, "fund": 2.0, "bl": i} for i in range(30)]
    o = acierto(rs, "E")
    assert o["ac"].mean() == 0.5 and o["acc"][29] == pytest.approx(14 / 20)  # los 20 mas cercanos al de arriba: del 9 al 28
    assert o["neto"][29] == pytest.approx(10 - 11 - 1.5 - 2)


@con_datos
def test_r1_rangos_y_etiquetas():
    P, X, oi, fund = entradas("BTC")
    todo = {L: confirma(P, L) for L in (24, 168)}
    n = 0
    for T in VEINTE:
        p, x, o, f = entradas("BTC", T)
        for L in (24, 168):
            a = [r for r in todo[L] if r["t"] <= T]
            b = [r for r in confirma(p, L) if r["t"] <= T]
            assert [(r["t"], r["lo"], r["hi"], r["x"]) for r in a] == [(r["t"], r["lo"], r["hi"], r["x"]) for r in b]
            for q, w in zip(a[-3:], b[-3:], strict=True):
                n += 1
                assert etiquetas(P, X, q, oi, fund) == etiquetas(p, x, w, o, f)
    assert n > 60


@con_datos
def test_r1_cada_rango_existe_ya_a_su_hora():
    """Con los datos cortados en su propio instante, el rango ya sale, y es el ultimo: ni una hora antes ni una despues."""
    todo = confirma(entradas("BTC")[0], 24)
    for i in np.random.default_rng(32052).choice(len(todo), 20, replace=False):
        r = todo[i]
        b = confirma(entradas("BTC", r["t"])[0], 24)
        assert b and [b[-1][k] for k in ("t", "lo", "hi", "x")] == [r[k] for k in ("t", "lo", "hi", "x")]
