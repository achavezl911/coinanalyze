"""R1, nada mira adelante: se corta el dato en T, se recalcula y todo aviso hasta T tiene que salir IGUAL. 20 T al azar por familia.

Lee la base ya construida (scripts/base.py). Los cortes caen en 2023-06..2025-06, donde existen todas las familias.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import comun as C  # noqa: E402
import empuje as E  # noqa: E402
import eq  # noqa: E402
import f as F  # noqa: E402
import g as G  # noqa: E402
import zonas as Z  # noqa: E402

if not (C.SALIDA / "base/BTC_c.npy").exists():
    pytest.skip("falta la base (scripts/base.py)", allow_module_level=True)
CORTES = np.sort(np.random.default_rng(32052).integers(C.a_minuto("2023-06-01"), C.a_minuto("2025-06-30"), 20))


def _iguales(a, b):
    a, b = np.asarray(a), np.asarray(b)
    if a.dtype.kind in "fc":
        np.testing.assert_allclose(a, b, rtol=1e-6, atol=1e-6, equal_nan=True)
    else:
        assert (a == b).all()


def test_indicador_quien_empuja():
    z, sig = E.prepara("BTC")
    for t in CORTES:
        e = np.arange((t - 5 * 1440) // 60 * 60, t + 1, 60)
        entero = E.indicador(z, sig, e)
        zc, sc = E.prepara("BTC", int(t))
        # la serie cortada solo se necesita desde 10 dias antes: el indicador no mira mas atras (las velas de 5 min van ancladas)
        a = int(e[0] // 1440 * 1440 - 10 * 1440)
        corto = E.indicador({k: x[a:] for k, x in zc.items()}, sc[a // 1440:], e - a)
        assert (entero["estado"] == corto["estado"]).all()
        _iguales(entero["X"], corto["X"])


def test_empujones_de_compra():
    z = E.series("SOL")
    k, _v = eq.empujones(z)
    for t in CORTES:
        kc, _v = eq.empujones(E.series("SOL", int(t)))
        _iguales(k[(k + 1) * 5 <= t], kc)


def test_extremos_del_ratio_de_cuentas():
    e, x, alto = eq.cuentas("BTC")
    for t in CORTES:
        ec, xc, altoc = eq.cuentas("BTC", int(t))
        n = len(ec)
        assert ec[-1] <= t < ec[-1] + 1440
        _iguales(x[:n], xc)
        _iguales(alto[:n], altoc)


def test_estado_del_libro_publico():
    d = F.fotos()
    a = F.estados(d, "1", C.a_minuto("2025-07-01"))
    for t in CORTES:
        c = F.estados(F.fotos(int(t)), "1", int(t))
        q = a[a["e"] <= t]
        for k in ("I", "compras", "ventas", "listo"):
            _iguales(q[k], c[k])


def test_zonas_estimadas(monkeypatch):
    """GC: las zonas de cada hora hasta T con el dato cortado en T. Se arranca 20 dias antes en los dos (el mapa olvida a los 7)."""
    entera = C.carga

    def desde(a):
        def carga(s, series, hasta=None):
            b = entera(s, series, hasta)
            for x in b.values():
                x[: a] = np.nan
            return b
        return carga
    for t in CORTES:
        a = int(t) // 1440 * 1440 - 20 * 1440
        monkeypatch.setattr(Z, "carga", desde(a))
        todo = Z.zonas_gc("BTC", int(t) + 3 * 1440)
        corto = Z.zonas_gc("BTC", int(t))
        todo = todo[todo["e"] <= t].reset_index(drop=True)
        assert len(corto) > 400 and corto["e"].iloc[-1] <= t
        pd.testing.assert_frame_equal(todo, corto, check_exact=False, rtol=1e-6)


def test_zonas_de_las_rutas():
    """GA y GB: las liquidaciones de T en adelante no cambian ninguna zona de T."""
    ev = G.eventos("BTC")["propia"]
    c = C.carga("BTC", ["c"])["c"]
    a = np.random.default_rng(1)
    for t in a.integers(C.a_minuto("2026-11-10"), C.a_minuto("2026-12-15"), 20) // 60 * 60:
        e = np.arange(t - 600, t + 1, 60)
        for regla in ("GA", "GB"):
            todo = G.zonas_de(regla, "BTC", e, ev, c)
            corto = G.zonas_de(regla, "BTC", e, ev[ev["t"] < (C.ORIGEN.value / 1e6 + t * 60_000)], np.where(np.arange(len(c)) < t, c, np.nan))
            for x, y in zip(todo, corto, strict=True):
                _iguales(x, y)
