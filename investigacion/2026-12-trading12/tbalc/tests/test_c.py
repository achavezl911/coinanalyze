"""Mapas de calor: el reparto del volumen a mano, las zonas, el toque y que el mapa de T solo usa lo anterior a T."""

import numpy as np
import pytest
from conftest import VEINTE, con_datos
from lib import TRAMOS
from mapa import Mapa, cargadas, fria, reparte, toque, volumen
from sucesos import Serie
from t48 import lleno
from test_a import serie


def test_reparto_a_mano():
    b = np.arange(5.0)  # cubos [0,1) [1,2) [2,3) [3,4)
    # 30 entre 0,5 y 3,5: 5 en el primero, 10, 10 y 5; mas 4 en un minuto sin rango en 2,2
    x = reparte(np.array([0.5, 2.2]), np.array([3.5, 2.2]), np.array([30.0, 4.0]), b)
    assert x == pytest.approx([5, 10, 14, 5], abs=1e-6)
    # lo que cae fuera de los bordes no se cuela dentro
    assert reparte(np.array([-1.0]), np.array([1.0]), np.array([8.0]), b).sum() == pytest.approx(4)


def test_zonas_cargadas_y_fria():
    v = np.zeros(30)
    v[[5, 6, 7]] = (1, 9, 1)  # centro 6
    v[9] = 7  # suma 8 con su vecino, pero esta a 2 o 3 cubos del centro 6: es la misma zona, no otra
    v[20] = 5  # centros 19, 20 y 21 empatan: gana el primero
    assert cargadas(v, 2) == [6, 19]
    f = fria(np.r_[np.full(3, 9.0), 3, 3, 1, 0, 1, 3, 3, np.full(3, 9.0)], [1, 11])
    assert f == 6
    assert fria(np.ones(10), [3, 6]) is None


def test_toque_a_mano():
    # zona [-0,01, 0], s = 0,04 (0,25 s = 0,01). El cierre anterior a t ya esta a 0,01: viene de arriba
    c = np.r_[0.010, 0.010, 0.005, 0.0, 0.005, 0.010, np.full(300, 0.010)]
    x = toque(serie(c), 1, -0.01, 0.0, 0.04, 999)
    assert (x["lado"], x["t"], x["edad"], x["aguanta"], x["min"], x["cruza"]) == (1, 3, 2, 1, 2, False)
    assert x["r4"] == pytest.approx(0.010 / (0.04 * (4 / 24) ** 0.5))
    # desde abajo y pasando: resistencia rota, con cierre al otro lado
    c = np.r_[-0.020, -0.020, -0.010, 0.002, 0.012, np.full(300, 0.012)]
    x = toque(serie(c), 1, -0.01, 0.0, 0.04, 999)
    assert (x["lado"], x["t"], x["aguanta"], x["min"], x["cruza"]) == (-1, 2, 0, 2, True)
    # nunca se aleja: no hay suceso
    assert toque(serie(np.zeros(100)), 1, -0.01, 0.0, 0.04, 999) is None


@con_datos
def test_r1_mapa():
    """El mapa y sus zonas a la hora T son identicos con los datos cortados en T, y con el futuro cambiado."""
    S, v = Serie("BTC", "perpetuo"), volumen("BTC")
    n = 0
    for T in VEINTE:
        C, w = Serie("BTC", "perpetuo", T), volumen("BTC", T)
        a, b = Mapa(S, v, T), Mapa(C, w, T)
        assert a.vale == b.vale
        if a.vale:
            n += 1
            assert np.array_equal(a.h, b.h) and np.array_equal(a.bordes, b.bordes)
            assert cargadas(a.h) == cargadas(b.h) and fria(a.h, cargadas(a.h)) == fria(b.h, cargadas(b.h))
            assert a.h.sum() == pytest.approx(np.nansum(v[T - 7 * 1440:T]), rel=1e-6)
    assert n >= 15


@con_datos
def test_r1_se_llena_la_zona():
    """T48-Q2: los avisos «se llena» dados hasta T, con su resultado ya cumplido, no cambian al cortar los datos en T."""
    def avisos(S, v, tramo):
        return [(x["bl"], x["y"], x["m"], x["pb"]) for x in lleno(S, v, tramo)]

    S, v = Serie("BTC", "perpetuo"), volumen("BTC")
    todo = {t: avisos(S, v, t) for t in ("ajuste", "seleccion")}
    frontera = TRAMOS["ajuste"][1]
    n = 0
    for T in VEINTE:
        tramo = "ajuste" if frontera > T else "seleccion"
        c = avisos(Serie("BTC", "perpetuo", T), volumen("BTC", T), tramo)
        assert c == todo[tramo][: len(c)]
        n += len(c)
    assert n > 1000
