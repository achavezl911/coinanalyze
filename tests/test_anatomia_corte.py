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
R = pytest.importorskip("anatomia_rangos")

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


# L55-R1: la muestra a mercado, y contra que se desplazan las dos clases de orden
MECANISMO = dict(simbolo="BTC", lado="largo", objetivo=0.01, stop=0.01, capa="A", tipo="mecanismo", nombre="m1")


def a_mercado(d, x, decisiones, hasta=HASTA):
    d["M"] = {("m1", "A"): np.where(np.isin(d["G"], decisiones), 1.0, 0.0)}
    return G.mide_celda({"BTC": d}, {"BTC": x}, MECANISMO, 0, hasta, con_p=True)


def test_a_mercado_no_entra_lo_que_cruza_el_corte_ni_lo_de_otra_capa():
    d, x = mercado([])
    assert a_mercado(d, x, [4, 604, 1204])[0]["n"] == 3
    # 1564 abre antes del corte y cierra despues; 1804 es entera de despues. Ninguna se solapa con otra
    c, tr = a_mercado(d, x, [4, 604, 1204, 1564, 1809])
    assert c["n"] == 3 and int(tr["ts"][-1]) == HASTA - (1800 - 1204) * 60
    d["capa"]["A"][d["G"] == 604] = False
    c, tr = a_mercado(d, x, [4, 604, 1204])
    assert c["n"] == 2 and tr["ts"].tolist() == [HASTA - 1796 * 60, HASTA - 596 * 60]


@pytest.mark.parametrize("limite, horizonte", [(True, HORIZONTE_LIMITE), (False, H + 1)], ids=["limite", "a mercado"])
def test_los_desplazamientos_solo_ven_decisiones_enteras_de_su_capa(monkeypatch, limite, horizonte):
    d, x = mercado([4, 604])
    d["capa"]["A"][:20] = d["G"][:20] == 4             # de las 20 primeras, solo la primera es de la capa
    vistos = []
    real = G.p_circular
    monkeypatch.setattr(G, "p_circular", lambda m, y, v, S, *a, **k: (vistos.append((m, y, v, k)), real(m, y, v, S, *a, **k))[1])
    mide(d, x) if limite else a_mercado(d, x, [4, 604])
    (m, y, v, k), = vistos
    dentro = d["G"][d["capa"]["A"] & (d["ts"] + horizonte * 60 <= HASTA)]
    assert len(m) == len(y) == len(v) == len(dentro) and dentro[-1] + horizonte == 1800
    assert dentro[m].tolist() == [4, 604]              # y cada mascara, en su sitio
    assert k["minimo"] == C.P_MIN_DEFINIDOS


@pytest.mark.parametrize("definidos, via", [(C.P_MIN_DEFINIDOS - 1, "sin muestra"), (C.P_MIN_DEFINIDOS, "conteo")])
def test_a_mercado_con_el_minimo_justo_de_desplazamientos(monkeypatch, definidos, via):
    d, x = mercado([])
    monkeypatch.setattr(G, "desplazamientos", lambda n, semilla: np.arange(1, definidos + 1))
    c = a_mercado(d, x, [4])[0]
    assert c["p_via"] == via and (c["p"] is None) == (via == "sin muestra")


# ---------------------------------------------------------------- Z5-16: rangos
CORTE = C._ts(C.RANGO_CORTE)
VENTANA_H = 24 * C.RANGO_DIAS + 1                      # horas desde que abre la barra k hasta que cierra la ultima


def rango(horas_antes, tercil, maximo=115.0, en=31):
    """Un rango 100-110 detectado `horas_antes` del corte: sale arriba en k+1 y acaba en k+25; `maximo` en k+`en`."""
    h, lo, c = np.full(180, 115.0), np.full(180, 112.0), np.full(180, 114.0)
    h[en] = maximo
    fin = R.final(h, lo, c, 0, 110.0, 100.0)
    assert fin["acaba"] == 25 and fin["lado_final"] == "ARRIBA"
    ts = CORTE - horas_antes * 3600
    return {"ts": ts, "ts_acaba": ts + 25 * 3600, "posicion": tercil / 2, **fin}


def filas(eventos):
    return R.celdas({"BTC": eventos}, estados=("posicion",))


def test_la_altura_de_mas_del_ajuste_no_lee_la_prueba():
    def ajuste(maximo):
        return [f["ajuste"] for f in filas([rango(600, 0), rango(300, 1), rango(30, 2, maximo)])]
    assert ajuste(115.0) == ajuste(121.0)
    a = ajuste(121.0)[2]
    assert a["n"] == 1 and a["n_1_altura"] == 0 and a["fuera_1_altura"] == 1
    assert a["pct_1_altura_arriba"] is None and a["pct_1_altura_abajo"] is None      # sin muestra no es 0 %
    assert a["ARRIBA"]["exitos"] == 1 and a["pct_ARRIBA"] == 1                       # la direccion la sigue contando


@pytest.mark.parametrize("horas_antes, dentro", [(VENTANA_H, 1), (VENTANA_H - 1, 0), (VENTANA_H + 1, 1)])
def test_corte_exacto_de_la_ventana_de_siete_dias(horas_antes, dentro):
    f = filas([rango(900, 0), rango(600, 1), rango(horas_antes, 2, 121.0, en=168)])[2]["ajuste"]
    assert (f["n"], f["n_1_altura"], f["fuera_1_altura"]) == (1, dentro, 1 - dentro)
    assert f["pct_1_altura_arriba"] == (1.0 if dentro else None)


def test_en_la_prueba_cuentan_todos():
    ev = [rango(900, 0), rango(600, 1), rango(300, 2)] + [rango(-24 * i, 2, 121.0) for i in range(4)]
    p = filas(ev)[2]["prueba"]
    assert (p["n"], p["n_1_altura"], p["fuera_1_altura"], p["pct_1_altura_arriba"]) == (4, 4, 0, 1.0)


def test_el_informe_dice_cuantos_rangos_salen(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "horas", lambda hist, s: s)
    ev = {"BTC": [rango(900, 0), rango(100, 1), rango(30, 2), rango(10, 2)], "ETH": [rango(900, 0)], "SOL": []}
    monkeypatch.setattr(R, "rangos", lambda Hd, **k: ev[Hd])
    r = R.corre(tmp_path, tmp_path / "o.json")
    assert r["ajuste_fuera_1_altura"] == {"BTC": 2, "ETH": 0, "SOL": 0}   # el de 10 h acaba en la prueba: no es ajuste
