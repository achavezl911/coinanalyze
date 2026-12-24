"""PAN-3 · el mapa del libro en reposo, «Media» y «Maximo»: la compra y la venta de un nivel son de las mismas fotos.

El revisor (informe del 2026-12-24, hallazgo 4) midio que el nivel mas brillante de BTC en la vista de 6 h salia x1,91 su media de
verdad: donde el precio cruza un nivel, su compra (de unas fotos) y su venta (de otras) se sumaban como si hubieran estado a la vez.
Su control: con la regla de antes copiada aparte salen las celdas de la ruta al centavo, y lo unico que cambia es el divisor. Aqui, igual."""

from __future__ import annotations

import random
from decimal import ROUND_HALF_EVEN, Decimal

import pytest

from app.libro import VENUES
from app.libro_lectura import _niveles_mapa
from app.orderflow_lectura import texto

D = Decimal
A, B = list(VENUES)[:2]
FINO = 10


def foto(compra: int, compras: list[int], venta: int, ventas: list[int]) -> dict:
    return dict(paso=D(FINO), compra_nivel=D(compra), compras=",".join(map(str, compras)), venta_nivel=D(venta),
                ventas=",".join(map(str, ventas)))


def usd(f: dict) -> tuple[dict[int, int], dict[int, int]]:
    """Las dos caras de una foto, nivel a nivel, en USD."""
    c, v = [int(q) for q in f["compras"].split(",")], [int(q) for q in f["ventas"].split(",")]
    return ({int(f["compra_nivel"]) - i * FINO: q * (int(f["compra_nivel"]) - i * FINO + 5) for i, q in enumerate(c)},
            {int(f["venta_nivel"]) + i * FINO: q * (int(f["venta_nivel"]) + i * FINO + 5) for i, q in enumerate(v)})


def centavo(x: Decimal | None) -> str | None:
    return None if x is None else texto(x.quantize(D("0.01"), rounding=ROUND_HALF_EVEN))


def celdas(por_venue: dict, estadistica: str, paso: int = FINO) -> dict[int, tuple]:
    _, niveles = _niveles_mapa(por_venue, D(paso), estadistica)
    return {int(c["nivel"]): (c["compra_usd"], c["venta_usd"], c["n"]) for c in niveles}


def de_antes(fotos: list[dict]) -> dict[int, tuple[Decimal | None, Decimal | None]]:
    """La regla de la base: cada lado, entre las fotos en que ESE lado llegaba al nivel."""
    caras = [usd(f) for f in fotos]
    return {n: tuple(D(sum(xs)) / len(xs) if (xs := [c[i][n] for c in caras if n in c[i]]) else None for i in (0, 1))
            for n in set().union(*(k for c in caras for k in c))}


def al_azar(azar: random.Random, quieto: bool = False) -> list[dict]:
    """Doce fotos de un venue: el precio pasea y cruza niveles, o se queda quieto con el mismo fondo."""
    precio, salida = 81000, []
    fondo = azar.randrange(3, 9), azar.randrange(3, 9)
    for _ in range(12):
        if not quieto:
            precio += FINO * azar.randrange(-2, 3)
            fondo = azar.randrange(1, 9), azar.randrange(1, 9)
        salida.append(foto(precio, [azar.randrange(5) for _ in range(fondo[0])], precio + FINO * (1 if quieto else azar.randrange(1, 4)),
                           [azar.randrange(5) for _ in range(fondo[1])]))
    if quieto:  # el mismo mejor precio en las dos caras toda la vela
        for f in salida:
            f["venta_nivel"] = D(81000 + FINO)
    return salida


# --------------------------------------------------------------------------------------------- lo que vio el revisor
def test_un_nivel_que_el_precio_cruza_a_mitad_de_vela_no_vale_el_doble():
    """Seis fotos con 2 BTC de compra en 81000 y seis con 2 BTC de venta: nunca hubo mas de 2 BTC, y salian 4."""
    antes, despues = foto(81000, [2, 1], 81010, [1, 1]), foto(80990, [1, 1], 81000, [2, 1])
    vela = {A: [antes] * 6 + [despues] * 6}
    dos = 2 * 81005
    assert celdas(vela, "media")[81000] == (str(dos // 2), str(dos // 2), 1)
    assert celdas(vela, "maximo")[81000] == (str(dos), None, 1)
    assert sum(de_antes(vela[A])[81000]) == 2 * dos  # la regla de antes, para que conste


@pytest.mark.parametrize("semilla", range(20))
def test_el_control_del_revisor_solo_cambia_el_divisor(semilla):
    fotos = al_azar(random.Random(semilla))
    base, media = de_antes(fotos), celdas({A: fotos}, "media")
    caras = [usd(f) for f in fotos]
    for nivel, lados in base.items():
        llegan = sum(min(c) <= nivel <= max(v) for c, v in caras)
        esperado = [None if x is None else x * sum(nivel in c[i] for c in caras) / llegan for i, x in enumerate(lados)]
        if any(esperado):
            assert media[nivel] == (centavo(esperado[0]), centavo(esperado[1]), 1), nivel
        else:
            assert nivel not in media


@pytest.mark.parametrize("semilla", range(20))
def test_ninguna_estadistica_da_mas_de_lo_que_hubo_en_una_foto(semilla):
    """La media nunca pasa del maximo, ni el maximo de la mayor compra + venta de UNA foto de cada venue."""
    azar = random.Random(1000 + semilla)
    vela = {A: al_azar(azar), B: al_azar(azar)}
    media, maximo = celdas(vela, "media"), celdas(vela, "maximo")
    total = {n: sum(max(c.get(n, 0) + v.get(n, 0) for c, v in map(usd, fotos)) for fotos in vela.values()) for n in maximo}
    assert media.keys() == maximo.keys()
    for n, (compra, venta, _) in maximo.items():
        assert D(compra or 0) + D(venta or 0) == total[n]
        assert D(media[n][0] or 0) + D(media[n][1] or 0) <= total[n] + D("0.02")


@pytest.mark.parametrize("semilla", range(10))
def test_si_el_precio_no_se_mueve_la_media_es_la_de_antes_al_centavo(semilla):
    fotos = al_azar(random.Random(2000 + semilla), quieto=True)
    assert celdas({A: fotos}, "media") == {n: (centavo(c), centavo(v), 1) for n, (c, v) in de_antes(fotos).items() if c or v}


# --------------------------------------------------------------------------------------------- ausente, tarde, repetida, desorden, borde
def test_el_lado_que_ninguna_foto_tuvo_sale_ausente_y_no_cero():
    c = celdas({A: [foto(81000, [1], 81010, [1])] * 3}, "media")
    assert c == {81000: ("81005", None, 1), 81010: (None, "81015", 1)}


def test_un_nivel_dentro_del_hueco_entre_las_dos_caras_cuenta_cero_en_esa_foto():
    """La segunda foto llega a 81000 (esta entre su compra y su venta) y no tiene nada: es un 0 sabido, y divide."""
    c = celdas({A: [foto(81000, [4], 81010, [1]), foto(80990, [1], 81020, [1])]}, "media")
    assert c[81000] == (str(4 * 81005 // 2), None, 1)
    assert c[81010] == (None, "40507.5", 1)


def test_borde_exacto_del_alcance_una_foto_que_no_llega_no_divide():
    honda, corta = foto(81000, [1, 1, 6], 81010, [1]), foto(81000, [1, 1], 81010, [1])
    assert celdas({A: [honda, corta]}, "media")[80980] == (str(6 * 80985), None, 1)  # la corta acaba justo encima
    justa = foto(81000, [1, 1, 0], 81010, [1])
    assert celdas({A: [honda, justa]}, "media")[80980] == (str(3 * 80985), None, 1)  # llega, y no hay nada


def test_el_orden_de_las_fotos_no_cambia_la_media_y_repetirlas_todas_tampoco():
    fotos = al_azar(random.Random(7))
    media = celdas({A: fotos}, "media")
    assert celdas({A: fotos[::-1]}, "media") == media == celdas({A: fotos * 2}, "media")
    assert celdas({A: fotos * 2}, "maximo") == celdas({A: fotos}, "maximo")


def test_el_maximo_es_una_foto_y_a_igualdad_la_primera():
    primera, segunda = foto(81000, [2, 1], 81010, [1]), foto(80990, [1], 81000, [2])
    assert celdas({A: [primera, segunda]}, "maximo")[81000] == ("162010", None, 1)
    assert celdas({A: [segunda, primera]}, "maximo")[81000] == (None, "162010", 1)
    # un USD de mas en la otra, y es la otra
    assert celdas({A: [primera, foto(80990, [1], 81000, [3])]}, "maximo")[81000] == (None, "243015", 1)


def test_el_maximo_de_un_nivel_grueso_no_es_la_suma_de_los_maximos_de_sus_finos():
    """Un muro de 9 BTC que pasa de 80980 a 80970: en la franja de 50 nunca hubo 18."""
    vela = {A: [foto(81000, [0, 0, 9, 0, 0, 0], 81010, [1] * 6), foto(81000, [0, 0, 0, 9, 0, 0], 81010, [1] * 6)]}
    assert celdas(vela, "maximo", 50)[80950] == (str(9 * 80985), None, 1)
    fino = celdas(vela, "maximo")
    assert D(fino[80980][0]) + D(fino[80970][0]) == 9 * 80985 + 9 * 80975


@pytest.mark.parametrize("estadistica", ["media", "maximo", "ultimo"])
def test_ausente_y_otro_venue_que_no_llega(estadistica):
    f = foto(81000, [1, 1], 81010, [1, 1])
    lejos = foto(82000, [1], 82010, [1])
    assert celdas({A: []}, estadistica) == {}
    c = celdas({A: [f, f], B: [lejos, lejos]}, estadistica)
    assert c[81000] == ("81005", None, 1) and c[82000] == ("82005", None, 1)
