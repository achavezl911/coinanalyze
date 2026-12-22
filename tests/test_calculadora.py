"""T53-A · la calculadora de tamano (app/calculadora.py, app/rutas/calculadora.py).

(a) doce casos hechos a mano y el ejemplo del encargo;  (b) contra app/bot/calc.py con los costes de mas a 0 y contra tests/hoja_calculadora.py;
(c) propiedades en 10.000 casos al azar;                (d) liquidacion: bordes, tramos, apalancamiento maximo;
(e) funding: los pagos de verdad, lo que no se sabe;     (f) redondeo y minimo;
(g) lo que no vale, con su frase;                        (h) sigmas, origenes y textos.
La ruta, en tests/test_calculadora_ruta.py."""

from __future__ import annotations

import inspect
import random
import re
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import hoja_calculadora as hoja
import pytest

from app import calculadora as c
from app.bot import calc as bot

RAIZ = Path(__file__).resolve().parents[1]
T = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
A_LAS_16 = T + timedelta(hours=4)
OCHO = timedelta(hours=8)
SIN_ROCE = c.Costes(diferencial=D(0), deslizamiento=D(0))


def tasa(x: str = "0.0001", proximo: datetime = A_LAS_16, cada: timedelta = OCHO) -> c.Funding:
    return c.Funding(D(x), proximo, cada, "medido", T)


def cuenta(moneda="BTC", lado="largo", entrada="100000", stop="98000", riesgo="5", x="10", horas="0", **mas):
    return c.calcula(moneda, lado, entrada, stop, riesgo, x, horas, ahora=T, **mas)


# ------------------------------------------------------------------------------------------------------------- (a)
# Por unidad: distancia + (entrada + stop) x 0,00055 + entrada x 0,00015 + funding que se paga. La cantidad, 5 USD entre eso,
# hacia abajo al paso (BTC 0,001; ETH 0,01; SOL 0,1). Liquidacion: entrada x (1 - 1 / apalancamiento) / (1 - MMR) en un largo
# y entrada x (1 + 1 / apalancamiento) / (1 + MMR) en un corto, con MMR 0,33 % en BTC y ETH y 0,5 % en SOL. El proximo pago es a las 16:00 (4 h) y luego cada 8 h.
A_MANO = [
    # 2000 + 108,9 + 15 + 10 = 2133,9 -> 0,002343 -> 0,002. El pago de las 16:00 cae JUSTO dentro de las 4 h
    ("BTC", "largo", 100000, 98000, 10, "4", "0.0001", 0.002, 4.2478, 1, 0.02, 90297.983345, "despues_del_stop", 20.209),
    # lo mismo y 3,6 s menos: el pago queda fuera
    ("BTC", "largo", 100000, 98000, 10, "3.999", "0.0001", 0.002, 4.2478, 0, 0, 90297.983345, "despues_del_stop", 20.209),
    # 2000 + 111,1 + 15 = 2126,1 (el corto cobra 10 y no agranda el tamano) -> 0,00235 -> 0,002
    ("BTC", "corto", 100000, 102000, 10, "4", "0.0001", 0.002, 4.2522, 1, -0.02, 109638.19396, "despues_del_stop", 20.231),
    # 40 + 2,178 + 0,3 = 42,478 -> 0,1177 -> 0,11; sin tasa: el funding no se sabe
    ("ETH", "largo", 2000, 1960, 15, "10", None, 0.11, 4.67258, None, None, 1872.847062, "despues_del_stop", 14.9006),
    # 100 + 2,255 + 0,3 = 102,555 -> 0,04875 -> 0,04
    ("ETH", "corto", 2000, 2100, 5, "0", None, 0.04, 4.1022, 0, 0, 2392.10605, "despues_del_stop", 16.0968),
    # 1,5 + 0,109175 + 0,015 + 2 pagos de 0,01 (16:00 y 00:00, este justo a las 12 h) = 1,644175 -> 3,04 -> 3
    ("SOL", "largo", 100, 98.5, 20, "12", "0.0001", 3, 4.872525, 2, 0.06, 95.477387, "despues_del_stop", 15.32175),
    # 3 + 0,11165 + 0,015 = 3,12665 -> 1,599 -> 1,5; liquida en 104,48, a 1,48 puntos del stop (el margen es 1,131)
    ("SOL", "corto", 100, 103, 20, "0", None, 1.5, 4.689975, 0, 0, 104.477612, "despues_del_stop", 7.669125),
    # 0,18 + 0,010901 + 0,0015 = 0,192401 -> 25,98 -> 25,9; liquida en 9,85, antes de 9,82. Margen 5,18 + comisiones 0,14245 y 0,1396
    ("SOL", "largo", 10, 9.82, 50, "0", None, 25.9, 4.9831859, 0, 0, 9.849246, "antes_del_stop", 5.462051),
    # 0,18 + 0,011099 + 0,0015 = 0,192599 -> 25,96 -> 25,9
    ("SOL", "corto", 10, 10.18, 50, "0", None, 25.9, 4.9883141, 0, 0, 10.149254, "antes_del_stop", 5.467749),
    # 0,47 + 0,0107415 + 0,0015 = 0,4822415 -> 10,36 -> 10,3; liquida en 9,55, antes de 9,53. 5,15 + 0,05665 + 0,053818
    ("SOL", "largo", 10, 9.53, 20, "0", None, 10.3, 4.96708745, 0, 0, 9.547739, "antes_del_stop", 5.260468),
    # 120 + 3,234 + 0,45 + 3 pagos de 0,3 (16:00, 00:00 y 08:00, a las 20 h justas) = 124,584 -> 0,0401 -> 0,04.
    # liquida a 4,69 %: a 0,69 puntos del stop, menos que el margen de los largos de ETH (0,941)
    ("ETH", "largo", 3000, 2880, 20, "20", "0.0001", 0.04, 4.94736, 3, 0.036, 2859.436139, "junto_al_stop", 6.1287),
    # tasa negativa: paga el corto. 2500 + 56,375 + 7,5 + 10 = 2573,875 -> 0,00194 -> 0,001
    ("BTC", "corto", 50000, 52500, 15, "8", "-0.0002", 0.001, 2.563875, 1, 0.01, 53157.912223, "despues_del_stop", 3.390167),
]


@pytest.mark.parametrize("caso", A_MANO, ids=lambda x: "-".join(map(str, x[:6])))
def test_a_a_mano(caso):
    moneda, lado, e, s, x, horas, t, cantidad, sin, pagos, fund, liq, llega, real = caso
    r = cuenta(moneda, lado, str(e), str(s), "5", str(x), horas, funding=None if t is None else tasa(t))
    p = r["perdida_al_stop"]
    assert r["cantidad"] == D(str(cantidad)) and r["cabe"]
    assert float(p["total_sin_funding_usd"]) == pytest.approx(sin, abs=1e-9)
    assert r["funding"]["pagos"] == pagos
    if fund is None:
        assert p["total_usd"] is None and p["funding_usd"] is None and p["dice"] == "sin contar el funding"
    else:
        assert float(p["funding_usd"]) == pytest.approx(fund, abs=1e-12)
        assert float(p["total_usd"]) == pytest.approx(sin + fund, abs=1e-9)
    assert float(r["liquidacion"]["precio"]) == pytest.approx(liq, abs=1e-6)
    assert r["liquidacion"]["llega"] == llega
    assert float(r["liquidacion"]["perdida_real_usd"]) == pytest.approx(real, abs=1e-6)
    assert [a["tipo"] for a in r["avisos"]] == ([] if llega == "despues_del_stop" else [f"liquidacion_{llega}"])


@pytest.mark.parametrize(("x", "stop", "real", "a"), [("50", "98.2", 5.48, 1.507538), ("20", "95.3", 5.30, 4.522613)])
def test_a_el_ejemplo_del_encargo(x, stop, real, a):
    """50x con el stop a 1,8 % y 20x con el stop a 4,7 %, riesgo 5: sin el redondeo del paso, 5,48 y 5,30 USD (con la
    comision de salida al precio de bancarrota; sin ella, 5,34 y 5,24)."""
    fino = replace(c.MERCADOS["SOL"], paso=D("0.000001"), minimo=D("0.000001"))
    r = cuenta("SOL", "largo", "100", stop, "5", x, mercado=fino)
    assert next(iter(r)) == "avisos" and r["avisos"][0]["tipo"] == "liquidacion_antes_del_stop"  # es lo PRIMERO que se dice
    assert round(float(r["avisos"][0]["perdida_real_usd"]), 2) == real and r["stop_llega_primero"] is False
    assert float(r["liquidacion"]["distancia_entrada_pct"]) == pytest.approx(a, abs=1e-6)
    assert (r["avisos"][0]["clase"], r["avisos"][0]["n"]) == ("SIN CALIBRAR", 0)  # la formula, sin comparar con Bybit
    assert f"{real:.2f}".replace(".", ",") + " USD, el margen y las comisiones de entrada y de salida, y no" in r["avisos"][0]["texto"]
    q, liq = r["cantidad"], r["liquidacion"]
    quiebra = 100 * (1 - 1 / D(x))  # el precio de bancarrota: el que gasta el margen entero
    assert liq["comision_salida_usd"] == q * quiebra * D("0.00055")
    assert liq["perdida_real_usd"] == liq["margen_usd"] + liq["comision_entrada_usd"] + liq["comision_salida_usd"]


# ------------------------------------------------------------------------------------------------------------- (b)
def _azar(rnd: random.Random) -> tuple[str, str, str, str, str, str]:
    moneda = rnd.choice(("BTC", "ETH", "SOL"))
    cifras, base = {"BTC": (1, 68000), "ETH": (2, 2500), "SOL": (2, 120)}[moneda]
    e = round(base * rnd.uniform(0.3, 2), cifras)
    signo = rnd.choice((1, -1))
    s = round(e * (1 - signo * rnd.uniform(0.002, 0.08)), cifras)
    return moneda, "largo" if signo > 0 else "corto", str(e), str(s), f"{rnd.uniform(1, 5):.2f}", f"{rnd.uniform(1, 100):.2f}"


def test_b_igual_que_la_del_bot_sin_los_costes_de_mas():
    rnd, dichas = random.Random(53), 0
    for _ in range(10_000):
        moneda, lado, e, s, r, x = _azar(rnd)
        m = c.MERCADOS[moneda]
        tramos = [{"riskLimitValue": str(t.hasta_usd), "maintenanceMargin": str(t.mmr), "mmDeduction": str(t.deduccion)} for t in m.tramos]
        b = bot.calcula(float(e), float(s), riesgo=float(r), apalancamiento=float(x), corto=lado == "corto", paso=str(m.paso), tramos=tramos)
        n = cuenta(moneda, lado, e, s, r, x, costes=SIN_ROCE)
        if any(a.startswith("NO CABE") for a in b["avisos"]):
            assert not n["cabe"] and n["cantidad"] is None
            assert float(n["minimo"]["perdida_al_stop_usd"]) >= float(r)
            continue
        if not n["cabe"]:  # el del bot no mira el nominal minimo de 5 USD
            assert b["valor_usd"] < 5
            continue
        dichas += 1
        assert float(n["cantidad"]) == pytest.approx(b["cantidad"], rel=1e-12), (moneda, lado, e, s, r, x)
        for mia, suya in ((n["perdida_al_stop"]["total_usd"], b["perdida_stop_usd"]), (n["liquidacion"]["precio"], b["liquidacion"]),
                          (n["nominal_usd"], b["valor_usd"]), (n["margen_usd"], b["margen_usd"])):
            assert float(mia) == pytest.approx(suya, rel=1e-9), (moneda, lado, e, s, r, x)
        antes = any("ANTES del stop" in a for a in b["avisos"])
        assert antes == (n["liquidacion"]["llega"] == "antes_del_stop")
    assert dichas > 5000


def test_b_200_casos_contra_la_hoja_aparte():
    """tests/hoja_calculadora.py: sin nada de app/, con la liquidacion sacada de su definicion y no de la formula."""
    assert set(re.findall(r"^(?:from|import) (\S+)", (RAIZ / "tests/hoja_calculadora.py").read_text(encoding="utf-8"), re.M)) == {"fractions"}
    assert round(float(hoja.liquida("largo", 40_000, 1, 50, "0.005", 0, 3000 * hoja.F("1.00055"))), 2) == 36_380.25
    rnd, vistos = random.Random(2212), Counter()
    while sum(vistos.values()) < 200:
        moneda, lado, e, s, r, x = _azar(rnd)
        r = rnd.choice((r, r, str(rnd.randint(500, 30_000))))  # de vez en cuando, nominal de los tramos altos y por encima
        x = rnd.choice((x, f"{rnd.uniform(3, 20):.1f}"))
        n, h = cuenta(moneda, lado, e, s, r, x), hoja.plan(moneda, lado, e, s, r, x)
        caso = (moneda, lado, e, s, r, x)
        assert n["cabe"] == (h["cantidad"] is not None), caso
        if not n["cabe"]:
            continue
        liq = n["liquidacion"]
        for mia, suya in ((n["cantidad"], h["cantidad"]), (n["nominal_usd"], h["valor"]), (n["margen_usd"], h["margen"]),
                          (n["perdida_al_stop"]["total_usd"], h["pierde_en_el_stop"]), (liq["comision_entrada_usd"], h["comision_entrada"]),
                          (liq["comision_salida_usd"], h["comision_salida"]), (liq["perdida_real_usd"], h["pierde_al_liquidar"])):
            assert float(mia) == pytest.approx(float(suya), rel=1e-12), caso
        if h["liquida"] is None:
            assert liq["precio"] is None and liq["llega"] is None, caso
        else:
            assert float(liq["precio"]) == pytest.approx(float(h["liquida"]), rel=1e-12), caso
            assert liq["llega"] == hoja.antes_el_stop(moneda, lado, e, s, h["liquida"]), caso
        tramo = next((i for i, t in enumerate(hoja.TABLA[moneda][3], 1) if h["valor"] <= t[0]), 0)
        vistos[lado, tramo] += 1
    assert min(vistos[lado, tramo] for lado in c.LADOS for tramo in (0, 1, 2)) >= 5, vistos  # los dos tramos y por encima


# ------------------------------------------------------------------------------------------------------------- (c)
def test_b_una_sola_formula_en_el_arbol():
    assert bot.precio_liquidacion is c.precio_liquidacion
    assert "precio_liquidacion(" in inspect.getsource(bot.liquidacion) and "precio_liquidacion(" in inspect.getsource(c._Cuenta.liquidacion)


def test_c_propiedades_en_10000_casos():
    rnd, primero, al_reves = random.Random(5353), 0, {"largo": "corto", "corto": "largo"}
    for _ in range(10_000):
        moneda, lado, e, s, r, x = _azar(rnd)
        horas, f = f"{rnd.uniform(0, 72):.3f}", tasa(f"{rnd.uniform(-0.0008, 0.0008):.8f}")
        caso = (moneda, lado, e, s, r, x, horas, f)
        n = cuenta(moneda, lado, e, s, r, x, horas, funding=f)
        liq = n["liquidacion"]
        if n["cabe"]:
            p = n["perdida_al_stop"]
            # la perdida en el stop no pasa del riesgo, y un paso mas si pasaria
            assert p["total_usd"] <= D(r) + D("1e-20"), caso
            assert n["riesgo"]["tras_redondear_usd"] <= D(r) < n["riesgo"]["tras_redondear_usd"] + n["paso"] * D(r) / n["cantidad_sin_redondear"], caso
            if liq["llega"] == "despues_del_stop":
                primero += 1
                assert not n["avisos"] and n["stop_llega_primero"] is True, caso
            else:
                aviso = n["avisos"][0]
                assert aviso["tipo"].startswith("liquidacion_"), caso
                # el apalancamiento que se dice es el que cuenta con el margen, en la cifra y en la frase
                assert aviso["apalancamiento_max"] == liq["apalancamiento_max_con_margen"] != liq["apalancamiento_max_stop_primero"], caso
                assert f", es {c._es(aviso['apalancamiento_max'], -1)}x" in aviso["texto"], caso
                # junto al stop no se sabe cual llega primero: ni si ni no
                assert n["stop_llega_primero"] is (None if liq["llega"] == "junto_al_stop" else False), caso
        # otro apalancamiento no mueve ni el tamano ni lo que se pierde en el stop
        otro = cuenta(moneda, lado, e, s, r, f"{rnd.uniform(1, 100):.2f}", horas, funding=f)
        assert (otro["cantidad"], otro["perdida_al_stop"], otro["riesgo"]) == (n["cantidad"], n["perdida_al_stop"], n["riesgo"]), caso
        # el apalancamiento maximo que se dice, probado: con el, el stop primero; con 0,01 mas, no
        for clave, peor in (("apalancamiento_max_stop_primero", {"antes_del_stop"}),
                            ("apalancamiento_max_con_margen", {"antes_del_stop", "junto_al_stop"})):
            tope = liq[clave]
            if tope is not None:
                assert cuenta(moneda, lado, e, s, r, str(tope), horas, funding=f)["liquidacion"]["llega"] not in peor, caso
                if tope < (c.tramo_de(c.MERCADOS[moneda], liq["cantidad"] * D(e)).apalancamiento_max or c.MERCADOS[moneda].apalancamiento_max):
                    assert cuenta(moneda, lado, e, s, r, str(tope + D("0.01")), horas, funding=f)["liquidacion"]["llega"] in peor, caso
        # el corto es el espejo del largo: misma distancia, sin comisiones, y con el funding del otro signo
        espejo = str(2 * D(e) - D(s))
        nada = c.Costes(taker=D(0))
        a = cuenta(moneda, lado, e, s, r, x, horas, funding=f, costes=nada)
        z = cuenta(moneda, al_reves[lado], e, espejo, r, x, horas, funding=replace(f, tasa=-f.tasa), costes=nada)
        assert (a["cantidad"], a["perdida_al_stop"]) == (z["cantidad"], z["perdida_al_stop"]), caso
        # el mantenimiento va al precio de marca: el largo lo paga sobre un precio que baja y el corto, sobre uno que sube
        mmr = float(a["liquidacion"]["mmr_pct"]) / 100
        x_largo, x_corto = (k["liquidacion"]["distancia_entrada_pct"] for k in ((a, z) if lado == "largo" else (z, a)))
        assert float(x_largo) * (1 - mmr) == pytest.approx(float(x_corto) * (1 + mmr), rel=1e-12), caso
    assert primero > 1500  # con el apalancamiento de 1 a 100x al azar, en los demas la liquidacion esta antes o al lado


# ------------------------------------------------------------------------------------------------------------- (d)
def test_d_el_ejemplo_que_publica_bybit():
    """1 BTC a 40.000 con 50x y MMR 0,5 %; al anadir 3.000, 36.380,25. El margen anadido entra donde la deduccion y suelta su propia
    comision de cierre: 3.000 x 0,055 % = 1,65. Sin ese 1,65 saldria 36.381,91."""
    ejemplo = lambda anadido: float(c.precio_liquidacion(1, 40_000, 1, 50, D("0.005"), anadido))  # noqa: E731
    assert round(ejemplo(3000 * (1 + c.COSTES.taker)), 2) == 36_380.25
    assert round(ejemplo(0), 2) == 39_396.98 and round(ejemplo(3000), 2) == 36_381.91
    # el corto, a mano: 40.800 / 1,005; y la deduccion lo acerca, como al largo
    assert float(c.precio_liquidacion(-1, 40_000, 1, 50, D("0.005"), 0)) == pytest.approx(40_597.014925)
    assert float(c.precio_liquidacion(-1, 40_000, 1, 50, D("0.005"), 201)) == pytest.approx(40_797.014925)


def test_d_un_largo_con_todo_el_nominal_puesto_no_se_liquida():
    liq = cuenta(x="1")["liquidacion"]
    assert liq["precio"] == 0 and liq["llega"] == "despues_del_stop" and "ningún precio lo liquida" in liq["motivo"]
    assert cuenta(x="1", tamano="4")["tamano_actual"]["liquidacion"]["precio"] == 0  # con deduccion saldria negativo
    liq = cuenta(x="1.01")["liquidacion"]
    assert liq["precio"] > 0 and liq["motivo"] is None
    assert cuenta(lado="corto", stop="102000", x="1")["liquidacion"]["precio"] > 199_000


def test_d_el_borde_entre_la_liquidacion_y_el_stop():
    # SOL a 99,5 con 20x: 99,5 x 0,95 / 0,995, liquida en 95 justos
    llega = lambda s: cuenta("SOL", "largo", "99.5", s, "50", "20")["liquidacion"]["llega"]  # noqa: E731
    assert llega("94.99") == "antes_del_stop" and llega("95") == "antes_del_stop"  # en el mismo precio, no llega antes el stop
    assert llega("95.01") == "junto_al_stop"
    # el margen de los largos de SOL es 1,107 %, 1,101465 de 99,5: el stop en 96,101465 esta justo a esa distancia
    assert llega("96.101465") == "junto_al_stop" and llega("96.101466") == "despues_del_stop"


def test_d_el_margen_va_por_lado_y_la_frase_dice_en_que_se_midio():
    # T53_Q2.tsv, tramo ajuste, tecleado: percentil 95 en puntos basicos y stops tocados
    assert {(k, s): (float(10_000 * p.p95), p.n) for k, m in c.MERCADOS.items() for s, p in m.pasada.items()} == {
        ("BTC", 1): (79.93, 2596), ("BTC", -1): (72.74, 2620), ("ETH", 1): (94.1, 2694), ("ETH", -1): (76.2, 2585),
        ("SOL", 1): (110.7, 2441), ("SOL", -1): (113.1, 2325)}
    r = cuenta("ETH", "largo", "3000", "2880", x="20")
    texto = r["avisos"][0]["texto"]
    assert ("95 de cada 100 largos de ETH que tocan el stop lo pasan en ese minuto como mucho un 0,94 % (n 2.694); en los cortos, un 0,76 % (n 2.585)."
            " Está medido en Binance, no en Bybit, con entradas simuladas, de 2021-12 a 2023-12 y con el stop a media sigma del día.") in texto
    o = r["origenes"]["margen_seguridad"]
    assert (o["n"], o["pct"], o["largo"], o["corto"]) == (2694, D("0.941"), {"pct": D("0.941"), "n": 2694}, {"pct": D("0.762"), "n": 2585})
    corto = cuenta("ETH", "corto", "3000", "3117", x="20")
    assert "95 de cada 100 cortos de ETH" in corto["avisos"][0]["texto"] and "como mucho un 0,76 %" in corto["avisos"][0]["texto"]
    assert corto["liquidacion"]["margen_seguridad_pct"] == D("0.762") and corto["origenes"]["margen_seguridad"]["n"] == 2585


def test_d_un_lado_sin_medir_lo_dice_y_no_toma_el_del_otro():
    m = c.MERCADOS["ETH"]
    cojo = replace(m, pasada={1: None, -1: m.pasada[-1]})
    r = cuenta("ETH", "largo", "3000", "2880", x="10", mercado=cojo)  # con margen medido, el stop llega primero
    liq, aviso = r["liquidacion"], r["avisos"][0]
    assert liq["llega"] is None and r["stop_llega_primero"] is None and liq["margen_seguridad_pct"] is None
    assert liq["precio"] is not None and liq["apalancamiento_max_stop_primero"] is not None and liq["apalancamiento_max_con_margen"] is None
    assert aviso["tipo"] == "liquidacion_sin_dato" and "sin medir en los largos" in aviso["texto"] and aviso["apalancamiento_max"] is None
    o = r["origenes"]["margen_seguridad"]
    assert (o["origen"], o["n"], o["pct"], o["largo"]) == (None, 0, None, None) and "sin medir en los largos" in o["fuente"]
    # antes del stop si se sabe, sin margen que valga
    texto = cuenta("ETH", "largo", "3000", "2880", x="50", mercado=cojo)["avisos"][0]["texto"]
    assert "llega antes que el stop" in texto and "sin dato: cuánto pasa el precio de un stop está sin medir en los largos." in texto
    # y desde el otro lado, el que falta se dice
    assert "en los largos, sin medir." in cuenta("ETH", "corto", "3000", "3117", x="20", mercado=cojo)["avisos"][0]["texto"]


def test_d_el_apalancamiento_maximo_a_mano():
    # 0,5 % + 1,8 % x 0,995 = 2,291 % -> 43,649; con el margen de 1,107 %, 0,5 % + 2,907 % x 0,995 = 3,392465 % -> 29,477
    liq = cuenta("SOL", "largo", "10", "9.82", x="50")["liquidacion"]
    assert (liq["apalancamiento_max_stop_primero"], liq["apalancamiento_max_con_margen"]) == (D("43.64"), D("29.47"))
    # borde exacto: con 20x liquida en el mismo stop
    assert cuenta("SOL", "largo", "99.5", "95", x="50")["liquidacion"]["apalancamiento_max_stop_primero"] == D("19.99")
    # no pasa del maximo de la moneda, y con un stop casi a cero no hay ninguno
    assert cuenta("SOL", "largo", "100", "99.9", "0.1", "50")["liquidacion"]["apalancamiento_max_stop_primero"] == D(100)
    r = cuenta("SOL", "largo", "100", "0.1", "500", "2")
    assert r["liquidacion"]["apalancamiento_max_con_margen"] is None and "Ni con 1x" in r["avisos"][0]["texto"]


def test_d_los_tramos_y_por_encima_de_lo_grabado():
    m = c.MERCADOS["BTC"]
    assert c.tramo_de(m, D(300_000)).mmr == D("0.0033") and c.tramo_de(m, D("300000.01")).mmr == D("0.005")
    assert c.tramo_de(m, D(2_000_000)) is not None and c.tramo_de(m, D("2000000.01")) is None
    for mercado in c.MERCADOS.values():  # la deduccion empalma dos tramos: sin salto en el limite
        for a, b in zip(mercado.tramos, mercado.tramos[1:], strict=False):
            assert a.hasta_usd * a.mmr - a.deduccion == a.hasta_usd * b.mmr - b.deduccion
    # la segunda deduccion entra en la cuenta: 10 BTC a 100000: 100000 x (1 - 1 / 10 - 510 / 1000000) / 0,995
    r = cuenta(riesgo="21239", x="10")
    assert r["cantidad"] == 10 and float(r["liquidacion"]["precio"]) == pytest.approx(90401.005025, abs=1e-6)
    # y en el apalancamiento mas alto: 1 / (0,005 - 0,00051 + 0,02 x 0,995) = 41,0004; con el margen, 0,02 + 0,007993 -> 30,918
    assert (r["liquidacion"]["apalancamiento_max_stop_primero"], r["liquidacion"]["apalancamiento_max_con_margen"]) == (D(41), D("30.91"))
    assert [cuenta(riesgo="21239", x=x)["liquidacion"]["llega"] for x in ("41", "41.01")] == ["junto_al_stop", "antes_del_stop"]
    # la tabla leida el 2026-12-22T21:01Z, tecleada: hasta USD, MMR en %, deduccion y apalancamiento maximo del tramo
    assert {k: [tuple(map(lambda v: v if v is None else float(v), (t.hasta_usd, 100 * t.mmr, t.deduccion, t.apalancamiento_max))) for t in v.tramos]
            for k, v in c.MERCADOS.items()} == {
        "BTC": [(300_000, 0.33, 0, 150), (2_000_000, 0.5, 510, 100)], "ETH": [(300_000, 0.33, 0, 150), (900_000, 0.5, 510, 100)],
        "SOL": [(50_000, 0.5, 0, 100), (100_000, 0.56, 30, None)]}
    assert all(v.tramos_hora == "2026-12-22T21:01:00Z" and "risk-limit" in v.tramos_fuente for v in c.MERCADOS.values())
    # por encima del ultimo tramo no se inventa: sin dato, y se dice lo primero
    r = cuenta(riesgo="100000")
    assert r["liquidacion"]["llega"] is None and r["liquidacion"]["precio"] is None and r["stop_llega_primero"] is None
    assert r["avisos"][0]["tipo"] == "liquidacion_sin_dato" and "No se sabe" in r["avisos"][0]["texto"]
    assert r["cantidad"] is not None  # el tamano si se sabe


# un USD por debajo del borde, el borde y un USD por encima; precio de liquidacion con 10x y entrada 1, a mano
@pytest.mark.parametrize(("moneda", "hasta", "mmr", "deduccion", "mmr_2", "deduccion_2"), [
    ("BTC", 300_000, 0.0033, 0, 0.005, 510), ("BTC", 2_000_000, 0.005, 510, None, None),
    ("ETH", 300_000, 0.0033, 0, 0.005, 510), ("ETH", 900_000, 0.005, 510, None, None),
    ("SOL", 50_000, 0.005, 0, 0.0056, 30), ("SOL", 100_000, 0.0056, 30, None, None)])
def test_d_el_borde_de_cada_tramo_un_usd_a_cada_lado(moneda, hasta, mmr, deduccion, mmr_2, deduccion_2):
    for signo, lado, stop in ((1, "largo", "0.98"), (-1, "corto", "1.02")):
        for n, m, d in ((hasta - 1, mmr, deduccion), (hasta, mmr, deduccion), (hasta + 1, mmr_2, deduccion_2)):
            liq = cuenta(moneda, lado, "1", stop, x="10", tamano=str(n))["tamano_actual"]["liquidacion"]
            if m is None:
                assert liq["precio"] is None and liq["mmr_pct"] is None and liq["llega"] is None and "no hay margen de mantenimiento" in liq["motivo"]
                assert liq["perdida_real_usd"] > n / 10  # lo que se pierde si llega si se sabe
            else:
                assert float(liq["mmr_pct"]) == pytest.approx(100 * m)
                assert float(liq["precio"]) == pytest.approx((1 - signo * (0.1 + d / n)) / (1 - signo * m), rel=1e-12), n


def test_d_el_apalancamiento_de_cada_tramo():
    # con el stop pegado a la entrada el riesgo es casi todo costes, unos 1,25 USD por cada 1.000 de nominal: 1,3 dan algo mas de n
    pide = lambda n, x: cuenta("ETH", "largo", "3000", "2999.99", str(D(n) * D("0.0013")), x)  # noqa: E731
    dentro, fuera = pide(200_000, "125"), pide(320_000, "125")
    assert dentro["nominal_usd"] < 300_000 < fuera["nominal_usd"] <= 900_000
    assert "apalancamiento_del_tramo" not in [a["tipo"] for a in dentro["avisos"]]
    aviso = next(a for a in fuera["avisos"] if a["tipo"] == "apalancamiento_del_tramo")
    assert "de ETH en Bybit es 100x, y se han pedido 125x" in aviso["texto"]
    assert fuera["avisos"][0]["tipo"].startswith("liquidacion_")  # el de la liquidacion sigue el primero
    assert "apalancamiento_del_tramo" not in [a["tipo"] for a in pide(320_000, "100")["avisos"]]  # justo el maximo
    assert dentro["liquidacion"]["apalancamiento_max_stop_primero"] == 150 and fuera["liquidacion"]["apalancamiento_max_stop_primero"] == 100


# ------------------------------------------------------------------------------------------------------------- (e)
def test_e_los_pagos_con_su_hora_de_verdad():
    uno = timedelta(microseconds=1)
    assert c.pagos_dentro(T, D(4), A_LAS_16, OCHO) == 1  # el pago cae justo al final: dentro
    assert c.pagos_dentro(T, D(4), A_LAS_16 + uno, OCHO) == 0
    assert c.pagos_dentro(T, D(12), A_LAS_16, OCHO) == 2 and c.pagos_dentro(T, D("11.999"), A_LAS_16, OCHO) == 1
    # 5 h alrededor de un pago pagan uno entero, y no 5 / 8; con pagos cada hora, cinco
    assert c.pagos_dentro(T, D(5), A_LAS_16, OCHO) == 1
    assert c.pagos_dentro(T, D(5), T + timedelta(hours=1), timedelta(hours=1)) == 5
    assert c.pagos_dentro(T, D(8), T + uno, OCHO) == 1
    for proximo, cada in ((T, OCHO), (T - uno, OCHO), (A_LAS_16, timedelta(0))):
        with pytest.raises(ValueError):
            c.pagos_dentro(T, D(4), proximo, cada)


def test_e_el_intervalo_se_mide_entre_dos_pagos():
    h = lambda n: A_LAS_16 - timedelta(hours=n)  # noqa: E731
    mide = lambda sondas: c.intervalo_medido(A_LAS_16, sondas, T)  # noqa: E731
    # a las 12:00 con pago a las 16:00, las sondas de 1 y 2 h no han llegado; la de 4 h cae en este instante
    assert mide({4: A_LAS_16, 8: h(8)}) == OCHO
    assert mide({4: h(4), 8: h(8)}) == timedelta(hours=4)
    assert mide({4: None, 8: h(8)}) is None  # falta una: ahi pudo haber un pago
    assert mide({4: A_LAS_16, 8: h(6)}) is None  # un pago que no casa con la hora
    assert mide({4: A_LAS_16, 8: A_LAS_16}) is None and mide({}) is None
    assert c.intervalo_medido(T + timedelta(minutes=30), {1: T - timedelta(minutes=30)}, T) == timedelta(hours=1)


def test_e_lo_que_no_se_sabe_no_es_cero():
    r = cuenta(horas="9", funding_motivo="la tasa no ha llegado")
    p, f = r["perdida_al_stop"], r["funding"]
    assert p["total_usd"] is None and p["funding_usd"] is None and p["dice"] == "sin contar el funding"
    assert p["total_sin_funding_usd"] == sum(p[k] for k in ("precio_usd", "comision_usd", "diferencial_usd", "deslizamiento_usd"))
    assert f["pagos"] is None and f["tasa_pct"] is None and f["motivo"] == "la tasa no ha llegado"
    assert r["riesgo"]["cuenta_el_funding"] is False
    # el aviso tambien lo dice
    assert "del stop, sin contar el funding." in cuenta("SOL", "largo", "10", "9.82", x="50", horas="9")["avisos"][0]["texto"]
    # con 0 horas dentro no hay pago: eso si se sabe
    r = cuenta(horas="0")
    assert r["perdida_al_stop"]["funding_usd"] == 0 and r["funding"]["pagos"] == 0


def test_e_el_que_se_cobra_no_agranda_y_el_que_se_paga_encoge():
    fino = replace(c.MERCADOS["BTC"], paso=D("0.0000001"), minimo=D("0.0000001"))
    q = {t: cuenta(horas="100", funding=t and tasa(t), mercado=fino)["cantidad"] for t in (None, "-0.001", "0", "0.001")}
    assert q[None] == q["-0.001"] == q["0"] > q["0.001"]
    r = cuenta(horas="100", funding=tasa("-0.001"), mercado=fino)
    assert r["perdida_al_stop"]["funding_usd"] < 0 and r["perdida_al_stop"]["total_usd"] < r["riesgo"]["tras_redondear_usd"] <= 5
    # mas de un pago es suponer que la tasa sigue igual, y se dice
    assert r["funding"]["pagos"] == 13 and r["funding"]["origen"] == "supuesto" and "se supone" in r["funding"]["dice"]
    assert cuenta(horas="4", funding=tasa())["funding"]["origen"] == "del exchange"


# ------------------------------------------------------------------------------------------------------------- (f)
def test_f_el_paso_exacto_y_una_unidad_a_cada_lado():
    # SOL, 100 -> 98: 2 + 198 x 0,00055 + 0,015 = 2,1239 por unidad; 0,3 SOL son 0,63717 USD justos
    for riesgo, q in (("0.63717", "0.3"), ("0.637169", "0.2"), ("0.637171", "0.3")):
        r = cuenta("SOL", "largo", "100", "98", riesgo)
        assert r["cantidad"] == D(q), riesgo
        assert r["riesgo"]["tras_redondear_usd"] + r["riesgo"]["sin_usar_usd"] == D(riesgo)


def test_f_el_minimo_de_la_bolsa():
    # BTC, 100000 -> 98000: 0,001 BTC pierde 2,1239 USD
    assert cuenta(riesgo="2.1239")["cantidad"] == D("0.001")
    r = cuenta(riesgo="2.1238")
    assert r["cabe"] is False and r["cantidad"] is None and r["perdida_al_stop"] is None and r["riesgo"]["tras_redondear_usd"] is None
    assert r["minimo"]["cantidad"] == D("0.001") and r["minimo"]["perdida_al_stop_usd"] == D("2.1239")
    assert r["avisos"][-1]["tipo"] == "no_cabe" and r["motivo"] == r["avisos"][-1]["texto"] and "2,12 USD" in r["motivo"]
    # y 5 USD de nominal: SOL a 10 son 0,5, no 0,1; a 9,99 hacen falta 0,6
    assert cuenta("SOL", "largo", "10", "9.8")["minimo"]["cantidad"] == D("0.5")
    assert cuenta("SOL", "largo", "9.99", "9.8")["minimo"]["cantidad"] == D("0.6")
    # si con el minimo la liquidacion llega antes, eso va delante y dice con que cantidad
    r = cuenta("BTC", "largo", "100000", "97000", "1", "50")
    assert [a["tipo"] for a in r["avisos"]] == ["liquidacion_antes_del_stop", "no_cabe"]
    assert "Cuenta hecha con el mínimo de Bybit, 0,001 BTC." in r["avisos"][0]["texto"]


def test_f_el_tamano_que_ya_hay_se_mide_y_no_cambia_lo_demas():
    r, sin = cuenta("SOL", "largo", "100", "98", tamano="4"), cuenta("SOL", "largo", "100", "98")
    assert {k: v for k, v in r.items() if k not in ("tamano_actual", "pedido")} == {
        k: v for k, v in sin.items() if k not in ("tamano_actual", "pedido")}
    assert sin["tamano_actual"] is None
    ya = r["tamano_actual"]
    assert ya["dice"] == ("Se supone que el tamaño que ya hay es largo, el lado pedido, y se mide solo. Si es corto, no se suma con este plan y estas"
                          " cifras no son las suyas.")
    assert "es corto, el lado pedido, y se mide solo. Si es largo," in cuenta("SOL", "corto", "100", "102", tamano="4")["tamano_actual"]["dice"]
    assert ya["perdida_al_stop"]["total_usd"] == D("8.4956") and ya["veces_el_riesgo"] == D("1.69912") and ya["aviso"] is None
    ya = cuenta("SOL", "largo", "100", "95", x="20", tamano="4")["tamano_actual"]
    assert "Cuenta hecha con el tamaño que ya hay, 4 SOL." in ya["aviso"]["texto"]


# ------------------------------------------------------------------------------------------------------------- (g)
MALOS = [
    ({"stop": "100001"}, "por encima de la entrada 100.000: en un largo va por debajo"),
    ({"lado": "corto"}, "por debajo de la entrada 100.000: en un corto va por encima"),
    ({"stop": "100000"}, "igual que la entrada"), ({"stop": "100000.0"}, "igual que la entrada"),
    ({"lado": ""}, "largo o corto"), ({"lado": "long"}, "largo o corto"),
    ({"x": "150.01"}, "el máximo de BTC en Bybit es 150x"), ({"moneda": "SOL", "x": "100.01"}, "SOL en Bybit es 100x"),
    ({"x": "0.99"}, "el mínimo es 1x"), ({"horas": "-1"}, "horas: tiene que ser cero o más"), ({"horas": "8760.1"}, "un año"),
    ({"moneda": "DOGE"}, "uno de BTC, ETH, SOL"), ({"tamano": "0"}, "tamano"), ({"sigma_d": "0"}, "sigma"),
    ({"sigma_d": float("nan")}, "sigma"), ({"sigma_d": -0.02}, "sigma"),
    *[({k: v}, n) for k, n in (("entrada", "entrada"), ("stop", "stop"), ("riesgo", "riesgo"), ("x", "apalancamiento"),
                               ("tamano", "tamano"), ("horas", "horas"))
      for v in ("", " ", "-5", "nan", "NaN", "inf", "-Infinity", "abc", "1e5", "1_000", "68,000", "0x10", "٣", "9" * 13, "1." + "0" * 13,
                "1;drop", float("nan"), float("inf"), float("-inf"), True, [], {})],
    *[({k: v}, k if k != "x" else "apalancamiento") for k in ("entrada", "stop", "riesgo", "x") for v in ("0", "0.000", 0, -0.0, None)],
]


@pytest.mark.parametrize(("mal", "dice"), MALOS, ids=str)
def test_g_lo_que_no_vale_dice_por_que(mal, dice):
    with pytest.raises(c.Peticion) as e:
        cuenta(**mal)
    assert dice in str(e.value) and len(str(e.value)) < 200


def test_g_los_bordes_que_si_valen():
    assert cuenta(x="150") and cuenta(x="1") and cuenta(horas="8760", funding=tasa())
    assert cuenta(lado=" LARGO ")["lado"] == "largo"


# ------------------------------------------------------------------------------------------------------------- (h)
def test_h_sigmas_solo_con_prevision():
    r = cuenta(sigma_motivo="todavía no hay")
    assert r["sigmas"] == {"h1": None, "h4": None, "h24": None, "sigma_dia_pct": None, "motivo": "todavía no hay"}
    s = cuenta(sigma_d=D("0.02"))["sigmas"]  # stop a 2 %: una sigma del dia; a 4 h, raiz de 6; a 1 h, raiz de 24
    assert s["h24"] == 1 and float(s["h4"]) == pytest.approx(2.449489743) and float(s["h1"]) == pytest.approx(4.898979486)
    # la sigma se lee, no cambia el tamano
    assert cuenta(sigma_d=D("0.05"))["cantidad"] == cuenta()["cantidad"]


def test_h_cada_coste_lleva_su_origen():
    o = cuenta(horas="4", funding=tasa())["origenes"]
    assert all({"origen", "fuente", "hora", "n"} <= set(x) for x in o.values())
    assert {k: x["origen"] for k, x in o.items()} == {
        "precio": "dado", "comision": "del exchange", "diferencial": "supuesto", "deslizamiento": "supuesto", "funding": "del exchange",
        "paso_minimo_y_maximo": "del exchange", "margen_mantenimiento": "del exchange", "formula_liquidacion": "del exchange",
        "margen_seguridad": "medido"}
    f = o["formula_liquidacion"]  # la publica Bybit; con una posicion real no se ha comparado: n 0
    assert (f["clase"], f["n"], f["hora"]) == ("SIN CALIBRAR", 0, "2026-12-22") and "sin comparar con ninguna posición real" in f["fuente"]
    assert cuenta(horas="4")["origenes"]["funding"]["origen"] is None  # sin tasa no hay origen que decir


ORDENES = re.compile(r"\b(compra|compre|compras|vende|venda|vendes|entra|entre en|abre|abra|cierra|cierre|mueve|mueva|sube|baja|reduce|"
                     r"aumenta|conviene|deber[ií]as|recomend\w*|buena|mala)\b", re.I)


def _textos(v):
    if isinstance(v, dict):
        return [x for y in v.values() for x in _textos(y)]
    if isinstance(v, list):
        return [x for y in v for x in _textos(y)]
    return [v] if isinstance(v, str) else []


def test_h_ningun_texto_manda_ni_opina():
    rnd, vistos, tipos = random.Random(7), set(), set()
    for _ in range(600):
        moneda, lado, e, s, r, x = _azar(rnd)
        n = cuenta(moneda, lado, e, s, r, x, rnd.choice(("0", "30")), funding=rnd.choice((None, tasa())), tamano=rnd.choice((None, "1", "90000")))
        vistos |= set(_textos(n))
        tipos |= {a["tipo"] for a in n["avisos"]} | ({n["tamano_actual"]["aviso"]["tipo"]} if (n["tamano_actual"] or {}).get("aviso") else set())
    assert tipos == {"liquidacion_antes_del_stop", "liquidacion_junto_al_stop", "liquidacion_sin_dato", "no_cabe"}
    assert not [t for t in vistos if ORDENES.search(t)]
    assert ORDENES.search("baja el apalancamiento")  # el control


def test_h_a_json():
    r = c.a_json(cuenta(horas="4", funding=tasa()))
    assert r["hora"] == "2026-12-22T12:00:00Z" and r["cantidad"] == 0.002 and r["funding"]["proximo"] == "2026-12-22T16:00:00Z"
    assert r["funding"]["intervalo_h"] == 8 and r["perdida_al_stop"]["total_usd"] == 4.2678


def test_h_la_cuenta_es_pura():
    fuente = (RAIZ / "app/calculadora.py").read_text(encoding="utf-8")
    importa = set(re.findall(r"^(?:from|import) (\S+)", fuente, re.M))
    assert importa == {"__future__", "re", "dataclasses", "datetime", "decimal", "fractions", "math", "typing"}
