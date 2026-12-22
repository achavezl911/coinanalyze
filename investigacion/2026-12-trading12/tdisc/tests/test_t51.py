"""T51: toques de soporte, potencia y tiempo contra casos hechos a mano; y R1 de los toques y del contexto."""
from __future__ import annotations

import cambios as K
import comun as C
import numpy as np
import pandas as pd
import pytest
import t51


def test_toques_a_mano():
    # nivel 100, sigma 2 %: se arma en 101, toca en 100,2 y muere con un cierre por debajo de 99,5
    c = np.array([100.5, 101.2, 100.6, 100.1, 100.4, 101.1, 100.15, 99.4, 101.5, 100.0])
    b = {"c": c, "h": c, "l": c}
    t = t51.toques(b, pd.DataFrame({"nace": [0], "nivel": [100.0], "sig": [0.02]}))
    assert t.values.tolist() == [[0, 1, 4], [0, 2, 7]]  # el tercero no cuenta: el nivel murio en el minuto 7


def test_soporte_existe_cuando_se_confirma():
    v = np.r_[[105, 104, 103, 100, 103, 104, 105, 106]].repeat(240).astype(float)
    s = t51.soportes({"h": v, "l": v, "c": v}, np.full(3, 0.02))
    assert s["nivel"].tolist() == [100] and s["nace"].tolist() == [7 * 240]  # vela 3, confirmada al cerrar la 6


def test_potencia():
    # dos celdas con desviacion 100 y diferencia 50: 2 x 7,849 x 10.000 / 2.500 = 62,8
    assert t51.por_celda(50, 100, 100) == 63
    assert t51.por_celda(0, 1, 1) == np.inf


@pytest.mark.skipif(not (C.SALIDA / "base" / "BTC_c.npy").exists(), reason="pide la base de scripts/base.py")
def test_toques_y_contexto_no_miran_adelante():
    tes = np.sort(np.random.default_rng(C.SEMILLA + 1).integers(C.a_minuto("2022-03-01"), C.a_minuto("2025-06-30"), 20))
    for i, s in enumerate(C.ACTIVOS):
        largo = C.Precio(s)
        a = t51.toques(largo.b, t51.soportes(largo.b, largo.sig))
        ten = K.todos(s, clases=["tendencia_4h"])["tendencia_4h"]
        for t in tes[i::3]:
            corto = C.Precio(s, int(t))
            b = t51.toques(corto.b, t51.soportes(corto.b, corto.sig))
            pd.testing.assert_frame_equal(a[a["e"] <= t].reset_index(drop=True), b)
            u = int(a.loc[a["e"] <= t, "e"].max())  # y en el minuto del ultimo toque ya se sabia
            borde = C.Precio(s, u)
            pd.testing.assert_frame_equal(a[a["e"] <= u].reset_index(drop=True), t51.toques(borde.b, t51.soportes(borde.b, borde.sig)))
            tb = K.todos(s, int(t), ["tendencia_4h"])["tendencia_4h"]
            e = np.arange(t - 5000, t + 1, 60)
            assert np.array_equal(K.estado_en(ten, e), K.estado_en(tb, e))
