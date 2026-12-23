"""T53-B · el panel de colas sin base: la tabla congelada contra una cuenta aparte, lo que sabe cada día, los bordes exactos, las
etiquetas y los textos. El programa que congela se prueba sobre una cinta inventada; el fichero de verdad, contra CUENTA_APARTE.tsv."""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

import colas_congela as K  # noqa: E402

from app import colas as c  # noqa: E402

G = K.G
ESTUDIO = RAIZ / "investigacion/2026-12-colas"
LUNES_14 = datetime(2026, 12, 21, 14, tzinfo=UTC)
LLANO = ((1.0,) * 24, (1.0,) * 24)


@pytest.fixture(scope="module")
def tabla():
    return c.tabla()


# ------------------------------------------------------------------------------------- el fichero contra la cuenta aparte
def test_mil_casos_al_azar_dan_lo_que_una_cuenta_aparte_sobre_los_movimientos_crudos(tabla):
    """CUENTA_APARTE.tsv no usa nada de app/ ni de scripts/ (investigacion/2026-12-colas/cuenta_aparte.py). A 1 día la tabla guarda
    todos los movimientos y la cuenta es la misma; a 1 y 4 h, unos 240: entre dos, la parte se reparte, y no se puede apartar más que lo
    que hay de uno a otro."""
    fuente = (ESTUDIO / "cuenta_aparte.py").read_text(encoding="utf-8")
    assert "import app" not in fuente and "from app" not in fuente and "scripts/" in fuente and "sys.path" not in fuente
    with open(ESTUDIO / "CUENTA_APARTE.tsv", encoding="utf-8") as fh:
        casos = list(csv.DictReader(fh, delimiter="\t"))
    assert len(casos) == 1000 and {(x["moneda"], x["minutos"]) for x in casos} == {(m, str(k)) for m in K.ACTIVOS for k in c.PLAZOS}
    peor: dict[int, float] = {}
    for x in casos:
        m = int(x["minutos"])
        d = tabla["activos"][x["moneda"]]["movimientos"][x["minutos"]]
        assert d["n"] == int(x["n"])
        q = float(x["x_pct"]) / 100 / c.sigma_plazo(float(x["sigma_d"]), m, float(x["factor"]))
        p, cuenta = c.parte(d["v"], d["n"], c.NIVELES, q), int(x["llegan"]) / d["n"]
        ix = c.nodos(d["n"], c.NIVELES)
        k = min(np.searchsorted(d["v"], q * c.UNIDAD), len(ix) - 1)
        assert abs(p - cuenta) <= max(ix[k] - ix[max(k - 1, 0)], 1) / d["n"] + 1e-9, (x, p, cuenta)
        peor[m] = max(peor.get(m, 0), abs(p - cuenta))
    assert peor[1440] <= 1 / 671 + 1e-9 and peor[60] < 0.002 and peor[240] < 0.002, peor  # dos décimas de punto, en mil casos


def test_la_cuenta_aparte_y_el_programa_hacen_la_misma_sigma_y_el_mismo_perfil():
    """Sobre una cinta inventada, con las funciones de cada uno."""
    cinta = _cinta(500, 3)
    ns: dict = {"__name__": "aparte", "__file__": str(ESTUDIO / "cuenta_aparte.py")}
    fuente = (ESTUDIO / "cuenta_aparte.py").read_text(encoding="utf-8").replace("import duckdb\n", "").replace("sys.argv", "[]")
    exec(compile(fuente, "cuenta_aparte.py", "exec"), ns)  # noqa: S102 - es del repo; sin duckdb, que la CI no tiene
    ns["DIAS"] = 500
    r2, suyas = ns["prepara"](np.stack([cinta[k] for k in "ohlc"], 1))
    var, n, horas = K.varianzas(cinta["c"])
    mias = K.sigmas(var, n)
    assert len(suyas) > 60 and sorted(suyas) == [d for d in np.flatnonzero(np.isfinite(mias)) if d < 500]
    assert max(abs(suyas[d] / mias[d] - 1) for d in suyas) < 1e-9
    perfil, otro = K.perfiles(horas), ns["Horas"](r2)
    for e in (91 * 1440 + 60 * 5, 300 * 1440 + 60 * 22, 499 * 1440):
        for m in (60, 240):
            if e // 1440 + 1 < 500 or m == 60:
                assert K.factores(perfil, np.array([e]), m)[0] == pytest.approx(otro.factor(e, m), rel=1e-12)


def test_el_fichero_dice_de_que_salio_y_cabe():
    crudo = K.SALIDA.read_bytes()
    doc = json.loads(crudo)
    assert len(crudo) < 100_000
    assert doc["programa"]["sha256"] == hashlib.sha256((RAIZ / doc["programa"]["ruta"]).read_bytes()).hexdigest()
    har = json.loads((RAIZ / "config/volatilidad/har-1.json").read_text(encoding="utf-8"))
    assert doc["cinta"]["ficheros"] == har["cinta"]["ficheros"] and doc["sigma_version"] == har["version"] == K.V.VERSION
    assert doc["tramos"]["ajuste"][1] < doc["tramos"]["seleccion"][0] and doc["cinta"]["hasta"] == K.HASTA


# --------------------------------------------------------------------------------------------- una cinta inventada
def _cinta(dias: int, semilla: int) -> dict[str, np.ndarray]:
    """Un paseo con la volatilidad de cada día y de cada hora distintas, y las cuatro cifras de cada minuto."""
    g = np.random.default_rng(semilla)
    log_s = np.zeros(dias)
    for d in range(1, dias):
        log_s[d] = 0.9 * log_s[d - 1] + 0.25 * g.standard_normal()
    hora = 1 + 0.6 * np.sin(np.arange(24) / 24 * 2 * np.pi)
    s = 0.0008 * np.exp(np.repeat(log_s, 1440)) * np.repeat(np.tile(hora, dias), 60)
    c_ = 100 * np.exp(np.cumsum(s * g.standard_normal(dias * 1440)))
    o = np.r_[100.0, c_[:-1]]
    roce = 1 + 0.4 * s * np.abs(g.standard_normal(dias * 1440))
    return {"o": o, "h": np.maximum(o, c_) * roce, "l": np.minimum(o, c_) / roce, "c": c_}


TRAMOS = {"ajuste": ("2020-01-01", "2022-06-30"), "seleccion": ("2022-07-01", "2022-10-31"), "usado": ("2022-11-01", "2023-01-31")}
PESOS = (-0.5, 0.4, 0.4, 0.1)


@pytest.fixture(scope="module")
def calculada():
    cinta = _cinta(1127, 7)  # hasta el 2023-01-31
    cinta["h"][500 * 1440 + 77] = np.nan  # un minuto sin precio, en el ajuste
    filas: list = []
    with pytest.MonkeyPatch.context() as m:
        m.setattr(K, "TRAMOS", TRAMOS)
        return cinta, K.una_moneda(cinta, PESOS, filas), filas


@pytest.fixture
def inventada(calculada, monkeypatch):
    """La cinta se calcula una vez; los tramos cortos, solo mientras dura la prueba que los pide."""
    monkeypatch.setattr(K, "TRAMOS", TRAMOS)
    return calculada


def test_nada_de_un_dia_cambia_con_lo_que_pasa_despues(inventada):
    """σ, tercil y perfil del día T son los mismos con la cinta entera, cortada en T o cambiada desde T. Y el control: mover el minuto
    anterior a T sí los mueve."""
    cinta = inventada[0]
    T = 900
    otra = {k: x.copy() for k, x in cinta.items()}
    for k in otra:
        otra[k][T * 1440:] *= np.exp(0.05 * np.sin(np.arange(len(otra[k]) - T * 1440)))

    def sabe(x):
        var, n, horas = K.varianzas(x["c"])
        s = K.sigmas(var, n)
        return s[:T + 1], K.terciles(s)[:T + 1], K.perfiles(horas)[:T + 1]
    entera = sabe(cinta)
    for x in ({k: v[:T * 1440] for k, v in cinta.items()}, otra):
        assert all(np.array_equal(a, b, equal_nan=True) for a, b in zip(entera, sabe(x), strict=True))
    otra["c"][T * 1440 - 1] *= 1.01
    assert sabe(otra)[0][T] != entera[0][T]


@pytest.mark.parametrize("corte", ["2022-06-30", "2022-10-31"])
def test_la_tabla_cortada_en_T_es_la_de_quien_solo_tiene_datos_hasta_T(inventada, corte):
    """Lo que sale del ajuste no ve la selección, y las etiquetas no ven «usado» más que para quitarse."""
    cinta, entera, filas = inventada
    T = G.minuto(corte) + 1440
    fs: list = []
    cortada = K.una_moneda({k: v[:T] for k, v in cinta.items()}, PESOS, fs)
    for m, d in entera["movimientos"].items():
        assert {k: v for k, v in d.items() if k != "q"} == {k: v for k, v in cortada["movimientos"][m].items() if k != "q"}
    for lado, x in entera["contra"].items():
        for t, y in x.items():
            for h, d in y.items():
                assert d["v"] == cortada["contra"][lado][t][h]["v"] and d["n_efectivo"] == cortada["contra"][lado][t][h]["n_efectivo"]
    if corte == "2022-10-31":
        clave = [k for k in filas[0] if k.startswith("sel_")]
        assert [[f[k] for k in clave] for f in filas] == [[f[k] for k in clave] for f in fs if f["sel_n"] or f["que"] != "celda"]
        quitadas = [(a["motivo"], b["motivo"]) for a, b in zip(filas, fs, strict=True) if a["motivo"] != b["motivo"]]
        assert quitadas and {a for a, _ in quitadas} <= {"usado", "celda"}  # «usado» solo quita
        assert all(b in (None, "celda") for _, b in quitadas)


def test_la_ventana_con_un_minuto_sin_precio_queda_fuera_y_contada(inventada):
    cinta, t, _ = inventada
    assert {m: x["sin_precio"] for m, x in t["fuera"].items()} == {str(m): 1 for m in c.MINUTOS}
    e, sube, _ = K.recorridos(cinta, 60)
    assert np.isnan(sube[e == 500 * 1440 + 60]).all() and np.isfinite(sube[e != 500 * 1440 + 60]).all()


def test_mil_casos_sobre_la_cinta_inventada_a_fuerza_bruta(inventada):
    """La cadena entera -σ, perfil, recorrido, tabla- contra un recuento caso a caso, minuto a minuto."""
    cinta, t, _ = inventada
    var, n, horas = K.varianzas(cinta["c"])
    s, perfil, g = K.sigmas(var, n), K.perfiles(horas), np.random.default_rng(11)
    fin = G.minuto(TRAMOS["ajuste"][1]) + 1440
    pasados = {}
    for m in c.PLAZOS:
        r = []
        for e in range(0, fin - m + 1, m):
            d = e // 1440
            f = 1.0 if m == 1440 else sum(perfil[d, int((d + 2) % 7 >= 5), (e // 60 + k) % 24] for k in range(m // 60)) / (m // 60)
            hi, lo, o = cinta["h"][e:e + m], cinta["l"][e:e + m], cinta["o"][e]
            if np.isfinite(s[d] * f) and np.isfinite(hi).all():
                r.append(max(hi.max() / o - 1, 1 - lo.min() / o) / (s[d] * math.sqrt(m / 1440 * f)))
        pasados[m] = np.array(r)
        assert t["movimientos"][str(m)]["n"] == len(r)
    for _ in range(1000):
        m, x = int(g.choice(c.PLAZOS)), float(g.choice(c.X_PCT))
        sigma = float(s[g.integers(G.minuto(TRAMOS["ajuste"][1]) // 1440, len(s) - 1)]) * math.sqrt(m / 1440)
        d = t["movimientos"][str(m)]
        p = c.parte(d["v"], d["n"], c.NIVELES, x / 100 / sigma)
        assert abs(p - (pasados[m] >= x / 100 / sigma).mean()) <= (1 / d["n"] if m == 1440 else 0.002)


# --------------------------------------------------------------------------------------------------- los bordes
def test_llegar_justo_cuenta_y_una_unidad_menos_no():
    n, v = 5, [10_000, 20_000, 30_000, 40_000, 50_000]
    niveles = (0, 0.25, 0.5, 0.75, 1)
    assert [c.parte(v, n, niveles, q) for q in (0.5, 1.0, 3.0, 5.0, 5.0001)] == [1, 1, 0.6, 0.2, 0]
    assert c.parte(v, n, niveles, 3.0001) == 0.4 and c.parte(v, n, niveles, 2.9999) == 0.6  # entre dos seguidos no hay nada que repartir
    salteados = (0, 0.5, 1)  # de 9 se guardan el 1.º, el 5.º y el 9.º: entre dos hay tres más
    assert [c.parte([0, 40_000, 80_000], 9, salteados, q) for q in (4, 4.0001, 6, 8)] == pytest.approx([5 / 9, 4 / 9, 2.5 / 9, 1 / 9], abs=1e-4)


def test_el_tercil_de_un_dia_sale_de_los_365_anteriores_sin_el_propio():
    """Con el propio día dentro, un salto de la volatilidad movería la vara con la que se mide."""
    s = np.arange(1.0, 501.0)
    for i in (K.TERCIL_MIN, 400):
        antes = s[max(0, i - 365):i]
        assert K.limites(s, i) == tuple(float(q) for q in np.quantile(antes, (1 / 3, 2 / 3)))
        otro = s.copy()
        otro[i:] = 1e6
        assert K.limites(otro, i) == K.limites(s, i)
    assert K.limites(s, K.TERCIL_MIN - 1) is None  # con 179 días no hay terciles; con 180, sí


def test_cada_cuantil_deja_por_encima_la_parte_que_dice_su_nombre(tabla):
    """Un p99 que saliera del 98 diría una cola más corta: por encima del p99 queda el 1 %, y así en las 105 distribuciones."""
    vistas = 0
    for a in tabla["activos"].values():
        filas = [(d, c.NIVELES, c.CUANTILES) for d in a["movimientos"].values()]
        filas += [(d, c.NIVELES_EDAD, c.CUANTILES_EDAD) for x in a["contra"].values() for t in x.values() for d in t.values()]
        for d, niveles, cuantiles in filas:
            vistas += 1
            for q in cuantiles:
                assert abs(c.parte(d["v"], d["n"], niveles, c.valor(d, niveles, q)) - (100 - q) / 100) <= 1.5 / d["n"] + 5e-4, (d["n"], q)
    assert vistas == 3 * (len(c.MINUTOS) + len(c.LADOS) * len(c.TERCILES) * len(c.EDADES_H))


@pytest.mark.parametrize(("alto", "bajo", "llega"), [(100.5, 100, 1), (100.499999, 100, 0), (100, 99.5, 1), (100, 99.500001, 0)])
def test_el_X_exacto_de_un_movimiento(alto, bajo, llega):
    """100,5 / 100 - 1 da 0,00499999… en coma flotante: llegar justo cuenta igual."""
    cinta = {"o": np.full(60, 100.0), "h": np.full(60, float(alto)), "l": np.full(60, float(bajo)), "c": np.full(60, 100.0)}
    e, sube, baja = K.recorridos(cinta, 60)
    d = {"v": [0, 10_000], "n": 2}
    tr = K.casos_probabilidad(np.maximum(sube, baja), e, np.array([0.01]), np.array(["seleccion"]), d)
    assert tr["seleccion"]["y"].tolist() == [llega, 0, 0, 0, 0, 0]


def test_los_grupos_incluyen_su_borde_de_abajo():
    assert [c.grupo(p) for p in (0, 0.0499, 0.05, 0.0999, 0.1, 0.15, 0.2, 0.3999, 0.4, 0.6, 0.7999, 0.8, 1)] == [0, 0, 1, 1, 2, 3, 4, 4, 5, 6, 6, 7, 7]


def test_el_tercil_en_su_limite_exacto():
    lim = (0.01, 0.02)
    assert [c.tercil(x, lim) for x in (0.0099, 0.01, 0.010001, 0.02, 0.020001)] == ["tranquilo", "tranquilo", "medio", "medio", "movido"]


@pytest.mark.parametrize(("horas", "dan"), [(1, (1,)), (1.01, (1, 4)), (4, (4,)), (23.99, (12, 24)), (24, (24,)), (24.01, (24, 72)), (72, (72,)),
                                            (72.01, ()), (500, ()), (0.99, ())])
def test_una_edad_de_en_medio_da_sus_dos_vecinas_y_fuera_de_lo_medido_no_hay_dato(horas, dan):
    cuales, motivo = c.edades(horas)
    assert cuales == dan and (motivo is None) == bool(dan) and (motivo is None or motivo.startswith("sin dato: "))


def test_un_caso_que_cruza_el_final_de_su_tramo_no_es_de_ninguno():
    fin = G.minuto("2023-12-31") + 1440
    assert K.tramo(np.array([fin - 241, fin - 240, fin - 239, fin]), 240).tolist() == ["ajuste", "ajuste", "", "seleccion"]


def test_la_semana_empieza_el_lunes_a_las_cero():
    lunes = G.minuto("2024-01-01")
    assert K.semana([lunes - 1, lunes, lunes + 7 * 1440 - 1, lunes + 7 * 1440]).tolist() == [208, 209, 209, 210]


def test_el_perfil_pide_sus_horas_y_cada_hora_usa_su_clase_de_dia():
    horas = {(f, h): (18 if f else 45, (18 if f else 45) * (2.0 if h == 14 else 1.0)) for f in (False, True) for h in range(24)}
    p = c.perfil(horas)
    media = 25 / 24
    assert p[0][14] == pytest.approx(2 / media) and p[1][3] == pytest.approx(1 / media)
    for mala in ((False, 3), (True, 3)):
        assert c.perfil({**horas, mala: (horas[mala][0] - 1, horas[mala][1])}) is None  # una hora menos de las que hacen falta
    assert c.perfil({}) is None and c.perfil({k: (n, 0.0) for k, (n, _) in horas.items()}) is None
    q = ((1.0,) * 24, (3.0,) * 24)
    assert c.factor(q, datetime(2026, 12, 25, 22, tzinfo=UTC), 240) == 2.0  # viernes a las 22: dos horas laborables y dos de sábado


# ------------------------------------------------------------------------------------------------------ las etiquetas
def _mira(li, ls):
    return {"li": li, "ls": ls}


def test_la_regla_de_la_etiqueta():
    bien, nada = _mira(-0.02, 0.02), _mira(None, None)
    assert K.juzga(bien, bien) is None and K.juzga(bien, nada) is None
    assert K.juzga(nada, bien) == "pocos"
    assert K.juzga(_mira(0.0001, 0.02), bien) == "ic" and K.juzga(_mira(0.0, 0.02), bien) is None
    assert K.juzga(_mira(-0.05, 0.05), bien) == "ancho" and K.juzga(_mira(-0.0499, 0.05), bien) is None
    assert K.juzga(bien, _mira(0.001, 0.2)) == "usado" and K.juzga(bien, _mira(-0.5, 0.5)) is None  # en «usado», ancho no es contradecir


@pytest.mark.parametrize(("pasan", "entera", "dichas"), [
    ((9, 5), None, ["ic", "ic"]),  # uno pasa de más y el otro de menos: la celda entera acierta y no avala a ninguno
    ((7, 2), "ic", ["celda", "ic"]),  # el X bueno de una celda mala tampoco se sirve como medido
    ((7, 7), None, [c.MEDIDO, c.MEDIDO])])
def test_la_etiqueta_pide_que_acierten_la_celda_y_cada_X(pasan, entera, dichas):
    """Dos X con 70 de cada 100 dichos, un caso al día; pasan tantos de cada 10 días como se dice."""
    dias = np.arange(500)
    e = np.repeat(G.minuto("2024-01-01") + 1440 * dias, 2)
    x = np.tile([0, 1], len(dias))
    y = np.where(x == 0, np.repeat(dias * 7 % 10, 2) < pasan[0], np.repeat(dias * 7 % 10, 2) < pasan[1]).astype(float)
    sel = {"e": e, "x": x, "p": np.full(len(e), 0.7), "y": y, "g": np.full(len(e), c.grupo(0.7))}
    tabla, filas = K.celdas({"seleccion": sel, "usado": {k: v[:0] for k, v in sel.items()}}, G.minuto("2025-06-30") + 1440)
    assert filas[0]["x"] is None and filas[0]["motivo"] == entera
    assert [tabla[f"6:{x:g}"][0] for x in c.X_PCT[:2]] == dichas


def test_con_29_ventanas_o_9_semanas_no_hay_intervalo():
    fin = G.minuto("2025-06-30") + 1440
    dia = G.minuto("2024-01-01") + 1440 * np.arange(200)

    def mira(e):
        return K.mira(np.full(len(e), 0.5), np.tile([0.0, 1.0], len(e))[:len(e)], e, "seleccion", fin)["li"]
    assert mira(dia[:80:3][:27]) is None and mira(dia[::3][:29]) is None and mira(dia[::3][:30]) is not None
    assert mira(dia[:63]) is None and mira(dia[:64]) is not None  # 9 semanas, 63 casos; 10 semanas


def test_las_celdas_de_la_auditoria_salen_sin_calibrar(tabla):
    """SOL a 1 h con X = 1 % y ETH a 1 día con X = 5 %, entre 10 y 15 dicho: la auditoría de tdisc midió 10,9 -> 18,8 y 10,8 -> 19,6."""
    sol, eth = tabla["activos"]["SOL"]["celdas"]["60"]["2:1"], tabla["activos"]["ETH"]["celdas"]["1440"]["2:5"]
    assert c.MEDIDO not in (sol[0], eth[0]) and sol[2] - sol[1] > 0.05 and eth[2] - eth[1] > 0.05


def test_ninguna_etiqueta_del_fichero_se_regala(tabla):
    """MEDIDO en el fichero = las tres condiciones en CELDAS.tsv, para ese X y para su celda entera."""
    with open(ESTUDIO / "CELDAS.tsv", encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh, delimiter="\t"))
    grupos = {f"{a}-{b}": i for i, (a, b) in enumerate(zip(c.GRUPOS, c.GRUPOS[1:], strict=False))}

    def cumple(f):
        li, ls = (float(f[k]) if f[k] else math.nan for k in ("sel_li", "sel_ls"))
        usado = [float(f[k]) for k in ("usa_li", "usa_ls") if f[k]]
        return li <= 0 <= ls and (ls - li) / 2 < 0.05 and (not usado or usado[0] <= 0 <= usado[1])
    enteras = {(f["moneda"], f["minutos"], f["grupo"]): cumple(f) for f in filas if f["x"] == "todos"}
    medidas = 0
    for f in filas:
        if f["x"] != "todos":
            dicha = tabla["activos"][f["moneda"]]["celdas"][f["minutos"]][f"{grupos[f['grupo']]}:{f['x']}"]
            assert (dicha[0] == c.MEDIDO) == (cumple(f) and enteras[f["moneda"], f["minutos"], f["grupo"]]), f
            assert dicha[3] == int(f["sel_n"]) and dicha[1:3] == pytest.approx([float(f["sel_dicho"]), float(f["sel_visto"])], abs=1e-4)
            medidas += dicha[0] == c.MEDIDO
    assert medidas == sum(x[0] == c.MEDIDO for a in tabla["activos"].values() for k in a["celdas"].values() for x in k.values()) > 0


def test_una_parte_es_medida_solo_si_lo_son_los_dos_cuantiles_que_la_rodean():
    q = {str(k): [c.MEDIDO, 0.1, 9] for k in (20, 50, 80, 95, 99)}
    malo = {**q, "95": ["ancho", 0.1, 9]}
    assert c._etiqueta_parte({"q": q}, 0.13) == (c.MEDIDO, None)
    assert [c._etiqueta_parte({"q": malo}, p)[0] for p in (0.51, 0.2001, 0.2, 0.19, 0.05, 0.03, 0.01, 0.005)] == [
        c.MEDIDO, c.MEDIDO, c.MEDIDO, *[c.SIN_CALIBRAR] * 3, c.MEDIDO, c.MEDIDO]


# ------------------------------------------------------------------------------------------- la tabla que se carga
def _con(tmp_path, cambia) -> None:
    doc = json.loads(K.SALIDA.read_text(encoding="utf-8"))
    cambia(doc)
    (tmp_path / "colas-1.json").write_text(json.dumps(doc), encoding="utf-8")
    c.tabla("colas-1", tmp_path)


@pytest.mark.parametrize("cambia", [
    lambda d: d.update(version="colas-2"), lambda d: d.update(sigma_version=""), lambda d: d.pop("activos"), lambda d: d.update(x_pct=[1]),
    lambda d: d["activos"]["BTC"]["movimientos"]["60"]["v"].pop(), lambda d: d["activos"]["SOL"]["contra"]["largo"]["medio"].pop("72"),
    lambda d: d["activos"]["ETH"]["celdas"]["60"]["2:1"].__setitem__(0, "BIEN"), lambda d: d["activos"]["BTC"]["terciles"].update(limites=[2, 1]),
    lambda d: d["activos"]["BTC"]["movimientos"]["5"]["v"].reverse(), lambda d: d["activos"]["BTC"]["movimientos"]["5"].update(n_efectivo=0)])
def test_una_tabla_a_medias_no_vale(tmp_path, cambia):
    _con(tmp_path, lambda d: None)
    c.tabla.cache_clear()
    with pytest.raises(ValueError, match="colas-1.json"):
        _con(tmp_path, cambia)
    c.tabla.cache_clear()


def test_congela_se_niega_con_otra_cinta(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "lee", lambda *a: pytest.fail("ha leído la cinta"))
    monkeypatch.setattr(G, "ficheros", lambda raiz: "otra\t1\tabc\n")
    with pytest.raises(SystemExit, match="har-1 se ajustó con 042701a95e73"):
        K.congela(tmp_path)


def test_dos_veces_da_los_mismos_bytes_y_una_cinta_que_cambia_no_se_congela(inventada, monkeypatch):
    cinta = inventada[0]
    listas = ["a\t1\tx\n"] * 4 + ["a\t1\tx\n", "a\t1\ty\n"]
    monkeypatch.setattr(G, "ficheros", lambda raiz: listas.pop(0))
    monkeypatch.setattr(K, "lee", lambda raiz, hasta, pub: {"BTC": cinta})
    real = json.loads
    monkeypatch.setattr(K.json, "loads", lambda s: {"cinta": {"ficheros": {"sha256": hashlib.sha256(b"a\t1\tx\n").hexdigest()}}} if '"har-1"' in s else real(s))
    monkeypatch.setattr(K.V, "coeficientes", lambda: {"activos": {"BTC": {"w": PESOS}}})
    uno = K.congela(Path("nada"))
    assert uno == K.congela(Path("nada"))
    with pytest.raises(SystemExit, match="ha cambiado mientras se leía"):
        K.congela(Path("nada"))


# ------------------------------------------------------------------------------------------------ lo que se contesta
def _pide(tabla, activo="BTC", sigma=0.03, perfil=LLANO, motivo=None):
    a = tabla["activos"][activo]
    x = (a, activo, sigma, perfil, LUNES_14, motivo, None if perfil else "sin dato: el perfil")
    return c.horizontes(*x), c.maximo(*x)


def test_la_respuesta_se_rehace_a_mano(tabla):
    h, m = _pide(tabla)
    assert [(f["h"], f["x_pct"]) for f in h] == [(k, x) for k in (1, 4, 24) for x in c.X_PCT]
    assert all(a["probabilidad"] >= b["probabilidad"] for a, b in zip(h, h[1:], strict=False) if a["h"] == b["h"])  # a más X, menos veces
    d = tabla["activos"]["BTC"]["movimientos"]["60"]
    assert h[1]["probabilidad"] == pytest.approx(c.parte(d["v"], d["n"], c.NIVELES, 0.01 / (0.03 / math.sqrt(24))), rel=1e-12)
    assert (h[1]["desde"], h[1]["hasta"], h[12]["desde"]) == (LUNES_14, LUNES_14.replace(hour=15), LUNES_14.replace(hour=0))
    assert [f["minutos"] for f in m] == list(c.MINUTOS) and all(0 < f["p50_pct"] < f["p95_pct"] < f["p99_pct"] for f in m)
    # las dos cifras no se contradicen: la probabilidad de llegar al p95 es el 5 %
    s = c.sigma_plazo(0.03, 60)
    assert c.parte(d["v"], d["n"], c.NIVELES, m[2]["p95_pct"] / 100 / s) == pytest.approx(0.05, abs=1e-3)


def test_el_doble_de_sigma_dobla_los_cuantiles_y_el_perfil_solo_toca_lo_de_menos_de_un_dia(tabla):
    uno, dos = _pide(tabla)[1], _pide(tabla, sigma=0.06)[1]
    assert [b["p99_pct"] / a["p99_pct"] for a, b in zip(uno, dos, strict=True)] == pytest.approx([2] * 5)
    movida = ((4.0,) * 24, (1.0,) * 24)
    assert [b["p50_pct"] / a["p50_pct"] for a, b in zip(uno, _pide(tabla, perfil=movida)[1], strict=True)] == pytest.approx([2, 2, 2, 2, 1])


def test_sin_pronostico_no_hay_cifra_y_sin_perfil_solo_la_del_dia(tabla):
    h, m = _pide(tabla, sigma=None, motivo="sin dato: no hay pronóstico")
    assert all(f["probabilidad"] is None and f["etiqueta"] is None and f["motivo"] == "sin dato: no hay pronóstico" and f["texto"] is None for f in h)
    assert all(f["p50_pct"] is None and f["cuantiles"] is None and f["motivo"] for f in m)
    h, m = _pide(tabla, perfil=None)
    assert [f["probabilidad"] is None for f in h] == [True] * 12 + [False] * 6 and h[0]["motivo"] == "sin dato: el perfil"
    assert [f["p50_pct"] is None for f in m] == [True] * 4 + [False]


def test_la_etiqueta_que_se_sirve_es_la_de_su_moneda_plazo_grupo_y_X(tabla):
    a = copy.deepcopy(tabla["activos"]["BTC"])
    for k in a["celdas"].values():
        for x in k:
            k[x] = [c.MEDIDO, 0.5, 0.5, 99]
    p = c.horizontes(a, "BTC", 0.03, LLANO, LUNES_14, None, None)
    f = p[1]
    assert {x["etiqueta"] for x in p if x["seleccion"]["n"]} == {c.MEDIDO}
    a["celdas"]["60"][f"{c.grupo(f['probabilidad'])}:1"] = ["ic", 0.5, 0.7, 40]
    q = c.horizontes(a, "BTC", 0.03, LLANO, LUNES_14, None, None)
    assert [x["etiqueta"] == y["etiqueta"] for x, y in zip(p, q, strict=True)] == [i != 1 for i in range(18)]
    assert q[1]["seleccion"] == {"dicho": 0.5, "visto": 0.7, "n": 40} and q[1]["motivo"] == c.MOTIVOS["ic"]
    del a["celdas"]["60"][f"{c.grupo(f['probabilidad'])}:1"]
    sin = c.horizontes(a, "BTC", 0.03, LLANO, LUNES_14, None, None)[1]
    assert (sin["etiqueta"], sin["motivo"], sin["seleccion"]["n"]) == (c.SIN_CALIBRAR, c.SIN_CASOS, 0)


def test_en_contra_en_el_tercil_de_hoy_y_con_la_sigma_de_hoy(tabla):
    a = tabla["activos"]["ETH"]
    lo, hi = a["terciles"]["limites"]
    for sigma, t in ((lo * 0.9, "tranquilo"), ((lo + hi) / 2, "medio"), (hi * 1.2, "movido")):
        d = a["contra"]["corto"][t]["24"]
        f = c.a_su_edad(a, "ETH", "corto", 24, sigma, None)
        assert f["n"] == d["n"] and f["n_efectivo"] == d["n_efectivo"] < d["n"] and f["parte"] is None
        assert f["p80_pct"] == pytest.approx(100 * sigma * c.valor(d, c.NIVELES_EDAD, 80)) and f"Día {t}." in f["texto"]
        x = c.a_su_edad(a, "ETH", "corto", 24, sigma, f["p80_pct"])["parte"]
        assert x["parte"] == pytest.approx(0.2, abs=0.01)
    assert c.a_su_edad(a, "ETH", "corto", 24, hi, 100)["parte"]["parte"] == 0


# ------------------------------------------------------------------------------------------------------ los textos
MEDIDA = {"etiqueta": c.MEDIDO, "motivo": None, "seleccion": {"dicho": 0.2, "visto": 0.21, "n": 900}}
SIN = {"etiqueta": c.SIN_CALIBRAR, "motivo": c.MOTIVOS["ic"], "seleccion": {"dicho": 0.109, "visto": 0.188, "n": 948}}


def test_el_texto_medido_va_en_enteros_de_100():
    assert c.texto_probabilidad("BTC", 60, 1.0, 0.2149, MEDIDA) == (
        "Con la volatilidad de hoy, 21 de cada 100 veces BTC se mueve un 1 % o más en una hora, hacia arriba o hacia abajo. "
        "Es una frecuencia, no un aviso de dirección.")
    assert "menos de 1 de cada 100" in c.texto_probabilidad("BTC", 240, 10.0, 0.0, MEDIDA)
    assert "más de 99 de cada 100" in c.texto_probabilidad("BTC", 1440, 0.5, 1.0, MEDIDA)


def test_sin_calibrar_lo_dice_antes_que_la_cifra():
    t = c.texto_probabilidad("SOL", 60, 1.0, 0.112, SIN)
    assert t.startswith("SIN CALIBRAR: ") and t.index("10,9 de cada 100, pasó 18,8 (n 948") < t.index("11,2 %") and "11 de cada 100" not in t
    vacia = c.texto_probabilidad("SOL", 60, 1.0, 0.112, {**SIN, "seleccion": {"dicho": None, "visto": None, "n": 0}})
    assert vacia.startswith(f"SIN CALIBRAR: {c.SIN_CASOS}.")


def test_los_cuantiles_medidos_van_delante_y_los_demas_detras_de_su_aviso():
    filas = [{"p": 50, "pct": 1.1, "etiqueta": c.MEDIDO, "motivo": None}, {"p": 95, "pct": 3.456, "etiqueta": c.SIN_CALIBRAR, "motivo": "x"}]
    assert c.texto_cuantiles("En contra", filas, "Fin.") == "En contra: 50 de cada 100, un 1,10 % o más. SIN CALIBRAR: p95 = 3,46 % (x). Fin."
    assert c.texto_cuantiles("En contra", filas[1:], "Fin.") == "SIN CALIBRAR, En contra: p95 = 3,46 % (x). Fin."


def test_ningun_texto_aconseja_ni_dice_hacia_donde(tabla):
    textos = [*c.MOTIVOS.values(), c.SIMULADAS, c.MEDICION]
    for activo, a in tabla["activos"].items():
        for sigma in (0.01, 0.03, 0.08):
            h, m = _pide(tabla, activo, sigma)
            textos += [f["texto"] for f in (*h, *m)]
            textos += [t for lado in c.LADOS for e in c.EDADES_H for x in (c.a_su_edad(a, activo, lado, e, sigma, 2.0),) for t in (x["texto"], x["parte"]["texto"])]
    assert len(textos) > 390
    for t in textos:
        for mala in ("compra", "vende", "vender", "entra ya", "sal ya", "cierra", "cerrar", "mueve el stop", "stop detrás", "más seguro", "subirá", "bajará", "recomend"):
            assert mala not in t.lower(), t
        if "% de veces" in t or "cuando esta cuenta dijo" in t:
            assert t.startswith("SIN CALIBRAR"), t
    assert all("entradas simuladas" in t and "no tus operaciones" in t and "no dice si el precio va a volver" in t for t in textos if t.startswith(("Día", "De cada 100 entradas")))
