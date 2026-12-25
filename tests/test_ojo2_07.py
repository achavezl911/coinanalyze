"""OJO2-12 · K81: a la sesion recien congelada le falta la fila de una moneda, y el check dice «lo conserva en 2 de 2» (rc 0). PostgreSQL de verdad."""

import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from banco_ojo2 import arnes, bases, corre  # isort: skip  (pone tests/ en el camino)
import ses1_mercado as m
from banco_checks import esquema

NY = ZoneInfo("America/New_York")
K81 = "K81-el-bloque-oscuro-de-la-sesion.sh"


@pytest.fixture(autouse=True)
def _base(monkeypatch):
    with bases(1) as (dsn,):
        monkeypatch.setenv("TEST_DATABASE_URL", dsn)
        yield


async def _caso(tmp, congeladas, bloque=True):
    ahora = datetime.now(UTC)
    ny = ahora.astimezone(NY)
    viva = ny.date() if (ny.hour, ny.minute) >= (9, 30) else ny.date() - timedelta(days=1)
    async with esquema("daily_session_agg", "ohlcv", "open_interest", "funding_rate", "liquidations") as (c, dsn):
        for ts in (ahora - timedelta(days=6), ahora):
            await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',1,1)", ts, m.BTC)
        for off, monedas in ((0, (m.BTC, m.ETH, m.SOL)), (1, (m.BTC, m.ETH, m.SOL)), (2, congeladas)):
            for s in monedas:
                con = {} if off == 2 and s == m.ETH and not bloque else {
                    "long_liq_usd": 1.0, "short_liq_usd": 1.0, "liquidation_coverage_version": 2, "liquidation_observed_at": ahora,
                    "liquidation_source_start_at": ahora - timedelta(hours=75), "liquidation_source_cutoff_at": ahora}
                await m.inserta(c, s, viva - timedelta(days=off), updated_at=ahora, **con)
        arnes(tmp)
        return await asyncio.to_thread(corre, tmp, K81, dsn=dsn)


def test_control_la_congelada_con_una_fila_sin_bloque_es_roja(tmp_path):
    rc, sale = asyncio.run(_caso(tmp_path, (m.BTC, m.ETH, m.SOL), False))
    assert rc == 1 and "bloque en 2 de 3 filas" in sale, sale[:400]


def test_control_las_tres_monedas_enteras_es_verde(tmp_path):
    rc, sale = asyncio.run(_caso(tmp_path, (m.BTC, m.ETH, m.SOL)))
    assert rc == 0 and "lo conserva en 3 de 3" in sale, sale[:400]


def test_la_congelada_sin_la_fila_de_sol_no_es_verde(tmp_path):
    rc, sale = asyncio.run(_caso(tmp_path, (m.BTC, m.ETH)))
    assert rc != 0, f"SOL no tiene fila en la sesion congelada y K81 dice rc={rc}: {sale[:200]}"


def test_la_congelada_sin_ninguna_fila_no_es_verde(tmp_path):
    rc, sale = asyncio.run(_caso(tmp_path, ()))
    assert rc != 0, f"la sesion congelada no tiene NI UNA fila y K81 dice rc={rc}: {sale[:330]}"
