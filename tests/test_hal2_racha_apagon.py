"""HAL-2 · L5B3-N1: dos respuestas cortas con un apagon por medio no son una racha. El aviso decia «desde hace 130 min» de algo
que se vio dos veces. Pasadas del vigia cada 5 min, con su memoria yendo y viniendo por estado.json."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from test_vigia_ojos import AHORA, CORTA, con, con_proveedor, sano

from app.bot import vigia

MIN = timedelta(minutes=1)


def _pasa(pasadas: list[tuple[float, dict]]) -> dict[float, str | None]:
    """{minuto: texto del aviso del proveedor, o None} tras cada pasada."""
    memoria, salida = None, {}
    for m, ojos in pasadas:
        ahora = AHORA + m * MIN
        memoria = json.loads(json.dumps(vigia.recuerda(ahora, ojos, memoria)))
        salida[m] = vigia._ojos(ahora, ojos, memoria).get("proveedor")
    return salida


def test_el_apagon_de_130_min_no_se_cuenta_como_racha():
    """El corte del 2026-12-22 (10:02 a 12:10Z) con la ultima pasada y la primera a medias, y la siguiente ya entera."""
    corta, entera = con_proveedor(CORTA), con_proveedor(None)
    assert _pasa([(0, corta), (130, corta), (135, entera), (140, entera)]) == dict.fromkeys((0, 130, 135, 140))


def test_si_sigue_corta_despues_del_apagon_se_avisa_desde_la_primera_que_se_vio():
    corta = con_proveedor(CORTA)
    r = _pasa([(0, corta), *((m, corta) for m in range(130, 156, 5))])
    assert [m for m, x in r.items() if x] == [150, 155]
    assert "desde hace 20 min (08:12Z)" in r[150]  # 06:02Z + 130


@pytest.mark.parametrize(("hueco", "sigue"), [(14.99, True), (15, True), (15.01, False)])
def test_el_borde_es_el_de_siempre(hueco, sigue):
    """HEALTHZ_MIN: lo mismo que ya aguantaba la racha sin saber como vino la respuesta."""
    corta = con_proveedor(CORTA)
    assert (_pasa([(0, corta), (hueco, corta), (hueco + 5, corta)])[hueco + 5] is not None) is sigue


def test_lo_ya_avisado_no_se_da_por_resuelto_sin_ver_una_entera():
    """El apagon cae con el aviso en pie: al volver sigue corta, y no sale un «resuelto» que nadie vio. Con la entera, si."""
    corta, entera = con_proveedor(CORTA), con_proveedor(None)
    avisado = [(m, corta) for m in range(0, 25, 5)]
    r = _pasa([*avisado, (150, corta), (155, corta), (160, entera), (165, corta)])
    assert [m for m, x in r.items() if x] == [20, 150, 155]
    # con 15 min justos aun no se habia avisado: no hay nada que mantener
    assert _pasa([(m, corta) for m in (0, 5, 10, 15, 145, 150)]) == dict.fromkeys((0, 5, 10, 15, 145, 150))


def test_una_api_que_no_contesta_un_rato_no_corta_la_racha_y_un_reloj_hacia_atras_empieza_otra():
    corta, ciego = con_proveedor(CORTA), con(sano(), api=False, healthz=None, causa_api="HTTP 502")
    assert _pasa([(0, corta), (5, ciego), (10, ciego), (15, corta), (20, corta)])[20] is not None
    assert _pasa([(0, corta), (5, ciego), (10, ciego), (15, ciego), (20, corta)])[20] is None
    assert _pasa([(100, corta), (0, corta), (5, corta), (10, corta)]) == dict.fromkeys((100, 0, 5, 10))
