"""LEC-1 · REV2-N5: event_risk dice cuantos eventos hay, y no solo los seis que caben en su lista. PostgreSQL de verdad."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from slc_base import mercado

from app import external_macro as em

TABLAS = ("external_macro_observation", "macro_event", "daily_session_agg", "ohlcv")


@pytest.mark.parametrize("n", [0, 1, 6, 7, 40])
async def test_cuantos_eventos_hay_ademas_de_los_seis(n):
    async with mercado(*TABLAS) as c:
        ahora = datetime.now(UTC)
        await c.executemany("INSERT INTO macro_event (event_key,event_at,title,importance,source) VALUES ($2,$1,$2,2,'x')",
                            [(ahora + timedelta(days=i), f"e{i}") for i in range(n, 0, -1)] + [(ahora - timedelta(days=1), "pasado")])
        r = (await em.external_macro_context(c))["event_risk"]
    assert (r.get("upcoming_total"), len(r["upcoming"])) == (n, min(n, 6))
