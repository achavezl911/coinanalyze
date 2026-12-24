"""Z3-07: market_structure toma las sesiones diarias CERRADAS en el corte (la D acaba a las 09:30 de Nueva York del dia D),
antes de ordenar y recortar a 30."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from slc_base import DIA, INVIERNO, SEG, VERANO, S, de_la_definicion_de_hoy, mercado

from app.scalp_logic import market_structure

TABLAS = ("ohlcv", "daily_session_agg", "futures_trades_realtime", "liquidations_realtime", "liquidations", "open_interest",
          "spot_trades_agg", "futures_trades_agg")


async def sesion(c, dia, precio: float, cvd: float) -> None:
    abre = precio * (0.99 if cvd > 0 else 1.01)  # price_chg_pct la calcula la base
    await c.execute(
        "INSERT INTO daily_session_agg (session_date, symbol, price_open, price_close, cvd_spot_usd) VALUES ($1,$2,$3,$4,$5)"
        " ON CONFLICT (symbol, session_date) DO UPDATE SET price_open = EXCLUDED.price_open,"
        " price_close = EXCLUDED.price_close, cvd_spot_usd = EXCLUDED.cvd_spot_usd", dia, S, abre, precio, cvd)
    await de_la_definicion_de_hoy(c)


async def macro(c, t):
    m, = [x for x in (await market_structure(c, S, t))["layers"] if x["layer"] == "macro"]
    return m


@pytest.mark.parametrize("limite", [pytest.param(INVIERNO, id="invierno"), pytest.param(VERANO, id="verano")])
def test_la_sesion_entra_al_cerrar_y_ni_un_segundo_antes(limite):
    """Diez sesiones al alza; la que acaba en `limite` y las siguientes, a la baja con mucho mas volumen."""
    dias = [limite.date() + timedelta(days=d) for d in range(-10, 45)]

    async def caso():
        async with mercado(*TABLAS) as c:
            ausente = await macro(c, limite)
            for i, d in reversed(list(enumerate(dias))):  # fuera de orden: de la ultima a la primera
                if i < 10:
                    await sesion(c, d, 100 + i, 1e6)
                    await sesion(c, d, 100 + i, 1e6)  # repetida
            solo_antes = await macro(c, limite - SEG)
            en_t_sin_la_suya = await macro(c, limite)  # aun no se ha escrito (tarde)
            for i, d in enumerate(dias):
                if i >= 10:
                    await sesion(c, d, 50 - i / 10, -1e9)
            return (ausente, solo_antes, en_t_sin_la_suya, *[await macro(c, limite + x) for x in (-SEG, 0 * SEG, SEG, DIA - SEG)],
                    await macro(c, limite + DIA))

    ausente, solo_antes, tarde, antes, en_t, despues, vispera, otra = asyncio.run(caso())
    assert not any(v is not None for v in ausente["components"].values())  # sin sesiones no vota nadie
    assert solo_antes["bias"] == tarde["bias"] == "alcista"
    assert antes == solo_antes  # 1 s antes del cierre, 45 sesiones posteriores no mueven nada
    assert en_t["components"]["cvd7d"] != antes["components"]["cvd7d"]  # en el limite justo, la que acaba ahi ya cuenta
    assert en_t == despues == vispera
    assert otra["bias"] == "bajista"
