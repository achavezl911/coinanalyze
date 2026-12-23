"""R1: basura en TODO lo que hay desde T y lo que se sabia hasta T no se mueve. 20 T al azar por familia, con el codigo del estudio tal como lo corre rep1.

No se corta la serie: se ensucia (precios, flujos, OI, ratio y funding al azar), que es mas duro, porque un NaN se puede tapar y la basura no.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import rep  # noqa: E402

# isort: split
import comun as C  # noqa: E402
import e as EE  # noqa: E402
import empuje as E  # noqa: E402
import eq  # noqa: E402

if not (C.SALIDA / "base/SOL_c.npy").exists():
    pytest.skip("falta la base (scripts/cinta.py)", allow_module_level=True)
rep.instala()
AZAR = np.random.default_rng(32052)
CORTES = np.sort(AZAR.integers(C.a_minuto("2023-02-01"), C.a_minuto("2025-06-30"), 20))
CARGA_C, CARGA_EQ = C.carga, eq.carga  # la segunda ya lleva el OI de la fila que cierra


def _sucio(x: np.ndarray, t: int, k: str) -> np.ndarray:
    a = np.random.default_rng(t)
    n = len(x) - t
    x[t:] = a.normal(0, 1e7, n) if k.startswith("d_") else a.normal(0, 0.01, n) if k == "fund" else np.exp(a.normal(3, 3, n))
    return x


@pytest.fixture
def basura(monkeypatch):
    def pon(t):
        def carga(s, series, hasta=None):
            return {k: _sucio(x, t, k) for k, x in CARGA_C(s, series, hasta).items()}

        def carga_eq(s, series, hasta=None):
            """Se ensucia la base y DESPUES se corre el OI, en el orden en que pasa de verdad."""
            b = carga(s, series, hasta)
            if "oi" in b and rep.BRAZO != "foto":  # con REP_BRAZO=foto se lee como antes y test_q3 tiene que CAER: asi se sabe que muerde
                b["oi"] = np.r_[np.full(5, np.nan), b["oi"][:-5]]
            return b
        for m in (C, E):
            monkeypatch.setattr(m, "carga", carga)
        monkeypatch.setattr(eq, "carga", carga_eq)

    def quita():
        monkeypatch.setattr(C, "carga", CARGA_C)
        monkeypatch.setattr(E, "carga", CARGA_C)
        monkeypatch.setattr(eq, "carga", CARGA_EQ)
    return pon, quita


def _tramo(monkeypatch, t: int) -> None:
    """El ajuste acaba en T: la cifra entera de una familia no puede leer nada de T en adelante."""
    monkeypatch.setitem(C.TRAMOS, "ajuste", ("2020-01-01", str(C.a_fecha([t])[0].tz_localize(None))))


def test_e5_y_q4_indicador_y_cambio_de_lider(basura):
    pon, quita = basura
    limpio = {s: E.prepara(s) for s in ("ETH",)}
    for t in CORTES:
        e = np.arange((t - 5 * 1440) // 60 * 60, t + 1, 60)
        a = int(e[0] // 1440 * 1440 - 10 * 1440)  # no mira mas atras de 7 dias; asi no se recorre la serie entera 20 veces
        pon(int(t))
        z, sig = E.prepara("ETH")
        quita()
        salen = []
        for zz, ss in (limpio["ETH"], (z, sig)):
            salen.append(E.indicador({k: x[a: t + 1440] for k, x in zz.items()}, ss[a // 1440:], e - a))
        assert (salen[0]["estado"] == salen[1]["estado"]).all()
        np.testing.assert_allclose(salen[0]["X"], salen[1]["X"], rtol=1e-9, equal_nan=True)
        assert (E.lider(salen[0]["estado"].to_numpy()) == E.lider(salen[1]["estado"].to_numpy())).all()


def test_e1_e3_e4_sumas_del_tramo(basura, monkeypatch):
    pon, quita = basura
    entero = E.series("BTC")
    for t in CORTES:
        _tramo(monkeypatch, int(t))
        pon(int(t))
        sucio = E.series("BTC")
        quita()
        for m in (5, 60, 240):
            x, y = (EE.por_semana(E.velas(z, m), m, "ajuste") for z in (entero, sucio))
            np.testing.assert_allclose(x, y, rtol=1e-9, atol=1e-9)


def test_q2_empujones(basura):
    pon, quita = basura
    k, _v = eq.empujones(E.series("SOL"))
    for t in CORTES:
        pon(int(t))
        s, _v = eq.empujones(E.series("SOL"))
        quita()
        assert (k[(k + 1) * 5 <= t] == s[(s + 1) * 5 <= t]).all()


def test_q5_cuentas(basura):
    pon, quita = basura
    e, x, alto = eq.cuentas("BTC")
    for t in CORTES:
        pon(int(t))
        _e, y, alto2 = eq.cuentas("BTC")
        quita()
        q = e <= t
        np.testing.assert_array_equal(x[q], y[q])
        np.testing.assert_array_equal(alto[q], alto2[q])


def _q3(monkeypatch, t: int):
    _tramo(monkeypatch, t)
    monkeypatch.setattr(eq, "T", ["ajuste"])
    monkeypatch.setattr(eq, "TABLAS", rep.DATOS / "tmp")
    (rep.DATOS / "tmp").mkdir(exist_ok=True)
    eq.FILAS.clear()
    eq.q3()
    return eq.FILAS.pop()


def test_q3_oi_que_cierra(basura, monkeypatch):
    """La cifra entera de Q3 con el tramo acabado en T en punto: la ultima hora cierra justo en T y no lee nada de T en adelante."""
    pon, quita = basura
    for t in CORTES // 60 * 60:
        x = _q3(monkeypatch, int(t))
        pon(int(t))
        y = _q3(monkeypatch, int(t))
        quita()
        assert x == y


def test_q3_como_se_leia_antes_si_miraba_cinco_minutos_adelante():
    """La linea del estudio (`oi[e + 64]`) sin el arreglo lee una fila posterior al cierre de la hora; con el arreglo, la que cierra."""
    fila = np.arange(C.N, dtype=float)
    e = 600
    assert fila[e + 64] == e + 64 > e + 59  # antes: se sabe en e + 65
    corrida = np.r_[np.full(5, np.nan), fila[:-5]]
    assert corrida[e + 64] == e + 59 and corrida[e + 4] == e - 1  # ahora: se saben en e + 60 y en e
