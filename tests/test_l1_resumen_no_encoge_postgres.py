"""L1 · un resumen cerrado no encoge (Z2-01, Z2-02), contra Postgres de verdad.

open_interest_daily: una pasada con menos muestras que la fila no la sustituye (la purga
horaria borra el 5min por ts y deja dias a medias); con mas o las mismas, si.
daily_session_agg: los dos importes de liquidaciones y los cuatro campos de su certificado
viajan juntos; una revision sin certificado no los pone a NULL, una con certificado los
sustituye.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from reloj_fijo import RelojFijo

from app import daily_agg as d
from app.daily_agg import apply_retention, rollup_open_interest_daily
from app.ingest import LIQUIDATION_HISTORY_HEARTBEAT, _liquidation_history_observation

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SYMBOL = "BTCUSDT_PERP.A"
OI = "SELECT samples,oi_open,oi_high,oi_low,oi_close,expected_samples FROM open_interest_daily"
LIQ = """SELECT long_liq_usd,short_liq_usd,liquidation_coverage_version,liquidation_observed_at,
                liquidation_source_start_at,liquidation_source_cutoff_at
         FROM daily_session_agg WHERE symbol=$1 AND session_date=$2"""


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"l1_{uuid.uuid4().hex}"
    connection = await asyncpg.connect(_dsn())
    await connection.execute(f'CREATE SCHEMA "{schema}"')
    await connection.execute(f'SET search_path TO "{schema}", public')
    await connection.execute("SET TIME ZONE 'UTC'")
    await connection.execute(SCHEMA_SQL)
    await connection.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    await connection.execute(
        "INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", SYMBOL
    )
    try:
        yield connection
    finally:
        await connection.execute("SET search_path TO public")
        await connection.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await connection.close()


async def _dia_5min(conn, dia: datetime, desde: int, hasta: int) -> None:
    """Muestras i en [desde, hasta) del dia, con valor 100+i."""
    await conn.execute(
        """
        INSERT INTO open_interest
        SELECT $1::timestamptz + i * interval '5 minutes', $2, '5min', 100+i, 100+i, 100+i, 100+i
        FROM generate_series($3::int, $4::int - 1) i
        """,
        dia, SYMBOL, desde, hasta,
    )


async def _fila(conn):
    return tuple(await conn.fetchrow(OI))


# --- open_interest_daily ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_z2_01_el_resumen_no_se_degrada_al_purgar_la_mitad_del_5min(conn):
    dia = datetime(2026, 1, 1, tzinfo=UTC)
    await _dia_5min(conn, dia, 0, 288)
    await rollup_open_interest_daily(conn)
    assert await _fila(conn) == (288, 100, 387, 100, 387, 288)
    await conn.execute("DELETE FROM open_interest WHERE ts < '2026-01-01 12:00Z'")
    await rollup_open_interest_daily(conn)
    assert await _fila(conn) == (288, 100, 387, 100, 387, 288)


@pytest.mark.asyncio
async def test_tardio_una_recuperacion_que_sube_samples_sustituye(conn):
    dia = datetime(2026, 1, 1, tzinfo=UTC)
    await _dia_5min(conn, dia, 144, 288)
    await rollup_open_interest_daily(conn)
    assert await _fila(conn) == (144, 244, 387, 244, 387, 288)
    await _dia_5min(conn, dia, 0, 144)  # el rebarrido recupera la primera mitad
    await rollup_open_interest_daily(conn)
    assert await _fila(conn) == (288, 100, 387, 100, 387, 288)


@pytest.mark.asyncio
async def test_repetido_dos_pasadas_iguales_dejan_la_misma_fila(conn):
    dia = datetime(2026, 1, 1, tzinfo=UTC)
    await _dia_5min(conn, dia, 0, 200)
    assert await rollup_open_interest_daily(conn) == 1
    primera = await _fila(conn)
    assert await rollup_open_interest_daily(conn) == 1  # mismas muestras: pasa la guarda
    assert await _fila(conn) == primera == (200, 100, 299, 100, 299, 288)
    assert await conn.fetchval("SELECT count(*) FROM open_interest_daily") == 1


@pytest.mark.asyncio
async def test_borde_samples_iguales_con_valor_corregido_sustituye(conn):
    dia = datetime(2026, 1, 1, tzinfo=UTC)
    await _dia_5min(conn, dia, 0, 288)
    await rollup_open_interest_daily(conn)
    await conn.execute(
        "UPDATE open_interest SET oi_open=50, oi_low=50 WHERE ts=$1", dia
    )
    await rollup_open_interest_daily(conn)
    assert await _fila(conn) == (288, 50, 387, 50, 387, 288)


@pytest.mark.asyncio
async def test_menos_muestras_no_sustituye_ni_cuenta_como_escrita(conn):
    dia = datetime(2026, 1, 1, tzinfo=UTC)
    await _dia_5min(conn, dia, 0, 288)
    await rollup_open_interest_daily(conn)
    await conn.execute("DELETE FROM open_interest WHERE ts >= '2026-01-01 23:55Z'")
    assert await rollup_open_interest_daily(conn) == 0
    assert await _fila(conn) == (288, 100, 387, 100, 387, 288)


@pytest.mark.asyncio
async def test_purga_real_de_la_mitad_del_dia_no_cambia_samples_open_ni_low(conn, monkeypatch):
    """apply_retention de verdad: el corte now()-90 d cae dentro del dia UTC sembrado. Las 12:00Z de hoy: a las 23:56Z el
    corte se llevaria el dia entero, y a las 00:02Z del dia siguiente ninguna fila."""
    reloj = RelojFijo(monkeypatch, datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0))
    await reloj.en(conn)
    corte = await conn.fetchval("SELECT now() - interval '90 days'")
    dia = corte.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    await _dia_5min(conn, dia, 0, 288)
    await rollup_open_interest_daily(conn)
    antes = await _fila(conn)
    assert antes == (288, 100, 387, 100, 387, 288)

    await apply_retention(conn, 90, 400, 30, 6, 0)
    quedan = await conn.fetchval("SELECT count(*) FROM open_interest")
    assert 0 < quedan < 288, f"el corte tenia que partir el dia: quedan {quedan}"
    await rollup_open_interest_daily(conn)
    assert await _fila(conn) == antes


# --- daily_session_agg: liquidaciones ----------------------------------------------------

async def _certificar(conn, inicio: datetime, corte: datetime, eventos_en: list[datetime]) -> None:
    desde = corte - timedelta(hours=74)
    eventos = [{"t": int(t.timestamp())} for t in eventos_en if desde <= t]
    estado, detalle = _liquidation_history_observation(
        {SYMBOL: eventos}, (SYMBOL,), accepted_rows=len(eventos),
        source_start=desde, source_cutoff=corte,
    )
    await d.heartbeat(conn, LIQUIDATION_HISTORY_HEARTBEAT, status=estado, detail=detalle)


async def _sesion_certificada(conn, monkeypatch, offset: int):
    hoy = datetime(2026, 1, 10, 16, tzinfo=UTC)
    monkeypatch.setattr(d, "latest_closed_session_date", lambda: hoy.date())
    dia = hoy.date() - timedelta(days=offset)
    inicio, fin = d.session_bounds(dia)
    await conn.execute("INSERT INTO liquidations VALUES($1,$2,'5min',123,40)", inicio, SYMBOL)
    await conn.execute("INSERT INTO open_interest VALUES($1,$2,'5min',1,1,1,1)", inicio, SYMBOL)
    await _certificar(conn, inicio, fin, [inicio])
    assert await d.compute_session(conn, SYMBOL, "BTC", dia)
    fila = await conn.fetchrow(LIQ, SYMBOL, dia)
    assert tuple(fila)[:3] == (123, 40, 1)
    assert fila["liquidation_source_cutoff_at"] == fin
    return hoy, dia, inicio, fin, tuple(fila)


@pytest.mark.asyncio
@pytest.mark.parametrize("offset", [3, 5, 12])
async def test_z2_02_revisar_sin_certificado_conserva_las_seis(conn, monkeypatch, offset):
    hoy, dia, inicio, _fin, antes = await _sesion_certificada(conn, monkeypatch, offset)
    # El certificado de 74 h ya no alcanza la sesion; el spot ausente la deja incompleta.
    await _certificar(conn, inicio, hoy, [inicio])
    await d.backfill(conn, (SYMBOL,), offset + 1)
    despues = await conn.fetchrow(LIQ, SYMBOL, dia)
    assert tuple(despues) == antes
    # La revision si paso por la fila (no se salto): sigue incompleta por el spot.
    assert await conn.fetchval(
        "SELECT cvd_spot_usd IS NULL FROM daily_session_agg WHERE symbol=$1 AND session_date=$2",
        SYMBOL, dia,
    )


@pytest.mark.asyncio
async def test_una_observacion_con_certificado_sustituye_las_seis(conn, monkeypatch):
    _hoy, dia, inicio, fin, antes = await _sesion_certificada(conn, monkeypatch, 3)
    await conn.execute(
        "INSERT INTO liquidations VALUES($1,$2,'5min',7,3)", inicio + timedelta(minutes=5), SYMBOL
    )
    corte = fin + timedelta(hours=1)
    await _certificar(conn, inicio, corte, [inicio, inicio + timedelta(minutes=5)])
    assert await d.compute_session(conn, SYMBOL, "BTC", dia)
    despues = await conn.fetchrow(LIQ, SYMBOL, dia)
    assert tuple(despues)[:3] == (130, 43, 1)
    assert despues["liquidation_source_cutoff_at"] == corte
    assert despues["liquidation_source_start_at"] == corte - timedelta(hours=74)
    assert despues["liquidation_observed_at"] > antes[3]


@pytest.mark.asyncio
async def test_sin_certificado_previo_ni_nuevo_sigue_en_null(conn, monkeypatch):
    hoy = datetime(2026, 1, 10, 16, tzinfo=UTC)
    monkeypatch.setattr(d, "latest_closed_session_date", lambda: hoy.date())
    dia = hoy.date() - timedelta(days=3)
    inicio, _fin = d.session_bounds(dia)
    await conn.execute("INSERT INTO liquidations VALUES($1,$2,'5min',123,40)", inicio, SYMBOL)
    await conn.execute("INSERT INTO open_interest VALUES($1,$2,'5min',1,1,1,1)", inicio, SYMBOL)
    assert await d.compute_session(conn, SYMBOL, "BTC", dia)
    assert await d.compute_session(conn, SYMBOL, "BTC", dia)
    assert tuple(await conn.fetchrow(LIQ, SYMBOL, dia)) == (None,) * 6
