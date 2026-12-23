"""HAL-2 · L67-N4: perder un libro que no llegaba a los 10 pb no le quita la banda entera al minuto del libro que lo sustituye.

Con los mensajes de OKX y Bybit en su formato y el colector de verdad (`procesa`), minuto a minuto."""

from __future__ import annotations

import pytest
from test_l67_reposicion import LARGO_A, LARGO_B, T, _okx, _Uno

CORTO = [["9999.5", "1"], ["9999", "2"], ["9998.5", "4"]]  # 1,5 pb: no llega a los 10


def _pierde(u: _Uno, t: float) -> None:
    u.lib.invalida(t, "la conexion se corto", "disconnect")
    assert not u.lib.valido


@pytest.mark.parametrize(("perdido", "vuelve"), [(30.0, 62.0), (59.9, 60.0), (30.0, 130.0)])
def test_el_minuto_del_libro_nuevo_dice_lo_suyo(perdido, vuelve):
    u = _Uno("okx_spot")
    u.manda(_okx("snapshot", 1, -1, CORTO, LARGO_A), T + 1.0)
    _pierde(u, T + perdido)
    u.manda(_okx("snapshot", 9, -1, LARGO_B, LARGO_A), T + vuelve)
    m = T + int(vuelve) // 60 * 60
    assert u.minuto(T) is not None and not u.minuto(T).banda_entera  # el del libro corto lo sigue diciendo
    assert u.minuto(m).banda_entera and u.minuto(m).fin == u.minuto(m).inicio
    assert u.minuto(m + 60).banda_entera


@pytest.mark.parametrize("nuevo", [LARGO_B, CORTO], ids=["entero", "corto"])
def test_dentro_del_mismo_minuto_manda_el_peor(nuevo):
    u = _Uno("okx_spot")
    u.manda(_okx("snapshot", 1, -1, CORTO, LARGO_A), T + 1.0)
    _pierde(u, T + 20.0)
    u.manda(_okx("snapshot", 9, -1, nuevo, LARGO_A), T + 30.0)
    assert not u.minuto(T).banda_entera  # no llego todo el minuto
    assert u.minuto(T + 60).banda_entera is (nuevo is LARGO_B)


def test_si_el_nuevo_tampoco_llega_o_no_se_pierde_ninguno_sigue_diciendolo():
    u = _Uno("okx_spot")
    u.manda(_okx("snapshot", 1, -1, CORTO, LARGO_A), T + 1.0)
    assert not u.minuto(T).banda_entera and not u.minuto(T + 60).banda_entera  # quieto: el siguiente hereda el libro corto
    _pierde(u, T + 130.0)
    _pierde(u, T + 131.0)  # repetido
    u.manda(_okx("snapshot", 9, -1, CORTO, LARGO_A), T + 185.0)
    assert u.minuto(T + 180).banda_entera is False


def test_el_libro_entero_que_se_sustituye_por_otro_corto_lo_dice_desde_ese_minuto():
    u = _Uno("okx_spot")
    u.manda(_okx("snapshot", 1, -1, LARGO_B, LARGO_A), T + 1.0)
    u.manda(_okx("snapshot", 9, -1, CORTO, LARGO_A), T + 65.0)  # llega sin perder el anterior: `carga` tambien corta
    assert u.minuto(T).banda_entera and not u.minuto(T + 60).banda_entera
    u.manda(_okx("snapshot", 19, -1, LARGO_B, LARGO_A), T + 125.0)
    assert not u.minuto(T + 120).banda_entera  # empezo con el corto
    assert u.minuto(T + 180).banda_entera
