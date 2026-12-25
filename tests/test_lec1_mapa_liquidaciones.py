"""LEC-1 · CAB1-N9: el mapa de liquidaciones dice de cuando es su precio. PostgreSQL de verdad."""

from __future__ import annotations

import pytest
from sla_base import MIN, SEG, S, mercado
from slc_base import vela

from app import scalp_logic as sl


@pytest.mark.parametrize("hace", [60, 170])
async def test_el_mapa_dice_de_cuando_es_su_precio(hace):
    async with mercado() as c:
        ts = await c.fetchval("SELECT now() - $1::interval", hace * SEG)
        for i in (0, 5, 1, 0):  # fuera de orden y repetida
            await vela(c, ts - i * MIN, 103 - i)
        mapa = await sl.liquidation_map(c, S)
    assert (mapa["current_price"], mapa.get("current_price_ts")) == (103, ts.isoformat())
