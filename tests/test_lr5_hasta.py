"""LR5 (AUD-LR3, 2) · un corte de 5,5 s se leia «no se escucho 1.5 min». Es la cota de una reconexion, y se dice «hasta»."""

from __future__ import annotations

import pytest
from test_lr3_liquidaciones import (  # noqa: F401 -- conn y esquema son fixtures
    MIN,
    SEG,
    US,
    ahora,
    conn,
    esquema,
    evento,
    hueco_en_directo,
    rafaga,
    salud,
)

CORTE = "sin dato: el canal de liquidaciones no se escucho "


async def test_una_reconexion_dice_hasta_y_un_hueco_declarado_dice_lo_que_duro(conn) -> None:  # noqa: F811
    await salud(conn, "binance")
    await salud(conn, "bybit", sano=2 * MIN)
    assert (await rafaga(conn))["reason"] == f"{CORTE}durante hasta 1.5 min (solo bybit)"
    await evento(conn, 60 * SEG, 2500.0)
    r = await rafaga(conn)
    assert r["reason"] == f"{CORTE}durante hasta 1.5 min (solo bybit); lo oido en los ultimos 5 min es un minimo: 2,500 USD en 1 evento"
    # el hueco que declaro esa reconexion dice cuanto fue: ya no es una cota
    n = await ahora(conn)
    await hueco_en_directo(conn, n - 10 * MIN, n - 2 * MIN, "bybit")
    assert (await rafaga(conn))["reason"].startswith(f"{CORTE}8 min (solo bybit); ")


async def test_la_cota_de_un_venue_y_la_medida_del_otro(conn) -> None:  # noqa: F811
    n = await ahora(conn)
    await salud(conn, "binance")
    await salud(conn, "bybit", sano=90 * SEG)
    await hueco_en_directo(conn, n - 5 * MIN, n - 4 * MIN, "binance")
    assert (await rafaga(conn))["reason"] == f"{CORTE}durante hasta 2.5 min (binance y bybit)"  # 1 medido y 1.5 como mucho
    await hueco_en_directo(conn, n - 4 * MIN, n - 90 * SEG - US, "binance", fuente="otra")
    assert (await rafaga(conn))["reason"] == f"{CORTE}durante hasta 3.5 min (binance y bybit)"  # la cota aun anade un pelo
    await hueco_en_directo(conn, n - 4 * MIN, n - 80 * SEG, "binance", fuente="una mas")  # tapa la cota entera
    assert (await rafaga(conn))["reason"] == f"{CORTE}3.7 min (binance y bybit)"


async def test_sin_saber_desde_cuando_esta_sano_tambien_es_una_cota(conn) -> None:  # noqa: F811
    await salud(conn, "binance")
    await salud(conn, "bybit", sano=None)
    assert (await rafaga(conn))["reason"] == f"{CORTE}durante hasta 180 min (solo bybit)"


@pytest.mark.parametrize("sano,oida", [(5 * MIN, True), (5 * MIN - US, False)])
async def test_el_borde_de_la_reconexion_no_cambia(conn, sano, oida) -> None:  # noqa: F811
    await salud(conn, "binance")
    await salud(conn, "bybit", sano=sano)
    r = await rafaga(conn)
    assert (r["available"], r["reason"]) == ((True, None) if oida else (False, f"{CORTE}durante hasta 1.5 min (solo bybit)"))
