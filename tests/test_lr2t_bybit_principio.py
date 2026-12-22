"""LR2T-N1 · un fichero diario de Bybit al que le falta el principio no certifica ceros en el hueco que empieza a las 00:00.

Bybit no numera las operaciones de forma que se note lo que falta por delante. Si el hueco empieza con el dia no hay en su
fichero ningun minuto de antes con que contrastarlo, y los minutos que no traia salian con un cero y salida 0 (AUD-LR2T,
punto 5). Es la misma regla de los 120 s que ya tenia binance_usdm; en 64 dias reales la primera operacion cae a 5,8 s como
mucho."""
from __future__ import annotations

from datetime import timedelta

import pytest
from test_lr2_copia import base  # noqa: F401 -- fixture
from test_lr2s_contraste import DOS, corre, oidos, op
from test_orderflow_repone_pg import DIA, MIN, R, bd, dsn, fila, hueco, ms, un_dia  # noqa: F401 -- bd y dsn son fixtures

MANANA = DIA + timedelta(days=1)


def dos_dias(v, primera_ms: int):
    """La vispera, con la operacion del minuto de contraste al final, y el dia, cuya primera operacion cae a `primera_ms`."""
    red = un_dia(v, antes=None)
    red.dias[f"{DIA:%Y-%m-%d}"][-1] = fila(v, "x", ms(MANANA - MIN, 500), 100000, 1)
    red.dias |= un_dia(v, fila(v, "primera", ms(MANANA, primera_ms), 100000, 1),
                       *(fila(v, *op(MANANA + i * MIN)) for i in range(3, 6)), dia=MANANA, antes=None).dias
    return red


@pytest.mark.parametrize("v", DOS)
@pytest.mark.parametrize(("primera_ms", "vale"), [(120_000, True), (120_001, False)])
async def test_el_hueco_que_empieza_con_el_dia_pide_el_principio_del_fichero(base, v, primera_ms, vale):  # noqa: F811
    await oidos(base, v, MANANA - MIN)
    await hueco(base, v, MANANA, MANANA + 3 * MIN)
    inf, log = await corre(base, dos_dias(v, primera_ms), v, MANANA, MANANA + timedelta(days=1), n=1)
    assert (R.codigo(inf) == 0) == vale and len(inf["minutos"]) == (3 if vale else 0), log
    assert ("le falta el principio" in log) != vale


@pytest.mark.parametrize("v", DOS)
async def test_el_hueco_que_cruza_la_medianoche_no_certifica_el_dia_sin_principio(base, v):  # noqa: F811
    """El hueco empieza la vispera: el fichero del segundo dia tambien tiene que traer su principio."""
    await oidos(base, v, MANANA - 3 * MIN)
    await hueco(base, v, MANANA - 2 * MIN, MANANA + 3 * MIN)
    red = dos_dias(v, 20 * 60_000)
    red.dias[f"{DIA:%Y-%m-%d}"][-1:] = [fila(v, *op(MANANA - i * MIN)) for i in (3, 2, 1)]
    inf, log = await corre(base, red, v, DIA, MANANA + timedelta(days=1), n=1)
    assert R.codigo(inf) != 0 and "le falta el principio" in log, log
    assert not [m for m in inf["minutos"] if m["ts"] >= MANANA.isoformat()], inf["minutos"]


@pytest.mark.parametrize("v", DOS)
async def test_un_hueco_de_dentro_del_dia_no_lo_pide(base, v):  # noqa: F811
    """Con minutos de antes en el mismo fichero manda su contraste, no la hora de la primera operacion."""
    t = MANANA + 30 * MIN
    await oidos(base, v, t - MIN)
    await hueco(base, v, t, t + 3 * MIN)
    red = un_dia(v, *(fila(v, *op(t + i * MIN)) for i in range(-1, 4)), dia=MANANA, antes=None)
    inf, log = await corre(base, red, v, MANANA, MANANA + timedelta(days=1), n=1)
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 3, log
