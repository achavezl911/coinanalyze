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
    """Tres pasos y 100 ventanas por bloque; el segundo periodo cuenta un caso mas de objetivo."""
    filas = [[(30, 40), (35, 20), (40, 10)], [(20, 45), (25, 30), (30, 12)], [(8, 50), (10, 35), (3, 0)]]
    def bloque(m, lado, h, p, k):
        return {"moneda": m, "lado": lado, "horizonte_h": h, "periodo": p, "n": 100, "n_efectivo": 25, "meses": 12,
                "primera": "2021-01-01T00:00Z", "ultima": "2022-01-01T00:00Z", "fuera": {}, "sigma_min": 0.01, "sigma_max": 0.05,
                "celdas": [[_celda(o + k if o else 0, s) for o, s in f] for f in filas]}
    return {"version": "prueba", "estado": "SIN CALIBRAR", "fuente": {"texto": "cinta de prueba", "hasta": "2026-11-13T00:00Z"},
            "sigma": {"version": "s"}, "monedas": ["BTC"], "horizontes_h": [8, 24], "rejilla_sigma": [0.5, 1.0, 2.0],
            "columnas": list(T.COLUMNAS), "error_regla": {"8": {"p95": 1}, "24": {"p95": 2}},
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
    assert (p["n"], p["n_efectivo"], p["meses"]) == (100, 25, 12)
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
    for r, quien in ((_pide(0.499, 1.0), "objetivo"), (_pide(1.0, 2.001), "stop")):
        assert not r["disponible"] and "periodos" not in r
        assert r["motivo"].startswith(f"sin dato: el {quien} está a ") and "la tabla va de 0,50 a 2,00" in r["motivo"]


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


# ---------------------------------------------------------------- lo que no se puede medir
@pytest.mark.parametrize("cambio,motivo", [
    ({"objetivo": 100.0}, "el objetivo es igual a la entrada"), ({"stop": 100.0}, "el stop es igual a la entrada"),
    ({"objetivo": 99.0}, "el objetivo está en el lado contrario"), ({"stop": 101.0}, "el stop está en el lado contrario"),
    ({"lado": "corto"}, "el objetivo está en el lado contrario"), ({"lado": "LONG"}, "largo o corto"), ({"lado": None}, "largo o corto"),
    ({"moneda": "BNB"}, "solo mide BTC"), ({"horizonte_h": 12}, "solo mide plazos de 8, 24"), ({"horizonte_h": 24.0}, "plazos"),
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
        assert c["medida"] == p["frecuencias"]["objetivo"] and (c["n"], c["n_efectivo"]) == (100, 25) and k < 2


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
    lambda t: t["bloques"].append(t["bloques"][0]), lambda t: t["periodos"].pop(), lambda t: t["rejilla_sigma"].reverse(),
    lambda t: t["bloques"][0]["celdas"].pop(), lambda t: t["bloques"][0]["celdas"][0].pop(),
    lambda t: t["bloques"][0]["celdas"][0][0].__setitem__(0, 61), lambda t: t["bloques"][0]["celdas"][0][0].pop(),
])
def test_una_tabla_estropeada_no_se_usa(rompe):
    with pytest.raises(ValueError):
        T.prepara(_cambia(rompe))


def test_sin_tabla_es_sin_dato(tmp_path):
    rota = tmp_path / "rota.json"
    rota.write_text("{", encoding="utf-8")
    for ruta in (tmp_path / "no-esta.json", rota):
        r = _pide(tabla=T.carga(ruta))
        assert not r["disponible"] and "sin dato: la tabla" in r["motivo"]


def test_la_tabla_del_release_responde_y_dice_de_donde_sale():
    t = T.carga()
    assert t["disponible"], t["motivo"]
    r = T.mide("BTC", "largo", 100000, 102300, 98900, 24, SIGMA | {"valor": 0.023}, AHORA, 11)
    assert r["tabla"] == "toques-1" and r["datos_hasta"] == "2026-11-13T00:00Z" and "Binance" in r["fuente"]
    assert [p["n"] for p in r["periodos"]] == [4561, 1805] and all(p["n_efectivo"] < p["n"] / 3 for p in r["periodos"])
    assert r["texto"].startswith("SIN CALIBRAR. De 4561 ventanas pasadas entre el 2021-10-16 y el ") and "no un pronóstico" in r["texto"]
    assert r["regla"]["error"]["p95"] < 0.5 < r["regla"]["error"]["si_fuera_la_celda_mas_cercana"]["p95"]
    assert t["error_regla"]["todos"]["casos"] == 500
    r["regla"]["error"]["p95"] = 99                                       # tocar la respuesta no estropea la tabla guardada
    assert T.carga()["error_regla"]["24"]["p95"] < 0.5
    json.dumps(r, default=str)


def test_ningun_texto_recomienda_nada():
    prohibido = re.compile(r"\b(compr|vend|entra\b|entrar|cierr|cerrar|muev|mover|sub[ei] el stop|recomend|conviene|buen[ao]?\b)", re.I)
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
    for r in (_pide(comision_pb=11), _pide(2.0, 2.0, comision_pb=900), _pide(), _pide(0.1), _pide(sigma=None), T.puntua([], AHORA)):
        recorre(r)
    assert len(vistos) > 40 and not [v for v in vistos if prohibido.search(v)]
    assert prohibido.search("entra ya")


def test_es_puro_solo_biblioteca_estandar_y_sin_reloj():
    arbol = ast.parse((T.RUTA.parents[2] / "app" / "toques.py").read_text(encoding="utf-8"))
    modulos = {(n.module if isinstance(n, ast.ImportFrom) else n.names[0].name).split(".")[0]
               for n in ast.walk(arbol) if isinstance(n, ast.Import | ast.ImportFrom)}
    assert modulos <= set(sys.stdlib_module_names) | {"__future__"}
    assert not {n.attr for n in ast.walk(arbol) if isinstance(n, ast.Attribute)} & {"now", "utcnow", "today", "time"}


# ---------------------------------------------------------------- la nota
BUENA, PLANA = {"objetivo": 0.8, "stop": 0.1, "ninguno": 0.1}, {"objetivo": 0.34, "stop": 0.33, "ninguno": 0.33}


def _casos(h=24, dias=365, desde=T.CALIBRA_DESDE, tabla=BUENA, ref=PLANA):
    """Un ano de ventanas de un dia; de cada diez, ocho objetivo, una stop y una ninguno: lo que anuncia BUENA."""
    sale = []
    for m in ("BTC", "ETH", "SOL"):
        for k in range(dias):
            t = desde + timedelta(days=k)
            for lado in T.LADOS:
                sale.append({"moneda": m, "lado": lado, "horizonte_h": h, "entrada_ts": t, "conocido_ts": t + timedelta(hours=h),
                             "tabla": tabla, "referencia": ref, "salio": T.SALIDAS[0 if k % 10 < 8 else k % 10 - 7]})
    return sale


def _plazo(r, h=24):
    return next(p for p in r["plazos"] if p["horizonte_h"] == h)


def test_la_nota_distingue_la_tabla_que_acierta_de_la_que_no():
    r = T.puntua(_casos(), T.CALIBRA_HASTA)
    p = _plazo(r)
    a = (293 * (0.2 ** 2 + 2 * 0.1 ** 2) + 72 * (0.8 ** 2 + 0.9 ** 2 + 0.1 ** 2)) / 365      # 293 dias de 365 son objetivo
    assert p["brier_tabla"] == pytest.approx(a) and p["n_por_moneda"] == {"BTC": 365, "ETH": 365, "SOL": 365}
    assert p["diferencia_ic99"][1] < 0 and p["diferencia"] == pytest.approx(p["brier_tabla"] - p["brier_sin_sigma"])
    assert p["cumple"] is True and r["estado"] == "SIN CALIBRAR"            # la etiqueta no cambia sola: es otra PR
    assert _plazo(T.puntua(_casos(tabla=PLANA, ref=BUENA), T.CALIBRA_HASTA))["cumple"] is False
    assert _plazo(T.puntua(_casos(tabla=PLANA), T.CALIBRA_HASTA))["cumple"] is False                 # igual que sin sigma
    sesgada = {"objetivo": 0.70, "stop": 0.20, "ninguno": 0.10}             # gana en Brier, pero anuncia otra cosa
    p = _plazo(T.puntua(_casos(tabla=sesgada), T.CALIBRA_HASTA))
    assert p["diferencia_ic99"][1] < 0 and not p["fiabilidad"]["objetivo"]["dentro"] and p["cumple"] is False


def test_la_nota_no_se_da_antes_de_tiempo_ni_con_pocas():
    antes = _plazo(T.puntua(_casos(), T.CALIBRA_HASTA - timedelta(microseconds=1)))
    assert antes["cumple"] is None and "una sola vez" in antes["motivo"] and "brier_tabla" not in antes
    todos = _casos()                                                       # a ETH le faltan 3 dias de 11 meses: 365 - 33 = 332
    justo = [c for c in todos if c["moneda"] != "ETH" or c["entrada_ts"].day > 3 or c["entrada_ts"].month == 12]
    cuantas = len({c["entrada_ts"] for c in justo if c["moneda"] == "ETH"})
    assert cuantas == 332 > T.CALIBRA_N[24] == 330 and _plazo(T.puntua(justo, T.CALIBRA_HASTA))["cumple"] is True
    tres = sorted({c["entrada_ts"] for c in justo})[-3:]
    poco = [c for c in justo if c["moneda"] != "ETH" or c["entrada_ts"] not in tres]
    p = _plazo(T.puntua(poco, T.CALIBRA_HASTA))
    assert p["cumple"] is None and p["n_por_moneda"]["ETH"] == 329 and "hacen falta 330" in p["motivo"]


def test_la_nota_con_casos_ausentes_tardios_repetidos_y_en_desorden():
    casos = _casos()
    limpio = T.puntua(casos, T.CALIBRA_HASTA)
    assert T.puntua(casos[::-1], T.CALIBRA_HASTA) == limpio
    uno = casos[0]
    malos = [uno, uno | {"entrada_ts": T.CALIBRA_DESDE - timedelta(microseconds=1)},
             uno | {"entrada_ts": T.CALIBRA_HASTA - timedelta(hours=1), "conocido_ts": T.CALIBRA_HASTA + timedelta(hours=23)},
             uno | {"entrada_ts": uno["entrada_ts"] + timedelta(hours=1), "conocido_ts": uno["conocido_ts"] + timedelta(hours=1), "tabla": None},
             uno | {"entrada_ts": uno["entrada_ts"] + timedelta(hours=2)},                                # sabido antes de acabar
             uno | {"entrada_ts": uno["entrada_ts"] + timedelta(hours=3), "conocido_ts": uno["conocido_ts"] + timedelta(hours=3),
                    "tabla": {"objetivo": 0.9, "stop": 0.3, "ninguno": 0.1}}]
    r = T.puntua(casos + malos, T.CALIBRA_HASTA)
    assert r["fuera"] == {"anterior_al_preregistro": 1, "posterior_a_la_lectura": 1, "repetido": 1, "sin_dato": 1, "imposible": 2}
    assert r["plazos"] == limpio["plazos"]


def test_la_nota_no_cuenta_dos_veces_las_ventanas_que_se_pisan():
    casos = _casos()
    pisadas = [c | {"entrada_ts": c["entrada_ts"] + timedelta(hours=6), "conocido_ts": c["conocido_ts"] + timedelta(hours=6)}
               for c in casos if c["entrada_ts"] < T.CALIBRA_HASTA - timedelta(days=2)]
    assert _plazo(T.puntua(casos + pisadas, T.CALIBRA_HASTA))["n_por_moneda"]["BTC"] == 365


def test_lo_que_pronostica_la_tabla_en_la_nota_suma_los_dos_periodos():
    assert T.unida(_pide(1.0, 1.0)) == pytest.approx({"objetivo": 0.255, "stop": 0.30, "ninguno": 0.445})
    assert T.unida(_pide(sigma=None)) is None
