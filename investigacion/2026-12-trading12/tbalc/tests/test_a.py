"""Familia A y T49: nada mira hacia delante, y cada cuenta sobre un caso hecho a mano."""

from types import SimpleNamespace

import numpy as np
import pytest
from conftest import VEINTE, con_datos
from puntos import W, episodios
from sucesos import Serie, con_signo, repartido, sumado, vivos, vuelve
from t49 import baraja, carrera


def serie(c, h=None, m=None, sig=0.04):
    """Serie de juguete en ln: 0 es el precio de partida."""
    c = np.asarray(c, float)
    s = SimpleNamespace(c=c, h=np.asarray(h if h is not None else c, float), l=np.asarray(m if m is not None else c, float),
                        sig=np.full(len(c) // 1440 + 2, sig), pj=np.array([], int), plado=np.array([], int), pusd=np.array([]),
                        palto=np.array([]), pbajo=np.array([]))
    s.s = lambda t: float(s.sig[t // 1440])
    s.espejo = lambda lado, a, b: Serie.espejo(s, lado, a, b)
    return s


def test_vuelve_aguanta_rompe_y_empata():
    # zona [-0,01, 0]; s = 0,04, asi que 0,25 s = 0,01. Se aleja en el minuto 2, vuelve en el 4
    base = [0.0, 0.005, 0.010, 0.012, 0.0]
    assert vuelve(serie(base + [0.005, 0.010]), 0, -0.01, 0.0, 1, 0.04, 99) == (4, 1)
    assert vuelve(serie(base + [-0.015, -0.020, 0.02]), 0, -0.01, 0.0, 1, 0.04, 99) == (4, 0)
    # las dos cosas en el mismo minuto: no aguanta
    assert vuelve(serie(base + [0.0], h=base + [0.02], m=base + [-0.03]), 0, -0.01, 0.0, 1, 0.04, 99) == (4, 0)
    # el maximo del propio minuto del toque no cuenta: pudo ser anterior
    assert vuelve(serie(base, h=[0.0, 0.005, 0.010, 0.012, 0.011]), 0, -0.01, 0.0, 1, 0.04, 99) == (4, -1)
    # nunca se alejo: no hay vuelta
    assert vuelve(serie([0.0, 0.005, 0.0]), 0, -0.01, 0.0, 1, 0.04, 99) == (-1, -1)
    # en espejo da lo mismo
    assert vuelve(serie([-x for x in base + [0.005, 0.010]]), 0, -0.01, 0.0, -1, 0.04, 99) == (4, 1)


def con_puntos():
    s = serie(np.zeros(3000))
    # compra 100 en la ventana 0 (zona hasta 0,0); ventas pasivas: 30 en la 10 (encima), 40 en la 20 (toca la zona: no cuenta), 25 en la 30
    s.pj, s.plado, s.pusd = np.array([0, 10, 20, 30]), np.array([1, -1, -1, -1]), np.array([100.0, 30.0, 40.0, 25.0])
    s.pbajo, s.palto = np.array([-0.01, 0.002, -0.001, 0.003]), np.array([0.0, 0.004, 0.001, 0.004])
    return s


def test_inventario_es_una_resta():
    s = con_puntos()
    t, u = repartido(s, 5, 0.0, 1, 3000)
    assert list(t) == [55, 155] and list(u) == [30.0, 25.0]
    assert repartido(s, 5, 0.0, 1, 154)[1].sum() == 30.0  # la de la ventana 30 se conoce en el minuto 155


def test_carrera_entre_repartir_y_llegar():
    e = {"t": 5, "s": 0.04, "lado": 1, "hi": 0.0, "usd0": 100.0, "n": 1, "usd": 100.0, "j": 0, "ult": 0}
    s = con_puntos()
    assert carrera(s, e, 3000, 1, True) == 1  # 55 de 100 en el minuto 155 y el precio no se mueve
    s.c[100:] = 0.05
    assert carrera(s, e, 3000, 1, True) == 0  # el precio llega antes
    s.c[100:] = 0.0
    s.pusd[3] = 15.0
    assert carrera(s, e, 3000, 1, True) == -1  # 45 de 100: ni una ni otra


def test_signo_a_4_h():
    s = serie(np.zeros(600))
    s.c[300:] = 0.02
    assert con_signo(s, 100, 1) == pytest.approx(0.02 / (0.04 * (4 / 24) ** 0.5))
    assert con_signo(s, 100, -1) == pytest.approx(-0.02 / (0.04 * (4 / 24) ** 0.5))
    assert np.isnan(con_signo(s, 500, 1))


def test_baraja_no_sale_de_su_grupo():
    clave = np.array([1, 0, 1, 0, 1, 2])
    r = np.array([10.0, 1.0, 11.0, 2.0, 12.0, 99.0])
    x = baraja(np.random.default_rng(1), clave, r)
    for g in (0, 1, 2):
        assert sorted(x[clave == g]) == sorted(r[clave == g])


@con_datos
@pytest.mark.parametrize("mercado", ["perpetuo", "spot"])
def test_cortar_en_T_no_cambia_el_inventario(mercado):
    """R1: el estado de cada zona viva a la hora T es el mismo con los datos cortados en T."""
    S = Serie("BTC", mercado)
    vistos = 0
    for T in VEINTE:
        C = Serie("BTC", mercado, T)
        assert C.s(T) == pytest.approx(S.s(T), nan_ok=True)
        for lado in (1, -1):
            a = [(y["j"], y["usd0"], y["alto0"], y["bajo0"], round(f, 9)) for y, f in vivos(S, T, lado)]
            b = [(y["j"], y["usd0"], y["alto0"], y["bajo0"], round(f, 9)) for y, f in vivos(C, T, lado)]
            assert a == b
            vistos += len(a)
    assert vistos > 20


def test_lo_sumado_lleva_su_hora():
    v = {"punto": np.array([1, 0, 1, 0]), "absorbido": np.array([5.0, 0, 7.0, 0]), "alto": np.full(4, 2.0), "bajo": np.full(4, 1.0)}
    e = episodios(v)[0]
    s = SimpleNamespace(pj=np.array([0, 2]), plado=np.array([1, 1]), pusd=np.array([5.0, 7.0]))
    assert e["n"] == 2 and sumado(s, e, 3 * W - 1) == 5.0 and sumado(s, e, 3 * W) == 12.0
