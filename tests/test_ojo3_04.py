"""OJO3-04 · Las series de 5 min aceptan una marca que no cae en su rejilla (L54 lo cerro solo en ohlcv): la liquidacion se suma dos veces
y, con el dia del OI lleno, la fila de mas para la pasada diaria entera."""
from __future__ import annotations

import asyncpg
import pytest
from comun_ojo3 import BTC, HORA, TABLAS, Proveedor, en_punto, mercado

from app import daily_agg, ingest


@pytest.mark.parametrize("corrida", [150, 0], ids=["a_media_marca", "en_punto"])
async def test_una_marca_fuera_de_la_rejilla_no_se_guarda(corrida) -> None:
    fin = en_punto().replace(hour=0, minute=0)
    ini, uno = fin - 24 * HORA, {BTC: BTC}
    a, b = int(ini.timestamp()), int(fin.timestamp()) - 1
    async with mercado(*TABLAS) as conn:
        for endpoint in ("open-interest-history", "liquidation-history"):
            r = await Proveedor().history(endpoint, [BTC], interval="5min", start_ts=a, end_ts=b)
            r[BTC].append({**r[BTC][-1], "t": r[BTC][-1]["t"] - corrida})
            if endpoint == "liquidation-history":
                await ingest.upsert_liquidations(conn, r, uno, a, b)
            else:
                await ingest.upsert_ohlc_metric(conn, "open_interest", "oi", r, uno, a, b)
        suma = await conn.fetchval("SELECT sum(long_liq) FROM liquidations")
        filas = await conn.fetchval("SELECT count(*) FROM open_interest")
        try:
            async with conn.transaction():
                diario = await daily_agg.rollup_open_interest_daily(conn)
        except asyncpg.CheckViolationError as exc:
            diario = f"{type(exc).__name__} {exc.constraint_name}"
        assert (suma, filas, diario) == (288_000.0, 288, 1), (
            f"en un dia de 288 cubos: {filas} filas de OI, long_liq={suma:.0f} (la fuente, 288000) y la pasada diaria da {diario}")
