"""L42 · Z1-11: una salida inferida del rango de una vela de 1 min libera su capital cuando la vela ACABA; la que se
ejecuta en la apertura, en la apertura. Los resultados salen del resolutor de verdad, no de dicts escritos a mano."""

from __future__ import annotations

import copy
import random

import pytest
from l42_banco import SALIDAS, lote, modulo_base, secuencia, sin_lo_libre
from test_entradas_papel import DOC, V2, disparado
from test_entradas_resolutor import T, fila, tarde, velas

from app.entradas import papel as PAPEL
from app.entradas import resolutor as RES

# La vela de las 20:30 (o la de antes, si es ella la que decide) con que la primera operacion sale A LAS 20:30.
INFERIDAS = {
    RES.OBJETIVO: {"2026-10-12T20:30": (100.0, 102.5, 100.0, 101.0)},
    RES.STOP: {"2026-10-12T20:30": (100.0, 100.0, 98.9, 99.5)},
    RES.MISMA_VELA: {"2026-10-12T20:30": (100.0, 102.5, 98.9, 100.0)},
}
EN_APERTURA = {
    RES.OBJETIVO: {"2026-10-12T20:30": (102.5, 102.5, 101.0, 101.0)},
    RES.STOP: {"2026-10-12T20:30": (98.5, 99.0, 98.0, 98.9)},
    RES.INVALIDADO: {"2026-10-12T20:29": (100.0, 100.0, 99.4, 99.4)},
}
CASOS = [(n, c, False) for n, c in INFERIDAS.items()] + [(n, c, True) for n, c in EN_APERTURA.items()]


def tomadas(ra: dict, a: dict, minuto: int) -> list[int]:
    """Los registros que operan con un lote ENTERO cuando el segundo entra en la apertura de las 20:`minuto` (el banco, a
    las :03). Con la primera abierta sobran unos 10 USD: el segundo se salta o compra 0.1 SOL, segun el lado."""
    b, rb = disparado(2, {}, horas=(minuto - 3) / 60)
    assert rb["entrada"]["instante"] == f"2026-10-12T20:{minuto:02d}:00Z"
    return [op["registro_id"] for op in PAPEL.cuenta(V2, [a, b], {1: ra, 2: rb})["operaciones"] if op["lote"] > 1]


@pytest.mark.parametrize("corto", [False, True])
@pytest.mark.parametrize(("salida", "cambios", "en_apertura"), CASOS)
def test_borde_exacto_un_minuto_a_cada_lado(salida, cambios, en_apertura, corto):
    a, ra = disparado(1, cambios, corto=corto)
    assert (ra["salida"], ra["instante"]) == (salida, "2026-10-12T20:30:00Z")
    assert tomadas(ra, a, 29) == [1]                                  # antes de la vela, ninguna ha salido
    assert tomadas(ra, a, 30) == ([1, 2] if en_apertura else [1])     # en su apertura, solo la que se ejecuta en ella
    assert tomadas(ra, a, 31) == [1, 2]                               # acabada la vela, todas


def test_la_caducidad_sale_en_la_apertura_y_libera_en_ella():
    a, ra = disparado(1, {})
    assert ra["salida"] == RES.CADUCADO
    sale = RES._t(ra["instante"])
    for horas, espera in (((sale - T).total_seconds() / 3600 - 4 / 60, [1]),
                          ((sale - T).total_seconds() / 3600 - 3 / 60, [1, 2])):
        b, rb = disparado(2, {}, horas=horas)
        assert [op["registro_id"] for op in PAPEL.cuenta(V2, [a, b], {1: ra, 2: rb})["operaciones"]] == espera


def test_ausente_sin_caso_a_favor_que_las_distinga_cuenta_como_inferida():
    """El stop saltado con hueco se reconoce por su caso a favor: si el resultado no lo trae, el instante tardio."""
    a, ra = disparado(1, EN_APERTURA[RES.STOP])
    assert tomadas(ra, a, 30) == [1, 2]
    for sin in ({**ra, "a_favor": None}, {k: v for k, v in ra.items() if k != "a_favor"}):
        assert tomadas(sin, a, 30) == [1]
        assert tomadas(sin, a, 31) == [1, 2]


def test_tarde_la_salida_que_aun_no_se_sabe_no_libera_nada_y_al_llegar_su_vela_si():
    f = fila("intradia")
    f.update(registro_id=1, symbol="SOLUSDT_PERP.A")
    todas = velas(f, INFERIDAS[RES.STOP])
    hasta_las_30 = [v for v in todas if v["ts"] < RES._t("2026-10-12T20:30:00Z")]
    vivo = RES.resolver(f, hasta_las_30, RES._t("2026-10-12T20:32:00Z"))
    assert vivo["estado"] == RES.ABIERTO and tomadas(vivo, f, 31) == [1]
    assert tomadas(RES.resolver(f, todas, tarde(f)), f, 31) == [1, 2]


def test_repetido_y_fuera_de_orden_dan_lo_mismo_y_no_tocan_los_resultados():
    a, ra = disparado(1, INFERIDAS[RES.OBJETIVO])
    b, rb = disparado(2, {}, horas=27 / 60)
    c, rc = disparado(3, {}, horas=28 / 60)
    resultados = {1: ra, 2: rb, 3: rc}
    antes = copy.deepcopy(resultados)
    uno = PAPEL.cuenta(V2, [a, b, c], resultados)
    assert [op["registro_id"] for op in uno["operaciones"]] == [1, 3]   # la 2, a las 20:30, no cabe; la 3, a las 20:31, si
    assert PAPEL.cuenta(V2, [a, b, c], resultados) == uno
    assert PAPEL.cuenta(V2, [c, a, b], resultados) == uno
    assert resultados == antes


def test_ninguna_clave_nueva_en_la_respuesta():
    a, ra = disparado(1, INFERIDAS[RES.STOP])
    [op] = PAPEL.cuenta(V2, [a], {1: ra})["operaciones"]
    assert set(op) == {
        "registro_id", "symbol", "familia", "perfil", "lado", "vela_cierre", "estado", "salida", "firmeza", "lote",
        "paso", "instante_entrada", "precio_entrada", "nocional_usd", "instante_salida", "precio_salida",
        "asentado_en", "comision_usd", "funding_usd", "pnl_usd", "r_neto", "funding_sin_medir"}
    assert op["instante_salida"] == ra["instante"]    # la hora servida sigue siendo la del resultado


def test_diferencial_sin_entrada_en_el_minuto_de_una_salida_inferida_es_identico_a_la_base():
    """Un solo lote a la vez (la comision de Z1-12 no interviene): cambia SOLO si se entra en el minuto de la salida."""
    base = modulo_base("app/entradas/papel.py")
    azar, iguales, cambian = random.Random(42), 0, 0
    for _ in range(500):
        (tipo, hueco) = azar.choice(SALIDAS), azar.choice((-3, -1, 0, 1, 2, 9))
        a = lote(1, 0, 100.0, sale=5, salida=tipo, precio_s=azar.choice((98.0, 104.0)))
        b = lote(2, 5 + hueco, 100.0, sale=60)
        filas, res = [a[0], b[0]], {1: a[1], 2: b[1]}
        nueva, vieja = PAPEL.cuenta(V2, filas, res), base.cuenta(V2, filas, res)
        if hueco == 0 and not tipo[2]:
            assert [op["registro_id"] for op in vieja["operaciones"]] == [1, 2]
            assert [op["registro_id"] for op in nueva["operaciones"]] == [1]
            cambian += 1
        else:
            assert sin_lo_libre(nueva) == sin_lo_libre(vieja)
            iguales += 1
    assert iguales > 300 and cambian > 20


def test_el_banco_al_azar_cubre_las_dos_clases_de_salida():
    casos = [c for i in range(50) for c in secuencia(random.Random(i))]
    assert {(r["salida"], ap) for _, r, ap in casos if r["salida"]} == {(s, ap) for s, _, ap in SALIDAS}
    for _, r, ap in casos:
        if r["salida"]:
            assert (PAPEL._libera(r) == r["instante"]) is ap
    assert DOC["versiones"]
