"""L62, punto 6 · concilia_contra_tabla cerraba como `recovered` un hueco de cadencia SIN cadencia: generate_series no da
ningun bucket con un paso nulo o negativo y «no falta ninguno» se leia como «esta entero»; con un paso 0 la base da error
y se paraba la corrida entera. Ahora ninguna de esas filas se cierra, se nombran en el registro y se cuentan.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

import scripts.recupera_huecos as R
from app.data_gaps import concilia_contra_tabla

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
SYM = "BTCUSDT_PERP.A"
T0 = datetime(2026, 12, 20, 10, tzinfo=UTC)
P5 = timedelta(minutes=5)


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"l62c_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(dsn)
    await conn.execute(f'CREATE SCHEMA "{esquema}"')
    await conn.execute(f'SET search_path TO "{esquema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    # El CHECK de la tabla ya veda la cadencia <= 0 (y la rama de L51, tambien la nula): se quita aqui para plantarlas.
    for r in await conn.fetch("SELECT conname FROM pg_constraint WHERE conrelid = 'data_gap'::regclass AND contype = 'c'"
                              " AND pg_get_constraintdef(oid) LIKE '%expected_cadence%'"):
        await conn.execute(f'ALTER TABLE data_gap DROP CONSTRAINT "{r["conname"]}"')
    await conn.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    await conn.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", SYM)
    try:
        yield conn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE')
        await conn.close()


async def _planta(conn, cadencia: timedelta | None, ini: datetime = T0, buckets: int = 1) -> int:
    return await conn.fetchval(
        "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,"
        "evidence_type,detection_reason,detection_source) VALUES('funding_rate','cadence','binance','perpetual',$1,'5min',"
        "$2,$3,$4,'missing_interval','prueba','prueba') RETURNING id", SYM, ini, ini + buckets * P5, cadencia)


async def _concilia(conn) -> dict:
    return await concilia_contra_tabla(conn, series=[("funding_rate", "funding_rate", "binance", "5min")],
                                       desde=T0 - timedelta(days=1), hasta=T0 + timedelta(days=1), proof_source="prueba")


@pytest.mark.parametrize("cadencia", [None, timedelta(0), timedelta(microseconds=-1), -P5],
                         ids=["nula", "cero", "un_us_menos", "negativa"])
async def test_una_fila_sin_cadencia_no_se_cierra_y_se_nombra(base, caplog, cadencia) -> None:
    gid = await _planta(base, cadencia)
    antes = await base.fetchrow("SELECT * FROM data_gap WHERE id=$1", gid)
    with caplog.at_level(logging.WARNING, logger="app.data_gaps"):
        r = await _concilia(base)
    assert r == {"miradas": 1, "cerradas": 0, "sin_cadencia": 1}
    assert await base.fetchrow("SELECT * FROM data_gap WHERE id=$1", gid) == antes
    assert f"ids=[{gid}]" in caplog.text


async def test_la_fila_sin_cadencia_no_tapa_ni_estorba_a_las_buenas(base) -> None:
    """Una nula, una entera y una a la que le falta un bucket: solo se cierra la entera."""
    nula = await _planta(base, None)
    entera = await _planta(base, P5, T0 + P5, 2)
    falta = await _planta(base, P5, T0 + 3 * P5, 2)
    await base.executemany("INSERT INTO funding_rate VALUES ($1,$2,'5min',0,0,0,0)",
                           [(T0 + i * P5, SYM) for i in range(4)])
    assert await _concilia(base) == {"miradas": 3, "cerradas": 1, "sin_cadencia": 1}
    estados = dict(await base.fetch("SELECT id, status FROM data_gap"))
    assert estados == {nula: "unresolved", entera: "recovered", falta: "unresolved"}


async def test_con_todo_en_orden_la_respuesta_no_cambia(base) -> None:
    await _planta(base, P5)
    await base.execute("INSERT INTO funding_rate VALUES ($1,$2,'5min',0,0,0,0)", T0, SYM)
    assert await _concilia(base) == {"miradas": 1, "cerradas": 1}
    assert await _concilia(base) == {"miradas": 0, "cerradas": 0}


async def test_la_corrida_de_recupera_la_cuenta_en_el_horizonte_y_en_la_historia(base) -> None:
    class Muda:
        async def history(self, _endpoint, symbols, **_k):
            return {s: [] for s in symbols}

    reciente, vieja = await _planta(base, None), await _planta(base, None, T0 - timedelta(days=30))
    r = await R.recupera(base, Muda(), ahora=T0 + timedelta(hours=1), permitidos={SYM})
    assert r["sin_cadencia"] == 2 and r["conciliados_en_tabla"] == 0 and r["historia_conciliada"] == "completa"
    assert {f["id"] for f in await base.fetch("SELECT id FROM data_gap WHERE status='unresolved'")} == {reciente, vieja}
