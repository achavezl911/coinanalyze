"""Los estudios no leen nada de despues del corte (Z5-15, Z5-16). Sinteticos; necesita numpy."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

np = pytest.importorskip("numpy")
C = pytest.importorskip("anatomia_comun")
G = pytest.importorskip("anatomia_gestion")

H, HASTA = C.HORIZONTE, C.CORTE_DESCUBRIMIENTO
HORIZONTE_LIMITE = C.LIM_CADUCA + H + 1               # minutos desde que abre t hasta que cierra la ultima vela posible


# ---------------------------------------------------------------- Z5-15: ordenes limite
def mercado(armadas, corte_en=1800, n=2600, paso=5):
    """BTC plano a 100 con minimo 99.9: toda orden armada se llena en t+1 y vence, salvo que se toque el maximo. El
    corte cae en la apertura del minuto `corte_en`."""
    G_ = np.arange(4, n - 2 * H - 10, paso)
    d = {"G": G_, "ts": HASTA + (G_ - corte_en) * 60, "capa": {"A": np.ones(len(G_), bool)}}
    nivel = np.full(n, np.nan)
    nivel[list(armadas)] = 100.0
    x = {"o": np.full(n, 100.0), "h": np.full(n, 100.0), "l": np.full(n, 99.9), "c": np.full(n, 100.0),
         "niv": {"largo": {"24h": nivel}}}
    return d, x


REGLA = dict(simbolo="BTC", lado="largo", objetivo=0.01, stop=0.01, capa="A", tipo="limite", nivel="24h")


def mide(d, x, hasta=HASTA):
    return G.mide_celda({"BTC": d}, {"BTC": x}, REGLA, 0, hasta, con_p=True)[0]


def test_lo_que_pasa_despues_del_corte_no_cambia_la_celda():
    d, x = mercado([4, 604, 1804])
    antes = mide(d, x)
    x["h"][1806] = 102.0                               # seis minutos despues del corte: un acierto que no existia
    x["niv"]["largo"]["24h"][1809] = 99.7              # y otra armada, a otra distancia
    assert mide(d, x) == antes
    assert antes["n"] == 2 and antes["n_todas"] == 2 and antes["tasa_todas"] == 0


def test_la_distancia_mediana_no_mira_las_armadas_de_despues():
    d, x = mercado([4])
    vistos = []
    real = G.llenado
    def espia(x_, g, lado, lim):
        vistos.append(np.array(lim))
        return real(x_, g, lado, lim)
    G.llenado = espia
    try:
        mide(d, x)
        x["niv"]["largo"]["24h"][[1804, 1809, 1814]] = 99.6
        mide(d, x)
    finally:
        G.llenado = real
    assert np.array_equal(vistos[1], vistos[3])        # el limite fijo de los desplazamientos es el mismo


@pytest.mark.parametrize("sobra, cuenta", [(0, 1), (-1, 0), (1, 1)])
def test_corte_exacto_del_horizonte_entero(sobra, cuenta):
    # la decision de t = 4 abre en HASTA - 1796 min; su horizonte cierra HORIZONTE_LIMITE minutos despues de abrir
    d, x = mercado([4])
    hasta = int(d["ts"][0]) + HORIZONTE_LIMITE * 60 + sobra
    c = mide(d, x, hasta)
    assert c["n"] == cuenta and c["armadas"] == cuenta


def test_una_orden_que_resuelve_pronto_no_entra_si_su_horizonte_cruza_el_corte():
    # misma decision, dos finales: con la salida realizada entraba el acierto rapido y no la que vence
    d, x = mercado([1504])
    lenta = mide(d, x)
    x["h"][1506:1508] = 102.0
    assert mide(d, x)["n"] == lenta["n"] == 0


def test_sin_corte_la_muestra_es_la_de_siempre():
    d, x = mercado([4, 604, 1204])
    c = mide(d, x, np.inf)
    assert (c["n"], c["armadas"], c["llenadas"], c["n_todas"]) == (3, 3, 3, 3)


def test_a_mercado_el_horizonte_no_cambia():
    d, x = mercado([])
    d["M"] = {("m1", "A"): np.where(np.isin(d["G"], [4, 1554, 1559, 1564]), 1.0, 0.0)}
    defn = dict(simbolo="BTC", lado="largo", objetivo=0.01, stop=0.01, capa="A", tipo="mecanismo", nombre="m1")
    c, tr = G.mide_celda({"BTC": d}, {"BTC": x}, defn, 0, HASTA, con_p=True)
    assert c["n_todas"] == 3 and c["n"] == 2           # 1559 cierra justo en el corte (241 min); 1564 se pasa
    assert int(tr["ts"][-1]) == HASTA - 246 * 60       # 1554; la de 1559 se solapa con ella
