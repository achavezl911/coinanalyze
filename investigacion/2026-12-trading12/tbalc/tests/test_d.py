"""La aritmetica de la definicion sobre casos hechos a mano, y R1: cortar en T no cambia nada de lo anterior a T."""

import math

import lib
import numpy as np
import puntos
import pytest
from conftest import VEINTE, con_datos
from d1_umbral import KMAX, LN, cola, corte_escalera, corte_exacto, histogramas, reglas


def test_corte_y_cola_a_mano():
    h = np.zeros(KMAX)
    h[100], h[110], h[120] = 700.0, 200.0, 100.0  # el 10 % superior es justo el cubo 120
    assert corte_exacto(h, 0.10) == pytest.approx(math.exp(120 * LN))
    # el 20 % superior: todo el cubo 120 y la mitad del 110 (100 de 200) -> mitad del cubo en ln(usd)
    assert corte_exacto(h, 0.20) == pytest.approx(math.exp(110.5 * LN))
    assert cola(h, math.exp(110.5 * LN)) == pytest.approx(200.0)
    assert cola(h, 0.5) == pytest.approx(1000.0)
    # la escalera baja al escalon de medio log2: 1 M USD exacto es el cubo 120 -> 2^(39/2) = 741.455
    assert corte_escalera(h, 0.10) == pytest.approx(2 ** 19.5)


def test_reglas_solo_con_dias_cerrados():
    dia = np.zeros((40, KMAX))
    dia[:, 100] = 90.0
    dia[:, 120] = 10.0
    dia[20, :], dia[20, 160] = 0.0, 1e9  # el dia 20 es enorme: no puede mover el U del dia 20, si el del 21
    u = reglas(dia)
    assert not np.isfinite(u["V3"][6]) and np.isfinite(u["V3"][7])
    assert u["V3"][20] == u["V3"][19] and u["V3"][21] > 50 * u["V3"][20]
    # V1 solo cambia en lunes: el dia 5 fue lunes (2020-01-06); el primero con 7 dias previos es el 12
    assert not np.isfinite(u["V1"][11]) and np.isfinite(u["V1"][12])
    assert u["V1"][21] == u["V1"][20] and u["V1"][26] > u["V1"][25]


def test_umbral_diario_a_mano():
    n = 9 * puntos.VD
    t = np.ones(n)
    t[5] = 7 * puntos.VD  # un dia 0 con una ventana enorme: ella sola pasa del 10 % de la semana
    q = puntos.umbral_diario(t, np.ones(n, bool))
    dia7, dia8 = 7 * puntos.VD, 8 * puntos.VD
    assert not np.isfinite(q[dia7 + puntos.PUBLICA - 1])  # hasta las 01:15Z rige el de ayer, que no existe
    assert q[dia7 + puntos.PUBLICA] == 7 * puntos.VD
    assert q[dia8 + puntos.PUBLICA - 1] == 7 * puntos.VD and q[dia8 + puntos.PUBLICA] == 1.0


def test_el_umbral_del_dia_rige_desde_la_01_15():
    """La hora va escrita a mano (01:15Z = ventana 15), no leida del codigo: si alguien lo adelanta a las 00:00Z, esto cae."""
    d9 = 9 * 288  # las 00:00Z del dia 9: hasta las 01:15Z rige el umbral de los dias 1 a 7; despues, el de los dias 2 a 8
    for n in (10 * 288, d9 + 100):  # con el dia 9 ya cerrado y con el dia 9 en curso
        t = np.ones(n)
        t[288 + 5] = 7 * 288  # el dia 1 tuvo una ventana enorme
        q = puntos.umbral_diario(t, np.ones(n, bool))
        assert (q[d9:d9 + 15] == 7 * 288).all() and (q[d9 + 15:] == 1.0).all(), n


def test_un_hueco_del_flujo_no_es_cero(monkeypatch):
    """Tres ventanas y dos bolsas: a una le falta un minuto en la 1, a las dos en la 2. Ningun hueco puede salir como 0."""
    cinta = {("compra_usd", "a"): np.full(15, 3.0), ("venta_usd", "a"): np.full(15, 1.0),
             ("compra_usd", "b"): np.full(15, 10.0), ("venta_usd", "b"): np.full(15, 30.0)}
    cinta["venta_usd", "a"][7] = np.nan  # solo falta la venta: la bolsa entera deja de contar en esa ventana
    cinta["compra_usd", "a"][12] = cinta["compra_usd", "b"][10] = np.nan
    precio = np.repeat([100.0, 101.0, 102.0], 5)
    monkeypatch.setattr(puntos, "carga", lambda activo, col, bolsa="a", mercado="perpetuo": cinta.get((col, bolsa), precio))
    monkeypatch.setattr(puntos, "umbral_diario", lambda tam, valido: np.full(len(tam), 50.0))
    d, b, n = puntos.flujo("BTC", "perpetuo", bolsas=("a", "b"))
    np.testing.assert_array_equal(d, [-90.0, -100.0, np.nan])
    np.testing.assert_array_equal(b, [220.0, 200.0, np.nan])
    assert list(n) == [2, 1, 0]
    v = puntos.ventanas("BTC", "perpetuo", bolsas=("a", "b"))
    assert list(v["valido"]) == [False, True, False]  # la 0 no tiene retorno; la 2 no tiene flujo
    np.testing.assert_array_equal(v["absorbido"], [np.nan, 100.0, np.nan])
    assert list(v["punto"]) == [0, 1, 0]


def test_ventana_que_falta_no_es_cero():
    x = np.arange(10.0)
    x[7] = np.nan
    s = puntos.por_ventana(x, "suma")
    assert s[0] == 10 and np.isnan(s[1])
    assert puntos.por_ventana(x, "max")[1] == 9


def test_episodios_a_mano():
    v = {"punto": np.array([1, 0, 1, -1, 1] + [0] * 14 + [1]), "absorbido": np.full(20, 5.0),
         "alto": np.full(20, 11.0), "bajo": np.full(20, 10.0)}
    v["alto"][4], v["bajo"][4] = 21.0, 20.0  # otra zona: episodio nuevo
    e = puntos.episodios(v)
    assert [(x["j"], x["lado"], x["n"], x["usd"]) for x in e] == [(0, 1, 2, 10.0), (3, -1, 1, 5.0), (4, 1, 1, 5.0), (19, 1, 1, 5.0)]


def test_holm_y_remuestreo():
    assert lib.holm([0.01, 0.04, 0.03, float("nan")]) == pytest.approx([0.04, 0.09, 0.09, float("nan")], nan_ok=True)
    r = lib.remuestrea(np.array([1.0, 1, 3, 3]), np.array([0, 0, 1, 1]), np.array([1.0, 1.0]), np.array([0, 1]), replicas=500)
    assert r["efecto"] == 1.0 and r["n"] == 4 and r["bloques"] == 2 and r["lo"] == 0.0 and r["hi"] == 2.0


@con_datos
@pytest.mark.parametrize("mercado", ["perpetuo", "spot"])
def test_r1_puntos_y_q(mercado):
    todo = puntos.ventanas("BTC", mercado)
    for t in VEINTE:
        corte = puntos.ventanas("BTC", mercado, hasta=t)
        k = t // puntos.W
        for c in ("punto", "Q", "absorbido", "n_bolsas"):
            np.testing.assert_array_equal(corte[c][:k], todo[c][:k], err_msg=f"{c} T={t}")


@con_datos
def test_r1_umbral_de_orden_grande():
    """El U que rige el dia d sale igual con los datos cortados a las 00:00Z de ese dia, y con el propio dia cambiado."""
    if not (lib.DATOS / "d1_hist.npz").exists():
        pytest.skip("sin histogramas (d1_umbral.py)")
    for (a, m), (dia, _, _) in histogramas().items():
        todo = reglas(dia)
        for d in sorted({t // 1440 for t in VEINTE}):
            corte = dia[: d + 1].copy()
            corte[d] = 1e12  # lo de hoy no puede pesar en el umbral de hoy
            u = reglas(corte)
            for v in ("V1", "V3"):
                np.testing.assert_array_equal(u[v], todo[v][: d + 1], err_msg=f"{a} {m} {v} dia {d}")


@con_datos
def test_r1_sigma():
    c = lib.carga("BTC", "cierre")
    s, _ = lib.sigma_m1(lib.rv_diaria(c))
    for t in VEINTE:
        d = t // 1440
        s2, _ = lib.sigma_m1(np.append(lib.rv_diaria(c[: d * 1440]), np.nan))  # en el dia d solo hay d dias cerrados
        np.testing.assert_allclose(s2[: d + 1], s[: d + 1], rtol=1e-12)
