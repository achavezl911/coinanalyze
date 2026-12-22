"""T57: pagos, episodios, supervivencia y carry contra casos hechos a mano."""
from __future__ import annotations

from math import isclose

import comun as C
import numpy as np
import pandas as pd
import t57


def pagos(f8, horas=8):
    n = len(f8)
    return pd.DataFrame({"i": np.arange(n) * horas * 60, "tasa": np.array(f8) * horas / 8, "horas": float(horas), "f8": np.array(f8, float)})


def test_episodio_y_duracion():
    f = [0.0001, 0.00005] * 100 + [0.001, 0.0009, 0.0002, 0.00001, 0.00005] + [0.00005] * 5
    p = t57.marca_extremos(pagos(f))
    assert np.isnan(p["extremo"][100]) and list(np.flatnonzero(p["inicio"])) == [200]
    assert p["extremo"][201] == 1 and isclose(p["mediana"][200], 0.000075)
    d = t57.duraciones(p, 10**9, t57.TOPE_30D)
    assert len(d) == 1 and d["vuelve"][0] and (d["fin"][0] - d["i"][0]) / 60 == 24  # al tercer pago ya esta por debajo de la mediana
    d = t57.duraciones(p, int(p["i"][201]), t57.TOPE_30D)
    assert not d["vuelve"][0] and d["fin"][0] == p["i"][201]  # censurado al acabar el tramo


def test_kaplan_meier():
    # vuelven a 8, 16 y 24 h; uno censurado a 12 h: S = 3/4, 3/4 x 1/2, 0
    d = pd.DataFrame({"i": 0, "fin": np.array([8, 12, 16, 24]) * 60, "vuelve": [True, False, True, True]})
    q = t57.km(d)
    assert (q["p25_h"], q["p50_h"], q["p75_h"]) == (8, 16, 24)


def mercado():
    m = object.__new__(t57.Mercado)
    m.n = 2000
    m.per = np.r_[np.nan, np.full(1000, 100.0), np.full(1000, 101.0)]
    m.con = np.r_[np.nan, np.full(1000, 99.0), np.full(1000, 100.485)]
    m.pagos = {"binance": pagos([0.0003, 0.0004, -0.0001, 0.0002])}
    return m


def test_carry_a_mano():
    m = mercado()
    # entra al cierre del minuto 0 (el pago del 0 no cuenta), sale en el 1440: pagos 480, 960 y 1440
    solo, par, f = t57.netos(m, np.array([0]), np.array([1440]))
    assert isclose(f[0], 5.0)
    assert isclose(solo[0], 5 - 100 - C.COSTE)  # el perpetuo subio 1 %: el corto pierde 100 pb
    assert isclose(par[0], 5 + 150 - 100 - 33)  # el contado subio 1,5 %


def test_f8_con_el_intervalo_de_verdad(monkeypatch, tmp_path):
    (tmp_path / "base").mkdir()
    pd.DataFrame({"bolsa": "bybit", "i": [0, 480, 720, 1440], "tasa": [0.0001, 0.0001, 0.0001, 0.0002]}).to_parquet(tmp_path / "base" / "X_pagos.parquet")
    monkeypatch.setattr("base.SALIDA", tmp_path)
    p = C.pagos_de("X", "bybit")
    assert np.isnan(p["f8"][0]) and isclose(p["f8"][1], 0.0001) and isclose(p["f8"][2], 0.0002)  # cada 4 h: vale el doble por 8 h
    assert np.isnan(p["f8"][3])  # 12 h desde el anterior: falta un pago, no se inventa


def test_extremos_no_miran_adelante():
    rng = np.random.default_rng(3)
    f = 1e-4 + 1e-4 * rng.standard_normal(1200)
    a = t57.marca_extremos(pagos(f))
    for t in rng.integers(200, 1200, 20):
        b = t57.marca_extremos(pagos(f[:t]))
        pd.testing.assert_frame_equal(a.iloc[:t], b)
