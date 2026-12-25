"""OJO6-04 · «retest hecho» de la ruptura vale con el retest de otra ruptura, anterior al episodio que se juzga."""

import pytest
from velas_ojo6 import RESISTENCIA, _req, _setup


@pytest.mark.asyncio
async def test_04_control_el_retest_del_episodio_se_dice():
    cierres = [106.0, 108.0, 112.0, 110.5, 112.0, 113.0]  # rompe 110, vuelve a tocarlo y sigue
    ev, ctx, _ = await _setup(cierres, "ruptura", "long", {}, nearest_support=RESISTENCIA)
    retest = ctx["observables"]["retest_done"]
    assert _req(ev, "retest del nivel")["estado"] == "cumple" and retest["retest_time"] > ctx["episodio"]["vela_apertura_ts"]


@pytest.mark.asyncio
async def test_04_el_retest_de_una_ruptura_vieja_no_es_el_de_esta():
    # Rompio, volvio a tocar y FALLO (cierres en 104); horas despues rompe otra vez y no ha vuelto al nivel.
    cierres = [106.0, 112.0, 110.5, 112.0, 106.0, 104.0, 104.0, 105.0, 114.0, 116.0]
    ev, ctx, _ = await _setup(cierres, "ruptura", "long", {}, nearest_support=RESISTENCIA)
    retest, abre = ctx["observables"]["retest_done"], ctx["episodio"]["vela_apertura_ts"]
    assert _req(ev, "retest del nivel")["estado"] != "cumple", (
        f"«{_req(ev, 'retest del nivel')['detalle']}» con un retest de {(abre - retest['retest_time']) // 60} min ANTES de la ruptura que se juzga")
