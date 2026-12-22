"""M2: la lectura de la tabla de objetivo antes que stop (app/toques.py). Pura: sin red, base ni reloj."""
import ast
import json
import math
import sys
from datetime import UTC, datetime, timedelta

import pytest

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
    r = T.mide("BTC", "largo", 100000, 102300, 98900, 24, SIGMA | {"valor": 0.023}, AHORA)
    assert r["tabla"] == "toques-1" and r["datos_hasta"] == "2026-11-13T00:00Z" and "Binance" in r["fuente"]
    assert [p["n"] for p in r["periodos"]] == [4561, 1805] and all(p["n_efectivo"] < p["n"] / 3 for p in r["periodos"])
    assert r["texto"].startswith("SIN CALIBRAR. De 4561 ventanas pasadas entre el 2021-10-16 y el ") and "no un pronóstico" in r["texto"]
    assert r["regla"]["error"]["p95"] < 0.5 < r["regla"]["error"]["si_fuera_la_celda_mas_cercana"]["p95"]
    assert t["error_regla"]["todos"]["casos"] == 500
    r["regla"]["error"]["p95"] = 99                                       # tocar la respuesta no estropea la tabla guardada
    assert T.carga()["error_regla"]["24"]["p95"] < 0.5
    json.dumps(r, default=str)


def test_es_puro_solo_biblioteca_estandar_y_sin_reloj():
    arbol = ast.parse((T.RUTA.parents[2] / "app" / "toques.py").read_text(encoding="utf-8"))
    modulos = {(n.module if isinstance(n, ast.ImportFrom) else n.names[0].name).split(".")[0]
               for n in ast.walk(arbol) if isinstance(n, ast.Import | ast.ImportFrom)}
    assert modulos <= set(sys.stdlib_module_names) | {"__future__"}
    assert not {n.attr for n in ast.walk(arbol) if isinstance(n, ast.Attribute)} & {"now", "utcnow", "today", "time"}
