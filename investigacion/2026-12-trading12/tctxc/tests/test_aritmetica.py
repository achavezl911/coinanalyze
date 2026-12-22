"""La aritmetica de cada medida sobre casos hechos a mano, sin datos de verdad."""
import datetime as dt

import numpy as np
import pytest
from avisos import Vista, cierre5, separa
from b_estacional import ganancia, perfil
from c_correl import asimetria, corr_filas, lleno, martes_despues
from calendario import fomc_2020, fomc_actual, vencimientos
from lib import (
    acumula,
    boot_media,
    clase_descriptor,
    dia_semana,
    dif_cola,
    dif_medias,
    holm,
    idx,
    iso,
    movil,
    muestra,
    ny_a_idx,
    precio_antes,
    suma,
    tercil_previo,
)
from q56 import empareja


def test_reloj():
    assert idx("2020-01-02T00:00Z") == 1440
    assert iso(1441) == "2020-01-02T00:01Z"
    # 08:30 de Nueva York: 13:30Z en invierno, 12:30Z en verano
    assert iso(ny_a_idx(dt.date(2024, 1, 11), 8, 30)) == "2024-01-11T13:30Z"
    assert iso(ny_a_idx(dt.date(2024, 7, 11), 8, 30)) == "2024-07-11T12:30Z"
    assert dia_semana(idx("2026-12-22T10:00Z")) == 1  # martes


def test_muestras_con_purga():
    b = idx("2024-01-01T00:00")
    assert list(muestra(np.array([b - 1441, b - 1, b + 1439, b + 1440]))) == ["ajuste", "", "", "seleccion"]


def test_suma_no_rellena():
    x = np.array([1.0, np.nan, 3.0, 4.0])
    ac = acumula(x)
    assert np.isnan(suma(ac, 0, 4))  # 75 % de cobertura no llega al 95 %
    assert suma(ac, 2, 4) == 7.0
    assert suma(ac, 0, 4, 0.7) == pytest.approx(8.0 * 4 / 3)
    assert np.isnan(suma(ac, 3, 6))


def test_movil_y_precio():
    m = movil(acumula(np.array([1.0, 2.0, 3.0, 4.0])), 4, 2)
    assert np.isnan(m[0]) and np.isnan(m[1])
    assert list(m[2:]) == [1.5, 2.5, 3.5]  # m[i] usa solo i - 2 e i - 1
    c = np.array([10.0, np.nan, 12.0])
    assert list(precio_antes(c, np.array([1, 2, 3]))) == [10.0, 10.0, 12.0]
    assert list(cierre5(np.array([1, 2, 3, 4, np.nan, 6, 7, 8, 9, 10.0, 11]))) == [4.0, 10.0]


def test_holm_a_mano():
    # 3 pruebas: 0,01 x 3 = 0,03; 0,03 x 2 = 0,06; 0,04 x 1 = 0,04 -> no baja de la anterior = 0,06
    assert holm([0.04, 0.01, np.nan, 0.03])[[0, 1, 3]] == pytest.approx([0.06, 0.03, 0.06])


def test_boot_media():
    r = boot_media([1, 1, 1, 1, 1, 1], [0, 0, 1, 1, 2, 2])
    assert (r["est"], r["lo"], r["hi"]) == (1, 1, 1)
    assert boot_media([1.0, -1.0] * 50, np.repeat(np.arange(50), 2))["p"] == 1.0


def test_colas():
    casos = np.stack([-np.arange(1.0, 41), np.ones(40)], 1)  # peor 5 % de 40 = 2 valores: -40 y -39
    ctrl = np.stack([-np.arange(1.0, 31), np.zeros(30)], 1)  # 1,5 valores: (-30 - 29 x 0,5) / 1,5
    assert dif_cola(np.vstack([casos, ctrl])) == pytest.approx(-39.5 + 44.5 / 1.5)
    assert dif_medias(np.array([[3.0, 1], [5, 1], [1, 0]])) == 3.0


def test_clases():
    a = {"n": 40, "p": 0.001, "est": 1.0}
    s = {"n": 40, "est": 0.5, "lo": 0.1, "hi": 0.9}
    assert clase_descriptor(a, s, 0.01) == "DESCRIPTOR"
    assert clase_descriptor(a, s, 0.2) == "RUIDO"
    assert clase_descriptor(a, s | {"lo": -0.1}, 0.01) == "RUIDO"
    assert clase_descriptor(a, s | {"n": 18}, 0.01) == "DESCRIPTOR*"
    assert clase_descriptor(a | {"n": 29}, s, 0.01) == "SIN CALIBRAR"


def test_tercil():
    rv = np.repeat(np.arange(1.0, 101), 1440)
    t = tercil_previo(rv, dias=90, minimo=90)
    assert (t[:90 * 1440] == -1).all() and (t[90 * 1440:] == 2).all()


def test_correlacion_y_adelanto():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(3, 5000))
    y = np.hstack([rng.normal(size=(3, 1)), x[:, :-1]])  # y repite a x un paso despues
    assert corr_filas(x, x, 10) == pytest.approx([1, 1, 1])
    assert (asimetria(x, y, 10) > 0.9).all() and (asimetria(y, x, 10) < -0.9).all()
    assert np.isnan(corr_filas(x[:, :5], y[:, :5], 10)).all()


def test_lleno():
    assert np.array_equal(lleno(np.array([np.nan, 2.0, np.nan, 3.0])), [np.nan, 2, 2, 3], equal_nan=True)
    assert np.isnan(lleno(np.array([5.0] + [np.nan] * 5), 3)).tolist() == [False] * 4 + [True] * 2


def test_dolar_publicado():
    # viernes 2026-12-11 -> martes 2026-12-15; lunes 2026-12-07 -> tambien el martes 15
    assert iso(martes_despues(dt.date(2026, 12, 11))) == "2026-12-15T00:00Z"
    assert iso(martes_despues(dt.date(2026, 12, 7))) == "2026-12-15T00:00Z"


def test_calendario():
    v = {u.date(): t for t, u in ((a[0], a[1]) for a in vencimientos())}
    assert v[dt.date(2026, 12, 25)] == "VTO_TRIM" and v[dt.date(2026, 11, 27)] == "VTO_MES" and len(v) == 96
    pag = ('2024 FOMC Meetings <div class="fomc-meeting__month">Apr/May</div><div class="fomc-meeting__date">30-1</div>'
           '<div class="fomc-meeting__month">August</div><div class="fomc-meeting__date">22 (notation vote)</div>')
    assert [f for f, _ in fomc_actual(pag)] == [dt.date(2024, 5, 1), None]
    assert [f for f, _ in fomc_2020("<h5>January 28-29 Meeting - 2020</h5> March 2 (unscheduled) Meeting - 2020")] == [
        dt.date(2020, 1, 29), None]


def test_separa_y_empareja():
    assert list(separa([1, 5, 40, 69, 70], 30)) == [1, 40, 70]
    pares = empareja(np.array([1.0, 2.0]), np.zeros(2), np.array([1.1, 1.9, 2.05]), np.array([0, 1, 0]), 0.2)
    assert sorted(pares.tolist()) == [[0, 0], [1, 2]]  # el 1,9 es de otro grupo


def test_vista_no_usa_el_minuto_actual():
    c = np.full(3000, 100.0)
    c[2000:] = 110.0
    v = Vista({"c": c})
    assert v.rw(15)[2000] == 0 and v.rw(15)[2001] == pytest.approx(np.log(1.1))
    assert v.var24[2000] == 0 and v.var24[2001] > 0


def test_perfil():
    x, g = np.array([1.0, 3.0, 10.0, 12.0, 2.0, 11.0]), np.array([0, 0, 1, 1, 0, 1])
    previo = np.array([1, 1, 1, 1, 0, 0], bool)
    assert list(perfil(x[previo], g[previo], 2)) == [2.0, 11.0]
    d, e = ganancia(x, g, 2, None, previo, ~previo)
    assert list(e) == [(2 - 6.5)**2, (11 - 6.5)**2] and list(d) == list(e)  # el perfil acierta exacto
