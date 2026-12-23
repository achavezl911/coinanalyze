"""La aritmetica de cada metrica sobre casos hechos a mano: S = 100, R = 110, sigma = 1 %."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import base as B  # noqa: E402
import contrastes as C  # noqa: E402
import lib as L  # noqa: E402

S, R, SIG = 100.0, 110.0, 0.01
LIMITE = S * np.exp(-0.2 * SIG)  # 99,80: por debajo de esto, ruptura


def velas(*filas) -> dict:
    """Cada fila: (minimo, maximo, cierre). La vela 0 es la de la confirmacion."""
    x = np.array([(104, 106, 105), *filas], float)
    n = len(x)
    return {"l": x[:, 0], "h": x[:, 1], "c": x[:, 2], "s": np.full(n, SIG), "ok": np.isfinite(x[:, 2]), "terc": np.full(n, 2)}


def vive(*filas) -> dict:
    return L.vida(velas(*filas), [0], [S], [R])


def alerta(x: dict, lado: int) -> tuple:
    q = 0 if lado > 0 else 1
    return x["br"][0, q, 0], x["al"][0, q, 0], x["ex"][0, q, 0]


def test_igualar_el_borde_no_es_romperlo():
    for minimo in (100.0, 99.9, LIMITE):  # el borde exacto, un pelo por debajo, y el limite exacto de 0,2 sigmas
        x = vive((minimo, 105, 104), (103, 105, 104))
        assert x["rupt"][0, 0] == -1 and x["n_al"][0, 0] == 0
    x = vive((LIMITE - 1e-6, 105, 104), (103, 105, 104))
    assert alerta(x, 1)[:2] == (1, 1)


def test_igualar_el_borde_por_arriba():
    assert vive((105, R * np.exp(0.2 * SIG), 108))["n_al"][0, 1] == 0
    assert vive((105, R * np.exp(0.2 * SIG) + 1e-6, 108))["n_al"][0, 1] == 1


@pytest.mark.parametrize("fuera", [0, 1, 2])
def test_vuelve_dentro_en_tres_velas(fuera):
    """Con 0, 1 o 2 cierres fuera hay spring; el extremo es el minimo de TODA la perforacion."""
    x = vive(*[(98.0 - i, 101, 99) for i in range(fuera)], (97.5, 102, 100.0), (101, 105, 104))
    assert alerta(x, 1) == (1, 1 + fuera, min([98.0 - i for i in range(fuera)] + [97.5]))
    assert x["motivo"][0] == 0


def test_tres_cierres_fuera_matan_el_rango():
    x = vive((98, 101, 99), (98, 101, 99), (98, 101, 99), (98, 105, 104))
    assert x["n_al"][0].sum() == 0 and x["motivo"][0] == 1 and x["fin"][0] == 3 and x["lado_fin"][0] == -1
    assert x["rupt"][0, 0] == 1


def test_dos_eventos_en_la_misma_vela_no_avisan():
    x = vive((98, 112, 105), (98, 105, 104))
    assert x["dobles"][0] == 1
    assert alerta(x, 1)[:2] == (2, 2) and x["n_al"][0, 1] == 0  # la doble no gasta el primer spring


def test_los_dos_lados_rotos_en_velas_distintas_tampoco():
    x = vive((98, 101, 99), (99, 112, 105), (104, 106, 105))
    assert x["n_al"][0].sum() == 0 and x["dobles"][0] == 1


def test_barre_abajo_y_cierra_por_encima_del_techo():
    """Barrer el suelo y cerrar sobre el techo no es un spring: el cierre no esta dentro."""
    x = vive((98, 113, 112), (111, 113, 112), (111, 113, 112), (104, 106, 105))
    assert x["n_al"][0].sum() == 0 and x["motivo"][0] == 1 and x["lado_fin"][0] == 1


def test_un_hueco_mata_el_rango():
    x = vive((104, 106, 105), (np.nan, np.nan, np.nan), (98, 105, 104))
    assert x["motivo"][0] == 2 and x["fin"][0] == 2 and x["n_al"][0].sum() == 0


def test_segunda_alerta_y_tope():
    x = vive(*[(98, 105, 104)] * 5)
    assert x["n_al"][0, 0] == 5 and list(x["al"][0, 0]) == [1, 2, 3]


def test_sigma_es_la_raiz_de_la_media_de_los_cuadrados():
    c = np.exp(np.cumsum(np.r_[0, np.tile([0.01, -0.03], 60)]))
    s = L.sigma(c)
    assert np.isnan(s[89]) and s[110] == pytest.approx(np.sqrt((0.01**2 + 0.03**2) / 2))


def test_volumen_contra_su_hora_de_la_semana():
    q = 10080 // 1440
    v = np.tile(np.arange(1.0, q + 1), 10)
    v[9 * q + 2] = 6.0  # lo normal de ese dia de la semana es 3
    x = L.volumen_relativo(v, 1440)
    assert x[9 * q + 2] == pytest.approx(np.log(2)) and x[9 * q + 1] == 0 and np.isnan(x[5 * q])


def test_carrera_al_otro_lado():
    v = velas((101, 106, 105), (103, 110, 109), (96, 104, 97))
    d = L.carrera(v, [0, 0], [105, 105], [110, 100], [98, 112], [1, -1], tope=3)
    # largo desde 105: toca 110 en la segunda vela, antes que 98 (tercera). Corto desde 105 hacia 100 con el error en 112: toca 100 en la tercera
    assert list(d["gana"]) == [1, 1] and list(d["t"]) == [2, 3] and list(d["t_favor"]) == [2, 3]
    assert d["justa"][0] == pytest.approx(np.log(105 / 98) / np.log(110 / 98))
    v = velas((97, 111, 105), (103, 105, 104), (103, 105, 104))
    d = L.carrera(v, [0], [105], [110], [98], [1], tope=3)
    assert d["gana"][0] == 0 and d["valor"][0] == 0  # los dos en la misma vela: pierde
    v = velas((104, 106, 105), (104, 106, 105), (103, 105, 104))
    d = L.carrera(v, [0], [105], [110], [98], [1], tope=3)
    assert d["resuelto"][0] == 0 and d["valor"][0] == pytest.approx(np.log(104 / 98) / np.log(110 / 98)) and np.isnan(d["t"][0])


def _uno(camino_h, camino_l, cierre, fund=None):
    """Una entrada a 100 tras 100 velas de 1 min con sigma conocida; el futuro, minuto a minuto. Marco de 1 min para poder contarlo a mano."""
    n0 = 101
    c = 100 * np.exp(0.01 * (np.arange(n0) % 2))
    c = c / c[-1] * 100
    k = len(cierre)
    b = {"c": np.r_[c, cierre], "o": np.r_[c, 100, cierre[:-1]], "h": np.r_[c, camino_h], "l": np.r_[c, camino_l], "v": np.ones(n0 + k)}
    b["fund"] = np.r_[np.zeros(n0), fund if fund is not None else np.zeros(k)]
    return L.universo(b, L.velas(b, 1), 1).iloc[n0 - 1], n0


def test_barreras_y_neto():
    plano = np.full(12, 100.0)
    s = 0.01
    alto = np.where(np.arange(12) == 4, 100 * (1 + 1.5 * s) + 0.01, 100.0)
    u, _ = _uno(alto, plano, plano)
    assert u["L_res"] == 1 and u["L_pb"] == pytest.approx(150) and u["C_res"] == -1 and u["C_pb"] == pytest.approx(-100)
    u, _ = _uno(alto, np.where(np.arange(12) == 4, 98.9, 100.0), plano)
    assert u["L_res"] == -1 and u["C_res"] == -1  # los dos en el mismo minuto: pierden los dos lados
    fin = plano.copy()
    fin[-1] = 100.5
    u, _ = _uno(np.maximum(plano, fin), plano, fin, fund=np.where(np.arange(12) == 6, 0.0001, 0))
    assert u["L_res"] == 0 and u["L_pb"] == pytest.approx(50) and u["L_fund"] == pytest.approx(1) and u["C_fund"] == pytest.approx(-1)
    assert u["r12"] == pytest.approx(np.log(1.005) / s)
    d = L.con_lado(pd.DataFrame([u]), [0], [1])
    assert d["neto"][0] == pytest.approx(50 - 1 - 12.5)
    assert L.con_lado(pd.DataFrame([u]), [0], [-1])["r12"][0] == pytest.approx(-np.log(1.005) / s)


def test_unidad_de_tiempo_de_cada_fichero():
    ms, us = b"1577836800000,1,2,0.5,1.5,10,0,0,1,4,0,0\n", b"1577836860000000,1,2,0.5,1.5,10,0,0,1,4,0,0\n"
    assert B.lee_velas(ms)[0][0] == 0 and B.lee_velas(ms)[2] == "ms"
    assert B.lee_velas(us)[0][0] == 1 and B.lee_velas(us)[2] == "us"
    assert B.lee_velas(b"open_time,open,high,low,close,volume,a,b,c,d,e,f\n" + ms)[0][0] == 0
    with pytest.raises(ValueError):
        B.lee_velas(ms + us)


def test_control_por_estratos_a_mano():
    """Dos estratos: casos (1, 3) y (10); controles medios 0 y 4. Diferencia = ((1-0)+(3-0)+(10-4))/3."""
    r = L.contra_estratos([1, 3, 10], [1, 1, 2], [0, 0, 1], [0, 0, 4, 4], [1, 2, 1, 2], [0, 0, 1, 1], np.array([1, 2]))
    assert r["x"] == pytest.approx(10 / 3) and r["n"] == 3 and r["nc"] == 4


def test_holm_y_casos_que_se_pisan():
    assert list(np.round(L.holm(np.array([0.01, 0.04, 0.03, np.nan])), 3)[:3]) == [0.03, 0.06, 0.06]
    ev = pd.DataFrame({"e": [0, 0, 60, 720, 1500], "m": 60, "r12": [1.0, 1, 1, 1, 1]})
    assert C.n_ef(ev, "r12") == 3  # los dos del minuto 0 son uno, el de 60 se pisa, 720 y 1500 cuentan


def test_candidatos_d2_y_su_borde():
    n = 150
    rng = np.random.default_rng(1)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    c[110:] = c[109] * (1 + 0.002 * (np.arange(40) % 2))
    v = {"c": c, "h": c * 1.0001, "l": c * 0.9999, "ok": np.ones(n, bool)}
    v["s"] = L.sigma(c)
    d = L.candidatos(v, "D2")
    j = d["j0"].iloc[-1]
    assert j == n - 1 and d["ini"].iloc[-1] == n - 40
    assert d["S"].iloc[-1] == v["l"][n - 40:].min() and d["R"].iloc[-1] == v["h"][n - 40:].max()
    assert np.log(d["R"].iloc[-1] / d["S"].iloc[-1]) <= 1.2 * v["s"][n - 41] * np.sqrt(40)
