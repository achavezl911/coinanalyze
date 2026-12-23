"""M2: la lectura de la tabla de objetivo antes que stop (app/toques.py). Pura: sin red, base ni reloj."""
import ast
import json
import math
import re
import sys
from datetime import UTC, datetime, timedelta

import pytest

from app import anatomia
from app import toques as T

AHORA = datetime(2026, 12, 22, 15, tzinfo=UTC)
SIGMA = {"valor": 0.02, "horizonte_h": 24, "hora": AHORA - timedelta(hours=15), "version": "v-prueba"}


def _celda(o, s, ms=0):
    saldo = 100 * (o - s) // 2                                             # como con objetivo = stop y las que vencen, a cero
    return [o, s, ms, 100 * o - 50, 100 * o + 50, 100 * s - 50, 100 * s + 50, 100 * (100 - o - s) - 50, 100 * (100 - o - s) + 50,
            saldo, saldo - 100, saldo + 100]


def _cruda():
    """Tres pasos de stop, uno mas de objetivo, y 100 ventanas por bloque; el segundo periodo cuenta un caso mas de objetivo."""
    filas = [[(30, 40), (35, 20), (40, 10)], [(20, 45), (25, 30), (30, 12)], [(8, 50), (10, 35), (3, 0)], [(2, 52), (4, 40), (1, 0)]]
    cubre = {str(h): dict.fromkeys(T.CIFRAS, 94.0) for h in (8, 24)}
    def bloque(m, lado, h, p, k):
        return {"moneda": m, "lado": lado, "horizonte_h": h, "periodo": p, "n": 100, "n_efectivo": 100, "meses": 12, "ensanche": dict.fromkeys(T.CIFRAS, 1.1) | {"ninguno": 1.6},
                "primera": "2021-01-01T00:00Z", "ultima": "2022-01-01T00:00Z", "fuera": {}, "sigma_min": 0.01, "sigma_max": 0.05,
                "celdas": [[_celda(o + k if o else 0, s) for o, s in f] for f in filas]}
    return {"version": "prueba", "estado": "SIN CALIBRAR", "fuente": {"texto": "cinta de prueba", "hasta": "2026-11-13T00:00Z"},
            "sigma": {"version": "s"}, "monedas": ["BTC"], "horizontes_h": [8, 24], "rejilla_sigma": {"objetivo": [0.5, 1.0, 2.0, 6.0], "stop": [0.5, 1.0, 2.0]},
            "columnas": list(T.COLUMNAS), "error_regla": {h: {"hasta_4": {"p95": p}, "de_4_a_8": {"p95": 11 * p}} for h, p in (("8", 1), ("24", 2))},
            "margen": {"texto": "95 % por meses", "cobertura": {"paseo": "un paseo", "medidas": {"16": cubre, "45": cubre}},
                       "un_ano": {"medido": {str(h): dict.fromkeys(T.CIFRAS, [90, 100]) for h in (8, 24)}}},
            "periodos": [{"id": "a", "desde": "2020-01-01", "hasta": "2025-06-30"}, {"id": "b", "desde": "2025-07-01", "hasta": "2026-11-12"}],
            "bloques": [bloque("BTC", lado, h, p, k) for lado in T.LADOS for h in (8, 24) for k, p in enumerate("ab")]}


TABLA = T.prepara(_cruda())


def _pide(d_obj=1.0, d_stop=1.0, lado="largo", h=24, sigma=SIGMA, momento=AHORA, tabla=TABLA, **k):
    s = T.LADOS[lado] * (0.02 if h == 24 else 0.02 * math.sqrt(h / 24))
    return T.mide("BTC", lado, 100.0, 100 * math.exp(d_obj * s), 100 * math.exp(-d_stop * s), h, sigma, momento, tabla=tabla, **k)


def _valores(r, k=0):
    return {n: f["valor"] for n, f in r["periodos"][k]["frecuencias"].items()}


# ---------------------------------------------------------------- las celdas
def test_en_un_paso_exacto_usa_una_celda_y_sus_cuentas():
    r = _pide(1.0, 1.0)
    assert r["disponible"] and r["estado"] == "SIN CALIBRAR" and [p["periodo"] for p in r["periodos"]] == ["a", "b"]
    p = r["periodos"][0]
    assert p["celdas"] == [{"objetivo_sigma": 1.0, "stop_sigma": 1.0, "peso": 1.0, "objetivo": 25, "stop": 30, "mismo_minuto": 0, "ninguno": 45}]
    assert (p["n"], p["n_efectivo"], p["meses"]) == (100, 100, 12)
    assert _valores(r) == {"objetivo": 0.25, "stop": 0.30, "ninguno": 0.45} and _valores(r, 1)["objetivo"] == 0.26
    assert p["frecuencias"]["objetivo"]["ic95"] == [0.245, 0.255] and p["frecuencias"]["ninguno"]["ic95"] == [0.445, 0.455]
    assert _valores(_pide(1.0, 0.5))["objetivo"] == 0.20 and _valores(_pide(0.5, 1.0))["objetivo"] == 0.35   # filas = objetivo


def test_entre_pasos_reparte_por_logaritmo_entre_los_vecinos():
    r = _pide(math.sqrt(0.5), 1.0)                                        # a medio camino, en logaritmo, de 0,5 y 1
    c = r["periodos"][0]["celdas"]
    assert [(x["objetivo_sigma"], x["stop_sigma"], x["peso"]) for x in c] == [(0.5, 1.0, 0.5), (1.0, 1.0, 0.5)]
    assert _valores(r) == {"objetivo": 0.30, "stop": 0.25, "ninguno": 0.45}
    cuatro = _pide(0.6, 0.8)["periodos"][0]["celdas"]
    assert len(cuatro) == 4 and sum(x["peso"] for x in cuatro) == pytest.approx(1, abs=2e-4)
    assert r["regla"]["error"] == {"p95": 2} and r["distancias"]["objetivo_sigma"] == 0.7071


def test_los_bordes_de_la_rejilla_entran_y_un_pelo_fuera_no():
    assert T.vecinos(0.5, [0.5, 1, 2]) == [(0, 1.0)] and T.vecinos(2.0, [0.5, 1, 2]) == [(2, 1.0)]
    assert T.vecinos(0.5 * (1 - 1e-6), [0.5, 1, 2]) == [] == T.vecinos(2 * (1 + 1e-6), [0.5, 1, 2])
    assert _pide(0.5, 2.0)["disponible"]
    for r, quien, hasta in ((_pide(0.499, 1.0), "objetivo", "6"), (_pide(6.001, 1.0), "objetivo", "6"), (_pide(1.0, 2.001), "stop", "2")):
        assert not r["disponible"] and "periodos" not in r
        assert r["motivo"].startswith(f"sin dato: el {quien} está a ") and f"la tabla va de 0,50 a {hasta},00" in r["motivo"]


def test_el_objetivo_llega_mas_lejos_que_el_stop_y_dice_su_propio_error():
    assert _valores(_pide(6.0, 1.0))["objetivo"] == 0.04 and [c["objetivo_sigma"] for c in _pide(3.0, 1.0)["periodos"][0]["celdas"]] == [2.0, 6.0]
    for d, p95 in ((3.9, 2), (4.0, 2), (4.0 * (1 + 1e-6), 22), (6.0, 22)):
        assert _pide(d, 1.0)["regla"]["error"] == {"p95": p95}, d


def test_largo_y_corto_piden_su_bloque_con_precios_espejo():
    assert _valores(_pide(1.0, 0.5, "corto")) == _valores(_pide(1.0, 0.5, "largo"))
    t = _cruda()
    for b in t["bloques"]:
        if b["lado"] == "corto":
            b["celdas"][1][1] = _celda(11, 22)
    t = T.prepara(t)
    assert _valores(_pide(tabla=t, lado="corto"))["objetivo"] == 0.11 and _valores(_pide(tabla=t))["objetivo"] == 0.25


def test_una_celda_a_cero_no_da_un_margen_de_anchura_cero():
    f = _pide(2.0, 2.0)["periodos"][0]["frecuencias"]
    assert f["stop"] == {"valor": 0.0, "ic95": None, "motivo": f["stop"]["motivo"]} and "sin dato" in f["stop"]["motivo"]
    assert _pide(1.5, 2.0)["periodos"][0]["frecuencias"]["stop"]["ic95"] is None    # basta con que una de las usadas este a cero


def test_el_margen_se_da_solo_con_bastantes_casos_sin_solape_a_los_dos_lados():
    k, b = T.CASOS_MINIMOS, {"n": 4000, "n_efectivo": 1000}
    assert [T.con_margen(x, b) for x in (0, 4 * k - 1, 4 * k, 4000 - 4 * k, 4000 - 4 * k + 1, 4000)] == [False, False, True, True, False, False]
    t = _cruda()
    for b in t["bloques"]:
        b["celdas"][1][1] = _celda(k - 1, 60)
        b["celdas"][0][1] = _celda(60, k - 1)
    t = T.prepara(t)
    p = _pide(1.0, 1.0, tabla=t, comision_pb=11)["periodos"][0]
    assert p["frecuencias"]["objetivo"]["ic95"] is None and f"{k - 1} veces de 100, unas {k - 1},0 entre las 100 sin solaparse; hacen falta {k}" in p["frecuencias"]["objetivo"]["motivo"]
    assert p["frecuencias"]["objetivo"]["valor"] == (k - 1) / 100 and p["frecuencias"]["stop"]["ic95"]
    for d in (1.0, 0.5):                                                  # la diferencia pide los casos del objetivo y los del stop
        c = _pide(d, 1.0, tabla=t, comision_pb=11)["periodos"][0]["coste"]["diferencia"]
        assert c["ic95"] is None and "sin dato" in c["motivo"] and c["valor"] is not None
    assert _pide(1.0, 0.5, tabla=t, comision_pb=11)["periodos"][0]["coste"]["diferencia"]["motivo"] is None


def test_cada_periodo_dice_lo_que_cubre_su_margen_con_el_numero_de_meses_mas_parecido():
    t = _cruda()
    t["margen"]["cobertura"]["medidas"]["45"] = {h: dict.fromkeys(T.CIFRAS, 95.5) for h in ("8", "24")}
    for b, meses in zip(t["bloques"], [30, 31] * 4, strict=True):
        b["meses"] = meses
    a, b = _pide(tabla=T.prepara(t))["periodos"]
    assert a["margen"] == {"nivel_pct": 95, "ensanche": {"objetivo": 1.1, "stop": 1.1, "ninguno": 1.6, "diferencia": 1.1},
                           "cobertura_medida_pct": {"con_meses": 16, **dict.fromkeys(T.CIFRAS, 94.0)}, "un_ano_contiene_la_media_pct": dict.fromkeys(T.CIFRAS, 90.0)}
    assert b["margen"]["cobertura_medida_pct"]["con_meses"] == 45 and b["margen"]["cobertura_medida_pct"]["stop"] == 95.5


@pytest.mark.parametrize("cifra", T.CIFRAS)
def test_la_cifra_que_un_ano_de_cinta_no_sostiene_se_queda_sin_margen_a_ese_plazo_y_solo_ella(cifra):
    """90 de 100 basta; 899 de 1.000 no, aunque redondee a 89,9; y si no se pudo mirar, tampoco."""
    t = _cruda()
    medido = t["margen"]["un_ano"]["medido"]
    for contado, queda in (([90, 100], True), ([899, 1000], False), ([900, 1000], True), ([0, 0], False)):
        medido["24"][cifra] = contado
        for h in (8, 24):
            p = _pide(h=h, tabla=T.prepara(t), comision_pb=11)["periodos"][1]
            suyos = {**p["frecuencias"], "diferencia": p["coste"]["diferencia"]}
            for k, x in suyos.items():
                if h == 24 and k == cifra and not queda:
                    assert x["ic95"] is None and x["valor"] is not None and x["motivo"].startswith("margen sin dato a 24 horas: el de un solo año")
                    assert ("lo cumplen 899 de 1000" in x["motivo"]) == (contado[1] == 1000)
                else:
                    assert x["ic95"] and x["motivo"] is None, (h, k)


def test_la_etiqueta_es_de_un_plazo_y_una_banda_de_stops_con_sus_dos_bordes(monkeypatch):
    assert set(T.BANDAS) == {4, 8, 24, 72, 216} and set(T.BANDAS.values()) == {None}
    r = _pide(h=24)
    assert r["estado"] == "SIN CALIBRAR" and r["calibracion"] == {"stops_comprobados_pct": None, "motivo": "ningún stop a 24 horas ha pasado la nota preregistrada"}
    assert r["texto"].endswith(f" Es lo que pasó, no un pronóstico. {T.NO_VE}")
    monkeypatch.setitem(T.BANDAS, 24, (0.02, 0.025))
    for d, dentro in ((1.0, True), (1.25, True), (1.1, True), (1.0 - 1e-6, False), (1.25 + 1e-6, False), (0.6, False), (2.0, False)):
        for lado in T.LADOS:
            r = _pide(1.0, d, lado)
            assert r["estado"] == ("PASÓ LA NOTA" if dentro else "SIN CALIBRAR"), d
            assert r["texto"].startswith(f"{r['estado']}. ") and r["calibracion"]["stops_comprobados_pct"] == [2.0, 2.5]
            assert r["calibracion"]["motivo"] == (None if dentro else "solo pasaron la nota los stops del 2,00 al 2,50 %; este sigue SIN CALIBRAR")
    assert _pide(1.0, 1.0, h=8)["estado"] == "SIN CALIBRAR"                # el plazo de al lado no se entera
    assert _pide(20.0, 1.1)["estado"] == "SIN CALIBRAR"                    # y sin cifras no hay etiqueta que valga
    monkeypatch.setitem(T.BANDAS, 24, (0.02, 0.02))                       # paso un solo stop: esa distancia y ninguna mas
    assert [_pide(1.0, d)["estado"] for d in (1.0, 1.001)] == ["PASÓ LA NOTA", "SIN CALIBRAR"]


def test_a_216_horas_se_dice_desde_hoy_que_no_se_podra_comprobar_aunque_alguien_le_ponga_banda(monkeypatch):
    assert T.NO_COMPROBABLES == (216,)
    monkeypatch.setitem(T.BANDAS, 216, (0.02, 0.09))
    r = T.mide("BTC", "largo", 1e5, 1.09e5, 9.3e4, 216, SIGMA | {"valor": 0.07, "horizonte_h": 216}, AHORA)
    assert r["disponible"] and r["estado"] == "SIN CALIBRAR" and r["texto"].endswith(" A 216 horas no se podrá comprobar.") and T.NO_VE not in r["texto"]
    assert r["calibracion"] == {"stops_comprobados_pct": None, "motivo": "a 216 horas no se podrá comprobar: harían falta unos 16 años de datos nuevos"}


def test_a_72_horas_la_respuesta_dice_que_una_tabla_que_acierta_puede_quedarse_sin_calibrar_y_a_los_demas_plazos_no():
    """La frase, escrita aqui a proposito: si desaparece de la respuesta, nadie le dice al dueno lo que vale un «no cumple»."""
    frase = "A 72 horas, una tabla que acierta se queda SIN CALIBRAR hasta una de cada cuatro veces."
    for h, sg in ((4, .01), (8, .014), (24, .023), (72, .04), (216, .07)):
        r = T.mide("BTC", "largo", 1e5, 1e5 * math.exp(sg), 1e5 * math.exp(-sg), h, SIGMA | {"valor": sg, "horizonte_h": h}, AHORA)
        assert r["disponible"], r["motivo"]
        assert r["texto"].endswith(f" {T.NO_VE} {frase}") if h == 72 else "que acierta" not in r["texto"], h


def test_las_dos_coberturas_dicen_que_son_del_margen_y_no_del_objetivo():
    r = _pide()
    dicho = r["regla"]["margen_medido_con"]
    assert dicho.startswith("un paseo. ") and "del margen y no del objetivo" in dicho
    for clave in ("cobertura_medida_pct", "un_ano_contiene_la_media_pct"):
        assert clave in dicho and all(clave in p["margen"] for p in r["periodos"])


# ---------------------------------------------------------------- lo que no se puede medir
@pytest.mark.parametrize("cambio,motivo", [
    ({"objetivo": 100.0}, "el objetivo es igual a la entrada"), ({"stop": 100.0}, "el stop es igual a la entrada"),
    ({"objetivo": 99.0}, "el objetivo está en el lado contrario"), ({"stop": 101.0}, "el stop está en el lado contrario"),
    ({"lado": "corto"}, "el objetivo está en el lado contrario"), ({"lado": "LONG"}, "largo o corto"), ({"lado": None}, "largo o corto"),
    ({"moneda": "BNB"}, "solo mide BTC"), ({"moneda": ["BTC"]}, "solo mide BTC"), ({"horizonte_h": 12}, "solo mide plazos de 8, 24"), ({"horizonte_h": 24.0}, "plazos"),
    ({"entrada": None}, "falta la entrada"), ({"stop": 0}, "falta el stop"), ({"objetivo": math.nan}, "falta el objetivo"),
    ({"stop": True}, "falta el stop"), ({"entrada": math.inf}, "falta la entrada"), ({"entrada": -5}, "falta la entrada"),
    ({"sigma": None}, "no hay σ"), ({"sigma": SIGMA | {"valor": 0}}, "no hay σ"),
    ({"sigma": SIGMA | {"valor": None}}, "no hay σ"), ({"sigma": SIGMA | {"version": None}}, "versión"),
    ({"sigma": SIGMA | {"valor": 2.0}}, "tanto por uno"), ({"sigma": SIGMA | {"horizonte_h": 72}}, "la σ es de 72 horas"),
    ({"sigma": SIGMA | {"horizonte_h": None}}, "de qué plazo"), ({"sigma": SIGMA | {"hora": None}}, "hora"), ({"sigma": SIGMA | {"hora": datetime(2026, 12, 22)}}, "zona horaria"),
    ({"momento": datetime(2026, 12, 22, 15)}, "zona horaria"),
])
def test_sin_dato_con_su_motivo_y_sin_ninguna_cifra(cambio, motivo):
    pide = {"moneda": "BTC", "lado": "largo", "entrada": 100.0, "objetivo": 102.0, "stop": 98.0, "horizonte_h": 24, "sigma": SIGMA,
            "momento": AHORA, "tabla": TABLA}
    assert T.mide(**pide)["disponible"]
    r = T.mide(**pide | cambio)
    assert r["disponible"] is False and r["motivo"].startswith("sin dato: ") and motivo in r["motivo"]
    assert r["estado"] == "SIN CALIBRAR" and not {"periodos", "distancias", "texto"} & set(r)


def test_la_sigma_posterior_o_vieja_no_vale_y_los_bordes_si():
    un = timedelta(microseconds=1)
    for hora, vale in ((AHORA, True), (AHORA + un, False), (AHORA - T.SIGMA_EDAD_MAX, True), (AHORA - T.SIGMA_EDAD_MAX - un, False)):
        assert _pide(sigma=SIGMA | {"hora": hora})["disponible"] is vale, hora


def test_a_8_h_la_sigma_de_un_dia_se_lleva_con_la_raiz_y_la_de_8_h_se_usa_tal_cual():
    r = _pide(1.0, 1.0, h=8)
    assert r["sigma"]["usada"] == pytest.approx(0.02 / math.sqrt(3)) and r["sigma"]["llevada"] and r["distancias"]["objetivo_sigma"] == 1.0
    r = _pide(1.0, 1.0, h=8, sigma=SIGMA | {"horizonte_h": 8, "valor": 0.02 / math.sqrt(3)})
    assert r["sigma"]["llevada"] is None and r["distancias"]["stop_sigma"] == 1.0
    assert not _pide(1.0, 1.0, h=24, sigma=SIGMA | {"horizonte_h": 8})["disponible"]      # al reves, no


# ---------------------------------------------------------------- el coste
def test_la_frecuencia_de_empate_deja_la_media_en_cero_y_la_diferencia_lleva_su_margen():
    r = T.mide("BTC", "largo", 100.0, 102.0, 98.0, 24, SIGMA, AHORA, 11, tabla=TABLA)
    for k, p in enumerate(r["periodos"]):
        c, f = p["coste"], {n: x["valor"] for n, x in p["frecuencias"].items()}
        dif = c["diferencia"]["valor"]
        neta = f["objetivo"] * 200 - f["stop"] * 200 - 11                    # las que vencen salieron a cero en esta tabla
        assert dif == pytest.approx(neta / 400, abs=2e-3) and c["frecuencia_empate"] == pytest.approx(f["objetivo"] - dif, abs=2e-4)
        en_empate = (c["frecuencia_empate"] - (1 - f["ninguno"] - c["frecuencia_empate"])) * 200 - 11
        assert en_empate == pytest.approx(0, abs=1)
        assert c["diferencia"]["ic95"] == pytest.approx([dif - 0.01, dif + 0.01], abs=1.1e-4)
        assert c["medida"] == p["frecuencias"]["objetivo"] and (c["n"], c["n_efectivo"]) == (100, 100) and k < 2


def test_la_comision_pesa_entre_la_suma_de_las_dos_distancias_tambien_si_no_son_iguales():
    for objetivo, stop in ((103.0, 98.5), (101.2, 97.5)):
        sin, con = (T.mide("BTC", "largo", 100.0, objetivo, stop, 24, SIGMA, AHORA, c, tabla=TABLA)["periodos"][0]["coste"] for c in (0, 60))
        pesa = 60 / (objetivo - stop) / 100
        assert sin["diferencia"]["valor"] - con["diferencia"]["valor"] == pytest.approx(pesa, abs=1.1e-4)
        assert con["frecuencia_empate"] - sin["frecuencia_empate"] == pytest.approx(pesa, abs=1.1e-4)


def test_si_ninguna_venciera_es_la_de_anatomia_con_la_comision_del_dueno():
    from app.bot.calc import TAKER
    assert pytest.approx(11) == 2 * 1e4 * TAKER
    tp, sl = anatomia.ESQUEMAS["E1"]
    r = T.mide("BTC", "largo", 100.0, 100 * (1 + tp), 100 * (1 - sl), 24, SIGMA | {"valor": 0.01}, AHORA, 2 * 1e4 * TAKER, tabla=TABLA)
    assert r["periodos"][0]["coste"]["si_ninguna_venciera"] == pytest.approx(anatomia.empate("E1"), abs=1e-4)


def test_el_coste_sin_comision_es_sin_dato_y_con_cero_es_cero():
    for mala in (None, -1, math.nan, "x"):
        r = _pide(comision_pb=mala)
        c = r["periodos"][0]["coste"]
        assert r["disponible"] and "sin dato" in c["motivo"]
        assert all(c[k] is None for k in ("comision_pb", "frecuencia_empate", "medida", "diferencia", "si_ninguna_venciera"))
    c = T.mide("BTC", "largo", 100, 102, 98, 24, SIGMA, AHORA, 0, tabla=TABLA)["periodos"][0]["coste"]
    assert c["si_ninguna_venciera"] == 0.5 and c["motivo"] is None and c["comision_pb"] == 0
    c = _pide(1.0, 1.0, comision_pb=500)["periodos"][0]["coste"]
    assert c["frecuencia_empate"] > 1 and "fuera de 0 a 1" in c["motivo"]


# ---------------------------------------------------------------- la tabla de verdad
def _cambia(f):
    t = _cruda()
    f(t)
    return t


@pytest.mark.parametrize("rompe", [
    lambda t: t.update(estado="CALIBRADA"), lambda t: t["columnas"].reverse(), lambda t: t["bloques"].pop(),
    lambda t: t["bloques"].append(t["bloques"][0]), lambda t: t["periodos"].pop(), lambda t: t["rejilla_sigma"]["objetivo"].reverse(),
    lambda t: t["rejilla_sigma"]["stop"].reverse(), lambda t: t.pop("error_regla"), lambda t: t["error_regla"].pop("24"),
    lambda t: t["error_regla"]["8"].pop("de_4_a_8"), lambda t: t.pop("fuente"), lambda t: t["fuente"].pop("hasta"), lambda t: t["sigma"].clear(),
    lambda t: t.pop("margen"), lambda t: [x.pop("24", None) for x in t["margen"]["cobertura"]["medidas"].values()], lambda t: t["margen"]["cobertura"]["medidas"].clear(),
    lambda t: t["bloques"][0].pop("sigma_min"), lambda t: t["bloques"][0].pop("ensanche"), lambda t: t["bloques"][0]["ensanche"].update(stop=0.9),
    lambda t: t["margen"].pop("un_ano"), lambda t: t["margen"]["un_ano"]["medido"]["24"].update(stop=[5, 4]), lambda t: t["margen"]["cobertura"]["medidas"]["16"].update({"24": {"stop": 94}}), lambda t: t["bloques"][0].update(n_efectivo=0),
    lambda t: t["bloques"][0]["celdas"][0][0].__setitem__(0, -5), lambda t: t["periodos"][0].pop("desde"),
    lambda t: t["bloques"][0]["celdas"].pop(), lambda t: t["bloques"][0]["celdas"][0].pop(),
    lambda t: t["bloques"][0]["celdas"][0][0].__setitem__(0, 61), lambda t: t["bloques"][0]["celdas"][0][0].pop(),
])
def test_una_tabla_estropeada_no_se_usa(rompe):
    with pytest.raises(ValueError):
        T.prepara(_cambia(rompe))


def _otra(f):
    """Los bytes de la tabla del release con un cambio en su JSON."""
    def cambia(crudo):
        t = json.loads(crudo)
        f(t)
        return json.dumps(t, ensure_ascii=False, separators=(",", ":")).encode()
    return cambia


def _sin_objetivos(t):
    for b in t["bloques"]:
        for fila in b["celdas"]:
            for c in fila:
                c[0] = 0


DANOS = {
    "no esta": (None, "No such file"), "vacio": (lambda _: b"", "Expecting value"), "cortado": (lambda x: x[:len(x) // 2], "(char "),
    "binario": (lambda _: bytes(range(128, 256)) * 9, "codec"), "una lista": (lambda _: b"[1, 2]", "no es una tabla"), "nulo": (lambda _: b"null", "no es una tabla"),
    "otra version": (_otra(lambda t: t.update(version="toques-9")), "dice ser toques-9 y se espera toques-3"),
    "otra sigma": (_otra(lambda t: t["sigma"].update(version="har-1")), "ha cambiado"),
    "objetivos a cero": (_otra(_sin_objetivos), "ha cambiado"),
    "una cuenta a -500": (_otra(lambda t: t["bloques"][7]["celdas"][3][4].__setitem__(1, -500)), "imposibles"),
    "sin error_regla": (_otra(lambda t: t.pop("error_regla")), "error_regla"), "sin fuente": (_otra(lambda t: t.pop("fuente")), "fuente"),
    # y lo que solo ve la huella: un caso de mas, y los mismos datos con otro espacio
    "un caso de mas": (_otra(lambda t: t["bloques"][7]["celdas"][3][4].__setitem__(0, t["bloques"][7]["celdas"][3][4][0] + 1)), "ha cambiado"),
    "un espacio": (lambda x: x + b" ", "ha cambiado"),
}


@pytest.mark.parametrize("dano", DANOS)
def test_un_fichero_danado_o_de_otra_version_es_sin_dato_y_nunca_se_sirve(tmp_path, dano):
    f, motivo = DANOS[dano]
    ruta = tmp_path / "t.json"
    if f:
        ruta.write_bytes(f(T.RUTA.read_bytes()))
    r = T.mide("BTC", "largo", 100000, 102300, 98900, 24, SIGMA | {"valor": 0.023}, AHORA, 11, tabla=T.carga(ruta))
    assert not r["disponible"] and r["motivo"].startswith("sin dato: la tabla t.json no se puede usar: ") and motivo in r["motivo"], r["motivo"]
    assert "periodos" not in r and r["estado"] == "SIN CALIBRAR"


def test_un_fallo_no_se_guarda_y_se_reintenta_como_mucho_una_vez_por_minuto(tmp_path, monkeypatch):
    ruta, ahora, veces = tmp_path / "t.json", [1000.0], []
    lee = T._lee
    monkeypatch.setattr(T, "_lee", lambda *a: veces.append(a) or lee(*a))
    def carga():
        return T.carga(ruta, reloj=lambda: ahora[0])["disponible"]
    assert not carga() and not carga() and len(veces) == 1
    ruta.write_bytes(T.RUTA.read_bytes())                                 # ya esta bien, pero aun no toca mirar
    ahora[0] += T.REINTENTO_S - 1e-6
    assert not carga() and len(veces) == 1
    ahora[0] += 1e-6
    assert carga() and len(veces) == 2
    ruta.unlink()                                                         # la buena se queda: es la de la huella
    ahora[0] += 9999
    assert carga() and len(veces) == 2


def test_un_fallo_que_sigue_vuelve_a_esperar_su_minuto(tmp_path, monkeypatch):
    ahora, veces = [0.0], []
    monkeypatch.setattr(T, "_lee", lambda *a: veces.append(1) or {"disponible": False, "motivo": "x"})
    for t in (0, 59, 60, 61, 119, 120, 500, 501):
        ahora[0] = float(t)
        T.carga(tmp_path / "t.json", reloj=lambda: ahora[0])
    assert len(veces) == 4                                                # a los 0, 60, 120 y 500 s


def test_la_tabla_del_release_responde_y_dice_de_donde_sale():
    t = T.carga()
    assert t["disponible"], t["motivo"]
    r = T.mide("BTC", "largo", 100000, 102300, 98900, 24, SIGMA | {"valor": 0.023}, AHORA, 11)
    assert r["tabla"] == "toques-3" and r["datos_hasta"] == "2026-11-13T00:00Z" and "Binance" in r["fuente"]
    suyos = [b for b in json.loads(T.RUTA.read_bytes())["bloques"] if (b["moneda"], b["lado"], b["horizonte_h"]) == ("BTC", "largo", 24)]
    assert [(p["periodo"], p["n"], p["n_efectivo"], p["primera_ventana"]) for p in r["periodos"]] == [(b["periodo"], b["n"], b["n_efectivo"], b["primera"]) for b in suyos]
    assert len(suyos) == 2 and all(1000 < b["n"] < 9000 and b["n_efectivo"] < b["n"] / 3 for b in suyos)      # las del fichero, sean las que sean
    assert r["texto"].startswith(f"SIN CALIBRAR. De {suyos[0]['n']} ventanas pasadas entre el {suyos[0]['primera'][:10]} y el ") and "no un pronóstico" in r["texto"]
    assert r["regla"]["error"]["p95"] < 0.5 < r["regla"]["error"]["si_fuera_la_celda_mas_cercana"]["p95"]
    assert [t["error_regla"]["todos"][p]["casos"] for p, _ in T.PARTES] == [500, 500]
    for p in r["periodos"]:
        medida = p["margen"]["cobertura_medida_pct"]
        assert min(p["margen"]["ensanche"].values()) > 1 and all(93 <= medida[k] <= 99 for k in T.CIFRAS), medida
    r["regla"]["error"]["p95"] = 99                                       # tocar la respuesta no estropea la tabla guardada
    assert T.carga()["error_regla"]["24"]["hasta_4"]["p95"] < 0.5
    json.dumps(r, default=str)


def test_lo_que_cubre_cada_margen_esta_medido_con_los_meses_que_tiene_su_bloque():
    """En los 60 bloques de la tabla del release, no en uno. Si cae tras rehacerla, tiene otros meses: scripts/toques_simula.py MESES_TABLA."""
    t = T.carga()
    suyos = {k: (b["meses"], T.cobertura(t, b["meses"], b["horizonte_h"])["con_meses"]) for k, b in t["bloques"].items()}
    assert len(suyos) == 60 and {k: x for k, x in suyos.items() if x[0] != x[1]} == {}


def test_ningun_texto_recomienda_nada():
    prohibido = re.compile(r"\b(compr(?!ob)|vend|entra\b|entrar|cierr|cerrar|muev|mover|sub[ei] el stop|recomend|conviene|buen[ao]?\b)", re.I)
    vistos = []

    def recorre(x):
        if isinstance(x, dict):
            for v in x.values():
                recorre(v)
        elif isinstance(x, list | tuple):
            for v in x:
                recorre(v)
        elif isinstance(x, str):
            vistos.append(x)
    for r in (_pide(comision_pb=11), _pide(2.0, 2.0, comision_pb=900), _pide(), _pide(0.1), _pide(sigma=None), T.mide("BTC", "largo", 1e5, 1.2e5, 99900, 24, SIGMA, AHORA, 11),
              T.mide("BTC", "largo", 1e5, 1.09e5, 9.3e4, 216, SIGMA | {"valor": 0.07, "horizonte_h": 216}, AHORA, 11)):
        recorre(r)
    assert len(vistos) > 40 and not [v for v in vistos if prohibido.search(v)]
    assert prohibido.search("entra ya") and prohibido.search("compra") and any("no se podrá comprobar" in v for v in vistos)


def test_es_puro_solo_biblioteca_estandar_y_sin_reloj():
    arbol = ast.parse((T.RUTA.parents[2] / "app" / "toques.py").read_text(encoding="utf-8"))
    modulos = {(n.module if isinstance(n, ast.ImportFrom) else n.names[0].name).split(".")[0]
               for n in ast.walk(arbol) if isinstance(n, ast.Import | ast.ImportFrom)}
    assert modulos <= set(sys.stdlib_module_names) | {"__future__"}
    assert not {n.attr for n in ast.walk(arbol) if isinstance(n, ast.Attribute)} & {"now", "utcnow", "today", "time"}
