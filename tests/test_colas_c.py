"""T53-C · lo que reparó la auditoría del panel de colas, sin base: la hora de entrada, las dos preguntas, lo que se ha movido hoy, las
semillas y los pesos, qué quiere decir MEDIDO, cada motivo con su texto y el perfil en memoria. Las cifras del fichero, contra un
recuento que no importa nada de app/ ni de scripts/ (investigacion/2026-12-colas/cuenta_aparte.py --contra)."""

from __future__ import annotations

import asyncio
import copy
import csv
import math
import re
import types
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest
from test_colas import (  # noqa: F401 - las fixtures
    CUANDO,
    ESTUDIO,
    LLANO,
    LUNES_14,
    PESOS,
    TRAMOS,
    K,
    _hoy,
    _pide,
    c,
    calculada,
    inventada,
    tabla,
)

from app.rutas import colas as ruta

G = K.G
P95 = [(p, s, h) for p in c.PREGUNTAS for s in c.LADOS for h in c.EDADES_H]


def _tsv(nombre):
    with open(ESTUDIO / nombre, encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


# ------------------------------------------------------------------------------- lo que decide: el recuento de aparte
def test_ningun_p95_medido_se_pasa_mas_de_8_de_cada_100_a_ninguna_hora_ni_con_ningun_ritmo(tabla):  # noqa: F811
    """Las tablas de la auditoría, contadas otra vez con las dos σ y en los dos tramos. Con prisa solo cuenta donde se sirve MEDIDO."""
    filas = _tsv("TRES_TABLAS.tsv")
    for f in filas:
        assert float(f["pasa"]) <= 8 and all(float(f[t] or 0) <= 8 for t in c.TERCILES), f
        for k in range(4 if f["con_prisa"] == "si" else 2):
            assert float(f[f"r{k}"]) <= 8, f
    suyas = {(f["moneda"], f["que"], int(f["minutos"])) for f in filas}
    esperadas = {(m, "movimiento", int(k)) for m, a in tabla["activos"].items() for k, d in a["movimientos"].items() if d["q"]["95"][0] == c.MEDIDO}
    esperadas |= {(m, f"{p} {s}", 60 * h) for m, a in tabla["activos"].items() for p, s, h in P95
                  if any(x[0] == c.MEDIDO for t in c.TERCILES for x in a["contra"][p][s][t][str(h)]["q"]["95"])}
    assert suyas == esperadas and all(len([f for f in filas if (f["moneda"], f["que"], int(f["minutos"])) == x]) == 4 for x in suyas)
    avisa = {f"{p} {s}": tabla["avisa"][p] for p, s, _ in P95} | {"movimiento": [m / 60 for m in tabla["avisa"]["movimientos"]]}
    assert all((f["con_prisa"] == "no") == (int(f["minutos"]) / 60 in avisa[f["que"]]) for f in filas)


def test_mil_casos_en_contra_dan_lo_que_la_cuenta_aparte(tabla):  # noqa: F811
    casos = _tsv("CUENTA_APARTE_CONTRA.tsv")
    assert len(casos) == 1000 and len({(x["moneda"], x["pregunta"], x["lado"], x["horas"]) for x in casos}) == 3 * len(P95)
    for x in casos:
        d = tabla["activos"][x["moneda"]]["contra"][x["pregunta"]][x["lado"]][x["tercil"]][x["horas"]]
        assert d["n"] == int(x["n"])
        q = float(x["contra_pct"]) / 100 / float(x["sigma"])
        ix = c.nodos(d["n"], c.NIVELES_EDAD)
        k = min(np.searchsorted(d["v"], q * c.UNIDAD), len(ix) - 1)
        hueco = max(ix[k] - ix[max(k - 1, 0)], 1) / d["n"]
        assert abs(c.parte(d["v"], d["n"], c.NIVELES_EDAD, q) - int(x["llegan"]) / d["n"]) <= hueco + 1e-9, x


# --------------------------------------------------------------------------------------------- 1 · la hora de entrada
def test_los_grupos_de_hora_en_sus_bordes():
    assert [c.grupo_hora(h) for h in (0, 7, 8, 12, 13, 15, 16, 23)] == [0, 0, 1, 1, 2, 2, 3, 3]
    assert sorted(h for a, b in c.GRUPOS_HORA for h in range(a, b + 1)) == list(range(24))


@pytest.mark.parametrize("h", [1, 4, 72])
def test_una_entrada_en_cada_hora_en_punto_con_su_recorrido(inventada, h):  # noqa: F811
    cinta = inventada[0]
    e, sube, baja = K.en_punto(cinta, h)
    assert np.array_equal(e, np.arange(len(e)) * 60) and e[-1] + 60 * h == len(cinta["o"])
    for k in np.random.default_rng(1).integers(0, len(e), 200).tolist() + [500 * 24 + 1, len(e) - 1]:
        i = int(e[k])
        hi, lo = cinta["h"][i:i + 60 * h], cinta["l"][i:i + 60 * h]
        if np.isnan(hi).any():
            assert np.isnan(sube[k]) and np.isnan(baja[k])
        else:
            assert (sube[k], baja[k]) == pytest.approx((hi.max() / cinta["o"][i] - 1, 1 - lo.min() / cinta["o"][i]), abs=1e-12)


@pytest.mark.parametrize(("pregunta", "lado", "h"), [("cumple", "largo", 1), ("entro", "corto", 4), ("cumple", "corto", 24), ("entro", "largo", 72)])
def test_en_contra_a_fuerza_bruta(inventada, pregunta, lado, h):  # noqa: F811
    """La distribución de cada tercil, rehecha entrada a entrada: el día que manda es el de cumplir la edad o el de entrar, y solo a 1 y
    4 h entra el perfil de las horas que cubre."""
    cinta, t, _ = inventada
    var, n, horas = K.varianzas(cinta["c"])
    s, perfil = K.sigmas(var, n), K.perfiles(horas)
    ter, fin = K.terciles(s), G.minuto(TRAMOS["ajuste"][1]) + 1440
    suyos = {k: [] for k in range(3)}
    for e in range(0, fin - 60 * h + 1, 60):
        dia = (e + 60 * h if pregunta == "cumple" else e) // 1440
        f = np.mean([perfil[dia, int((x // 24 + 2) % 7 >= 5), x % 24] for x in range(e // 60, e // 60 + h)]) if h in (1, 4) else 24 / h
        w = cinta["l"][e:e + 60 * h].min() if lado == "largo" else cinta["h"][e:e + 60 * h].max()
        x = max(0, (1 - w / cinta["o"][e]) if lado == "largo" else w / cinta["o"][e] - 1)
        if ter[dia] >= 0 and np.isfinite(x / s[dia] / f) and np.isfinite(cinta["h"][e:e + 60 * h]).all():
            suyos[ter[dia]].append(x / (s[dia] * math.sqrt(h / 24 * f)))
    for i, nombre in enumerate(c.TERCILES):
        d = t["contra"][pregunta][lado][nombre][str(h)]
        v = np.sort(suyos[i])
        assert d["n"] == len(v) and np.allclose(np.array(d["v"]) / c.UNIDAD, v[list(c.nodos(len(v), c.NIVELES_EDAD))], atol=1e-4)


def test_la_etiqueta_que_se_sirve_es_la_del_grupo_de_la_hora_de_entrada(tabla):  # noqa: F811
    a = copy.deepcopy(tabla["activos"]["BTC"])
    for d in a["contra"]["cumple"]["largo"]["movido"].values():
        for q in d["q"]:
            d["q"][q] = [[c.MEDIDO, 0.05, 90 + g] for g in range(4)]
    a["contra"]["cumple"]["largo"]["movido"]["1"]["q"]["95"][2] = ["ic", 0.16, 77]
    for hora, si in ((12, True), (13, False), (15, False), (16, True)):
        f = c.a_su_edad(a, _hoy(), "cumple", "largo", 1, LUNES_14.replace(hour=hora), 1.0)
        p95 = f["cuantiles"][2]
        assert (p95["p"], p95["etiqueta"] == c.MEDIDO, p95["seleccion"]["n"] == 77) == (95, si, not si) and f["grupo_de_entrada"][:2] <= f"{hora:02d}"


def test_a_1_y_4_horas_la_sigma_es_la_de_las_horas_que_cubre_y_a_las_demas_la_del_dia(tabla):  # noqa: F811
    a, movida = tabla["activos"]["BTC"], ((1.0,) * 13 + (4.0,) * 3 + (1.0,) * 8, (1.0,) * 24)
    for h, veces in ((1, 2.0), (4, math.sqrt(13 / 4)), (12, 1.0), (24, 1.0), (72, 1.0)):
        x, y = (c.a_su_edad(a, _hoy(perfil=p), "entro", "largo", h, LUNES_14.replace(hour=13), None)["p95_pct"] for p in (LLANO, movida))
        assert y / x == pytest.approx(veces)
    d = a["contra"]["entro"]["largo"]["movido"]["1"]
    assert c.a_su_edad(a, _hoy(), "entro", "largo", 1, LUNES_14, None)["p95_pct"] == pytest.approx(3 / math.sqrt(24) * c.valor(d, c.NIVELES_EDAD, 95))
    sin = c.a_su_edad(a, _hoy(perfil=None), "entro", "largo", 4, LUNES_14, 1.0)
    assert sin["p95_pct"] is sin["cuantiles"] is sin["parte"] is None and sin["motivo"] == "sin dato: el perfil"


def test_la_hora_de_entrada_se_cuenta_hacia_atras_o_es_la_de_ahora():
    ahora = datetime(2026, 12, 22, 14, 37, tzinfo=UTC)
    assert c.entrada("cumple", ahora, 4) == ahora.replace(hour=10, minute=0) and c.entrada("entro", ahora, 4) == ahora.replace(minute=0)
    assert c.entrada("cumple", ahora, 1.5).hour == 13 and c.entrada("cumple", ahora, 1.7).hour == 12
    assert c.entrada("cumple", ahora, 72) == datetime(2026, 12, 19, 14, tzinfo=UTC)


def test_ocho_justos_de_cada_cien_no_quitan_y_uno_mas_si():
    pasa, hora, g = np.zeros(200), np.repeat([5, 9], 100), np.tile([1, 3], 100)[:, None]
    pasa[:8] = 1
    assert not K.ocho(pasa, hora, g)[0].any()
    pasa[8] = 1
    por_hora, por_ritmo = K.ocho(pasa, hora, g)
    assert np.flatnonzero(por_hora).tolist() == [5] and not por_ritmo.any()
    assert np.flatnonzero(K.ocho(pasa, hora, np.where(np.arange(200) < 50, 3, -1)[:, None])[1]).tolist() == [3]  # sin cociente, no cuenta


def test_el_tope_de_cada_etiqueta_va_despues_del_de_las_horas_y_este_otra_vez_detras(inventada, monkeypatch):  # noqa: F811
    """Puesto antes no solo quitaba: sin la que se pasa, su hora bajaba de 8 y otras se quedaban con MEDIDO (tres en colas-2). Aquí las 10Z se
    pasan mientras sus tres terciles lleven MEDIDO, y las 14Z en cuanto falte alguno; y «tranquilo» se pasa él solo de 00 a 12Z."""
    z, cuentas, llenas = K.Moneda(inventada[0], PESOS), [], []
    monkeypatch.setattr(K, "decide", lambda casos, hasta, *_: (None, K.columnas({
        w: {t: K.mira(*x, t, hasta, K.semana, 1) for t, x in de.items()} for w, de in casos.items()})))

    def ocho(pasa, hora, g):
        cuentas.append(int(((hora >= 8) & (hora <= 12)).sum()))
        mal = np.zeros(24, bool)
        if llenas:
            mal[10] = cuentas[-1] == llenas[(len(cuentas) - 1) % 4]
            mal[14] = not mal[10]
        return mal, np.zeros(4, bool)

    def quedan():
        cuentas.clear()
        return {(t, g) for t, d in K.en_contra(z, "entro", "largo", 1, [], K.avisos()).items() for g, x in enumerate(d["q"]["95"]) if x[0] == c.MEDIDO}
    sola = K.se_pasa_sola
    monkeypatch.setattr(K, "ocho", ocho)
    monkeypatch.setattr(K, "se_pasa_sola", lambda fila: False)
    assert quedan() == {(t, g) for t in c.TERCILES for g in range(4)} and min(cuentas[:4]) > 0
    llenas += cuentas[:4]
    monkeypatch.setattr(K, "se_pasa_sola", lambda fila: "tranquilo" in fila["que"] and fila["horas"] in ("00-07", "08-12"))
    assert quedan() == {("medio", 0), ("movido", 0), *((t, 3) for t in c.TERCILES)}
    fila = {"sel_visto": 0.08, "usa_visto": None, "har_sel_visto": 0.08, "har_usa_visto": 0.03}
    assert not sola(fila) and all(sola({**fila, k: 0.0801}) for k in fila)


def test_lo_visto_en_calma_sale_solo_de_las_horas_a_menos_de_la_mitad():
    y, p, g = np.array([1.0, 0.0, 1.0]), np.array([0.5, 0.1, 0.3]), np.array([[0, 0, 1], [0, 2, 3], [1, 1, 0]])
    assert K.calma(y, g) == [0.75, 4] and K.calma(y, g, p) == [0.35, 0.75, 4] and K.deprisa(y, g) == [[0.0, 1], [0.0, 1]]
    assert K.calma(y, np.where(g == 0, 1, g)) == [None, 0]


# --------------------------------------------------------------------------------------------- 2 · dos preguntas
def test_cada_pregunta_tiene_su_cuenta_y_dice_para_quien_no_vale(tabla):  # noqa: F811
    a = tabla["activos"]["ETH"]
    calma = _hoy("ETH", sigma=a["terciles"]["limites"][0] * 0.9)
    uno, dos = (c.a_su_edad(a, calma, p, "largo", 24, LUNES_14, 3.0) for p in c.PREGUNTAS)
    assert dos["p95_pct"] > 1.15 * uno["p95_pct"]  # lo que vio la auditoría: abrir en un día tranquilo no es cumplir en uno tranquilo
    assert "HOY cumplen 24 h" in uno["texto"] and "No vale para una que se abre hoy." in uno["texto"] and "No vale para una que se abre hoy." in uno["parte"]["texto"]
    assert "se abren ahora, a 24 h vista" in dos["texto"] and "No vale para una que ya está abierta." in dos["texto"] and "HOY cumplen" not in dos["parte"]["texto"]


# --------------------------------------------------------------------------------------------- 3 · lo que se ha movido hoy
def test_el_cociente_en_sus_bordes_exactos():
    assert [c.grupo_cociente(r) for r in (0, 0.4999999, 0.5, 2.0, 2.0000001, 4.0, 4.0000001)] == [0, 0, 1, 1, 2, 2, 3]
    e = np.array([0])
    for r, g in ((0.4999, 0), (0.5, 1), (2.0, 1), (2.0001, 2), (4.0, 2), (4.0001, 3), (np.nan, -1)):
        assert K.grupos_de(e, 60, np.array([r])).tolist() == [[g]]


def test_el_cociente_de_la_respuesta_es_el_que_se_midio(inventada):  # noqa: F811
    cinta = inventada[0]
    var, n, horas = K.varianzas(cinta["c"])
    s, perfil = K.sigmas(var, n), K.perfiles(horas)
    coc = K.cocientes(horas, s, perfil)
    for h in (600 * 24, 600 * 24 + 1, 603 * 24 + 14, 700 * 24 + 23, len(var) * 24):
        ahora = G.ORIGEN + timedelta(hours=h)
        cierres = cinta["c"][h * 60 - 181:h * 60].tolist()
        assert c.cociente(c.varianza(cierres), s[h // 24], perfil[h // 24].tolist(), ahora) == pytest.approx(coc[h], rel=1e-9)
    real = sum(math.log(cinta["c"][k] / cinta["c"][k - 5]) ** 2 for k in range(700 * 1440 - 176, 700 * 1440, 5))
    assert c.varianza(cinta["c"][700 * 1440 - 181:700 * 1440].tolist()) == pytest.approx(real, rel=1e-12)


def test_por_encima_del_doble_no_hay_medido_a_plazo_corto_y_se_dice_lo_que_se_vio(tabla):  # noqa: F811
    a = copy.deepcopy(tabla["activos"]["BTC"])
    for k in a["celdas"].values():
        for x in k:
            k[x] = [c.MEDIDO, 0.3, 0.3, 99, [[0.311, 0.506, 80], [0.317, 0.711, 40]], [0.3, 0.2, 70]]
    for d in a["movimientos"].values():
        d["q"], d["deprisa"] = {q: [c.MEDIDO, 0.05, 99] for q in d["q"]}, {q: [[0.14, 300], [0.2, 50]] for q in d["deprisa"]}
    en_dos = [c.horizontes(a, _hoy(cociente=r)) for r in (1.0, 2.0)]
    assert en_dos[0] == en_dos[1] and c.maximo(a, _hoy(cociente=0.5)) == c.maximo(a, _hoy(cociente=2.0))  # de la mitad al doble no cambia nada
    for r, visto in ((2.0000001, 0.506), (4.0, 0.506), (4.0000001, 0.711)):
        h, m = c.horizontes(a, _hoy(cociente=r)), c.maximo(a, _hoy(cociente=r))
        con = [f for f in h if f["seleccion"]["n"]]
        assert {(f["h"], f["etiqueta"]) for f in con} == {(1, c.SIN_CALIBRAR), (4, c.SIN_CALIBRAR), (24, c.MEDIDO)}
        cortas = [f for f in con if f["h"] < 24]
        assert {(f["motivo"], f["deprisa"]["visto"]) for f in cortas} == {("hoy se mueve más de lo previsto: pasa más a menudo", visto)}
        assert all(f["texto"].count("Hoy se mueve más de lo previsto: pasa más a menudo.") == 1 and f"pasó {100 * visto:.1f}".replace(".", ",") in f["texto"] for f in cortas)
        assert [f["cuantiles"][1]["etiqueta"] for f in m] == [c.SIN_CALIBRAR] * 4 + [c.MEDIDO] and "con las 3 horas anteriores así, se pasaron 14,0" in m[2]["texto"].replace("20,0", "14,0")


def _medido_todo(a):
    """Una moneda con MEDIDO en todas partes: lo que quite el ritmo se ve."""
    a = copy.deepcopy(a)
    for k in a["celdas"].values():
        for x in k:
            k[x][0] = c.MEDIDO
    for d in a["movimientos"].values():
        for q in d["q"].values():
            q[0] = c.MEDIDO
    for p, s, h in P95:
        for t in c.TERCILES:
            for q in a["contra"][p][s][t][str(h)]["q"].values():
                for x in q:
                    x[0] = c.MEDIDO
    return a


def test_por_debajo_de_la_mitad_tampoco_hay_medido_donde_se_aparta_mas_de_cinco_puntos(tabla):  # noqa: F811
    """La mitad justa no cambia nada; por debajo, SIN CALIBRAR en los plazos de EN_CALMA y con lo que se vio así. Los demás, como estaban."""
    a = _medido_todo(tabla["activos"]["BTC"])
    normal, calma = (_hoy(cociente=r) for r in (0.5, 0.4999999))
    for x, y in zip(c.horizontes(a, normal), c.horizontes(a, calma), strict=True):
        assert y["probabilidad"] == x["probabilidad"] and x["calma"] is None and y["deprisa"] is None
        if x["seleccion"]["n"]:
            suya = a["celdas"][str(60 * x["h"])][f"{c.grupo(x['probabilidad'])}:{x['x_pct']:g}"][5]
            assert (x["etiqueta"], y["etiqueta"], y["motivo"]) == (c.MEDIDO, c.SIN_CALIBRAR, c.CALMA) and list(y["calma"].values()) == suya
            assert y["texto"].count("Hoy se mueve menos de lo previsto: pasa menos a menudo.") == 1 and "con las 3 horas anteriores así" in y["texto"]
    for x, y in zip(c.maximo(a, normal), c.maximo(a, calma), strict=True):
        calla = x["minutos"] in c.EN_CALMA["movimientos"]
        assert (y == x) != calla and {q["etiqueta"] for q in y["cuantiles"]} == {c.SIN_CALIBRAR if calla else c.MEDIDO}
        assert calla == all(q["calma"] == dict(zip(("visto", "n"), a["movimientos"][str(x["minutos"])]["calma"][str(q["p"])], strict=True)) for q in y["cuantiles"])
    for p, s, h in P95:
        x, y = (c.a_su_edad(a, z, p, s, h, LUNES_14, 2.0) for z in (normal, calma))
        calla = h in c.EN_CALMA[p]
        assert (y == x) != calla and {q["etiqueta"] for q in (*y["cuantiles"], y["parte"])} == {c.SIN_CALIBRAR if calla else c.MEDIDO}
        assert calla == ("Hoy se mueve menos de lo previsto: pasa menos a menudo" in y["texto"]) == (y["parte"]["motivo"] == c.CALMA)


def test_en_calma_ninguna_etiqueta_medido_que_se_sirve_se_aparta_mas_de_cinco_puntos(tabla):  # noqa: F811
    """Con lo que dice la propia tabla de los casos en calma: los plazos de EN_CALMA son justo los que tienen alguna que se aparta más."""
    lejos = {k: set() for k in c.EN_CALMA}
    for a in tabla["activos"].values():
        for m in c.PLAZOS:
            lejos["movimientos"] |= {m for x in a["celdas"][str(m)].values() if x[0] == c.MEDIDO and x[5][2] >= 30 and abs(x[5][1] - x[5][0]) > 0.05}
        filas = [("movimientos", m, q, [x], d["calma"][q]) for m in c.MINUTOS for d in (a["movimientos"][str(m)],) for q, x in d["q"].items()]
        filas += [(p, h, q, x, d["calma"][q]) for p, s, h in P95 for t in c.TERCILES for d in (a["contra"][p][s][t][str(h)],) for q, x in d["q"].items() if q != "20"]
        for que, plazo, q, etiquetas, (visto, n) in filas:
            if any(e[0] == c.MEDIDO for e in etiquetas) and n >= 30 and round(abs(visto - (1 - int(q) / 100)), 6) > 0.05:  # sin redondear, 1 - 0,95 pasa de 0,05 y un p95 con 0 vistos contaría
                lejos[que].add(plazo)
    assert lejos == {k: set(v) for k, v in c.EN_CALMA.items()}


@pytest.mark.parametrize(("h", "calla"), [(1, True), (4, True), (24, False)])
def test_en_contra_tambien_calla_con_prisa(tabla, h, calla):  # noqa: F811
    a = copy.deepcopy(tabla["activos"]["BTC"])
    for q, x in a["contra"]["entro"]["largo"]["movido"][str(h)]["q"].items():
        a["contra"]["entro"]["largo"]["movido"][str(h)]["q"][q] = [[c.MEDIDO, 0.05, 99] for _ in x]
    for r in (2.0, 2.01, None):
        f = c.a_su_edad(a, _hoy(cociente=r), "entro", "largo", h, LUNES_14, 2.0)
        si = not calla or r == 2.0
        assert {x["etiqueta"] for x in (*f["cuantiles"], f["parte"])} == {c.MEDIDO if si else c.SIN_CALIBRAR}
        if not si:
            assert {x["motivo"] for x in (*f["cuantiles"], f["parte"])} == {c.DEPRISA if r else c.SIN_RITMO}
            assert all((x["deprisa"] is not None) == (r is not None) for x in f["cuantiles"])


def test_sin_las_velas_de_las_tres_horas_no_hay_medido_y_lo_demas_conserva_su_motivo(tabla):  # noqa: F811
    con, sin = _pide(tabla), _pide(tabla, cociente=None)
    for x, y in zip(con[0], sin[0], strict=True):
        assert y["probabilidad"] == x["probabilidad"]
        if x["h"] == 24 or x["etiqueta"] != c.MEDIDO:
            assert y == x
        else:
            assert (y["etiqueta"], y["motivo"]) == (c.SIN_CALIBRAR, c.SIN_RITMO) and "Faltan velas" in y["texto"] or c.SIN_RITMO in y["texto"]
    assert not any(q["etiqueta"] == c.MEDIDO for f in sin[1][:4] for q in f["cuantiles"])


def test_el_pronostico_se_dice_en_la_hora_del_lector():
    escrita = datetime(2026, 12, 22, 0, 1, tzinfo=UTC)
    assert c.prevista(escrita, datetime(2026, 12, 22, 14, 37, tzinfo=UTC)) == "Con la volatilidad prevista ayer a las 18:01 (CDMX)"
    for ahora, dia in ((datetime(2026, 12, 22, 5, 59, 59, tzinfo=UTC), "hoy"), (datetime(2026, 12, 22, 6, tzinfo=UTC), "ayer")):
        assert c.prevista(escrita, ahora) == f"Con la volatilidad prevista {dia} a las 18:01 (CDMX)"
    assert "hoy a las 06:30" in c.prevista(datetime(2026, 12, 22, 12, 30, tzinfo=UTC), datetime(2026, 12, 22, 14, tzinfo=UTC))


# --------------------------------------------------------------------------------------------- 4 · semillas y pesos
def _r(li=-0.01, ls=0.01, li_max=-0.005, ls_min=0.005, semi=0.012, dicho=0.3):
    return {"li": li, "ls": ls, "li_max": li_max, "ls_min": ls_min, "semi_max": semi, "dicho": dicho, "visto": dicho, "n": 99}


def _decide(monkeypatch, r, tope=K.ANCHO, baja=False):
    """`decide` con lo que daría cada mirada ya puesto: el caso lleva el nombre de su σ y de su tramo."""
    monkeypatch.setattr(K, "mira", lambda w, *_: r[w[0]][w[1]])
    return K.decide({w: {t: ((w, t), None, None) for t in K.FUERA} for w in r}, 0, tope, baja)[0]


@pytest.mark.parametrize(("w", "t", "malo", "motivo"), [
    ("mes", "seleccion", {"li_max": 1e-9}, "semilla"), ("mes", "seleccion", {"ls_min": -1e-9}, "semilla"), ("mes", "seleccion", {"semi": 0.05}, "semilla"),
    ("mes", "usado", {"li_max": 1e-9}, "semilla"), ("mes", "usado", {"li": 0.001, "li_max": 0.002}, "usado"), ("mes", "seleccion", {"ls": -0.001}, "ic"),
    ("har", "seleccion", {"li_max": 1e-9}, "pesos"), ("har", "usado", {"ls_min": -1e-9}, "pesos"), ("har", "seleccion", {"semi": 0.05}, "pesos"),
    ("mes", "usado", {"semi": 0.4}, None), ("har", "usado", {"semi": 0.4}, None), ("mes", "seleccion", {"li_max": 0.0, "ls_min": 0.0}, None)])
def test_medido_pide_las_20_semillas_y_las_dos_sigmas(monkeypatch, w, t, malo, motivo):
    assert _decide(monkeypatch, {a: {b: _r(**(malo if (a, b) == (w, t) else {})) for b in K.FUERA} for a in ("mes", "har")}) == motivo


def test_las_semillas_son_veinte_y_lo_peor_sale_de_todas():
    assert len(set(K.SEMILLAS)) == 20 and K.SEMILLAS[0] == 32053
    e = G.minuto("2024-01-01") + 1440 * np.arange(500)
    y = np.random.default_rng(5).random(500) < 0.3
    fin = G.minuto("2025-06-30") + 1440
    r = K.mira(np.full(500, 0.3), y.astype(float), e, "seleccion", fin)
    x = K.intervalo(y - 0.3, K.semana(e), K.bloques("seleccion", fin))
    assert np.array_equal(K.intervalo(y - 0.3, K.semana(e), K.bloques("seleccion", fin), 1), x[:1]) and x.shape == (20, 2) and len(set(x[:, 0])) > 10
    assert (r["li"], r["ls"]) == tuple(x[0]) and (r["li_max"], r["ls_min"]) == (x[:, 0].max(), x[:, 1].min())
    assert r["semi_max"] == pytest.approx((x[:, 1] - x[:, 0]).max() / 2) and r["li"] <= r["li_max"] and r["ls_min"] <= r["ls"]


def test_las_13_que_se_fueron_de_las_36_y_por_que(tabla):  # noqa: F811
    """De las 36 X con MEDIDO en colas-1 quedan 23, y ninguna otra la ha ganado. En «celda», la que cae es la de su grupo entero."""
    fuera = {"BTC": {"60 5:1": "semilla", "240 4:3": "pesos", "240 7:1": "celda", "1440 7:0.5": "celda"},
             "ETH": {"240 0:3": "ancho", "240 0:5": "semilla", "240 0:10": "semilla", "240 3:3": "pesos", "1440 0:10": "ancho", "1440 7:2": "celda"},
             "SOL": {"60 5:1": "celda", "240 4:2": "celda", "240 6:2": "celda"}}
    for m, x in fuera.items():
        for k, motivo in x.items():
            plazo, celda = k.split()
            assert tabla["activos"][m]["celdas"][plazo][celda][0] == motivo, (m, k)
    assert tabla["medidas"]["probabilidad"][0] == 36 - sum(map(len, fuera.values())) == 23


# --------------------------------------------------------------------------------------------- 5 · qué quiere decir MEDIDO
def test_con_menos_de_cinco_dicho_el_margen_no_llega_a_la_mitad_de_lo_dicho(monkeypatch):
    for semi, dicho, baja, motivo in ((0.0099, 0.02, True, None), (0.01, 0.02, True, "ancho"), (0.01, 0.02, False, None), (0.024, 0.0499, True, None)):
        r = {w: {t: _r(li=-semi, ls=semi, semi=semi, dicho=dicho) for t in K.FUERA} for w in ("mes", "har")}
        assert _decide(monkeypatch, r, baja=baja) == motivo


def test_el_p99_tambien_pide_la_mitad_de_lo_que_dice(tabla):  # noqa: F811
    p99 = [f for f in _tsv("CUANTILES.tsv") if f["cuantil"] == "99" and not f["motivo"]]
    assert p99 and all(float(f["sel_semi_max"]) < 0.005 and float(f["har_sel_semi_max"]) < 0.005 for f in p99)


def test_cuantas_pueden_tener_mas_error():
    g = np.random.default_rng(3)
    real, margen = g.normal(0, 0.03, 4000), g.uniform(0.005, 0.02, 4000)
    visto = real + g.normal(0, margen)
    filas = [{"sel_visto": 0.5 + d, "sel_dicho": 0.5, "sel_li": d - 1.96 * s, "sel_ls": d + 1.96 * s, "motivo": None if abs(d) < 1.96 * s and s < 0.0255 else "ic"}
             for d, s in zip(visto, margen, strict=True)]
    n, mal = K.pueden_fallar(filas)
    de_verdad = sum(abs(r) > 0.05 for r, f in zip(real, filas, strict=True) if not f["motivo"])
    assert n == sum(not f["motivo"] for f in filas) and abs(mal - de_verdad) <= max(3, 3 * math.sqrt(de_verdad + 1)) and mal >= 1


def test_la_respuesta_dice_que_quiere_decir_medido(tabla):  # noqa: F811
    assert c.que_es_medido({"probabilidad": [30, 1], "contra": [9, 2]}, {"probabilidad": "de probabilidad"}) == (
        "MEDIDO: de media, el error medido es menor de 5 puntos; de estas 30 etiquetas de probabilidad, 1 puede tener más.")
    n = {"probabilidad": sum(x[0] == c.MEDIDO for a in tabla["activos"].values() for k in a["celdas"].values() for x in k.values()),
         "movimiento": sum(x[0] == c.MEDIDO for a in tabla["activos"].values() for d in a["movimientos"].values() for x in d["q"].values()),
         "contra": sum(x[0] == c.MEDIDO for a in tabla["activos"].values() for p, s, h in P95 for t in c.TERCILES
                       for q, y in a["contra"][p][s][t][str(h)]["q"].items() if q != "20" for x in y)}
    assert {k: v[0] for k, v in tabla["medidas"].items()} == n and all(1 <= v[1] < v[0] for v in tabla["medidas"].values())


# --------------------------------------------------------------------------------------------- 6 · cada motivo, con su texto
def test_cada_motivo_del_fichero_sale_como_sin_calibrar_con_su_texto(tabla):  # noqa: F811
    """Todas las etiquetas del fichero, una a una, por la función que las sirve: MEDIDO solo si la tabla lo dice, y si no el motivo suyo."""
    vistos = set()

    def mira(e, fila):
        vistos.add(e)
        assert (fila["etiqueta"], fila["motivo"]) == ((c.MEDIDO, None) if e == c.MEDIDO else (c.SIN_CALIBRAR, c.MOTIVOS[e])), (e, fila)
    for a in tabla["activos"].values():
        for m in c.PLAZOS:
            for k, x in a["celdas"][str(m)].items():
                g, equis = k.split(":")
                fila = c._celda(a, m, (c.GRUPOS[int(g)] + 0.01) / 100, float(equis), True, 1.0)
                mira(x[0], fila)
                assert fila["seleccion"] == {"dicho": x[1], "visto": x[2], "n": x[3]}
                texto = c.texto_probabilidad("BTC", m, float(equis), x[1], fila, CUANDO)
                assert ("Sin calibrar" in texto) == (x[0] != c.MEDIDO) == (x[0] != c.MEDIDO and c.MOTIVOS[x[0]] in texto)
        for m in c.MINUTOS:
            d = a["movimientos"][str(m)]
            for f in c._cuantiles(d, c.NIVELES, c.CUANTILES, 0.01, True, 1.0):
                mira(d["q"][str(f["p"])][0], f)
        for p, s, h in P95:
            for t in c.TERCILES:
                d = a["contra"][p][s][t][str(h)]
                for g in range(4):
                    for f in c._cuantiles(d, c.NIVELES_EDAD, (20, *c.CUANTILES_EDAD), 0.01, True, 1.0, g):
                        mira(d["q"][str(f["p"])][g][0], f)
    assert vistos >= {c.MEDIDO, "ic", "ancho", "pocos", "usado", "celda", "cola", "semilla", "pesos"} and vistos <= {c.MEDIDO, *c.MOTIVOS}


@pytest.mark.parametrize("motivo", sorted(c.MOTIVOS))
def test_un_motivo_plantado_sale_en_las_dos_respuestas(tabla, motivo):  # noqa: F811
    a = copy.deepcopy(tabla["activos"]["BTC"])
    for k in a["celdas"].values():
        for x in k:
            k[x][0] = motivo
    for d in a["movimientos"].values():
        d["q"] = {q: [motivo, 0.1, 50] for q in d["q"]}
    for d in a["contra"]["entro"]["corto"]["movido"].values():
        d["q"] = {q: [[motivo, 0.1, 50]] * 4 for q in d["q"]}
    texto = c.MOTIVOS[motivo]
    h, m = c.horizontes(a, _hoy()), c.maximo(a, _hoy())
    assert {f["etiqueta"] for f in h} == {c.SIN_CALIBRAR} == {q["etiqueta"] for f in m for q in f["cuantiles"]}
    assert {f["motivo"] for f in h if f["seleccion"]["n"]} == {texto} == {q["motivo"] for f in m for q in f["cuantiles"]}
    for f in (*[f for f in h if f["seleccion"]["n"]], *m):
        assert "Sin calibrar: " in f["texto"] and f["texto"].lower().count(texto.lower()) == 1
    e = c.a_su_edad(a, _hoy(), "entro", "corto", 24, LUNES_14, 3.0)
    assert e["parte"]["etiqueta"] == c.SIN_CALIBRAR and e["parte"]["motivo"] == texto and e["texto"].lower().count(texto.lower()) == 1


# --------------------------------------------------------------------------------------------- 7 · el perfil en memoria
class _Pool:
    """Cuenta las lecturas y las conexiones que hay a la vez."""

    def __init__(self):
        self.lecturas, self.abiertas, self.a_la_vez, self.falla, self.de_ayer, self.sigue = [], 0, 0, False, 24, asyncio.Event()

    @asynccontextmanager
    async def acquire(self):
        self.abiertas += 1
        self.a_la_vez = max(self.a_la_vez, self.abiertas)
        try:
            yield self
        finally:
            self.abiertas -= 1


@pytest.fixture
def lee(monkeypatch):
    async def horas(pool, symbol, dia):
        pool.lecturas.append((symbol, dia))
        await pool.sigue.wait()
        if pool.falla:
            raise ConnectionError("se fue la base")
        return {"de": (symbol, dia, len(pool.lecturas))}, pool.de_ayer
    monkeypatch.setattr(ruta, "datos", types.SimpleNamespace(horas=horas))


HOY = date(2026, 12, 22)


async def test_cuatro_a_la_vez_hacen_una_lectura_y_ocupan_una_conexion(lee):
    pool, p = _Pool(), ruta.Perfiles()
    cuatro = [asyncio.create_task(p.horas(pool, "BTC", HOY)) for _ in range(4)]
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    pool.sigue.set()
    r = await asyncio.gather(*cuatro)
    assert pool.lecturas == [("BTC", HOY)] and pool.a_la_vez == 1 and all(x is r[0] for x in r)
    assert await p.horas(pool, "BTC", HOY) is r[0] and len(pool.lecturas) == 1


async def test_se_pierde_al_cambiar_el_dia_la_version_la_moneda_o_el_proceso(lee, monkeypatch):
    pool, p = _Pool(), ruta.Perfiles()
    pool.sigue.set()
    await p.horas(pool, "BTC", HOY)
    manana = await p.horas(pool, "BTC", HOY + timedelta(days=1))
    assert manana["de"][1] == HOY + timedelta(days=1)  # nunca el de ayer
    for k, cambia in enumerate((lambda: monkeypatch.setattr(ruta.c, "VERSION", "colas-9"), lambda: monkeypatch.setattr(ruta.v, "VERSION", "har-9"))):
        cambia()
        await p.horas(pool, "BTC", HOY + timedelta(days=1))
        assert len(pool.lecturas) == 3 + k
    await p.horas(pool, "ETH", HOY + timedelta(days=1))
    await ruta.Perfiles().horas(pool, "BTC", HOY + timedelta(days=1))
    assert len(pool.lecturas) == 6 and (await p.horas(pool, "BTC", HOY + timedelta(days=1)))["de"][0] == "BTC" and len(pool.lecturas) == 6


async def test_un_fallo_no_se_guarda_y_quien_se_va_no_deja_sin_perfil_a_los_demas(lee):
    pool, p = _Pool(), ruta.Perfiles()
    pool.falla = True
    dos = [asyncio.create_task(p.horas(pool, "BTC", HOY)) for _ in range(2)]
    await asyncio.sleep(0)
    pool.sigue.set()
    assert all(isinstance(x, ConnectionError) for x in await asyncio.gather(*dos, return_exceptions=True)) and len(pool.lecturas) == 1
    pool.falla, pool.sigue = False, asyncio.Event()
    primera, segunda = (asyncio.create_task(p.horas(pool, "BTC", HOY)) for _ in range(2))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    primera.cancel()
    await asyncio.sleep(0)
    pool.sigue.set()
    assert (await segunda)["de"] == ("BTC", HOY, 2) and primera.cancelled() and not p._en_curso


async def test_si_a_ayer_le_falta_una_hora_se_sirve_y_se_vuelve_a_leer(lee):
    pool, p = _Pool(), ruta.Perfiles()
    pool.sigue.set()
    pool.de_ayer = 23
    await p.horas(pool, "BTC", HOY)
    await p.horas(pool, "BTC", HOY)
    pool.de_ayer = 24
    await p.horas(pool, "BTC", HOY)
    await p.horas(pool, "BTC", HOY)
    assert len(pool.lecturas) == 3


# --------------------------------------------------------------------------------------------- 8 · los textos
MEDIDA = {"etiqueta": c.MEDIDO, "motivo": None, "deprisa": None, "seleccion": {"dicho": 0.2, "visto": 0.21, "n": 900}}
SIN = {"etiqueta": c.SIN_CALIBRAR, "motivo": c.MOTIVOS["ic"], "deprisa": None, "seleccion": {"dicho": 0.018, "visto": 0.014, "n": 1948}}


def test_los_textos_de_una_probabilidad():
    assert c.texto_probabilidad("BTC", 60, 1.0, 0.2149, MEDIDA, CUANDO) == (
        "Con la volatilidad prevista ayer a las 18:01 (CDMX), 21 de cada 100 veces BTC se mueve un 1 % o más en una hora.")
    assert c.texto_probabilidad("SOL", 60, 0.5, 0.0204, SIN, CUANDO) == (
        "SOL, un 0,5 % o más en una hora. Sin calibrar: da 2 de cada 100. En 2024-25 dijo 1,8 y pasó 1,4 (n 1.948): se aparta más de lo que explica el azar.")
    con_prisa = {**SIN, "motivo": c.DEPRISA, "deprisa": {"dicho": 0.311, "visto": 0.506, "n": 80}}
    assert c.texto_probabilidad("BTC", 60, 1.0, 0.31, con_prisa, CUANDO) == (
        "BTC, un 1 % o más en una hora. Sin calibrar: da 31 de cada 100. Hoy se mueve más de lo previsto: pasa más a menudo. "
        "En 2024-25, con las 3 horas anteriores así, dijo 31,1 y pasó 50,6 (n 80).")
    nunca = {**SIN, "seleccion": {"dicho": 0.0004, "visto": 0.0, "n": 60}}
    assert "dijo menos de 0,1 y no pasó ninguna de 60 veces" in c.texto_probabilidad("BTC", 60, 10.0, 0.0, nunca, CUANDO)


@pytest.mark.parametrize(("p", "dice"), [(0.0, "menos de 1 de cada 1.000"), (0.00099, "menos de 1 de cada 1.000"), (0.001, "1 de cada 1.000"),
                                         (0.0099, "10 de cada 1.000"), (0.01, "1 de cada 100"), (0.2149, "21 de cada 100"), (0.99, "99 de cada 100"),
                                         (0.9905, "990 de cada 1.000"), (0.9991, "más de 999 de cada 1.000"), (1.0, "más de 999 de cada 1.000")])
def test_nunca_se_dice_cero(p, dice):
    assert c._veces(p) == dice


def test_los_cuantiles_medidos_delante_y_cada_motivo_una_vez():
    base = {"deprisa": None, "seleccion": {"n": 1350}}
    f = [{"p": 50, "pct": 0.44, "etiqueta": c.MEDIDO, "motivo": None, **base}, {"p": 80, "pct": 1, "etiqueta": c.SIN_CALIBRAR, "motivo": "zeta", **base},
         {"p": 95, "pct": 1.418, "etiqueta": c.SIN_CALIBRAR, "motivo": "x y", **base}, {"p": 99, "pct": 3.3, "etiqueta": c.SIN_CALIBRAR, "motivo": "zeta", **base}]
    assert c.texto_cuantiles("En una hora", f[:1]) == "En una hora: la mitad de las veces, menos de 0,44 %."
    assert c.texto_cuantiles("En una hora", f) == (
        "En una hora: la mitad de las veces, menos de 0,44 %. Sin calibrar: 20 de cada 100, más de 1,00 %; 1 de cada 100, más de 3,30 % (zeta); "
        "5 de cada 100, más de 1,42 % (x y); n 1.350.")
    assert c.texto_cuantiles("De cada 100", f, "habían ido") == (
        "De cada 100, 50 habían ido más de un 0,44 % en contra. Sin calibrar: 20 habían ido más de un 1,00 % en contra; 1, más de un 3,30 % (zeta); "
        "5, más de un 1,42 % (x y); n 1.350.")
    prisa = [{**x, "etiqueta": c.SIN_CALIBRAR, "motivo": c.DEPRISA, "deprisa": {"visto": v, "n": 527}} for x, v in zip(f[1:], (0.355, 0.158, 0.0), strict=True)]
    assert c.texto_cuantiles("De cada 100", prisa, "van") == (
        "De cada 100, sin calibrar: 20 van más de un 1,00 % en contra; 5, más de un 1,42 %; 1, más de un 3,30 %. Hoy se mueve más de lo previsto: pasa más "
        "a menudo. En 2024-25, con las 3 horas anteriores así, se pasaron 35,5, 15,8 y menos de 0,1 de cada 100 (n 527).")


def test_ningun_texto_aconseja_ni_dice_hacia_donde_ni_nunca(tabla):  # noqa: F811
    textos = [*c.MOTIVOS.values(), *c.PREGUNTAS.values(), c.SIMULADAS, c.MEDICION, c.DEPRISA, c.CALMA, c.SIN_RITMO, ruta.NOTA, c.que_es_medido(tabla["medidas"], ruta.NOMBRES)]
    for activo, a in tabla["activos"].items():
        for sigma in (0.01, 0.03, 0.08):
            for r in (0.3, 1.0, 3.0, 9.0, None):
                h, m = _pide(tabla, activo, sigma=sigma, cociente=r)
                textos += [f["texto"] for f in (*h, *m)]
                textos += [t for p, s, e in P95 for x in (c.a_su_edad(a, _hoy(activo, sigma=sigma, cociente=r), p, s, e, LUNES_14, 2.0),)
                           for t in (x["texto"], x["parte"]["texto"])]
    assert len(textos) > 2000
    for t in textos:
        for mala in ("compra", "vende", "vender", "entra ya", "sal ya", "cierra", "cerrar", "mueve el stop", "stop", "más seguro", "subirá", "bajará", "recomend"):
            assert mala not in t.lower(), t
        assert not re.search(r"(?<![\d,.])0(,0+)? (%|de cada)", t) and "None" not in t and "nan" not in t.lower() and ".." not in t, t
        assert len(t) < 560 and t.lower().count("sin calibrar") <= 1, (len(t), t)
