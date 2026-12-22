"""LR5 (AUD-LR3, 1) · un barrido del historico de liquidaciones no certifica los 5 min anteriores a su hora: el proveedor
puede no haberlos entregado aun, y la vela a la que le faltan salia entera."""

from __future__ import annotations

from datetime import timedelta

import pytest
import test_l34_series as l34
from test_lr3_liquidaciones import (  # noqa: F401 -- conn, esquema y reloj son fixtures
    HORA,
    MIN,
    SEG,
    US,
    T,
    cifras,
    conn,
    esquema,
    pide,
    puntos,
    reloj,
    sesion_certificada,
)


async def test_la_vela_que_se_quedo_a_medias_cuando_la_ingesta_se_paro(conn, reloj) -> None:  # noqa: F811
    """El caso de AUD-LR3 (1): el barrido de las 14:00 no trajo 13:55-14:00 y la ingesta se paro 80 h."""
    await puntos(conn, *range(23))
    await l34.barrido(conn, T, T + 2 * HORA)
    reloj(T + 2 * HORA + 5 * MIN)  # hace 5 min justos que cerro: puede estar de camino
    assert cifras(await pide(conn))[1] == (11000.0, 77.0)
    for tarde in (5 * MIN + US, 80 * HORA):
        reloj(T + 2 * HORA + tarde)
        r = await pide(conn)
        assert cifras(r) == {0: (12000.0, 84.0), 1: (None, None)}
        assert r["data_gaps"]["status"] == "undeclared" and r["coverage"]["served_window"]["complete"] is False
        assert r["data_gaps"]["as_of"] == (T + 2 * HORA - 5 * MIN).isoformat(), "se sabe hasta las 13:55"
    await puntos(conn, 23, usd=900_000.0)  # llega tarde: la vela dice lo que hubo
    assert cifras(await pide(conn))[1] == (911_000.0, 84.0)


@pytest.mark.parametrize("fin,callada", [(5 * MIN, False), (5 * MIN - SEG, True), (5 * MIN + SEG, False), (0 * MIN, True)])
@pytest.mark.parametrize("de_sesion", [False, True])
async def test_el_punto_vale_si_el_barrido_acaba_5_min_despues(conn, reloj, fin, callada, de_sesion) -> None:  # noqa: F811
    reloj(T + 30 * HORA)
    await puntos(conn, *(k for k in range(36) if k != 15))  # falta el de 13:15 a 13:20
    hasta = T + HORA + 20 * MIN + fin
    if de_sesion:
        await sesion_certificada(conn, T.date(), T, hasta)
    else:
        await l34.barrido(conn, T, hasta)
    for _ in range(2):
        assert cifras(await pide(conn)) == {
            0: (12000.0, 84.0), 1: (None, None) if callada else (11000.0, 77.0), 2: (12000.0, 84.0)}


async def test_el_barrido_siguiente_lo_certifica_y_uno_de_5_min_no_certifica_nada(conn, reloj) -> None:  # noqa: F811
    reloj(T + 30 * HORA)
    await puntos(conn, *range(11), *range(12, 24))  # falta el ultimo punto de las 12:00
    await l34.barrido(conn, T + 55 * MIN, T + HORA)
    await sesion_certificada(conn, T.date(), T + 55 * MIN, T + HORA)
    assert cifras(await pide(conn))[0] == (None, None)
    await sesion_certificada(conn, T.date() + timedelta(days=1), T + 55 * MIN, T + HORA + 5 * MIN)
    assert cifras(await pide(conn))[0] == (11000.0, 77.0)


async def test_en_marcha_solo_puede_callar_la_ultima_vela(conn, reloj) -> None:  # noqa: F811
    """Dos ciclos de la ingesta (un barrido cada 5 min, guardado 18 s despues) mirados cada 5 s: como mucho una vela, la
    del ultimo punto que ya tocaba, y solo los segundos que tarda en guardarse el barrido siguiente."""
    await puntos(conn, *range(0, 49, 3))
    calladas = {}
    for s in range(0, 600, 5):
        t = T + 4 * HORA + 2 * MIN + s * SEG
        barrido = t - 18 * SEG
        barrido -= (barrido - T) % (5 * MIN)
        await l34.barrido(conn, T, barrido)
        reloj(t)
        nulas = [h for h, (x, _) in cifras(await pide(conn)).items() if x is None]
        if nulas:
            calladas[s] = nulas
    # de 16:05:00 a 16:05:18 falta el punto 15:55-16:00, que no tiene fila; a las 16:10, el de las 16:00 si la tiene
    assert calladas == {185: [3.0], 190: [3.0], 195: [3.0]}
