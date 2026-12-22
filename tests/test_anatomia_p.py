"""El p por desplazamiento cuenta solo los desplazamientos DEFINIDOS, y con menos de P_MIN_DEFINIDOS no hay p ni
veredicto (Z5-18). La funcion compartida, sin numpy; las celdas de la gestion y del estudio, con el."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ / "tests"))
import anatomia_comun as C  # noqa: E402

NAN, M = float("nan"), 20                          # M: con menos desplazamientos definidos no hay p


# ---------------------------------------------------------------- la funcion compartida
def test_los_no_definidos_no_cuentan_ni_arriba_ni_abajo():
    st = [1.0] * 5 + [0.0] * 25
    assert C.p_desplazado(1.0, st) == (6 / 31, "conteo")
    assert C.p_desplazado(1.0, st + [NAN] * 1000) == (6 / 31, "conteo")          # antes 6 / 1031 con S = 1030
    assert C.p_desplazado(1.0, [NAN, *st[::-1], NAN, float("inf")]) == (6 / 31, "conteo")   # el orden no importa


@pytest.mark.parametrize("definidos, p", [(0, None), (1, None), (M - 1, None), (M, 1.0), (M + 1, 1.0)])
def test_borde_del_minimo(definidos, p):
    r = C.p_desplazado(1.0, [1.0] * definidos + [NAN] * 500)
    assert r == (p, "conteo" if p else "sin muestra")


def test_la_cola_normal_tampoco_ve_los_no_definidos():
    st = [i / 100 for i in range(40)]
    p, via = C.p_desplazado(0.9, st)
    assert via == "normal" and C.p_desplazado(0.9, st + [NAN] * 300) == (p, via)


# ---------------------------------------------------------------- las celdas
def test_p_circular_un_solo_desplazamiento_definido():
    np = pytest.importorskip("numpy")
    import anatomia_gestion as G
    m = np.zeros(200, bool)
    m[0] = True
    v = m.copy()
    v[100] = True
    S = G.desplazamientos(200, 7)
    assert G.p_circular(m, v, v, S) == (1.0, 1, 1, "conteo")                      # 2/2; antes 2/57
    assert G.p_circular(m, v, v, S, minimo=M) == (None, 1, 1, "sin muestra")      # lo que pide la celda


def _celda_limite(np, huecos):
    """Una celda limite con 40 armadas seguidas; con `huecos`, solo las decisiones armadas tienen precio despues, y casi
    ningun desplazamiento cae sobre una decision valida."""
    import anatomia_gestion as G
    H, paso = C.HORIZONTE, C.REJILLA
    arm = 4 + paso * np.arange(40)
    n = 9000
    g = np.arange(4, n - 2 * H - 10, paso)
    niv = np.full(n, np.nan)
    niv[arm] = 100.0
    x = {"o": np.full(n, 100.0), "h": np.full(n, 100.0), "l": np.full(n, 99.9), "c": np.full(n, 100.0),
         "niv": {"largo": {"24h": niv}}}
    if huecos:
        for k in "ohl":
            x[k][arm[-1] + 2 * H + 5:] = np.nan
    d = {"G": g, "ts": C.CAPA_A_DESDE + g * 60, "capa": {"A": np.ones(len(g), bool)}, "M": {}}
    defn = dict(simbolo="BTC", lado="largo", objetivo=0.01, stop=0.01, capa="A", tipo="limite", nivel="24h",
                nombre="limite_24h")
    return G, {"BTC": d}, {"BTC": x}, defn


def test_la_celda_sin_desplazamientos_definidos_no_tiene_p_ni_veredicto(monkeypatch):
    np = pytest.importorskip("numpy")
    G, D, X, defn = _celda_limite(np, huecos=True)
    monkeypatch.setattr(C, "N_MIN_CONFIRMA", 1)
    monkeypatch.setattr(C, "GESTION_ENTRADAS", ())
    monkeypatch.setattr(C, "SIMBOLOS", ("BTC",))
    monkeypatch.setattr(G, "definiciones", lambda cands: [defn])
    celdas, _, _ = G.descubre(D, X, [], hasta=np.inf)
    c = celdas[0]
    assert c["n"] >= 1 and c["n_todas"] == 40
    assert (c["p"], c["q"], c["p_via"], c["estado"]) == (None, None, "sin muestra", "SIN MUESTRA")
    G, D, X, defn = _celda_limite(np, huecos=False)
    c = G.descubre(D, X, [], hasta=np.inf)[0][0]
    assert c["p"] == 1.0 and c["p_via"] == "conteo" and c["estado"] == "NO"


def _estudio(np, n, validas):
    """Un simbolo, una variable binaria «si» en las 12 primeras decisiones; solo `validas` tienen etiqueta."""
    import anatomia_estudio as E
    g = np.arange(n) * C.REJILLA
    va = np.zeros(n, bool)
    va[validas] = True
    ex, ne, sa = np.ones(n), np.full(n, 0.01), g + 1
    x = np.zeros(n)
    x[:12] = 1.0
    d = {"G": g, "ts": C.CAPA_A_DESDE + g * 60, "capa": {"A": np.ones(n, bool), "B": np.zeros(n, bool)}, "M": {},
         "V": {"bina": x}, "lab": {(lado, "E1"): (ex, ne, sa, va) for lado in C.LADOS}}
    return E, {"BTC": d}


@pytest.mark.parametrize("definidos, p, estado", [(M - 1, None, "SIN MUESTRA"), (M, 1.0, "NO")])
def test_el_estudio_con_el_minimo_justo(monkeypatch, definidos, p, estado):
    np = pytest.importorskip("numpy")
    # la mascara ocupa 0..11; una valida suelta en 200 la alcanzan 12 desplazamientos (189..200), y en 200 + e, 12 + e
    e = definidos - 12
    E, D = _estudio(np, 600, [*range(12), 200, 200 + e])
    monkeypatch.setattr(C, "SIMBOLOS", ("BTC",))
    monkeypatch.setattr(C, "VARIABLES", {"bina": ("A", "bin", "")})
    celdas = E.mide(D, 0, np.inf, desplazamientos=10 ** 6)
    assert len(celdas) == 2 and all(c["n"] == 12 for c in celdas)
    assert {(c["p"], c["estado"]) for c in celdas} == {(p, estado)}
    cs = E.candidatas(celdas)                          # sin p no se puede ordenar ni elegir
    assert len(cs) == (0 if p is None else 2)


def test_el_minimo_es_el_del_encargo():
    assert C.P_MIN_DEFINIDOS == M


def test_bh_no_cuenta_las_celdas_sin_p():
    assert C.benjamini_hochberg([None, 0.01, None, 0.04]) == [None, 0.02, None, 0.04]
