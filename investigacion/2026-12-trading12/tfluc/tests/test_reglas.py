"""Las definiciones que deciden una cifra, cada una con un caso hecho a mano: avisos, toques, controles y el filtro del tramo ya usado."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import comun as C  # noqa: E402
import empuje as E  # noqa: E402
import eq as Q  # noqa: E402
import f as F  # noqa: E402
import g as G  # noqa: E402
import gq as GQ  # noqa: E402
import r as R  # noqa: E402


def test_fuera_de_ajuste_y_seleccion_solo_se_guarda_lo_congelado(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "TABLAS", tmp_path)
    si = C.congelado().iloc[0]
    filas = [{"familia": si["familia"], "hipotesis": si["hipotesis"], "celda": si["celda"], "tramo": "usado", "efecto": 1.0},
             {"familia": "F1", "hipotesis": "direccion: a favor del lado cargado menos su hora", "celda": "BTC 1 % a 1 h", "tramo": "usado", "efecto": 9.0}]
    assert C.anota(filas, "x_usado.tsv")["efecto"].tolist() == [1.0]
    assert pd.read_csv(tmp_path / "x_usado.tsv", sep="\t")["efecto"].tolist() == [1.0]
    for f in filas:
        f["tramo"] = "seleccion"
    assert len(C.anota(filas, "x.tsv")) == 2


def test_empujon_es_tres_desviaciones_de_lo_anterior_y_sin_otro_en_media_hora():
    n = 2100
    a = np.random.default_rng(5).normal(size=n)
    a[:2016] *= 1 / a[:2016].std(ddof=1)
    a[2016:] = 0
    a[2016], a[2020], a[2030], a[2040] = 3.002, 50, 50, 2  # contandose a si misma, 2016 necesitaria 3,006
    z = {"p": np.zeros(n * 5), "r": np.zeros(n * 5), "F": np.repeat(a, 5) / 5, "S": np.zeros(n * 5), "ok": np.ones(n * 5, bool)}
    k, _v = Q.empujones(z)
    k = k[k >= 2016]
    # 2016 pasa contra las 2016 velas ANTERIORES; 2020 cae a 20 min; 2030 vuelve a valer; 2040 es poco
    assert k.tolist() == [2016, 2030]


def test_extremo_del_ratio_de_cuentas_contra_los_dias_previos(monkeypatch):
    d = np.r_[np.arange(1.0, 91), 81.15, 81.0]  # percentil 90 de 1..90 = 81,1; contando el propio 81,15 serian 81,15
    monkeypatch.setattr(Q, "carga", lambda s, col, hasta=None: {"rcta": np.repeat(d, 1440)})
    e, x, alto = Q.cuentas("BTC")
    assert e[0] == 1440 and x.tolist() == d.tolist()
    assert np.isnan(alto[:90]).all() and alto[90:].tolist() == [1, 0]


def test_estado_del_libro_se_mide_contra_los_30_dias_anteriores(monkeypatch):
    monkeypatch.setattr(F, "DESDE", 0)
    n = F.MES30 + 40
    x = np.tile([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9], n // 10 + 1)[:n] - 0.45
    x[F.MES30:] = 0.0
    x[F.MES30 + 20], x[F.MES30 + 25], x[F.MES30 + 38] = 0.44, 0.44, -0.46
    d = pd.DataFrame({"t": np.arange(n) * 300.0 - 5, "c1": 1 + x, "v1": 1 - x})
    e = F.estados(d, "1", (n - 1) * 5)
    assert e["listo"].to_numpy()[F.MES30:].all() and not e["listo"].to_numpy()[: int(0.8 * F.MES30)].any()
    q = e.iloc[F.MES30:].reset_index(drop=True)
    assert np.flatnonzero(q["compras"]).tolist() == [20]  # 0,44 pasa del percentil 90 (0,35); a los 25 min no es aviso nuevo
    assert np.flatnonzero(q["ventas"]).tolist() == [38]


def test_volatilidad_previa_no_incluye_el_minuto_siguiente():
    c = np.exp(np.r_[np.zeros(61), 0.01, np.full(60, 0.01)])
    v = R.vol60(c)
    assert np.isnan(v[59]) and v[60] == v[61] == 0  # el salto es del minuto 61: en el corte 61 todavia no se sabe
    assert v[62] == pytest.approx(0.01) and v[121] == pytest.approx(0.01) and v[122] == pytest.approx(0.0)


def test_adelanto_del_flujo_a_mano():
    a = np.random.default_rng(3)
    s = a.normal(size=50_000)
    f = np.r_[0, s[:-1]] + a.normal(size=50_000)  # futuros copia a contado un segundo despues
    assert R.cruzado(f, s) > 0.2 and R.cruzado(s, f) == pytest.approx(-R.cruzado(f, s))


def test_barajar_cambia_bloques_enteros_y_conserva_la_suma():
    n = 10 * 1440
    a = np.random.default_rng(4)
    z = {"p": np.zeros(n), "r": np.zeros(n), "F": a.normal(size=n) * 3, "S": a.normal(size=n), "ok": np.ones(n, bool)}
    real, bar = E.barajado(z, 5, np.random.default_rng(1))
    q = real["ok"]
    cambia = (bar["F"] == real["S"]) & (bar["S"] == real["F"])
    assert ((bar["F"] == real["F"]) | cambia)[q].all() and 0.45 < cambia[q].mean() < 0.55
    assert (cambia[q].reshape(-1, 5).min(1) == cambia[q].reshape(-1, 5).max(1)).all()
    assert real["F"][q].std() == pytest.approx(1, abs=0.05)  # entre su desviacion de los 7 dias anteriores


def test_fronteras_del_indicador():
    # F y S sin relacion, r = F + k S: por varianza 100 / (1 + k2), por empuje 100 / (1 + k) si los dos compran lo mismo de media
    n = 9 * 1440
    a = np.random.default_rng(6)

    def estado(k, mf=0.5, ms=0.5):
        f, s = a.normal(size=n), a.normal(size=n)
        f[-60:], s[-60:] = np.tile([1, 1, -1, -1], 15) + mf, np.tile([1, -1, 1, -1], 15) + ms
        r = 1e-3 * (f + k * s)
        d = E.indicador({"p": np.cumsum(r), "r": r, "F": f, "S": s, "ok": np.ones(n, bool)}, np.full(10, 0.02), np.array([n]))
        return d["estado"][0], round(d["X"][0], 1)

    assert estado(1.30) == ("los dos", 40.3) and estado(1.35) == ("spot", 39.0)
    assert estado(1 / 1.30) == ("los dos", 59.7) and estado(1 / 1.35) == ("futuros", 61.0)
    assert estado(1.0, 1.0, 0.1)[0] == "no se distingue"  # 50 % por varianza y 91 % por empuje


def test_la_vara_del_barajado_es_de_dias_anteriores():
    n = 10 * 1440
    a = np.random.default_rng(7)
    z = {"p": np.zeros(n), "r": np.zeros(n), "F": a.normal(size=n), "S": a.normal(size=n), "ok": np.ones(n, bool)}
    z["F"][8 * 1440: 9 * 1440] *= 100
    real, _bar = E.barajado(z, 5, np.random.default_rng(1))
    assert not real["ok"][: 7 * 1440].any() and real["ok"][7 * 1440:].all()
    assert real["F"][8 * 1440: 9 * 1440].std() == pytest.approx(100, rel=0.05)


def test_purga_al_final_de_cada_tramo():
    e = [C.a_minuto("2023-12-31 23:00")]
    assert (C.tramo_de(e, 60)[0], C.tramo_de(e, 61)[0]) == ("ajuste", "")
    assert C.tramo_de([C.a_minuto("2024-01-01")], 0)[0] == "seleccion"


def test_toque_alejamiento_y_segundo_barrido():
    n = 6 * 1440
    c = np.full(n, 100.0)
    c[100:130] = 102.0  # toca la zona de +2 %
    c[130:200] = 100.0  # se aleja 0,5 sigmas (sigma = 2 %)
    c[200:210] = 102.0  # segundo barrido
    b = {"h": c.copy(), "l": c.copy(), "c": c}
    d = GQ.recorrido(b, pd.DataFrame({"e": [10, 10, 215], "z": [0.02, 0.05, 0.02], "sig": [0.02, 0.02, 0.02]}))
    assert d[["t1", "t2", "t3"]].to_numpy().tolist() == [[100, 130, 200], [-1, -1, -1], [-1, -1, -1]]
    d = GQ.recorrido(b, pd.DataFrame({"e": [150], "z": [0.02], "sig": [0.02]}))
    assert d[["t1", "t2", "t3"]].to_numpy().tolist() == [[200, 210, 0]]  # se alejo y no volvio en 24 h


def test_trasplante_viene_de_otro_dia_y_se_escala_con_la_volatilidad():
    e = np.arange(0, 100 * 60, 60)
    zs = [np.array([[0.01 * (k + 1), 0.002]]) for k in range(100)]
    sig = np.linspace(0.01, 0.02, 100)
    t = G.trasplantes(50, e, zs, np.ones(100, int), sig, np.random.default_rng(1))
    k = np.array([np.flatnonzero(np.isclose(0.01 * (np.arange(100) + 1) * sig[50] / sig, z[0, 0]))[0] for z in t])
    assert len(t) == 20 and (np.abs(e[k] - e[50]) >= 1440).all() and all(z[0, 1] == 0.002 for z in t)


def test_salir_o_seguir_paga_la_misma_comision():
    n = 3 * 1440
    o = np.full(n, 100.0)
    o[600:] = 99.5
    b = {"o": o, "h": o.copy(), "l": o.copy(), "c": o.copy(), "fund": np.zeros(n)}
    sig = np.full(4, 0.02)
    casos, ctrl = Q.salir_o_seguir(b, np.array([240]), 1, sig, lambda e, sal: e + 180)
    assert casos["edad"].tolist() == [3] and casos["d"][0] == pytest.approx(50)  # salir a 100 en vez de acabar en 99,5
    assert set(ctrl["edad"]) == {1, 2}  # el control solo son entradas vivas y sin aviso todavia
