"""R1: nada mira al futuro. Se corta la serie en T, se recalcula todo y cada aviso con hora <= T tiene que ser identico.

20 cortes al azar por familia, sobre los datos de verdad. Se salta solo si la rejilla no esta construida.
"""
import os

import numpy as np
import pytest
from avisos import Vista, beta7, cae_por_futuros, cascada, mueve15, rafaga, salto_btc, subida
from lib import DATOS, N, carga

COLS = ("c", "h", "l", "oi", "pv", "pc")
CORTES = np.sort(np.random.default_rng(32052).integers(400 * 1440, N, 20))
pytestmark = pytest.mark.skipif(not os.path.exists(f"{DATOS}/m1_BTC.npz"), reason="sin rejilla de 1 minuto")


@pytest.fixture(scope="module")
def z():
    return {s: carga(s, *COLS) for s in ("BTC", "ETH", "SOL")}


def corta(z, t):
    return {k: v[:t] for k, v in z.items()}


def saltos(z):
    b, y = Vista(z["BTC"]), Vista(z["ETH"])
    i, lado, obj = salto_btc(b, y)
    return i, np.stack([lado, obj], 1)


def completar(z):
    b, y = Vista(z["BTC"]), Vista(z["ETH"])
    i, zz = mueve15(b)
    return i, np.stack([zz, beta7(b, y)[i], y.rw(15)[i], np.sqrt(60 * y.var24[i])], 1)


def cascadas(z):
    b = Vista(z["BTC"])
    i, zz = mueve15(b, solo=-1)
    e, dx, p10 = cascada(b, i)
    return e, np.stack([i, zz, dx, p10], 1)


def rafagas(z):
    es, vale = rafaga(Vista(z["BTC"]))
    h = np.arange(es.size)
    return h * 60 + 60, np.stack([es, vale], 1).astype(float)


def subidas(z):
    i, zz, junta = subida(Vista(z["BTC"]), Vista(z["SOL"]))
    return i, np.stack([zz, junta], 1)


def terciles(z):
    t = Vista(z["BTC"]).tercil()
    i = np.arange(0, t.size, 7)
    return i, t[i].astype(float)[:, None]


@pytest.mark.parametrize("familia", [saltos, completar, cascadas, rafagas, subidas, terciles])
def test_corte_identico(z, familia):
    i, x = familia(z)
    vistos = 0
    for t in CORTES:
        j, y = familia({s: corta(q, t) for s, q in z.items()})
        a, b = i <= t, j <= t
        assert np.array_equal(i[a], j[b]), (familia.__name__, t)
        assert np.array_equal(x[a], y[b], equal_nan=True), (familia.__name__, t)
        vistos += a.sum()
    assert vistos > 100


def test_la_prueba_caza_una_fuga(z):
    """Un detector que mira 15 min adelante tiene que caer en esta misma prueba; si no, la prueba no vale."""
    def tramposo(q):
        i, zz = mueve15(Vista(q["BTC"]))
        c = q["BTC"]["c"]
        fin = np.minimum(i + 15, c.size - 1)
        return i, np.stack([zz, np.log(c[fin] / c[i - 1])], 1)

    i, x = tramposo(z)
    distintos = 0
    for t in [int(k) + 5 for k in i[1000:1020]]:  # cortes 5 min despues de un aviso
        j, y = tramposo({s: corta(q, t) for s, q in z.items()})
        distintos += not np.array_equal(x[i <= t], y[j <= t], equal_nan=True)
    assert distintos == 20


def test_corte_eventos(z):
    """Lectura a los 15 min, referencia de los eventos anteriores y ruptura del nivel previo."""
    from eventos_lib import EV, lectura_evento

    casos = [(tipo, int(t)) for tipo in ("CPI", "NFP", "FOMC", "VTO_MES") for t in EV[tipo] if 200 * 1440 < t < N - 1500]
    entero = {k: lectura_evento(z["BTC"], *k) for k in casos}
    n = 0
    for t in np.concatenate([CORTES, [c[1] + 15 for c in casos[::12]], [c[1] + 40 for c in casos[5::12]]]):
        for k in casos:
            if not t - 3000 < k[1] < t + 3000:
                continue
            corte = lectura_evento(corta(z["BTC"], t), *k)
            a = {q: v for q, v in entero[k].items() if v[0] <= t}
            b = {q: v for q, v in corte.items() if v[0] <= t}
            assert a == b, (k, t)
            n += len(a)
    assert n > 20


def test_corte_segundos():
    from c_correl import lleno, segundos_mes

    f, s = segundos_mes("2022-09", "futuros_BTC"), segundos_mes("2022-09", "spot_BTC")
    if f is None or s is None:
        pytest.skip("sin barras de segundo")
    i, fut = cae_por_futuros(lleno(f["p"]), lleno(s["p"]), f["d"])
    for t in np.random.default_rng(32052).integers(10_000, f["p"].size, 20):
        j, g = cae_por_futuros(lleno(f["p"][:t]), lleno(s["p"][:t]), f["d"][:t])
        assert np.array_equal(i[i <= t], j[j <= t])
        assert np.array_equal(fut[i <= t], g[j <= t])
