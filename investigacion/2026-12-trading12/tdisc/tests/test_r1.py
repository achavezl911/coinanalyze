"""R1 · nada mira al futuro: con los datos cortados en T, los avisos hasta T son identicos a los de la serie entera. 20 T al azar por familia."""
from __future__ import annotations

import cambios as K
import comun as C
import numpy as np
import pandas as pd
import pytest
import t53

pytestmark = pytest.mark.skipif(not (C.SALIDA / "base" / "BTC_c.npy").exists(), reason="pide la base de scripts/base.py")
TES = np.sort(np.random.default_rng(C.SEMILLA).integers(C.a_minuto("2022-03-01"), C.a_minuto("2025-06-30"), 20))


@pytest.fixture(scope="module")
def enteros():
    return {s: K.todos(s) for s in C.ACTIVOS}


@pytest.mark.parametrize("k", range(20))
def test_avisos_de_t52_iguales_al_cortar(enteros, k):
    s, t = C.ACTIVOS[k % 3], int(TES[k])
    corto = K.todos(s, t)
    for clase, d in enteros[s].items():
        if clase == "_rangos":
            a, b = d[d["nace"] <= t].copy(), corto[clase]
            a.loc[a["muere"] > t, ["muere", "rompe"]] = [-1, 0]
            pd.testing.assert_frame_equal(a.reset_index(drop=True), b)
            continue
        a = d[d["e"] <= t].reset_index(drop=True)
        assert len(a) > 0, clase
        pd.testing.assert_frame_equal(a, corto[clase])


@pytest.mark.parametrize("clase", K.CLASES)
def test_el_aviso_ya_se_podia_dar_en_su_minuto(enteros, clase):
    """El corte mas exigente: T = la hora del propio aviso. Un T al azar casi nunca cae junto a un aviso y no veria uno fechado antes de tiempo."""
    rng = np.random.default_rng(C.SEMILLA + 2)
    for s in C.ACTIVOS:
        d = enteros[s][clase]
        w = d[(d["e"] > C.a_minuto("2022-01-01")) & (d["e"] < C.a_minuto("2025-06-30"))]
        for t in rng.choice(w["e"].to_numpy(), 2, replace=False):
            corto = K.todos(s, int(t), [clase])[clase]
            pd.testing.assert_frame_equal(d[d["e"] <= t].reset_index(drop=True), corto)
            assert corto["e"].iloc[-1] == t


def test_marcas_de_t53_iguales_al_cortar():
    """Minimos de 24 h, quien empuja, sigma, tercil, perfil horario, zona del perfil y cascada: lo que decide en T no cambia al cortar en T."""
    for k, t in enumerate(TES):
        s, t = C.ACTIVOS[k % 3], int(t)
        largo, corto = C.Precio(s), C.Precio(s, t)
        e = np.arange(t // 60 * 60 - 60 * 800, t + 1, 60)
        m = t53.minimos_de_24h(largo)
        assert np.array_equal(m[m <= t], t53.minimos_de_24h(corto))
        assert np.array_equal(C.sigma_en(largo.sig, e, 60), C.sigma_en(corto.sig, e, 60))
        assert np.array_equal(C.tercil(largo.sig, e), C.tercil(corto.sig, e))
        pd.testing.assert_frame_equal(t53.empuje(s, e), t53.empuje(s, e, hasta=t))
        d = t // 1440
        a, b = t53.perfil_horario(largo.b["c"]), t53.perfil_horario(corto.b["c"])
        assert np.array_equal(a[: d + 1], b[: d + 1], equal_nan=True)
        w = e[e < t][-5:]
        va, vb = C.carga(s, ["v"])["v"], C.carga(s, ["v"], t)["v"]
        sig = C.sigma_en(largo.sig, w, 1440)
        assert np.array_equal(t53.franjas(largo, va, w, sig), t53.franjas(corto, vb, w, sig))
        ca, cb = t53.cascadas(C.carga(s, ["oi"])["oi"]), t53.cascadas(C.carga(s, ["oi"], t)["oi"])
        assert np.array_equal(ca[: len(cb)], cb, equal_nan=True)
