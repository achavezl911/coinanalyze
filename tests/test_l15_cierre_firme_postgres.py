"""L15 · el resultado diario exige cierre firme (Z2-03) y el flujo 2v, segundos (Z2-14).

daily_verdict_outcome es inmutable: solo se escribe cuando la vela de 1min que TERMINA en el
limite de la sesion objetivo esta guardada y price_close es su cierre. Mientras falte queda
pendiente; si no llega nunca, no hay resultado.
El flujo 2v (cvd_spot, inst_delta, cvd_fut_2v) se publica con el 95 % de los SEGUNDOS de la
sesion; las filas se siguen guardando aparte, como cuenta.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import daily_agg as d
from app.ingest import LIQUIDATION_HISTORY_HEARTBEAT, _liquidation_history_observation

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SYMBOL = "BTCUSDT_PERP.A"
WS = "BTC"
MIN = timedelta(minutes=1)
H24, H23, H25 = date(2026, 1, 10), date(2026, 3, 8), date(2026, 11, 1)
RESULTADO = "SELECT * FROM daily_verdict_outcome ORDER BY outcome_id"
FLUJO = """SELECT cvd_spot_usd,inst_delta_usd,cvd_fut_2v_usd,spot_2v_minutes,cvd_fut_2v_minutes
           FROM daily_session_agg WHERE symbol=$1 AND session_date=$2"""


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"l15_{uuid.uuid4().hex}"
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


# --- siembra -----------------------------------------------------------------------------

async def _velas(conn, desde: datetime, hasta: datetime, precio: float) -> None:
    """Velas de 1min con inicio en [desde, hasta)."""
    await conn.execute(
        """
        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
        SELECT t,$1,'1min',$4,$4,$4,$4,1,1,1,1
        FROM generate_series($2::timestamptz,$3::timestamptz - interval '1 minute',interval '1 minute') t
        """,
        SYMBOL, desde, hasta, precio,
    )


async def _spot(conn, inicio: datetime, desde: int, filas: int, segundos: int | None) -> None:
    """Minutos [desde, desde+filas) de la sesion: +1 USD de cvd y +0,5 de institucional cada uno."""
    await conn.execute(
        """
        INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,
          buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,
          retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)
        SELECT $1::timestamptz + i * interval '1 minute',$2,'combined',2,'1min',
               1,0,0.5,0,0,0,0.5,0,1,$5::smallint
        FROM generate_series($3::int,$3::int+$4::int-1) i
        """,
        inicio, WS, desde, filas, segundos,
    )


async def _fut2v(conn, inicio: datetime, desde: int, filas: int, segundos: int | None) -> None:
    """Minutos [desde, desde+filas) de futuros combinados: +2 USD de cvd cada uno."""
    await conn.execute(
        """
        INSERT INTO futures_trades_agg(ts,symbol,exchange,venue_count,interval,
          buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,covered_seconds)
        SELECT $1::timestamptz + i * interval '1 minute',$2,'combined',2,'1min',2,0,0,0,1,$5::smallint
        FROM generate_series($3::int,$3::int+$4::int-1) i
        """,
        inicio, SYMBOL, desde, filas, segundos,
    )


async def _veredicto(conn, dia: date, referencia: float = 100) -> None:
    fin = d.session_bounds(dia)[1]
    await conn.execute(
        """
        INSERT INTO daily_verdict_snapshot(session_date,symbol,snapshot_version,logic_version,
          observed_at,session_end_at,reference_price,reference_price_at)
        VALUES($1,$2,1,'daily-verdict-v4',$3,$3,$4,$3)
        """,
        dia, SYMBOL, fin, referencia,
    )


async def _resto_de_fuentes(conn, dia: date) -> None:
    """Todo menos las velas de 1min: con ellas la fila sale COMPLETA (backfill la salta desde offset 2)."""
    inicio, fin = d.session_bounds(dia)
    n = int((fin - inicio) / MIN)
    await _spot(conn, inicio, 0, n, 60)
    await _fut2v(conn, inicio, 0, n, 60)
    for tabla in ("open_interest", "funding_rate"):
        await conn.execute(
            f"""
            INSERT INTO {tabla}
            SELECT $1::timestamptz + i * interval '5 minutes',$2,'5min',1,1,1,1
            FROM generate_series(0,$3::int-1) i
            """,  # noqa: S608 - nombres fijos de esta prueba
            inicio, SYMBOL, n // 5,
        )
    desde = fin - timedelta(hours=74)
    estado, detalle = _liquidation_history_observation(
        {SYMBOL: [{"t": int(inicio.timestamp())}]}, (SYMBOL,), accepted_rows=1,
        source_start=desde, source_cutoff=fin,
    )
    await d.heartbeat(conn, LIQUIDATION_HISTORY_HEARTBEAT, status=estado, detail=detalle)


def _hoy(monkeypatch, dia: date) -> None:
    monkeypatch.setattr(d, "latest_closed_session_date", lambda: dia)


async def _pasada(conn, lookback: int = 13) -> int:
    """Lo que hace cycle() con la sesion y los resultados, en su orden."""
    await d.backfill(conn, (SYMBOL,), lookback)
    return await d.materialize_daily_verdict_outcomes(conn)


async def _cierre_guardado(conn, dia: date) -> float | None:
    return await conn.fetchval(
        "SELECT price_close FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", SYMBOL, dia
    )


# --- (a) las dos pruebas del hallazgo ----------------------------------------------------

@pytest.mark.asyncio
async def test_z2_03_no_fijar_retorno_inmutable_antes_de_medir_el_cierre(conn):
    inicio, fin = d.session_bounds(H24)
    await _veredicto(conn, H24 - timedelta(days=7))
    for desde, hasta, precio in ((inicio, fin - 60 * MIN, 110), (fin - 60 * MIN, fin, 90)):
        await _velas(conn, desde, hasta, precio)
        await d.compute_session(conn, SYMBOL, WS, H24)
        await d.materialize_daily_verdict_outcomes(conn)
    assert await _cierre_guardado(conn, H24) == 90
    fila = await conn.fetchrow(RESULTADO)
    assert fila["target_price_close"] == 90 and fila["return_pct"] < 0, dict(fila)


@pytest.mark.asyncio
async def test_z2_14_minutos_parciales_no_acreditan_el_95_por_ciento(conn):
    dia = date(2026, 12, 10)
    inicio, _fin = d.session_bounds(dia)
    await _spot(conn, inicio, 0, 1300, 60)
    await _spot(conn, inicio, 1300, 68, 5)
    assert await conn.fetchval("SELECT sum(covered_seconds) FROM spot_trades_agg") == 78340
    await d.compute_session(conn, SYMBOL, WS, dia)
    fila = await conn.fetchrow(FLUJO, SYMBOL, dia)
    assert fila["cvd_spot_usd"] is None and fila["inst_delta_usd"] is None, dict(fila)
    assert fila["spot_2v_minutes"] == 1368  # las filas siguen disponibles, aparte


# --- D1: tardio, nunca, el ultimo minuto, repetido, DST ----------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("edad", [0, 1, 2, 5, 12])
async def test_tardio_la_ultima_hora_llega_en_otra_pasada(conn, monkeypatch, edad):
    """edad = sesiones cerradas despues. Desde 2 la fila esta completa y solo la rehace su cierre."""
    _hoy(monkeypatch, H24 + timedelta(days=edad))
    inicio, fin = d.session_bounds(H24)
    await _veredicto(conn, H24 - timedelta(days=7))
    await _resto_de_fuentes(conn, H24)
    await _velas(conn, inicio, fin - 60 * MIN, 110)
    assert await _pasada(conn) == 0
    assert await _cierre_guardado(conn, H24) == 110  # provisional: se publica, no se fija
    assert await conn.fetch(RESULTADO) == []
    await _velas(conn, fin - 60 * MIN, fin, 90)
    assert await _pasada(conn) == 1
    (fila,) = await conn.fetch(RESULTADO)
    assert (fila["target_session_date"], fila["horizon_sessions"]) == (H24, 7)
    assert fila["target_price_close"] == await _cierre_guardado(conn, H24) == 90
    assert fila["return_pct"] == pytest.approx(-10)


@pytest.mark.asyncio
@pytest.mark.parametrize("faltan", [1, 60])
async def test_si_la_vela_final_no_llega_nunca_no_hay_resultado(conn, monkeypatch, faltan):
    """Con faltan=1 es el borde: 1439 de 1440 velas y el resultado sigue pendiente."""
    inicio, fin = d.session_bounds(H24)
    await _veredicto(conn, H24 - timedelta(days=7))
    await _resto_de_fuentes(conn, H24)
    await _velas(conn, inicio, fin - faltan * MIN, 110)
    for edad in range(16):  # mas alla del lookback de 13
        _hoy(monkeypatch, H24 + timedelta(days=edad))
        assert await _pasada(conn) == 0
    assert await _cierre_guardado(conn, H24) == 110
    assert await conn.fetch(RESULTADO) == []


@pytest.mark.asyncio
async def test_la_vela_final_esta_pero_la_fila_aun_no_la_ha_leido(conn, monkeypatch):
    """La vela entra entre el resumen y los resultados: price_close no es el suyo, sigue pendiente."""
    _hoy(monkeypatch, H24)
    inicio, fin = d.session_bounds(H24)
    await _veredicto(conn, H24 - timedelta(days=7))
    await _velas(conn, inicio, fin - MIN, 110)
    await d.backfill(conn, (SYMBOL,), 13)
    await _velas(conn, fin - MIN, fin, 90)
    assert await d.materialize_daily_verdict_outcomes(conn) == 0
    assert await _pasada(conn) == 1
    assert (await conn.fetchrow(RESULTADO))["target_price_close"] == 90


@pytest.mark.asyncio
async def test_los_dos_horizontes_se_deciden_por_separado(conn):
    """El de 7 con su vela se registra; el de 14 sin ella queda pendiente y no lo arrastra."""
    origen = H24 - timedelta(days=7)
    await _veredicto(conn, origen)
    for dia, hasta in ((H24, 0), (H24 + timedelta(days=7), 1)):
        inicio, fin = d.session_bounds(dia)
        await _velas(conn, inicio, fin - hasta * MIN, 120)
        await d.compute_session(conn, SYMBOL, WS, dia)
    assert await d.materialize_daily_verdict_outcomes(conn) == 1
    assert [f["horizon_sessions"] for f in await conn.fetch(RESULTADO)] == [7]


@pytest.mark.asyncio
async def test_repetir_la_pasada_no_cambia_ninguna_fila(conn, monkeypatch):
    """La sesion completa y su resultado: 0 escrituras. (Las incompletas y las de offset 0-1 se
    rehacen cada hora, como antes: mismos valores, updated_at nuevo.)"""
    _hoy(monkeypatch, H24 + timedelta(days=3))
    inicio, fin = d.session_bounds(H24)
    await _veredicto(conn, H24 - timedelta(days=7))
    await _resto_de_fuentes(conn, H24)
    await _velas(conn, inicio, fin, 107)
    assert await _pasada(conn) == 1
    sesion = "SELECT xmin::text,ctid::text,* FROM daily_session_agg WHERE session_date=$1"
    resultado = "SELECT xmin::text,ctid::text,* FROM daily_verdict_outcome WHERE target_session_date=$1"
    antes = [await conn.fetch(q, H24) for q in (sesion, resultado)]
    assert [len(f) for f in antes] == [1, 1]
    for _ in range(3):
        assert await _pasada(conn) == 0
    # La misma version fisica de cada fila: 0 filas escritas.
    assert [await conn.fetch(q, H24) for q in (sesion, resultado)] == antes
    assert await conn.fetchval("SELECT count(*) FROM daily_verdict_outcome") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("dia", "minutos"), [(H23, 1380), (H24, 1440), (H25, 1500)])
async def test_el_limite_sale_de_session_bounds_y_no_de_24_h(conn, dia, minutos):
    inicio, fin = d.session_bounds(dia)
    assert (fin - inicio) / MIN == minutos
    await _veredicto(conn, dia - timedelta(days=7))
    # Todo menos la vela final. En la de 25 h la de «inicio + 24 h» ya esta: no es el cierre.
    await _velas(conn, inicio, fin - MIN, 110)
    await d.compute_session(conn, SYMBOL, WS, dia)
    assert await d.materialize_daily_verdict_outcomes(conn) == 0
    # Lo de fuera de la sesion no cuenta: la vela que EMPIEZA en el limite es de la siguiente.
    await _velas(conn, fin, fin + 60 * MIN, 500)
    await d.compute_session(conn, SYMBOL, WS, dia)
    assert await d.materialize_daily_verdict_outcomes(conn) == 0
    await _velas(conn, fin - MIN, fin, 90)
    await d.compute_session(conn, SYMBOL, WS, dia)
    assert await d.materialize_daily_verdict_outcomes(conn) == 1
    assert (await conn.fetchrow(RESULTADO))["target_price_close"] == 90


# --- D2: segundos ------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(("dia", "minutos"), [(H23, 1380), (H24, 1440), (H25, 1500)])
async def test_borde_el_95_por_ciento_exacto_publica_y_un_segundo_menos_no(conn, dia, minutos):
    inicio, fin = d.session_bounds(dia)
    assert (fin - inicio) / MIN == minutos
    justo = minutos * 95 // 100  # 1311, 1368, 1425 minutos enteros: exacto en las tres
    assert justo * 100 == minutos * 95
    await _spot(conn, inicio, 0, justo - 1, 60)
    await _fut2v(conn, inicio, 0, justo - 1, 60)
    await _spot(conn, inicio, justo - 1, 1, 59)
    await _fut2v(conn, inicio, justo - 1, 1, 59)
    await d.compute_session(conn, SYMBOL, WS, dia)
    assert tuple(await conn.fetchrow(FLUJO, SYMBOL, dia)) == (None, None, None, justo, justo)
    await conn.execute("UPDATE spot_trades_agg SET covered_seconds=60")
    await conn.execute("UPDATE futures_trades_agg SET covered_seconds=60")
    await d.compute_session(conn, SYMBOL, WS, dia)
    assert tuple(await conn.fetchrow(FLUJO, SYMBOL, dia)) == (justo, justo / 2, 2 * justo, justo, justo)


@pytest.mark.asyncio
async def test_spot_y_futuros_se_miden_cada_uno_con_sus_segundos(conn):
    inicio, _fin = d.session_bounds(H24)
    await _spot(conn, inicio, 0, 1440, 60)
    await _fut2v(conn, inicio, 0, 1440, 50)  # 83 %
    await d.compute_session(conn, SYMBOL, WS, H24)
    assert tuple(await conn.fetchrow(FLUJO, SYMBOL, H24)) == (1440, 720, None, 1440, 1440)


# --- lo ya publicado con la regla vieja --------------------------------------------------

async def _publicada_con_la_regla_vieja(conn, dia: date, version: int | None) -> None:
    """Fila publicada por filas (1440 de 1440) cuya fuente no lleva covered_seconds (legado)."""
    inicio, _fin = d.session_bounds(dia)
    await _spot(conn, inicio, 0, 1440, None)
    await _fut2v(conn, inicio, 0, 1440, None)
    await conn.execute(
        """
        INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,inst_delta_usd,cvd_fut_2v_usd,
          cvd_fut_2v_minutes,session_coverage_version,session_expected_minutes,futures_ohlcv_minutes,
          spot_2v_minutes,session_expected_5m_samples,oi_5m_samples,funding_5m_samples,updated_at)
        VALUES($1,$2,1440,720,2880,1440,$3,1440,0,1440,288,0,0,'2026-01-11 14:00:45Z')
        """,
        dia, SYMBOL, version,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [None, 1, 2])
async def test_una_pasada_no_toca_una_sesion_fuera_de_su_lookback(conn, monkeypatch, version):
    """Con covered_seconds NULL (0 segundos) recalcularla daria NULL; no la recalcula."""
    await _publicada_con_la_regla_vieja(conn, H24, version)
    consulta = "SELECT xmin::text,* FROM daily_session_agg WHERE session_date=$1"
    antes = await conn.fetchrow(consulta, H24)
    _hoy(monkeypatch, H24 + timedelta(days=13))  # lookback 13 = offsets 0..12: la primera de fuera
    await d.backfill(conn, (SYMBOL,), 13)
    assert await conn.fetchrow(consulta, H24) == antes
    assert antes["cvd_spot_usd"] == 1440 and antes["cvd_fut_2v_usd"] == 2880


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("version", "queda"), [(2, (1440, 720, 2880)), (1, (1440, 720, 2880)), (None, (None, None, None))]
)
async def test_dentro_del_lookback_lo_verificado_no_se_blanquea(conn, monkeypatch, version, queda):
    """L1 y D2 juntos: una fila v1/v2 ya publicada conserva su flujo (COALESCE del upsert) aunque
    sus segundos no lleguen al 95 %; solo la fila sin version (legacy) sigue mandando EXCLUDED."""
    await _publicada_con_la_regla_vieja(conn, H24, version)
    _hoy(monkeypatch, H24 + timedelta(days=5))
    assert await d.backfill(conn, (SYMBOL,), 13) == 1  # incompleta: la revisa
    fila = await conn.fetchrow(FLUJO, SYMBOL, H24)
    assert tuple(fila)[:3] == queda
    assert tuple(fila)[3:] == (1440, 1440)
    assert await conn.fetchval("SELECT updated_at FROM daily_session_agg") > datetime(2026, 1, 12, tzinfo=UTC)
