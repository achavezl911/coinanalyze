"""M2: como se cuentan las ventanas de config/volatilidad/toques-3.json (scripts/toques_tabla.py). Sin cinta ni red.

La tabla entera se rehace byte a byte con `scripts/toques_tabla.py --comprueba`, que pide la cinta publica del UCS. Aqui se
comprueba lo que decide sin ella: cada regla con series plantadas, y que lo que conto el programa con la cinta del estudio
(fixtures/toques_contraste_m2.json) son sus cuentas. Con otra cinta esa diferencia se mide y se dice, y no decide."""
import csv
import hashlib
import json
import sys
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


@pytest.fixture(scope="module")
def contraste():
    return json.loads((RAIZ / "tests/fixtures/toques_contraste_m2.json").read_text(encoding="utf-8"))


def test_las_celdas_1_1_y_2_1_cuentan_lo_mismo_que_m2(contraste):
    estudio = _m2()
    mias = {tuple(f[:6]): f[6:10] for f in contraste["filas"]}
    pedidas = {k for k in estudio if k[2] == 0}
    assert {k[1] for k in pedidas} == {8, 24, 72, 216} and len(pedidas) == 3 * 4 * 3 * 2 * 2
    assert {k: mias[k] for k in pedidas} == {k: estudio[k] for k in pedidas}
    assert mias == estudio and len(mias) == 576                         # y las otras tres fases
    assert G.contra_m2(contraste["filas"]) == "contra M2.tsv: 576 de 576 filas iguales; ventanas de más, 0; la frecuencia se aparta 0.00 puntos (mediana) y 0.00 (máximo)"
    otras = [[*f[:6], f[6] + 10, *f[7:]] if f[0] == "SOL" else f for f in contraste["filas"]]          # otra cinta: se dice cuanto y no lanza
    assert G.contra_m2(otras).startswith("contra M2.tsv: 384 de 576 filas iguales; ventanas de más, 1920; ")


def test_los_margenes_de_contraste_son_los_del_estudio_sin_ensanchar(contraste):
    lado, vistos = {"L": "largo", "C": "corto"}, 0
    mias = {tuple(f[:6]): f[10:] for f in contraste["filas"]}
    with (RAIZ / "investigacion/2026-12-revision/M2.tsv").open(encoding="utf-8") as f:
        for x in csv.DictReader(f, delimiter="\t"):
            if x["sigma"] == "suma":
                suyas = mias[x["activo"], int(x["h"]), int(x["hora"]), x["tramo"], lado[x["lado"]], int(x["ratio"])]
                assert suyas == pytest.approx([1e4 * float(x[k]) for k in ("TP_li", "TP_ls", "SL_li", "SL_ls", "V_li", "V_ls")], abs=0.5 + 1e-5)
                vistos += 6
    assert vistos == 3456


def test_el_fichero_es_el_que_escribe_el_programa_y_cabe(tabla):
    crudo = T.RUTA.read_text(encoding="utf-8")
    assert G.escribe(tabla) == crudo                                    # mismo formato, sin retoques a mano
    assert len(crudo.encode()) < 2_000_000
    assert hashlib.sha256(crudo.encode()).hexdigest() == T.SHA256 and tabla["version"] == T.VERSION
    assert tabla["rejilla_sigma"] == {"objetivo": list(G.PASOS), "stop": list(G.PASOS_STOP)}
    assert (G.PASOS[0], G.PASOS[-1], G.PASOS_STOP[-1]) == (0.1, 8.0, 4.0) and G.PASOS[:22] == G.PASOS_STOP
    assert all(1.16 < b / a < 1.26 for a, b in zip(G.PASOS, G.PASOS[1:], strict=False))
    assert tabla["margen"]["cobertura"] == G.COBERTURA and tabla["margen"]["no_se_da"] == T.REGLA_MARGEN
    assert tabla["margen"]["factor_fijo"] == {str(h): dict(zip(T.CIFRAS, x, strict=True)) for h, x in G.EXTRA.items()}
    assert all(b["ensanche"] == pytest.approx(dict(zip(T.CIFRAS, G.ensanches(b["meses"], b["horizonte_h"]), strict=True)), rel=1e-5) for b in tabla["bloques"])
    assert tabla["periodos"] == list(G.PERIODOS) and tabla["horizontes_h"] == [4, 8, 24, 72, 216]


def test_la_tabla_trae_la_referencia_de_los_dos_stops_y_dice_de_que_ficheros_sale(tabla):
    x = tabla["sin_sigma"]
    assert x["stops"] == {str(h): {"escalado": 0.02 * (h / 24) ** .5, "fijo": 0.025} for h in G.HORIZONTES}
    filas = {tuple(f[:6]): f[6:] for f in x["filas"]}
    assert len(filas) == len(x["filas"]) == 3 * 2 * 5 * 2 * 2 * 2
    for (m, lado, h, cual, r, p), (n, o, s) in filas.items():
        assert min(o, s) >= 0 and o + s <= n
        if r == 1:                                                        # mas lejos el objetivo, menos veces y mas stops
            assert filas[m, lado, h, cual, 2, p][1] < o and filas[m, lado, h, cual, 2, p][2] >= s
        cerca, lejos = sorted(("escalado", "fijo"), key=lambda k: x["stops"][str(h)][k])
        assert sum(filas[m, lado, h, lejos, r, p][1:]) <= sum(filas[m, lado, h, cerca, r, p][1:])
    f = tabla["fuente"]["ficheros"]
    assert f["n"] >= 241 and len(f["sha256"]) == 64 and set(tabla["fuente"]["minutos_de_la_vela_publicada"]) == set(G.MONEDAS)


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
            for i, fila in enumerate(b["celdas"][:len(G.PASOS_STOP)]):
                for j, c in enumerate(fila):
                    d = otro["celdas"][j][i]
                    assert (c[0], c[1] - c[2], c[2]) == (d[1] - d[2], d[0], d[2])


def test_mas_lejos_el_objetivo_se_alcanza_menos_y_el_stop_mas(tabla):
    """Con las mismas ventanas, alejar el objetivo solo puede quitar objetivos y anadir stops: tambien de 4 a 8 sigmas."""
    lejos = np.zeros(2, int)
    for b in tabla["bloques"]:
        c = np.array([[x[:2] for x in fila] for fila in b["celdas"]])
        assert (np.diff(c[..., 0], axis=0) <= 0).all() and (np.diff(c[..., 1], axis=0) >= 0).all()
        lejos += c[[21, 25], :, 0].sum(1)
    assert lejos[0] > 2 * lejos[1] > 0                                   # y a 8 no es una copia de la de 4


# ---------------------------------------------------------------- no mira adelante
AJUSTE = 456                                                             # el 1 de abril de 2021: el dia que se reajusta


@pytest.mark.parametrize("dia", [455, AJUSTE, AJUSTE - 9])               # cualquiera, recien reajustado y 9 dias antes
@pytest.mark.parametrize("h,fase", [(24, 6), (72, 0)])
def test_cortar_o_cambiar_la_cinta_en_T_no_mueve_nada_anterior(cinta, h, fase, dia):
    assert (G.ORIGEN + G.timedelta(days=AJUSTE)).day == 1
    corte = dia * DIA + 9 * 60 + 5                                       # a media ventana y a medio dia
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


def test_el_reajuste_del_mes_usa_hasta_nueve_dias_antes_y_ni_uno_mas(cinta):
    """Los pesos con los que se pronostica desde el dia 1: cambiar los ocho dias de la purga, o el propio, no los mueve."""
    y = G.dias(G.varianza_5m(cinta["c"]), 0)
    w = G.ajuste(*G.regresores(y), AJUSTE)
    for desde, hasta, mueve in ((AJUSTE - 8, len(y), False), (AJUSTE, AJUSTE + 1, False), (AJUSTE - 9, AJUSTE - 8, True)):
        z = y.copy()
        z[desde:hasta] *= np.linspace(5, 50, hasta - desde)
        assert (G.ajuste(*G.regresores(z), AJUSTE) != w).any() == mueve, (desde, hasta)
    assert G.ajuste(*G.regresores(y), 403) is None and G.ajuste(*G.regresores(y), 404) is not None      # 365 filas justas
    z = y.copy()
    z[AJUSTE - 8:AJUSTE] *= 7                                            # y es ese ajuste el que usa la prevision del dia 1
    a, b = G.modelo(z, 0)[AJUSTE], np.array(G.camino(np.log(z[AJUSTE - 30:AJUSTE]), w))
    np.testing.assert_allclose(a, b, rtol=1e-12)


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


def _publicada(m, precio=50.0):
    p = np.full(len(m), precio)
    return np.array(m, int), np.stack([p, p + 2, p - 2, p + 1])


def test_el_minuto_sin_precio_toma_los_cuatro_de_la_vela_publicada_y_ningun_otro():
    m, x = np.arange(6), np.full((4, 6), 10.0)
    x[:, 2] = np.nan                                                     # sin precio
    x[1, 4] = np.nan                                                     # le falta solo el maximo: tampoco es una vela
    todos, y, n = G.con_publicadas(m, x, *_publicada([1, 2, 4, 6]))
    assert n == 3 and todos.tolist() == list(range(7))                   # el 6 no lo traia la cinta
    assert y[:, 1].tolist() == [10.0] * 4                                # donde hay precio manda la cinta
    assert all(y[:, k].tolist() == [50, 52, 48, 51] for k in (2, 4, 6))  # los cuatro de la publicada, no una mezcla
    assert np.array_equal(y[:, [0, 3, 5]], x[:, [0, 3, 5]]) and np.isnan(x[0, 2])
    nada, z, n = G.con_publicadas(m, x, *_publicada([]))                 # sin vela publicada no se inventa
    assert n == 0 and np.array_equal(nada, m) and np.array_equal(z, x, equal_nan=True)


@pytest.mark.parametrize("fila,valor", [(0, np.nan), (1, 49.0), (2, 50.5), (2, 0.0), (3, 53.0)])
def test_una_vela_publicada_a_medias_o_imposible_no_es_un_precio(fila, valor):
    m, x = np.arange(3), np.full((4, 3), 10.0)
    x[:, 1] = np.nan
    mp, xp = _publicada([1])
    assert G.con_publicadas(m, x, mp, xp)[2] == 1
    xp[fila, 0] = valor
    _, y, n = G.con_publicadas(m, x, mp, xp)
    assert n == 0 and np.isnan(y[:, 1]).all()


def test_la_vela_publicada_repetida_o_en_desorden_se_para():
    x = np.full((4, 3), 10.0)
    for mp in ([1, 1], [2, 1]):
        with pytest.raises(ValueError, match="la vela publicada trae minutos repetidos o en desorden"):
            G.con_publicadas(np.arange(3), x, *_publicada(mp))
    with pytest.raises(ValueError, match="la cinta trae minutos"):
        G.con_publicadas(np.array([0, 2, 1]), x, *_publicada([]))


def test_rellenar_un_minuto_devuelve_su_ventana_y_la_sigma_del_dia_siguiente_y_no_mueve_las_demas(cinta):
    _, entera = _todas(cinta, 8, 0)
    k = int(np.flatnonzero(entera["motivo"] == "")[60])
    minuto = int(entera["inicio"][k]) + 4                                # el cierre de un bloque de 5 min
    x = np.stack([cinta[z] for z in "ohlc"])
    x[:, minuto] = np.nan
    m = np.arange(x.shape[1])
    rota = _todas(dict(zip("ohlc", x, strict=True)), 8, 0)[1]
    _, y, n = G.con_publicadas(m, x, np.array([minuto]), np.array([[cinta[z][minuto]] for z in "ohlc"]))
    llena = _todas(dict(zip("ohlc", y, strict=True)), 8, 0)[1]
    assert n == 1 and (rota["motivo"] != "").sum() > (entera["motivo"] != "").sum() + 80        # se lleva 30 dias de sigma
    for z in ("motivo", "sigma", "sube", "baja"):
        np.testing.assert_array_equal(llena[z], entera[z])


def test_la_lista_de_ficheros_dice_ruta_bytes_y_huella_y_cambia_con_un_byte(tmp_path):
    base = tmp_path / "velas_1m/bolsa=binance/mercado=perpetuo"
    for m in G.MONEDAS:
        for mes in ("2026-02", "2026-01"):
            (base / f"simbolo={m}/mes={mes}").mkdir(parents=True)
            (base / f"simbolo={m}/mes={mes}/datos.parquet").write_bytes(f"{m}{mes}".encode())
    otra = tmp_path / "velas_1m/bolsa=binance/mercado=spot/simbolo=BTC/mes=2026-01"
    otra.mkdir(parents=True)
    (otra / "datos.parquet").write_bytes(b"no se usa")
    antes = G.ficheros(tmp_path)
    lineas = [x.split("\t") for x in antes.splitlines()]
    assert len(lineas) == 6 and lineas == sorted(lineas) and "spot" not in antes and lineas[0][1:] == ["10", hashlib.sha256(b"BTC2026-01").hexdigest()]
    (otra / "datos.parquet").write_bytes(b"sigue sin usarse")
    assert G.ficheros(tmp_path) == antes
    (tmp_path / "precio_vela").mkdir()
    (tmp_path / G.PUBLICADAS).write_bytes(b"velas")
    assert G.ficheros(tmp_path).startswith(antes) and "precio_vela/datos.parquet\t5\t" in G.ficheros(tmp_path)
    (base / "simbolo=SOL/mes=2026-02/datos.parquet").write_bytes(b"SOL2026-03")
    assert G.ficheros(tmp_path) != antes


def test_si_la_cinta_cambia_mientras_se_lee_no_hay_tabla(tmp_path, monkeypatch, capsys):
    listas = iter(["a\t1\tx\nb\t1\tx\n", "a\t1\tx\nb\t1\ty\n"])
    monkeypatch.setattr(G, "ficheros", lambda _: next(listas))
    monkeypatch.setattr(G, "lee_cinta", lambda *_, **__: _llana())
    monkeypatch.setattr(G, "construye", lambda *_: pytest.fail("no se llega a contar"))
    assert G.main(["--salida", str(tmp_path / "t.json"), "--ficheros", str(tmp_path / "f.tsv")]) == 2
    assert not list(tmp_path.iterdir()) and "la cinta ha cambiado mientras se leía (1: b)" in capsys.readouterr().err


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


def test_el_ensanche_es_el_fijado_de_antemano():
    for p, gl, t in ((.95, 15, 2.131449546), (.95, 44, 2.015367574), (.99, 11, 3.105806516), (.95, 1, 12.70620474), (.95, 2, 4.30265273), (.99, 47, 2.684555618)):
        assert G.t_student(p, gl) == pytest.approx(t, rel=1e-8)
    assert G.factor(16) == pytest.approx((16 / 15) ** .5 * 2.131449546 / 1.96) and G.factor(12, .99) == pytest.approx((12 / 11) ** .5 * 3.105806516 / 2.576)
    with pytest.raises(ValueError, match="un solo mes"):
        G.factor(1)
    sale = G.ensancha(np.array([.5, .02, .97]), np.array([[.4, .01, .95], [.55, .05, .99]]), 2.5, 0, 1)
    np.testing.assert_allclose(sale, [[.25, 0, .92], [.625, .095, 1]])   # cada mitad por su lado, sin salir de 0 a 1


def test_todos_los_margenes_de_una_celda_van_ensanchados_y_los_del_estudio_no(cinta):
    _, v = _todas(cinta, 8, 0)
    vale, uno, pasos = v["motivo"] == "", np.array([0]), np.array([0.5, 1.0, 2.0])
    ancho, crudo = (G.cuenta(v, vale, "corto", uno, uno, pasos, del_estudio=x)[0] for x in (False, True))
    m = G.meses(v["inicio"][vale])
    n, f = vale.sum(), G.ensanches(len(np.unique(m)), 8)
    centros = {3: crudo[0] / n, 5: crudo[1] / n, 7: 1 - (crudo[0] + crudo[1]) / n, 10: crudo[9]}
    assert min(f) > 1.5 and (ancho[[0, 1, 2, 9]] == crudo[[0, 1, 2, 9]]).all()     # tres o cuatro meses
    for (k, c), veces in zip(centros.items(), f, strict=True):
        cabe = np.clip(c + (crudo[k:k + 2] - c) * veces, -1 if k == 10 else 0, 1)      # una frecuencia no baja de 0 ni pasa de 1
        np.testing.assert_allclose(ancho[k:k + 2], cabe, rtol=1e-9)


def test_el_factor_fijo_es_por_plazo_y_cifra_en_pasos_de_0_05_y_se_suma_al_de_los_meses(monkeypatch):
    assert set(G.EXTRA) == set(G.HORIZONTES) and all(len(x) == 4 and min(x) >= 1 and all(abs(20 * y - round(20 * y)) < 1e-9 for y in x) for x in G.EXTRA.values())
    monkeypatch.setitem(G.EXTRA, 8, (1.2, 1.3, 1.4, 1.0))
    assert G.ensanches(16, 8) == pytest.approx([G.factor(16) * x for x in (1.2, 1.3, 1.4, 1.0)])


def _anos(altas, por_mes=60, meses=30):
    """Ventanas de 4 h, todas a 1 sigma del 1 %: cada mes, `altas(mes)` de ellas tocan arriba en el minuto 1 y las demas no tocan nada."""
    inicio, sube = [], []
    for k in range(meses):
        primero = G.minuto(f"{2022 + k // 12}-{k % 12 + 1:02d}-01")
        for q in range(por_mes):
            inicio.append(primero + 240 * q)
            sube.append([1 if q < altas(k) else 240] * len(G.PASOS))
    n = len(inicio)
    return {"inicio": np.array(inicio), "sigma": np.full(n, .01), "cierre": np.ones(n), "motivo": np.full(n, "", "<U10"), "sube": np.array(sube), "baja": np.full((n, len(G.PASOS)), 240),
            "defecto": np.zeros(n, bool), "fase": np.zeros(n, int), "fin": 240}


def test_un_ano_contra_todos_cuenta_los_anos_enteros_cuyo_margen_contiene_la_media():
    igual = _anos(lambda k: 25 + 10 * (k % 2))                            # cada ano se parece a los demas
    vale = np.ones(len(igual["inicio"]), bool)
    objetivo, stop, ninguno, diferencia = G.un_ano(igual, vale)
    # en 30 meses hay dos anos enteros; 16 celdas a un lado con objetivo y al otro con stop: 32 y 32
    assert objetivo.tolist() == [32, 32] and stop.tolist() == [32, 32] and ninguno.tolist() == [64, 64]
    assert diferencia.tolist() == [0, 0]                                  # nunca hay a la vez objetivos y stops con que darla
    cambia = _anos(lambda k: 15 + 5 * (k % 2) if k < 12 else 40 + 5 * (k % 2))        # el primer ano es otro mundo
    assert (G.un_ano(cambia, vale)[2] == [0, 64]).all()
    corto = _anos(lambda k: 20, meses=23)                                 # sin dos anos no hay contra que mirar
    assert not G.un_ano(corto, np.ones(len(corto["inicio"]), bool)).any()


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
    uno, dos = (G.escribe(G.construye({"BTC": cinta}, {"texto": "prueba"})) for _ in range(2))
    assert uno == dos
    t = json.loads(uno)
    assert t["estado"] == "SIN CALIBRAR" and len(t["bloques"]) == 4 and all(b["n"] > 50 for b in t["bloques"])
    assert all(len(b["celdas"]) == 26 and {len(f) for f in b["celdas"]} == {22} for b in t["bloques"])
