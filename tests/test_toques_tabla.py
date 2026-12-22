"""M2: como se cuentan las ventanas de config/volatilidad/toques-1.json (scripts/toques_tabla.py). Sin cinta ni red.

La tabla entera se rehace byte a byte con `scripts/toques_tabla.py --comprueba`, que pide la cinta publica del UCS. Aqui se
comprueba lo que decide sin ella: que sus cuentas de contraste son las del estudio y cada regla con series plantadas."""
import csv
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

import toques_tabla as G  # noqa: E402

from app import toques as T  # noqa: E402

DIA = 1440


@pytest.fixture(scope="module")
def tabla():
    return json.loads(T.RUTA.read_text(encoding="utf-8"))


def _cinta(dias=470, semilla=7):
    """Un paseo al azar de 1 min con maximos y minimos coherentes: basta para que haya sigma (30 + 365 + 9 dias)."""
    g = np.random.default_rng(semilla)
    c = 100 * np.exp(np.cumsum(g.normal(0, 5e-4, dias * DIA)))
    o = np.r_[100.0, c[:-1]]
    return {"o": o, "h": np.maximum(o, c) * (1 + 1e-4), "l": np.minimum(o, c) * (1 - 1e-4), "c": c}


@pytest.fixture(scope="module")
def cinta():
    return _cinta()


def _todas(cinta, h, fase, pasos=(0.5, 1.0, 2.0), fijas=(0.02,), moneda="ETH"):
    rv = G.varianza_5m(cinta["c"])
    prevista = G.modelo(G.dias(rv, fase), fase)
    return prevista, G.ventanas(cinta, moneda, h, fase, prevista, rv, np.array(pasos), np.array(fijas)) | {"fin": h * 60}


# ---------------------------------------------------------------- contra el estudio
def _m2():
    lado = {"L": "largo", "C": "corto"}
    with (RAIZ / "investigacion/2026-12-revision/M2.tsv").open(encoding="utf-8") as f:
        return {(x["activo"], int(x["h"]), int(x["hora"]), x["tramo"], lado[x["lado"]], int(x["ratio"])):
                [int(x[k]) for k in ("N", "nTP", "nSL", "empates")]
                for x in csv.DictReader(f, delimiter="\t") if x["sigma"] == "suma"}


def test_las_celdas_1_1_y_2_1_cuentan_lo_mismo_que_m2(tabla):
    estudio = _m2()
    mias = {tuple(f[:6]): f[6:] for f in tabla["contraste_m2"]["filas"]}
    pedidas = {k for k in estudio if k[2] == 0}
    assert {k[1] for k in pedidas} == {8, 24, 72, 216} and len(pedidas) == 3 * 4 * 3 * 2 * 2
    assert {k: mias[k] for k in pedidas} == {k: estudio[k] for k in pedidas}
    assert mias == estudio and len(mias) == 576                         # y las otras tres fases


def test_el_fichero_es_el_que_escribe_el_programa_y_cabe(tabla):
    crudo = T.RUTA.read_text(encoding="utf-8")
    assert G.escribe(tabla) == crudo                                    # mismo formato, sin retoques a mano
    assert len(crudo.encode()) < 2_000_000
    assert tabla["rejilla_sigma"] == list(G.PASOS) and len(G.PASOS) <= 24 and (G.PASOS[0], G.PASOS[-1]) == (0.1, 4.0)
    assert tabla["periodos"] == list(G.PERIODOS) and tabla["horizontes_h"] == [4, 8, 24, 72, 216]


def test_cada_ventana_de_la_rejilla_se_cuenta_o_se_dice_por_que_no(tabla):
    for b in tabla["bloques"]:
        f = b["fuera"]
        assert f["ventanas"] == b["n"] + sum(v for k, v in f.items() if k != "ventanas"), (b["moneda"], b["horizonte_h"])
        assert b["n"] / 4 - 1 <= b["n_efectivo"] <= b["n"] / 4 * 1.05
    assert all(b["fuera"]["dia_defectuoso"] > 0 for b in tabla["bloques"]
               if b["moneda"] == "SOL" and b["periodo"] == "2025-2026")   # 2025-07-16


# ---------------------------------------------------------------- espejo
def test_largo_y_corto_con_precios_espejo_son_espejos(cinta):
    espejo = {"o": 1e4 / cinta["o"], "h": 1e4 / cinta["l"], "l": 1e4 / cinta["h"], "c": 1e4 / cinta["c"]}
    _, a = _todas(cinta, 8, 6)
    _, b = _todas(espejo, 8, 6)
    i, j = np.array([0, 1, 2, 2]), np.array([1, 1, 1, 0])
    vale = a["motivo"] == ""
    assert vale.sum() > 100 and (vale == (b["motivo"] == "")).all()
    for uno, otro in (("largo", "corto"), ("corto", "largo")):
        x, y = G.cuenta(a, vale, uno, i, j), G.cuenta(b, vale, otro, i, j)
        assert (x[:, :3] == y[:, :3]).all() and x[:, 0].sum() > 0


def test_en_la_tabla_el_corto_es_el_largo_con_las_barreras_cambiadas(tabla):
    bloques = {(b["moneda"], b["lado"], b["horizonte_h"], b["periodo"]): b for b in tabla["bloques"]}
    for (m, lado, h, p), b in bloques.items():
        if lado == "largo":
            otro = bloques[m, "corto", h, p]
            assert b["n"] == otro["n"]
            for i, fila in enumerate(b["celdas"]):
                for j, c in enumerate(fila):
                    d = otro["celdas"][j][i]
                    assert (c[0], c[1] - c[2], c[2]) == (d[1] - d[2], d[0], d[2])


# ---------------------------------------------------------------- no mira adelante
@pytest.mark.parametrize("h,fase", [(24, 6), (72, 0)])
def test_cortar_o_cambiar_la_cinta_en_T_no_mueve_nada_anterior(cinta, h, fase):
    corte = 455 * DIA + 9 * 60 + 5                                       # a media ventana y a medio dia
    prevista, v = _todas(cinta, h, fase)
    cortada = {k: x[:corte] for k, x in cinta.items()}
    cambiada = {k: np.r_[x[:corte], x[corte:] * np.linspace(1, 3, len(x) - corte)] for k, x in cinta.items()}
    antes = v["inicio"] + h * 60 <= corte
    assert (v["motivo"][antes] == "").sum() > 5
    for otra in (cortada, cambiada):
        p2, w = _todas(otra, h, fase)
        dias = (corte - fase * 60) // DIA + 1                            # el dia que esta abierto en T ya tiene prevision
        assert np.isfinite(p2[dias - 1]).all()
        np.testing.assert_array_equal(prevista[:dias], p2[:dias])
        for k in ("inicio", "sigma", "motivo", "sube", "baja"):
            np.testing.assert_array_equal(v[k][antes], w[k][:antes.sum()])
        empezadas = w["inicio"] < corte
        np.testing.assert_array_equal(v["sigma"][:len(w["sigma"])][empezadas], w["sigma"][empezadas])


def test_la_sigma_de_una_entrada_usa_solo_dias_cerrados(cinta):
    """El propio dia de la entrada no entra en su prevision: cambiarlo entero no la mueve, y si mueve la siguiente."""
    y = G.dias(G.varianza_5m(cinta["c"]), 0)
    z = y.copy()
    z[450] *= 50
    a, b = G.modelo(y, 0), G.modelo(z, 0)
    np.testing.assert_array_equal(a[:451], b[:451])
    assert (b[451] != a[451]).all()


# ---------------------------------------------------------------- el minuto que toca las dos, y el precio justo
def _llana(n=600, p=100.0):
    return {k: np.full(n, p) for k in "ohlc"}


def _una(cinta, sigma=0.01, h=4, pasos=(1.0,)):
    """La ventana que empieza en el minuto 0 de una serie corta, con la sigma puesta a mano."""
    prevista = np.full((2, 3), sigma ** 2 * 24 / h)
    rv = np.full(len(cinta["c"]) // 5, 1e-8)
    return G.ventanas(cinta, "ETH", h, 0, prevista, rv, np.array(pasos), np.array([])) | {"fin": h * 60}


def test_un_minuto_que_toca_las_dos_cuenta_como_stop_y_se_anota():
    c = _llana()
    c["h"][50], c["l"][50] = 102.0, 98.0
    c["h"][40] = 100.5                                                   # antes, sin llegar
    v = _una(c)
    uno = np.array([0])
    for lado in ("largo", "corto"):
        assert G.cuenta(v, np.array([True, False]), lado, uno, uno)[0, :3].tolist() == [0, 1, 1]
    c["h"][49] = 102.0                                                   # un minuto antes solo arriba: ya no es empate
    v = _una(c)
    assert G.cuenta(v, np.array([True, False]), "largo", uno, uno)[0, :3].tolist() == [1, 0, 0]
    assert G.cuenta(v, np.array([True, False]), "corto", uno, uno)[0, :3].tolist() == [0, 1, 0]


def test_llegar_justo_al_precio_toca_y_un_pelo_menos_no():
    justo = np.log(101 / 100)
    fav = np.zeros(10)
    fav[4] = justo
    assert G.primeros(fav, np.array([justo]))[0] == 4
    assert G.primeros(fav, np.array([np.nextafter(justo, 1)]))[0] == 10   # 10 = no llego
    c = _llana()
    c["h"][239] = 101.0                                                  # el ultimo minuto de la ventana aun cuenta
    s = float(np.sqrt((justo ** 2) * 24 / 4 * 4 / 24))
    v = _una(c, sigma=s, pasos=(1 - 1e-12, 1 + 1e-12))
    assert v["sube"][0].tolist() == [239, 240]
    c["h"][239], c["h"][240] = 100.0, 101.0                              # y el siguiente ya no
    assert _una(c, sigma=s, pasos=(1 - 1e-12,))["sube"][0].tolist() == [240]


# ---------------------------------------------------------------- huecos, dias malos y bordes de periodo
def test_un_hueco_en_medio_quita_esa_ventana_y_ninguna_otra(cinta):
    _, v = _todas(cinta, 8, 0)
    k = int(np.flatnonzero(v["motivo"] == "")[60])
    i = int(v["inicio"][k])
    for minuto, fuera in ((i + 200, k), (i + 479, k), (i, k)):
        con = {x: y.copy() for x, y in cinta.items()}
        for x in "ohlc":
            con[x][minuto] = np.nan
        w = _todas(con, 8, 0)[1]
        hoy = [q for q in range(len(v["inicio"])) if v["inicio"][q] // DIA == i // DIA]
        assert np.isnan(w["sigma"][fuera])
        # el ultimo minuto es tambien el cierre del que parte la siguiente: como en m2.py, esa tampoco cuenta
        quitadas = [fuera, fuera + 1] if minuto == i + 479 else [fuera]
        assert np.flatnonzero(w["motivo"] == "sin_precio").tolist() == [0, *quitadas]     # la 0 no tiene cierre anterior
        # si el que falta es el cierre de un bloque de 5 min, el dia siguiente se queda sin sigma: no se arrastra la vieja
        assert w["motivo"][hoy[-1] + 1] == ("sin_sigma" if minuto % 5 == 4 else "")


def test_un_dia_defectuoso_solo_quita_lo_que_lo_pisa():
    malo = G.minuto("2022-09-06")
    n = malo + 3 * DIA
    c = _llana(n)
    c["o"][:malo - 2 * DIA] = np.nan
    prevista = np.full((n // DIA + 1, 3), 1e-4)
    v = G.ventanas(c, "ETH", 8, 0, prevista, np.full(n // 5, 1e-8), np.array([1.0]), np.array([]))
    pisa = v["inicio"][v["defecto"]].tolist()
    assert pisa == [malo, malo + 480, malo + 960]                        # la que acaba justo a las 00:00 no lo pisa
    v = G.ventanas(c, "ETH", 8, 6, prevista, np.full(n // 5, 1e-8), np.array([1.0]), np.array([]))
    assert v["inicio"][v["defecto"]].tolist() == [malo - 120, malo + 360, malo + 840, malo + 1320]
    vale, fuera = G.elige(v, 8, "2020-01-01", "2025-06-30")
    assert fuera["dia_defectuoso"] == 4 and not vale[v["defecto"]].any()
    assert G.elige(v, 8, "2020-01-01", "2025-06-30", con_defectos=True)[1]["dia_defectuoso"] == 0


def test_la_ventana_que_acaba_en_el_borde_entra_y_la_que_lo_cruza_no():
    borde = G.minuto("2025-07-01")
    v = {"inicio": np.array([borde - 481, borde - 480, borde - 479, borde]), "motivo": np.full(4, "", "<U10"),
         "defecto": np.zeros(4, bool)}
    vale, fuera = G.elige(v, 8, "2020-01-01", "2025-06-30")
    assert vale.tolist() == [True, True, False, False] and fuera["cruza_el_periodo"] == 1 and fuera["ventanas"] == 3
    vale, fuera = G.elige(v, 8, "2025-07-01", "2026-11-12")
    assert vale.tolist() == [False, False, False, True] and fuera["cruza_el_periodo"] == 0


def test_la_cinta_repetida_o_en_desorden_se_para_y_la_que_falta_queda_vacia():
    x = {"c": np.array([1.0, 2.0, 3.0])}
    for m in ([0, 1, 1], [0, 2, 1], []):
        with pytest.raises(ValueError, match="cinta"):
            G.coloca(np.array(m, int), x)
    c = G.coloca(np.array([1, 2, 4]), x)["c"]
    assert np.isnan(c[[0, 3]]).all() and c[[1, 2, 4]].tolist() == [1, 2, 3]


# ---------------------------------------------------------------- el margen y el n efectivo
def test_el_margen_es_el_del_estudio_y_remuestrea_meses():
    """Los mismos numeros que base.py del estudio (resumen + intervalo), escritos aqui aparte."""
    g = np.random.default_rng(1)
    m = np.sort(g.integers(0, 16, 400))
    x = g.random((400, 1)) < .3
    w = np.random.default_rng(32052).multinomial(16, [1 / 16] * 16, 10000).astype(float)
    n = np.bincount(m, minlength=16)
    medias = (w @ np.bincount(m, x[:, 0], 16)) / (w @ n)
    sale = G.margenes(G.por_mes(x, m), G.por_mes(np.ones((400, 1)), m), G.pesos(16))
    assert sale[:, 0].tolist() == np.quantile(medias, [.025, .975]).tolist()


def test_el_saldo_es_la_media_de_lo_que_dio_cada_ventana(cinta):
    """A mano, ventana a ventana: objetivo, stop o el cierre del plazo, en retorno simple, entre la suma de distancias."""
    pasos = np.array([0.5, 1.0, 2.0])
    _, v = _todas(cinta, 24, 0)
    vale = v["motivo"] == ""
    for lado, signo in T.LADOS.items():
        for i, j in ((1, 1), (2, 0)):
            suyos, salidas = [], set()
            for k in np.flatnonzero(vale):
                a, s = int(v["inicio"][k]), v["sigma"][k]
                o = cinta["o"][a]
                obj, stop = o * np.exp(signo * pasos[i] * s), o * np.exp(-signo * pasos[j] * s)
                fin, como = cinta["c"][a + 1439], "vence"
                for h, b in zip(cinta["h"][a:a + 1440], cinta["l"][a:a + 1440], strict=True):
                    if (b <= stop) if signo > 0 else (h >= stop):
                        fin, como = stop, "stop"
                        break
                    if (h >= obj) if signo > 0 else (b <= obj):
                        fin, como = obj, "objetivo"
                        break
                salidas.add(como)
                suyos.append(signo * (fin - o) / (abs(obj - o) + abs(stop - o)))
            c = G.cuenta(v, vale, lado, np.array([i]), np.array([j]), pasos)[0]
            assert len(salidas) == 3 and c[9] == pytest.approx(np.mean(suyos), abs=1e-12) and c[10] < c[9] < c[11]


def test_n_efectivo_son_las_que_caben_sin_pisarse():
    assert T.sin_solape([0, 6, 12, 18, 24, 30], 24) == 2                 # cuatro fases de un dia
    assert T.sin_solape([24, 0], 24) == 2 and T.sin_solape([23, 0], 24) == 1
    assert T.sin_solape([0, 0, 0], 24) == 1 and T.sin_solape([], 24) == 0


# ---------------------------------------------------------------- de punta a punta, dos veces
def test_una_cinta_pequena_da_dos_veces_el_mismo_texto(cinta, monkeypatch):
    monkeypatch.setattr(G, "HORIZONTES", (24,))
    monkeypatch.setattr(G, "PERIODOS", ({"id": "a", "desde": "2020-01-01", "hasta": "2021-03-15"},
                                        {"id": "b", "desde": "2021-03-16", "hasta": "2021-04-14"}))
    monkeypatch.setattr(G, "contraste_m2", lambda *_: [])
    uno, dos = (G.escribe(G.construye({"BTC": cinta}, {}, "prueba")) for _ in range(2))
    assert uno == dos
    t = T.prepara(json.loads(uno))
    assert t["estado"] == "SIN CALIBRAR" and all(b["n"] > 50 for b in t["bloques"].values())


# ---------------------------------------------------------------- los casos de la nota
def test_los_casos_de_la_nota_salen_de_la_tabla_y_de_las_mismas_barreras(cinta, monkeypatch):
    monkeypatch.setattr(G, "HORIZONTES", (24,))
    desde = G.ORIGEN + timedelta(days=440)
    casos = G.casos_nuevos(cinta, "ETH", T.carga(), desde)
    assert len(casos) == 2 * 30 and min(c["entrada_ts"] for c in casos) == desde
    v = _todas(cinta, 24, 0, pasos=(), fijas=(0.02,))[1]
    for c in casos:
        k = v["inicio"].tolist().index(int((c["entrada_ts"] - G.ORIGEN) / timedelta(minutes=1)))
        t, u = (v["sube"], v["baja"]) if c["lado"] == "largo" else (v["baja"], v["sube"])
        assert c["salio"] == ("objetivo" if t[k, 0] < u[k, 0] else "stop" if u[k, 0] < 1440 else "ninguno")
        assert abs(sum(c["tabla"].values()) - 1) < 1e-3 and abs(sum(c["referencia"].values()) - 1) < 1e-9
        assert c["conocido_ts"] - c["entrada_ts"] == timedelta(hours=24)
    r = T.puntua([c | {"entrada_ts": c["entrada_ts"].replace(year=2027), "conocido_ts": c["conocido_ts"].replace(year=2027)}
                  for c in casos], datetime(2027, 6, 1, tzinfo=UTC))
    assert not any(r["fuera"].values()) and all(p["cumple"] is None for p in r["plazos"])


def test_la_nota_no_se_lee_antes_de_su_fecha(capsys):
    assert G.main(["--puntua"], ahora=T.CALIBRA_HASTA - timedelta(seconds=1)) == 2
    assert "NO MEDIDO" in capsys.readouterr().out
