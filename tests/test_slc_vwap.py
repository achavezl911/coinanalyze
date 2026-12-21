"""Z3-05: los VWAP de sesion, de dia y de semana (y el perfil y las bandas del dia) toman una vela de 1 min solo si habia
CERRADO en el corte, como el precio."""

from __future__ import annotations

import asyncio

import pytest
from slc_base import CIERRE, CORTES, HORA, INVIERNO, MIN, SEG, VERANO, S, mercado, vela

from app.scalp_logic import scalp_context, volume_profile

TABLAS = ("ohlcv", "futures_trades_realtime", "spot_trades_realtime", "orderbook_snapshot", "liquidations_realtime",
          "open_interest", "market_feed_health", "metric_baseline", "futures_trades_agg", "spot_trades_agg", "data_gap")


async def vwaps(c, t):
    p = await volume_profile(c, S, t)
    sesion = (await scalp_context(c, S, t))["session_vwap"]
    return tuple(None if x is None else round(float(x), 2) for x in (sesion, p["vwap"]["utc_day"], p["vwap"]["weekly"]))


@pytest.mark.parametrize("cierre", CORTES)
def test_una_vela_cuenta_desde_el_instante_en_que_cierra(cierre):
    """Tres velas tras el limite: A cierra 1 min antes que B y B en `t`; C se abre en `t`. Volumenes iguales."""
    t = cierre + 2 * MIN

    async def caso():
        async with mercado(*TABLAS) as c:
            assert await vwaps(c, t) == (None, None, None)  # ausente: sin velas no hay VWAP, no un 0
            for k, precio in ((0, 130.0), (-1, 110.0), (-2, 100.0)):  # fuera de orden: de la ultima a la primera
                await vela(c, t + k * MIN, precio)
                await vela(c, t + k * MIN, precio)  # y repetida
            return [await vwaps(c, t + d) for d in (-MIN - SEG, -MIN, -SEG, 0 * SEG, SEG, MIN - SEG, MIN)]

    nada, a, a2, ab, ab2, ab3, abc = asyncio.run(caso())
    assert nada == (None,) * 3
    assert a == a2 == (100.0,) * 3
    assert ab == ab2 == ab3 == (105.0,) * 3  # C lleva ts = t, pero en t aun esta abierta
    assert abc == (113.33,) * 3


@pytest.mark.parametrize("limite", [pytest.param(INVIERNO, id="invierno"), pytest.param(VERANO, id="verano")])
def test_en_el_limite_de_nueva_york(limite):
    """La sesion nueva empieza en el limite: sin ninguna vela cerrada en ella no hay VWAP de sesion. 1 s antes manda la
    sesion anterior, y su ultimo minuto aun no ha cerrado."""
    async def caso():
        async with mercado(*TABLAS) as c:
            for k, precio in ((-2, 100.0), (-1, 200.0), (0, 400.0)):
                await vela(c, limite + k * MIN, precio)
            return [(await vwaps(c, limite + d))[0] for d in (-SEG, 0 * SEG, SEG, MIN - SEG, MIN)]

    assert asyncio.run(caso()) == [100.0, None, None, None, 400.0]


def test_lo_que_llega_tarde_y_lo_posterior():
    """Una vela que cerro antes del corte y se guardo tarde cuenta (es dato del pasado: la tabla no guarda cuando llego);
    las que cierran despues, ni el perfil ni las bandas las ven."""
    async def caso():
        async with mercado(*TABLAS) as c:
            for k in range(-90, 0):
                if k != -30:
                    await vela(c, CIERRE + k * MIN, 100 + k % 7)
            con_hueco = await volume_profile(c, S, CIERRE)
            await vela(c, CIERRE - 30 * MIN, 5000)
            entera = await volume_profile(c, S, CIERRE)
            for k in range(0, 240):
                await vela(c, CIERRE + k * MIN, 900, 1000)
            return con_hueco, entera, await volume_profile(c, S, CIERRE), await volume_profile(c, S, CIERRE + HORA)

    con_hueco, entera, despues, luego = asyncio.run(caso())
    assert con_hueco["vwap"]["utc_day"] < entera["vwap"]["utc_day"]
    assert despues == entera and luego["session"] != entera["session"]
