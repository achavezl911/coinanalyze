"""Cada medida contra un caso hecho a mano. Correr con scripts/py.sh -m pytest (ver scripts/COMANDOS.sh)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import comun as C  # noqa: E402
import e2  # noqa: E402
import empuje as E  # noqa: E402
import g as G  # noqa: E402
import vara as V  # noqa: E402
import zonas as Z  # noqa: E402


def _sumas(r, f, s):
    return E.productos(*(np.asarray(x, float) for x in (r, f, s))).sum(0)


def test_reparto_sin_solape():
    # F y S sin relacion y r = 2F + S: F explica 4/5 y S 1/5
    f, s = [1, 1, -1, -1], [1, -1, 1, -1]
    q = E.reparto(_sumas([3, 1, -1, -3], f, s))
    assert (q["r2f"], q["r2s"], q["r2"]) == pytest.approx((0.8, 0.2, 1.0))
    assert q["parte"] == pytest.approx(80)
    assert (q["lf"], q["ls"]) == pytest.approx((2, 1))


def test_reparto_con_solape():
    # correlaciones r-F 0,6; r-S 0,4; F-S 0,5 -> R2 = (0,36 + 0,16 - 2*0,6*0,4*0,5) / 0,75 = 0,37333; futuros (0,36 + 0,37333 - 0,16)/2/0,37333
    m = np.array([1, 0, 0, 0, 1, 1, 1, 0.6, 0.4, 0.5])
    q = E.reparto(m)
    assert q["r2"] == pytest.approx(0.28 / 0.75)
    assert q["parte"] == pytest.approx(100 * (0.36 + 0.28 / 0.75 - 0.16) / 2 / (0.28 / 0.75))
    assert E.reparto(m[E.INTERCAMBIO])["parte"] == pytest.approx(100 - q["parte"])


def _z(n, f, s, r):
    p = np.cumsum(np.nan_to_num(r))
    return {"p": p, "r": r, "F": f, "S": s, "ok": np.isfinite(r + f + s)}


def test_indicador_nombra_a_quien_empuja_y_calla_si_no():
    a = np.random.default_rng(1)
    n = 9 * 1440
    f, s = a.normal(size=n), a.normal(size=n)
    sig = np.full(10, 0.02)
    e = np.array([n])
    f[-60:] += 0.5
    d = E.indicador(_z(n, f, s, (1e-3 * f + 1e-5 * s)), sig, e)
    assert d["estado"][0] == "futuros" and d["X"][0] > 95
    s2 = s.copy()
    s2[-60:] += 0.5
    d = E.indicador(_z(n, f - 0.5 * (np.arange(n) >= n - 60), s2, (1e-5 * f + 1e-3 * s2)), sig, e)
    assert d["estado"][0] == "spot"
    r = 1e-3 * f
    r[-10:] = np.nan  # faltan 10 de 60 minutos
    assert E.indicador(_z(n, f, s, r), sig, e)["estado"][0] == "sin dato"
    r = 1e-3 * f
    r[-60:] -= r[-60:].mean()  # el precio acaba donde empezo
    assert E.indicador(_z(n, f, s, r), sig, e)["estado"][0] == "sin empuje"
    r = a.normal(size=n) * 1e-3 + 2e-4  # el precio se mueve sin relacion con los flujos
    assert E.indicador(_z(n, f, s, r), sig, e)["estado"][0] == "no se explica"


def test_velas():
    r = np.arange(10.0)
    z = {"p": np.cumsum(r), "r": r, "F": np.ones(10), "S": np.arange(10.0), "ok": np.ones(10, bool)}
    v = E.velas(z, 5)
    assert v["F"].tolist() == [5, 5] and v["S"].tolist() == [10, 35] and v["r"][1] == 5 + 6 + 7 + 8 + 9
    z["ok"][7] = False
    assert not E.velas(z, 5)["ok"][1]


def test_descubrimiento_si_el_contado_copia_al_futuro_un_segundo_despues():
    a = np.random.default_rng(2)
    pf = np.exp(np.cumsum(a.normal(size=20_000)) * 1e-5 + 10)
    ps = np.r_[pf[0], pf[:-1]] * np.exp(a.normal(size=20_000) * 1e-6)
    d = e2.un_dia(pf, ps, a.normal(size=20_000), a.normal(size=20_000), 5)
    assert d["componentes"] > 90 and d["informacion"] > 90


def _b(o, h, low, c, fund=None):
    return {"o": np.array(o, float), "h": np.array(h, float), "l": np.array(low, float), "c": np.array(c, float), "fund": np.zeros(len(o)) if fund is None else np.array(fund, float)}


def test_posiciones_a_mano():
    b = _b([100, 100, 101, 97], [100.5, 102.5, 101, 97], [99.5, 99.5, 96, 96], [100, 101, 97, 97])
    r = C.posiciones(b, [0], 1, 0.02, 0.03, 3)
    assert r["res"][0] == 1 and r["pb"][0] == pytest.approx(200) and r["sal"][0] == 1
    r = C.posiciones(b, [0], 1, 0.05, 0.03, 3)  # el minuto 2 abre a 101 y baja a 96: stop en 97
    assert r["res"][0] == -1 and r["pb"][0] == pytest.approx(-300)
    b = _b([100, 100], [103, 100], [96, 100], [100, 100])
    assert C.posiciones(b, [0], 1, 0.02, 0.03, 2)["res"][0] == -1  # objetivo y stop en el mismo minuto = stop
    b = _b([100, 90, 90], [100, 90, 90], [100, 90, 90], [100, 90, 90])
    assert C.posiciones(b, [0], 1, 0.02, 0.03, 3)["pb"][0] == pytest.approx(-1000)  # abre mas alla del stop


def test_ruta_de_produccion_a_mano():
    # precio 10.000, cubo de 10: 10.004 y 9.996 caen en el de 10.000; 10.020 en el suyo
    c, paso = Z.ruta_ga(np.array([10_004, 9_996, 10_020, 9_940.0]), np.array([5, 7, 20, 1.0]), 10_000, 2)
    assert paso == 10 and c.tolist() == [10_020, 10_000]


def test_dentro_no_cuenta_dos_veces():
    z = np.array([[0.01, 0.002], [0.011, 0.002], [-0.02, 0.001]])
    assert G.dentro(np.array([0.0105, 0.05, -0.02]), np.array([30, 50, 20.0]), z) == pytest.approx(0.5)


def test_mapa_estimado_a_mano():
    m = Z.MapaGC(np.log(80), np.log(120))
    m.paso(0, 400.0, 1000.0, 100.0, 99.9, 100.1)  # +400 contratos a 100: 100 por apalancamiento y lado
    ln = (np.arange(m.nb) + m.k0 + 0.5) * Z.CUBO
    abajo, arriba = np.exp(ln[m.d[0].sum(0) > 0]), np.exp(ln[m.d[1].sum(0) > 0])
    assert abajo == pytest.approx([90.5, 96.5, 98.5, 99.5], abs=0.1) and arriba == pytest.approx([100.5, 101.5, 103.5, 109.5], abs=0.1)
    (ab, peso, parte, edad, ap), (ar, *_r) = m.zona(12, 100.0)
    assert peso == pytest.approx(100) and edad == pytest.approx(1.0) and ap in (25, 50, 100)
    m.paso(1, -140.0, 1400.0, 100.0, 98.3, 100.1)  # el OI baja un 10 % y el precio baja a 98,3: saltan los largos de 50x y 100x
    (ab, peso, parte, edad, ap), (ar, *_r) = m.zona(12, 100.0)
    assert ab == pytest.approx(-0.035, abs=0.0016) and peso == pytest.approx(90) and ap == 25 and parte == pytest.approx(1)
    assert m.d[1].sum() * m.g == pytest.approx(360)
    m.paso(Z.CADUCA, 0.0, 1.0, 100.0, 99.9, 100.1)  # a los 7 dias la apertura caduca
    assert m.d.sum() == pytest.approx(0) and np.abs(m.t).sum() == pytest.approx(0)


def test_media_y_holm():
    r = V.media([1, 2, 3.0], [0, 1, 1], np.arange(3))
    assert r["n"] == 3 and r["x"] == 2
    assert V.holm([0.01, 0.04, 0.03, np.nan]).tolist()[:3] == pytest.approx([0.03, 0.06, 0.06])


def test_contra_estratos_a_mano():
    # estrato 1: 10 contra media 4; estrato 2: 0 contra 2 -> media de diferencias por caso (6 - 2) / 2 = 2
    r = V.contra_estratos([10, 0], [0, 1], [1, 2], [3, 5, 2], [0, 1, 1], [1, 1, 2], np.arange(2))
    assert r["x"] == pytest.approx(2)
