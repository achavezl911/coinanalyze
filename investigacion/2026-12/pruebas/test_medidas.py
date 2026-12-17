"""Pruebas de las funciones de medida con casos fabricados (primer toque con empate, sigma al entrar, bootstrap con
semilla, lectura de zips). Corre con /opt/investigacion/venv/bin/python -m pytest investigacion/2026-12/pruebas."""
import os
import sys
import zipfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import lib_medidas as lm  # noqa: E402
import t46  # noqa: E402


def test_primer_toque_tp_sl_vencimiento_y_empate():
    hi = np.array([100.5, 101.2, 100.0])
    lo = np.array([99.8, 100.1, 98.0])
    assert lm.primer_toque(hi, lo, 101.0, 99.0, 1) == ("TP", 1, False)
    assert lm.primer_toque(hi, lo, 102.0, 99.0, 1) == ("SL", 2, False)
    assert lm.primer_toque(hi, lo, 102.0, 97.0, 1) == ("VEN", 2, False)
    # las dos barreras en la misma vela: SL y marcado ambiguo (R5)
    assert lm.primer_toque(np.array([101.5]), np.array([98.5]), 101.0, 99.0, 1) == ("SL", 0, True)
    # corto: TP abajo, SL arriba
    assert lm.primer_toque(hi, lo, 99.9, 101.0, -1) == ("TP", 0, False)
    assert lm.primer_toque(hi, lo, 97.0, 101.0, -1) == ("SL", 1, False)


def test_toque_vectorizado_igual_que_el_escalar_y_hueco_en_el_stop():
    rng = np.random.default_rng(1)
    n, m = 400, 30
    pasos = rng.normal(0, 0.004, (n, m))
    C = 100 * np.exp(np.cumsum(pasos, axis=1))
    O = np.concatenate([np.full((n, 1), 100.0), C[:, :-1]], axis=1)
    H = np.maximum(O, C) * (1 + np.abs(rng.normal(0, 0.002, (n, m))))
    L = np.minimum(O, C) * (1 - np.abs(rng.normal(0, 0.002, (n, m))))
    ent = O[:, 0]
    H[::25, 0], L[::25, 0] = 103.0, 97.0      # velas fabricadas que tocan las dos barreras a la vez (empates)
    for lado in (1, -1):
        tp = ent * (1 + lado * 0.01)
        sl = ent * (1 - lado * 0.005)
        ret, ret_b, cod, amb, i_sal = t46._toque(O, H, L, C, ent, tp, sl, lado)
        for j in range(n):
            r, i, a = lm.primer_toque(H[j], L[j], tp[j], sl[j], lado)
            assert {"VEN": 0, "TP": 1, "SL": 2}[r] == cod[j] and i == i_sal[j] and a == amb[j]
        assert amb.sum() > 0 and np.all(ret_b[amb] > 0) and np.all(ret[amb] < 0)
    # hueco: la vela abre por debajo del stop de un largo -> se sale a la apertura, no al stop
    O = np.array([[100.0, 98.0]]); H = np.array([[100.2, 98.5]]); L = np.array([[99.8, 97.5]]); C = np.array([[100.0, 98.2]])
    ret, _, cod, _, _ = t46._toque(O, H, L, C, np.array([100.0]), np.array([101.0]), np.array([99.5]), 1)
    assert cod[0] == 2 and abs(ret[0] - (-0.02)) < 1e-12


def test_sigma_al_entrar_no_mira_el_futuro():
    rng = np.random.default_rng(2)
    n = 520
    L = np.cumsum(rng.normal(0, 0.1, n)) * 0.3 + rng.normal(0, 0.5, n) - 7
    dias = np.arange(19000, 19000 + n)
    a = lm.har_expansivo(L, dias)
    i = 450
    L2 = L.copy()
    L2[i:] += 3.0          # se cambia el dia i y todo lo posterior
    b = lm.har_expansivo(L2, dias)
    assert np.isfinite(a["har"][i])
    assert np.allclose(a["har"][: i + 1], b["har"][: i + 1], equal_nan=True)   # la prevision del dia i no cambia
    assert not np.isclose(a["har"][i + 1], b["har"][i + 1])
    assert np.isnan(a["har"][: 30 + 365]).all() and np.isfinite(a["har"][30 + 365])
    # horizonte 3: la primera prevision espera 2 dias mas (purga) y el objetivo es ln de la media de 3 dias
    c = lm.har_expansivo(L, dias, horizonte=3)
    assert np.isnan(c["har"][30 + 365 + 1]) and np.isfinite(c["har"][30 + 365 + 2])
    assert np.isclose(c["objetivo"][100], np.log(np.exp(L[100:103]).mean()))
    c2 = lm.har_expansivo(L2, dias, horizonte=3)
    assert np.allclose(c["har"][: i + 1], c2["har"][: i + 1], equal_nan=True)


def test_rv_diaria_excluye_el_retorno_que_cruza_un_hueco():
    t = np.arange(0, 3 * lm.DIA, 300)
    c = 100 * np.exp(np.cumsum(np.full(len(t), 0.001)))
    dias, rv, n = lm.rv_diaria(t, c)
    assert list(dias) == [0, 1, 2] and list(n) == [287, 288, 288] and np.isclose(rv[1], 288 * 1e-6)
    quita = (t >= lm.DIA + 3000) & (t < lm.DIA + 6000)
    dias, rv, n = lm.rv_diaria(t[~quita], c[~quita])
    assert n[1] == 288 - 11 and np.isclose(rv[1], (288 - 11) * 1e-6)


def test_bootstrap_con_semilla_es_reproducible_y_pareado():
    rng = np.random.default_rng(3)
    a = rng.normal(0, 1, 600)
    b = a + 0.2 + rng.normal(0, 0.01, 600)
    bloques = np.repeat(np.arange(30), 20)
    f = lambda i: np.array([b[i].mean() - a[i].mean(), a[i].mean()])  # noqa: E731
    base1, r1 = lm.bootstrap_bloques(bloques, f, n=500)
    base2, r2 = lm.bootstrap_bloques(bloques, f, n=500)
    assert np.array_equal(r1, r2) and np.allclose(base1, base2)
    _, r3 = lm.bootstrap_bloques(bloques, f, n=500, semilla=1)
    assert not np.array_equal(r1, r3)
    lo, hi = lm.ic95(r1)
    assert 0.19 < lo[0] < 0.2 < hi[0] < 0.21        # pareado: el IC de la diferencia es estrecho
    assert hi[1] - lo[1] > 0.05                      # el de la media sola no
    assert lm.p_bilateral(r1)[0] < 0.01 and lm.p_bilateral(r1)[1] > 0.05


def test_holm_y_cola():
    assert np.allclose(lm.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])
    x = np.arange(100.0)
    assert lm.es_cola(x, 0.05) == 2.0 and np.isnan(lm.es_cola([np.nan]))
    assert np.isclose(lm.qlike(2.0, 2.0), 0.0) and lm.qlike(2.0, 1.0) > lm.qlike(2.0, 4.0)


def test_lee_klines_con_y_sin_cabecera_ms_y_us(tmp_path):
    cab = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore\n"
    def fila(t, p):
        return f"{t},{p},{p + 1},{p - 1},{p + 0.5},10,{t + 59999},1000,5,4,400,0\n"
    with zipfile.ZipFile(tmp_path / "XXXUSDT-1m-2024-01.zip", "w") as z:
        z.writestr("XXXUSDT-1m-2024-01.csv", fila(1704067200000, 100) + fila(1704067260000, 101))
    with zipfile.ZipFile(tmp_path / "XXXUSDT-1m-2024-02-01.zip", "w") as z:
        z.writestr("XXXUSDT-1m-2024-02-01.csv", cab + fila(1706745600000000, 200) + fila(1704067260000, 999))
    with zipfile.ZipFile(tmp_path / "XXXUSDT-fundingRate-2024-01.zip", "w") as z:
        z.writestr("f.csv", "calc_time,funding_interval_hours,last_funding_rate\n1704067200003,8,0.0001\n1704096000000,8,-0.0002\n")
    k = lm.lee_klines(str(tmp_path), "XXXUSDT")
    assert list(k["t"]) == [1704067200, 1704067260, 1706745600] and k["duplicados"] == 1
    assert list(k["c"]) == [100.5, 101.5, 200.5] and list(k["tb"]) == [4, 4, 4]
    f = lm.lee_funding(str(tmp_path), "XXXUSDT")
    assert list(f["t"]) == [1704067200, 1704096000] and np.allclose(f["tasa"], [0.0001, -0.0002])


def test_simula_fijo_y_escalado_coinciden_cuando_sigma_es_la_mediana_y_funding_ausente_no_vale_cero():
    # 3 anos de velas de 1 min sinteticas con volatilidad constante: el escalado y el fijo ponen casi las mismas barreras
    rng = np.random.default_rng(4)
    n = 3 * 366 * 1440
    t = 1577836800 + 60 * np.arange(n)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.0005, n)))
    o = np.concatenate([[100.0], c[:-1]])
    k = {"t": t, "o": o, "h": np.maximum(o, c) * 1.0001, "l": np.minimum(o, c) * 0.9999, "c": c}
    sig = t46.sigma_diaria(k)
    fund = {"t": np.arange(t[0], t[0] + 400 * 86400, 28800), "horas": np.full(1200, 8.0), "tasa": np.full(1200, 0.0001)}
    r = t46.simula(k, fund, sig, 24, 2.0, 1.0, control=None)
    assert r["ventanas_validas"] > 300 and len(r["lado"]) == 2 * r["ventanas_validas"]
    assert np.mean(r["cod_fijo"] == r["cod_esc"]) > 0.9
    assert np.isnan(r["neto1000_fijo"]).all()          # las entradas evaluables caen fuera de la cobertura de funding
    assert np.isfinite(r["bruto_fijo"]).all()
    largo = r["lado"] == 1
    assert np.allclose(r["mae"][largo], -r["mfe"][~largo])
