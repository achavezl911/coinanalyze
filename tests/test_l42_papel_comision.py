"""L42 · Z1-12: lo libre descuenta el nocional Y la comision de entrada de cada lote abierto, y al cerrar no se cobra dos
veces. Lo juzga una contabilidad de caja aparte (l42_banco.libro_mayor), que no mira como la lleva papel.py."""

from __future__ import annotations

import random

from l42_banco import MIN, SALIDAS, T0, libro_mayor, lote, modulo_base, secuencia, sin_lo_libre
from test_entradas_papel import V2

from app.entradas import papel as PAPEL
from app.entradas import resolutor as RES

N = 1000
POLVO = 1e-6    # USD: el floor redondea a 9 decimales de paso
BTC, SOL = "BTCUSDT_PERP.A", "SOLUSDT_PERP.A"


def cuenta(casos, modulo=PAPEL) -> dict:
    return modulo.cuenta(V2, [c[0] for c in casos], {c[0]["registro_id"]: c[1] for c in casos})


def test_mil_secuencias_lo_libre_nunca_es_negativo_y_el_dinero_cuadra_al_centavo():
    solapadas = llenas = 0
    for semilla in range(N):
        casos = secuencia(random.Random(semilla))
        c = cuenta(casos)
        minimo, final = libro_mayor(casos, c)
        assert minimo >= -POLVO, (semilla, minimo)
        # el efectivo, con lo abierto devuelto a su coste, es el saldo servido
        assert abs(final - c["saldo_usd"]) <= 0.005 + POLVO, (semilla, final, c["saldo_usd"])
        assert len(c["operaciones"]) + len(c["saltados"]) == len(casos)
        solapadas += any(a["instante_entrada"] < b["instante_entrada"] < (a["instante_salida"] or "9")
                         for a in c["operaciones"] for b in c["operaciones"])
        llenas += bool(c["saltados"])
    assert solapadas > 100 and llenas > 500      # el banco ejercita el limite, no solo lotes sueltos


def pareja(azar: random.Random) -> list[tuple[dict, dict, bool]]:
    """Dos lotes abiertos a la vez con el segundo pegado al borde: su 0.1 SOL cuesta casi lo que el primero deja."""
    precio = round(azar.uniform(90_000, 99_000), 1)
    resto = 200 - 0.002 * precio
    a = lote(1, 0, precio, BTC, sale=azar.choice((None, 60)), precio_s=precio, salida=SALIDAS[4])
    b = lote(2, 1, round(resto / 0.1 / 1.00055 * azar.uniform(0.985, 1.005), 2), sale=azar.choice((None, 30)))
    return [(*a, True), (*b, False)]


def test_mil_parejas_en_el_borde_de_la_comision_ninguna_queda_en_descubierto():
    dos = 0
    for semilla in range(N):
        casos = pareja(random.Random(semilla))
        c = cuenta(casos)
        minimo, final = libro_mayor(casos, c)
        assert minimo >= -POLVO and abs(final - c["saldo_usd"]) <= 0.005 + POLVO, (semilla, minimo, final)
        dos += len(c["operaciones"]) == 2
    assert 100 < dos < N - 100    # el borde cae dentro del banco: unas parejas caben y otras no


def segundo(precio: float) -> list[int]:
    """El lote 1, 0.002 BTC a 90 000, reserva 180 + 0.099 USD: quedan 19.901. ¿Cabe 0.1 SOL a `precio`?"""
    a, b = lote(1, 0, 90_000.0, BTC), lote(2, 1, precio)
    c = cuenta([(*a, False), (*b, False)])
    assert c["saldo_usd"] == 200.0                  # la comision reservada no se cobra hasta salir
    return [op["registro_id"] for op in c["operaciones"]]


def test_borde_exacto_un_centavo_a_cada_lado():
    # 0.1 SOL a P cuesta 0.1 * P * 1.00055: cabe hasta P = 198.9005...
    assert segundo(198.90) == [1, 2]
    assert segundo(198.91) == [1]          # con la comision del primero sin reservar, cabia hasta 199.89


def test_la_comision_de_entrada_se_cobra_una_sola_vez_al_salir():
    a = lote(1, 0, 100.0, sale=5, precio_s=100.0, salida=SALIDAS[1])
    c = cuenta([(*a, False)])
    [op] = c["operaciones"]
    assert op["lote"] == 1.9 and op["comision_usd"] == round(2 * 190 * 5.5e-4, 2)
    assert c["saldo_usd"] == round(200 - 2 * 190 * 5.5e-4, 2)


def test_ausente_un_lote_sin_comision_de_entrada_no_reserva_ni_cuenta_como_cero():
    a, b = lote(1, 0, 100.0, comision=None), lote(2, 1, 100.0)
    c = cuenta([(*a, False), (*b, False)])
    assert [s["registro_id"] for s in c["saltados"]] == [1]
    assert c["saltados"][0]["motivo"].startswith("no dimensiona: su resultado no trae la comision de entrada")
    assert [(op["registro_id"], op["lote"]) for op in c["operaciones"]] == [(2, 1.9)]


def test_repetido_y_fuera_de_orden_dan_la_misma_cuenta():
    for semilla in range(50):
        casos = secuencia(random.Random(semilla))
        uno = cuenta(casos)
        revueltos = list(casos)
        random.Random(semilla).shuffle(revueltos)
        assert cuenta(revueltos) == uno == cuenta(casos)


def test_tarde_la_reserva_dura_hasta_que_se_sabe_la_salida():
    """El primero sale a los 5 min; mientras ese resultado no llega sigue abierto, con su comision reservada."""
    b = lote(2, 10, 198.91)
    antes = cuenta([(*lote(1, 0, 90_000.0, BTC), False), (*b, False)])
    assert [op["registro_id"] for op in antes["operaciones"]] == [1]
    despues = cuenta([(*lote(1, 0, 90_000.0, BTC, sale=5), False), (*b, False)])
    assert [op["registro_id"] for op in despues["operaciones"]] == [1, 2]


def test_diferencial_identico_a_la_base_si_la_base_no_gasto_de_mas():
    """Donde la cuenta de la base nunca quedo en descubierto, la de la rama es la misma -lotes, saldo y motivos-, salvo
    la cifra de lo libre en el texto de un saltado."""
    base = modulo_base("app/entradas/papel.py")
    iguales = descubiertas = 0
    bancos = [secuencia(random.Random(i)) for i in range(N)] + [pareja(random.Random(i)) for i in range(N)]
    for semilla, casos in enumerate(bancos):
        entradas = {r["entrada"]["instante"] for _, r, _ in casos}
        if any(r["salida"] and not en_apertura and r["instante"] in entradas for _, r, en_apertura in casos):
            continue    # alguien entra en el minuto de una salida inferida: es Z1-11, con su propio diferencial
        vieja = cuenta(casos, base)
        minimo, _ = libro_mayor(casos, vieja)
        if minimo >= 0:
            assert sin_lo_libre(cuenta(casos)) == sin_lo_libre(vieja), semilla
            iguales += 1
        else:
            descubiertas += 1
    assert iguales > 800 and descubiertas > 100, (iguales, descubiertas)


def test_diferencial_una_secuencia_sin_solapes_acaba_con_el_saldo_de_la_base():
    base = modulo_base("app/entradas/papel.py")
    azar = random.Random(7)
    for _ in range(200):
        casos = [(*lote(i + 1, 10 * i, round(azar.uniform(100, 200), 2), sale=10 * i + azar.randint(1, 9),
                        salida=azar.choice(SALIDAS), precio_s=round(azar.uniform(100, 200), 2),
                        lado=azar.choice(("largo", "corto"))), False) for i in range(azar.randint(1, 8))]
        assert repr(cuenta(casos)) == repr(cuenta(casos, base))
    assert RES.iso(T0 + MIN) == "2026-12-01T12:01:00Z"
