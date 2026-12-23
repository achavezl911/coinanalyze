"""T54-B · las horas de control (app/eventos_controles.py), a mano y en sus bordes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app import eventos_controles as C

VERANO = datetime(2026, 7, 14, 12, 30, tzinfo=UTC)  # 08:30 de Nueva York, en horario de verano
INVIERNO = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)  # las 08:30 también, ya en el de invierno


def test_un_ipc_de_verano_y_uno_de_invierno_a_mano():
    """El de julio, entero en horario de verano; el del 10 de diciembre de 2026 cruza el cambio de reloj del 1 de noviembre."""
    assert C.candidatas(VERANO, solo_antes=True) == [VERANO - timedelta(days=7 * k) for k in range(8, 0, -1)]
    a_mano = [datetime(2026, *d, tzinfo=UTC) for d in ((10, 15, 12, 30), (10, 22, 12, 30), (10, 29, 12, 30), (11, 5, 13, 30), (11, 12, 13, 30),
                                                      (11, 19, 13, 30), (11, 26, 13, 30), (12, 3, 13, 30))]
    assert C.candidatas(INVIERNO, solo_antes=True) == a_mano


@pytest.mark.parametrize("t", [VERANO, INVIERNO, datetime(2026, 3, 11, 12, 30, tzinfo=UTC), datetime(2026, 11, 5, 19, 0, tzinfo=UTC)])
def test_misma_hora_y_mismo_dia_de_nueva_york_a_los_dos_lados(t):
    todas = C.candidatas(t)
    local = t.astimezone(C.NY)
    assert len(todas) == 16 and t not in todas and todas == sorted(todas)
    assert {(x.astimezone(C.NY).time(), x.astimezone(C.NY).weekday()) for x in todas} == {(local.time(), local.weekday())}
    assert [round((x - t) / timedelta(days=7)) for x in todas] == [*range(-8, 0), *range(1, 9)]
    assert C.candidatas(t, solo_antes=True) == [x for x in todas if x < t]


@pytest.mark.parametrize("lejos, vale", [
    (timedelta(0), False), (timedelta(hours=4), False), (timedelta(hours=-4), False),
    (timedelta(hours=4, minutes=1), False), (timedelta(hours=-8, minutes=-30), False), (timedelta(hours=-8, minutes=-31), True),
    (timedelta(hours=15, minutes=29), False), (timedelta(hours=15, minutes=30), True)])
def test_un_control_con_otro_evento_cerca_o_ese_dia_no_vale(lejos, vale):
    """A 4 h justas no vale; a más, solo si cae en otro día de Nueva York (el control es a las 08:30 de allí)."""
    x = VERANO - timedelta(days=14)
    assert (x in C.controles(VERANO, [VERANO, x + lejos])) is vale


def test_de_madrugada_manda_la_distancia_y_no_el_dia():
    """Un control a las 23:30 de Nueva York con un evento a las 03:30 del día siguiente: otro día, pero a 4 h."""
    x = datetime(2026, 7, 8, 3, 30, tzinfo=UTC)
    assert not C.vale(x, [x + timedelta(hours=4)]) and C.vale(x, [x + timedelta(hours=4, minutes=1)])


@pytest.mark.parametrize("otro, tramo, estorba", [
    (-240, 5, False), (-239, 5, True), (0, 5, True), (4, 5, True), (5, 5, False), (59, 60, True), (60, 60, False), (0, 0, True), (1, 0, False)])
def test_cuando_otro_evento_impide_medir(otro, tramo, estorba):
    x = C.estorba(VERANO, VERANO + timedelta(minutes=tramo), [(VERANO + timedelta(minutes=otro), "PPI")])
    assert (x is not None) is estorba


def test_de_dos_que_estorban_dice_el_primero():
    a, b = (VERANO - timedelta(hours=1), "PPI"), (VERANO + timedelta(minutes=2), "NFP")
    assert C.estorba(VERANO, VERANO + timedelta(minutes=5), [b, a]) == a
