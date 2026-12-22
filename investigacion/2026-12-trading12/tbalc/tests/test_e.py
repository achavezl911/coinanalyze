"""Familia E: las huellas sobre casos hechos a mano, y que la bolsa dominante de un punto no mira hacia delante."""

from types import SimpleNamespace

import numpy as np
import pytest
from conftest import VEINTE, con_datos
from e_continua import HORA, cuenta, dominante, moda, tras_menos_antes, vecino
from e_escaleras import episodios, escalera
from sucesos import Serie


def test_moda_por_hora():
    ms = np.array([10, 20, 30, 40, HORA + 1, HORA + 2, HORA + 3])
    b = np.array([5, 7, 5, 7, 9, 9, 8])
    m = moda(ms, b, 2)
    assert m[0][0] == 7 and list(m[0][1]) == [20, 40]  # empate a dos: el mayor
    assert m[1][0] == 9 and list(m[1][1]) == [HORA + 1, HORA + 2]
    assert 1 not in moda(ms, b, 3) and 0 not in moda(ms, b, 3)


def test_cuenta_con_y_sin_cadencia():
    ts = np.array([0, 1000, 2000, 2100, 5000])
    assert cuenta(ts, 0, 5000, None) == 4  # el borde de la derecha no entra
    assert cuenta(ts, 0, 6000, 1000.0) == 2  # 1000 y 1000; 100 y 2900 no se parecen a la cadencia


def test_despues_menos_antes():
    # compras de tamano 5 en la hora 10, tres veces; ventas de tamano 5: una antes (hora 8), dos despues (horas 11 y 16) y una fuera (hora 17)
    c = 10 * HORA + np.array([1, 2, 3])
    v = np.array([8 * HORA, 11 * HORA, 16 * HORA + 5, 17 * HORA])
    args = (c, np.full(3, 5), v, np.full(4, 5))
    y, h, p = tras_menos_antes(*args, 3, False, (0, 24 * HORA))
    assert (y, h, p) == ([1.0], [10], [(1, 2)])
    # las ventas de dentro de la propia hora no cuentan para ningun lado
    assert tras_menos_antes(c, np.full(3, 5), np.array([10 * HORA + 9]), np.array([5]), 3, False, (0, 24 * HORA))[2] == [(0, 0)]
    # sin las 6 h enteras a los dos lados, la hora no entra
    assert tras_menos_antes(*args, 3, False, (5 * HORA, 24 * HORA))[0] == []
    assert tras_menos_antes(*args, 3, False, (0, 16 * HORA))[0] == []
    # la cadencia de 1 ms no es una cadencia
    assert tras_menos_antes(*args, 3, True, (0, 24 * HORA))[0] == []


def test_vecino_contrario_con_la_zona_entera_fuera():
    S = SimpleNamespace(pj=np.array([0, 10, 20, 30, 5000]), plado=np.array([-1, -1, 1, -1, -1]), pbajo=np.array([3.0, 0.5, 0.0, 2.0, 9.0]), palto=np.array([4.0, 1.5, 1.0, 3.0, 9.5]))
    dom = np.array([1, 1, 1, 2, 0])
    assert vecino(S, dom, 2, 1) == 3
    assert vecino(S, dom, 2, -1) == 0  # el 1 toca la zona (0,5 < 1,0): no vale
    dom[3] = -1  # sin las tres bolsas no cuenta, y el siguiente queda a mas de 7 dias
    assert vecino(S, dom, 2, 1) is None


@con_datos
@pytest.mark.parametrize("mercado", ["perpetuo", "spot"])
def test_r1_bolsa_dominante(mercado):
    S = Serie("BTC", mercado)
    d = dominante(S)
    vistos = 0
    for T in VEINTE:
        C = Serie("BTC", mercado, T)
        k = len(C.pj)
        assert np.array_equal(C.pj, S.pj[:k])
        assert np.array_equal(dominante(C, T), d[:k])
        vistos += int((d[:k] >= 0).sum())
    assert vistos > 100


def test_escalera_a_mano():
    # cinco de 150 a 160 (160/150 = 1,067) entre otros tamanos
    x = np.array([10.0, 150, 300, 155, 152, 40, 160, 151])
    assert list(escalera(x)) == [1, 3, 4, 6, 7]
    assert escalera(np.array([150.0, 155, 152, 151])) is None  # cuatro no bastan
    assert escalera(np.array([100.0, 109, 119, 130, 142])) is None  # cada uno se parece al vecino, no todos entre si


def test_episodios_de_escalera():
    m = np.array([0, 1, 2, 3, 20, 21, 200])
    e = episodios(m, np.array([1, 1, 0, 1, 1, 0, 1], bool), lambda a, b: "retirada")
    # 0-3 acaba en un hueco (la foto siguiente llega 17 min despues); 20 se ve acabar; 200 es la ultima foto
    assert e == [(0, 3, "hueco"), (4, 4, "retirada"), (6, 6, "hueco")]
