"""La aritmetica de cada medida contra un caso hecho a mano."""
from __future__ import annotations

import importlib.util
from math import isclose, sqrt
from pathlib import Path

import calculadora
import comun as C
import numpy as np
import pandas as pd
import pytest
import t53

RAIZ = Path(__file__).resolve().parents[4]


def precio(o, h, lo, c, fund=None) -> C.Precio:
    """Un Precio de juguete: velas de 1 min a mano y pagos {minuto: pb}."""
    px = object.__new__(C.Precio)
    px.s, px.n = "BTC", len(c)
    px.b = {k: np.array(v, float) for k, v in zip("ohlc", (o, h, lo, c), strict=True)}
    px.malos = np.r_[0, np.cumsum(~np.isfinite(px.b["c"]))]
    f = np.zeros(px.n)
    for i, x in (fund or {}).items():
        f[i] = x
    px.fund = np.r_[0, np.cumsum(f)]
    px.fund_ini, px.fund_fin, px.sig = 0, px.n + 10_000, np.array([0.02])
    return px


def test_posiciones_a_mano():
    # entra a 100; minuto 0: 100,5/99,8; minuto 1: 101,2/100; minuto 2: 100/98,5; minuto 3 cierra a 99
    px = precio([100, 100.2, 100, 98.8], [100.5, 101.2, 100, 99.1], [99.8, 100, 98.5, 98.7], [100.2, 101, 98.8, 99], {2: 3.0})
    d = C.posiciones(px, [0, 0, 0, 0], [1, 1, -1, 1], [0.01, 0.05, 0.05, 0.05], [0.01, 0.01, 0.011, 0.05], 4)
    # largo 1:1: toca +1 % en el minuto 1, antes del pago del minuto 2
    assert (d["sal"][0], d["res"][0]) == (1, 1) and isclose(d["pb"][0], 100) and d["fund"][0] == 0
    # largo con objetivo lejos: stop en el minuto 2, que abre a 100 (dentro): sale a -1 %, y paga el funding del minuto 2
    assert (d["sal"][1], d["res"][1]) == (2, -1) and isclose(d["pb"][1], -100) and d["fund"][1] == 3
    assert isclose(d["neto"][1], -100 - 3 - 12.5) and isclose(d["mae"][1], 0.015) and isclose(d["mfe"][1], 0.012)
    assert isclose(d["pasa"][1], 0.005)
    # corto con stop a 1,1 %: el 101,2 lo toca en el minuto 1
    assert (d["sal"][2], d["res"][2]) == (1, -1) and isclose(d["pb"][2], -110)
    # sin tocar nada: cierra a 99
    assert d["res"][3] == 0 and isclose(d["pb"][3], -100) and isclose(d["ret"][3], -0.01)


def test_las_dos_barreras_en_el_mismo_minuto_es_stop_y_la_apertura_mala_empeora():
    px = precio([100, 97], [102, 97], [98, 96], [100, 97])
    assert C.posiciones(px, [0], [1], 0.01, 0.01, 2)["res"][0] == -1
    d = C.posiciones(px, [0], [1], 0.05, 0.025, 2)  # el minuto 1 abre a 97: sale ahi, no a 97,5
    assert d["res"][0] == -1 and isclose(d["pb"][0], -300)


def test_hueco_no_se_simula():
    px = precio([100] * 10, [101] * 10, [99] * 10, [100, np.nan] + [100] * 8)
    assert np.isnan(C.posiciones(px, [0], [1], 0.5, 0.5, 10)["pb"][0])


def test_contra_estrato_a_estrato():
    # estrato 0: casos 1, 3; control 0. Estrato 1: caso 5; control 1 y 3. Mejora = ((2 - 0) * 2 + (5 - 2) * 1) / 3 = 7 / 3
    y, b, e = [1, 3, 5], [0, 1, 0], [0, 0, 1]
    yc, bc, ec = [0, 0, 1, 3], [0, 1, 0, 1], [0, 0, 1, 1]
    r = C.contra(y, b, e, yc, bc, ec, np.array([0, 1]))
    assert isclose(r["x"], 7 / 3) and r["n"] == 3 and r["nc"] == 4


def test_media_holm_y_n_efectivo():
    r = C.media([1, 2, 3, np.nan], [0, 0, 1, 1], np.arange(2))
    assert r["n"] == 3 and isclose(r["x"], 2)
    assert np.allclose(C.holm([0.01, 0.04, np.nan, 0.03]), [0.03, 0.06, np.nan, 0.06], equal_nan=True)
    assert C.n_efectivo([0, 5, 10, 12], 10) == 2


def test_sesion():
    e = [C.a_minuto(x) for x in ("2024-07-01 13:30", "2024-07-01 13:29", "2024-01-08 14:30", "2024-01-08 13:30", "2024-07-06 15:00", "2024-07-01 07:00")]
    assert list(C.sesion(e)) == ["eeuu", "resto", "eeuu", "resto", "finde", "madrugada"]


def test_calculadora_a_mano():
    # largo 100 -> stop 98, riesgo 10 USD: por unidad 2 + 198 x 0,00055 + 100 x 0,00015 + 100 x 0,0001 x 8 / 8 = 2,1339
    r = calculadora.calcula(100, 98, 10, sigma_d=0.02, funding_8h=0.0001, horas_dentro=8)
    assert isclose(r["cantidad"], 10 / 2.1339) and isclose(r["perdida_total_usd"], 10)
    assert isclose(r["distancia_sigmas"][24], 1.0) and isclose(r["distancia_sigmas"][4], sqrt(6))
    corto = calculadora.calcula(100, 102, 10, funding_8h=0.0001, horas_dentro=8)
    assert corto["perdida"]["funding"] < 0 and corto["perdida_total_usd"] < 10  # el corto cobra: el tamano no crece por eso
    assert corto["distancia_sigmas"][24] is None
    with pytest.raises(ValueError, match="distinto"):
        calculadora.calcula(100, 100, 10)


def test_calculadora_casa_con_la_del_bot():
    spec = importlib.util.spec_from_file_location("calc", RAIZ / "app" / "bot" / "calc.py")
    calc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(calc)
    r = calculadora.calcula(68_000, 67_000, 5, fuera=0.0)
    assert isclose(calc.perdida_al_stop(r["cantidad"], 68_000, 67_000, 1), 5)


def test_partida_a_mano():
    # S = 3 %: limites a 99 y 98, stop 97, objetivo 103. El precio cruza 99 en el minuto 1 y no llega a 98; objetivo en el minuto 2
    px = precio([100, 100, 99.5], [100.5, 100, 103], [99.5, 98.5, 99.4], [100, 99, 102.9])
    d = t53.partida(px, np.array([0]), np.array([0.03]), 3)
    assert isclose(d["A_bruto"][0], 1.0) and d["partes"][0] == 2
    # parte 1: un tercio del riesgo a 100 -> 1/3; parte 2: tamano (1/3)/0,02 y gana 0,04 -> 2/3
    assert isclose(d["B_bruto"][0], 1 / 3 + 2 / 3)
    t1, t2 = (1 / 3) / 0.03, (1 / 3) / 0.02
    coste = t1 * 6.25e-4 + t1 * 1.03 * 6.25e-4 + t2 * 0.99 * 2e-4 + t2 * 1.03 * 6.25e-4
    assert isclose(d["B"][0], 1 - coste)
    assert isclose(d["A"][0], 1 - (1 / 0.03) * (6.25e-4 + 1.03 * 6.25e-4))
    # al stop: las tres partes llenas y se pierde justo el riesgo, antes de costes
    px = precio([100, 98], [100, 98], [99.5, 96], [99.6, 96.5])
    d = t53.partida(px, np.array([0]), np.array([0.03]), 2)
    assert d["partes"][0] == 3 and isclose(d["B_bruto"][0], -1) and isclose(d["A_bruto"][0], -1)


def test_cascada_es_la_caida_rara_del_oi():
    oi = np.full(5 * 9000, np.nan)
    x = 100 * np.exp(0.001 * np.random.default_rng(1).standard_normal(9000))
    x[8900] = 90
    oi[4::5] = x
    cas = t53.cascadas(oi)
    assert cas[8900] == 1 and np.isnan(cas[100]) and np.nanmean(cas) < 0.03


def test_predice_a_mano():
    # 40 casos pasados con sigma 1 %: la mitad se movio 0,5 % y la mitad 1,5 %. Hoy sigma 2 %: 1,5 sigmas = 3 %, 0,5 sigmas = 1 %
    d = pd.DataFrame({"s": "BTC", "h": "1h", "e": np.r_[np.arange(40) * 60, 6000], "x": [0.005, 0.015] * 20 + [0.02],
                      "sig": [0.01] * 40 + [0.02], "sigh": [0.01] * 40 + [0.02], "ter": [0, 1] * 20 + [1]})
    p = t53.predice(d, 0.01, 5000, 5000, 7000)
    assert len(p) == 1
    f = p.iloc[0]
    assert (f["base"], f["tercil"], f["sigma"], f["y"]) == (0.5, 1.0, 1.0, 1.0)
    assert t53.predice(d, 0.02, 5000, 5000, 7000).iloc[0]["sigma"] == 0.5
