"""L21-G: /calc dice los precios que usa. Con «:.6g» y «:g», un BTC de 100.000 o mas perdia el decimal.

Lo tecleado (entrada, stop, objetivo) y la liquidacion que da Bybit salen con todas sus cifras; la liquidacion de la
formula, en la unidad minima del mercado (la de sombra.orden_calc). La aritmetica no se toca.
"""

from __future__ import annotations

import math
import random
import re
from decimal import Decimal

import pytest

from app.bot import calc, sombra
from app.bot.servicio import args_calc
from tests.test_toque_exacto_del_stop import PASOS, TRAMOS, candidata

UNIDAD = {"BTCUSDT": Decimal("0.1"), "ETHUSDT": Decimal("0.01"), "SOLUSDT": Decimal("0.01")}


def respuesta(orden: str) -> tuple[dict, str]:
    """Lo que hace servicio.calcula sin la red."""
    a = args_calc(orden)
    s = a.pop("activo")
    r = calc.calcula(*a.pop("numeros"), paso=PASOS[s[:3]], tramos=TRAMOS, **a)
    return r, calc.texto(r, s)


def dichos(t: str) -> list[str]:
    return re.search(r"entrada (\S+) · stop (\S+) · objetivo (\S+)\n", t).groups()


@pytest.mark.parametrize(("orden", "dice"), [
    ("/calc btc 100000.1 99400.1 101000.1", ["100000.1", "99400.1", "101000.1"]),
    ("/calc btc 99999.9 99399.9 100999.9", ["99999.9", "99399.9", "100999.9"]),
    ("/calc btc 99999.9 100600.5 98999.9 corto", ["99999.9", "100600.5", "98999.9"]),
    ("/calc btc 100000 99400 101000", ["100000", "99400", "101000"]),  # sin ceros de cola ni exponente
    ("/calc btc 1000000.1 994000.1 1010000.1", ["1000000.1", "994000.1", "1010000.1"]),  # con «:g», 1e+06
    ("/calc sol 58.027 57.68 58.61", ["58.027", "57.68", "58.61"]),  # fuera de la unidad: se dice el que se usa
    ("/calc eth 12345.67 12271.6 12469.13", ["12345.67", "12271.6", "12469.13"]),
])
def test_los_precios_que_se_dicen_son_los_que_se_usan(orden, dice):
    r, t = respuesta(orden)
    assert list(dichos(t)) == dice
    assert [float(x) for x in dichos(t)] == [r["entrada"], r["stop"], r["objetivo"]]


def test_la_respuesta_repite_la_orden_de_la_sombra():
    rng = random.Random(7)
    for s, (a, b) in {"BTC": (900_000, 1_500_000), "ETH": (80_000, 1_200_000), "SOL": (2_000, 40_000)}.items():
        for _ in range(300):
            e = float(rng.randrange(a, b) * sombra.UNIDAD[s])
            orden = sombra.orden_calc(candidata(s, rng.choice((1, -1))), {"entrada": e})
            r, t = respuesta(orden)
            assert list(dichos(t)) == orden.split()[2:5]
            liq = Decimal(re.search(r"\nliquidacion (\S+) \(", t)[1])
            assert liq % sombra.UNIDAD[s] == 0 and abs(liq - Decimal(str(r["liquidacion"]))) <= sombra.UNIDAD[s] / 2


@pytest.mark.parametrize(("simbolo", "x", "dice"), [
    ("BTCUSDT", 100_000.14, "100000.1"), ("BTCUSDT", 100_000.16, "100000.2"), ("BTCUSDT", 99_999.96, "100000"),
    ("SOLUSDT", 58.0274, "58.03"), ("SOLUSDT", 58.0249, "58.02"), ("ETHUSDT", 4_012.374, "4012.37"),
    ("ADAUSDT", 0.123456789, "0.123456789"), ("ADAUSDT", 1e-7, "0.0000001"),  # sin unidad conocida: entero
])
def test_un_precio_calculado_va_en_la_unidad_del_mercado(simbolo, x, dice):
    assert calc._precio(x, simbolo) == dice


@pytest.mark.parametrize(("orden", "aviso"), [("/calc btc 120000.1 119000.1 50x", "queda a"), ("/calc btc 120000.1 116000.1 50x", "queda ANTES")])
def test_el_aviso_dice_la_misma_liquidacion_que_la_linea(orden, aviso):
    r, t = respuesta(orden)
    linea = re.search(r"\nliquidacion (\S+) \(", t)[1]
    assert re.search(r"AVISO: la liquidacion \((\S+)\) " + aviso, t)[1] == linea == calc._precio(r["liquidacion"], "BTCUSDT")
    assert float(re.search(r"\((\S+)\) " + aviso, r["avisos"][0])[1]) == r["liquidacion"]  # calcula() no la recorta


def test_los_rechazos_dicen_el_precio_entero():
    with pytest.raises(ValueError, match=r"el stop 100000\.2 esta por encima de la entrada 100000\.1: en un LARGO"):
        respuesta("/calc btc 100000.1 100000.2 largo")
    with pytest.raises(ValueError, match=r"el objetivo 100000\.3 esta del lado del stop para un CORTO"):
        respuesta("/calc btc 100000.1 100000.2 100000.3")


@pytest.mark.parametrize("modo", ["aislado", "cruzado", None])
def test_la_liquidacion_de_bybit_sale_entera(modo):
    p = {"liquidacion": 112345.67, "entrada": 100000.1, "modo_margen": modo, "symbol": "BTCUSDT"}
    assert "112345.67" in calc.nota_liquidacion(p, None)


def test_diferencial_la_cuenta_no_cambia_y_con_seis_cifras_el_texto_tampoco():
    """Contra el formato de antes, reescrito aqui: iguales la entrada, el stop y el objetivo de hasta seis cifras."""
    rng, iguales = random.Random(3), 0
    for _ in range(2000):
        s = rng.choice(list(UNIDAD))
        e = rng.randrange(*{"BTCUSDT": (200_000, 1_500_000), "ETHUSDT": (80_000, 600_000), "SOLUSDT": (2_000, 40_000)}[s])
        d = rng.randrange(1, e // 20)
        precios = [float(x * UNIDAD[s]) for x in (e, e - d, e + d)]
        r = calc.calcula(*precios, paso=PASOS[s[:3]], tramos=TRAMOS)
        assert [r["entrada"], r["stop"], r["objetivo"]] == precios and math.isfinite(r["liquidacion"])
        for x, dicho in zip(precios, dichos(calc.texto(r, s)), strict=True):
            corto = len(f"{x:.2f}".rstrip("0").replace(".", "")) <= 6
            iguales += corto
            assert float(dicho) == x and (not corto or dicho == f"{x:.6g}")
    assert iguales > 3000
