"""L15 · el resultado diario exige cierre firme (Z2-03) y el flujo 2v, segundos (Z2-14).

daily_verdict_outcome es inmutable: solo se escribe cuando la vela de 1min que TERMINA en el
limite de la sesion objetivo esta guardada y price_close es su cierre. Mientras falte queda
pendiente; si no llega nunca, no hay resultado.
El flujo 2v (cvd_spot, inst_delta, cvd_fut_2v) se publica con el 95 % de los SEGUNDOS de la
sesion; las filas se siguen guardando aparte, como cuenta.
L15-R1: una cifra completa no se cambia por la parcial de una fuente a medio purgar.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import daily_agg as d
from app import scalp_collector as colector
from app.datos import funding_rate, liquidations, ohlcv, open_interest, spot_trades_agg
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


# --- L15-R1: mientras la purga se come los minutos, la cifra completa y su cuenta se quedan ----

ULTIMA_CERRADA = d.latest_closed_session_date  # la de verdad: _hoy la sustituye en el modulo
PAR = "SELECT cvd_fut_2v_usd,cvd_fut_2v_minutes FROM daily_session_agg WHERE symbol=$1 AND session_date=$2"
SEG_95 = 1440 * 60 * 95 // 100  # 82.080: el 95 % exacto de los segundos de una sesion de 24 h


async def _con_reloj(conn, ahora: datetime, borra):
    """Corre el DELETE real de una purga con now()=ahora: plantado en el esquema de la prueba, solo ahi."""
    camino = await conn.fetchval("SHOW search_path")
    await conn.execute(
        "CREATE OR REPLACE FUNCTION now() RETURNS timestamptz LANGUAGE sql STABLE AS "
        f"$$ SELECT '{ahora.isoformat()}'::timestamptz $$"
    )
    await conn.execute(f"SET search_path TO {camino}, pg_catalog")
    try:
        return await borra()
    finally:
        await conn.execute(f"SET search_path TO {camino}")


async def _purga_futuros(conn, monkeypatch, ahora: datetime) -> int:
    """cleanup_expired_rows del colector (sin lo que tira particiones). Devuelve las filas vivas."""
    async def nada(*_args, **_kwargs):
        return None

    monkeypatch.setattr(colector, "apply_temporal_retention", nada)
    assert colector.SETTINGS.SCALP_MINUTE_RETENTION_HOURS == 168
    await _con_reloj(conn, ahora, lambda: colector.cleanup_expired_rows(conn))
    return await conn.fetchval("SELECT count(*) FROM futures_trades_agg")


async def _segundos_de_spot(conn, total: int) -> None:
    """Las 1440 filas siguen; entre todas certifican `total` segundos."""
    await conn.execute(
        """
        UPDATE spot_trades_agg SET covered_seconds=
          LEAST(60,GREATEST(0,$2::int-60*(extract(epoch FROM ts-$1::timestamptz)/60)::int))::smallint
        """,
        d.session_bounds(H24)[0], total,
    )
    assert await conn.fetchval("SELECT sum(covered_seconds) FROM spot_trades_agg") == total


@pytest.mark.asyncio
@pytest.mark.parametrize("dia", [5, 6, 7, 8])
@pytest.mark.parametrize("segundos", [81_994, SEG_95, 82_166])  # 94,9 / 95 / 95,1 %
async def test_pasadas_y_purgas_horarias_no_degradan_el_flujo_de_futuros(conn, monkeypatch, dia, segundos):
    """La vela final llega con `dia` sesiones cerradas despues; purga y pasada, cada hora.

    El dia 6 empieza justo a las 168 h del inicio. Con spot por debajo del 95 % la fila esta siempre
    incompleta y todas las pasadas la rehacen, tambien las que cruzan esa hora."""
    inicio, fin = d.session_bounds(H24)
    await _velas(conn, inicio, fin - MIN, 110)
    await _resto_de_fuentes(conn, H24)
    await _segundos_de_spot(conn, segundos)
    llega = (dia + 1) * 24 + 1
    vivas = []
    for hora in sorted({24, 25, 48, *range(166, 172), llega - 1, llega, llega + 1, llega + 2, 192, 240}):
        ahora = inicio + timedelta(hours=hora, seconds=45)
        if hora == llega:
            await _velas(conn, fin - MIN, fin, 90)
        vivas.append(await _purga_futuros(conn, monkeypatch, ahora))
        ultima = ULTIMA_CERRADA(ahora)
        assert (ultima - H24).days == hora // 24 - 1
        _hoy(monkeypatch, ultima)
        await _pasada(conn)
        assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == (2880, 1440), (hora, vivas[-1])
        assert await _cierre_guardado(conn, H24) == (90 if hora >= llega else 110)
    assert {1440, 1439, 1379, 1319, 0} <= set(vivas)  # la purga se la comio de verdad, por horas
    diferencial = await conn.fetchval(
        "SELECT cvd_diff_2v_usd FROM daily_session_agg WHERE session_date=$1", H24
    )
    assert diferencial == (None if segundos < SEG_95 else 1440 - 2880)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pasado", "vivas"),
    [
        (timedelta(seconds=0), 1440),  # a las 168 h justas el DELETE (ts < corte) no toca la primera
        (timedelta(seconds=1), 1439),
        (timedelta(seconds=60), 1439),
        (timedelta(seconds=61), 1438),
        (timedelta(minutes=72), 1368),  # queda el 95 % exacto: el parcial aun se publicaria
        (timedelta(minutes=72, seconds=1), 1367),
        (timedelta(hours=12), 720),
        (timedelta(hours=24), 0),
    ],
)
async def test_una_sola_purga_del_borde_a_la_sesion_entera(conn, monkeypatch, pasado, vivas):
    inicio, fin = d.session_bounds(H24)
    await _velas(conn, inicio, fin, 110)
    await _resto_de_fuentes(conn, H24)
    await _segundos_de_spot(conn, SEG_95 - 1)
    _hoy(monkeypatch, H24)
    await _pasada(conn)
    assert await _purga_futuros(conn, monkeypatch, inicio + timedelta(hours=168) + pasado) == vivas
    _hoy(monkeypatch, H24 + timedelta(days=6))
    for _ in range(3):  # repetida: tampoco va perdiendo de pasada en pasada
        await _pasada(conn)
        assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == (2880, 1440)


@pytest.mark.asyncio
async def test_incompleta_por_otra_fuente_tampoco_se_degrada(conn, monkeypatch):
    """No hace falta el 95 % de segundos de spot: sin funding la fila tambien se rehace cada hora."""
    inicio, fin = d.session_bounds(H24)
    await _velas(conn, inicio, fin, 110)
    await _resto_de_fuentes(conn, H24)
    await conn.execute("DELETE FROM funding_rate")
    for hora in (24, 168, 169, 170):
        ahora = inicio + timedelta(hours=hora, seconds=45)
        await _purga_futuros(conn, monkeypatch, ahora)
        _hoy(monkeypatch, ULTIMA_CERRADA(ahora))
        await _pasada(conn)
        assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == (2880, 1440), hora


async def _guarda_par(conn, version: int | None, cifra: float | None, cuenta: int | None) -> None:
    await conn.execute(
        """
        INSERT INTO daily_session_agg(session_date,symbol,cvd_fut_2v_usd,cvd_fut_2v_minutes,
          session_coverage_version,session_expected_minutes,futures_ohlcv_minutes,spot_2v_minutes,
          session_expected_5m_samples,oi_5m_samples,funding_5m_samples)
        VALUES($1,$2,$3,$4,$5,1440,0,0,288,0,0)
        """,
        H24, SYMBOL, cifra, cuenta, version,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("version", "guardado", "filas", "segundos", "queda"),
    [
        # borde de la cuenta: una fila menos, las mismas, una mas
        (2, (9999, 1401), 1400, 60, (9999, 1401)),
        (2, (9999, 1400), 1400, 60, (2800, 1400)),
        (2, (9999, 1399), 1400, 60, (2800, 1400)),
        (1, (9999, 1401), 1400, 60, (9999, 1401)),
        # NULL guardado vale 0: sin cifra no hay nada que proteger. La cuenta solo puede ser NULL en
        # una fila sin version (daily_session_agg_pr20_coverage_check)
        (2, (None, 1440), 1400, 60, (2800, 1400)),
        (2, (None, 0), 1400, 60, (2800, 1400)),
        (None, (9999, None), 1400, 60, (2800, 1400)),
        (None, (None, None), 1400, 60, (2800, 1400)),
        # lo nuevo no llega al 95 % de segundos: no trae cifra y no se lleva la cuenta de la guardada
        (2, (9999, 1400), 1440, 50, (9999, 1400)),
        # sin cifra en ninguno de los dos lados, la cuenta es la mayor vista
        (2, (None, 1000), 900, 60, (None, 1000)),
        (2, (None, 1000), 1100, 60, (None, 1100)),
        # una fila sin version (legacy) no es una medicion verificada: manda lo nuevo, como siempre
        (None, (9999, 1401), 1400, 60, (2800, 1400)),
        (None, (9999, 1440), 900, 60, (None, 900)),
    ],
)
async def test_la_cifra_y_su_cuenta_viajan_juntas(conn, version, guardado, filas, segundos, queda):
    await _guarda_par(conn, version, *guardado)
    await _fut2v(conn, d.session_bounds(H24)[0], 1440 - filas, filas, segundos)
    for _ in range(2):
        assert await d.compute_session(conn, SYMBOL, WS, H24)
        assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == queda


@pytest.mark.asyncio
async def test_corregir_un_minuto_con_la_misma_cuenta_se_escribe(conn):
    inicio = d.session_bounds(H24)[0]
    await _fut2v(conn, inicio, 0, 1440, 60)
    await d.compute_session(conn, SYMBOL, WS, H24)
    assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == (2880, 1440)
    await conn.execute("UPDATE futures_trades_agg SET sell_vol_usd=12 WHERE ts=$1", inicio + 700 * MIN)
    await d.compute_session(conn, SYMBOL, WS, H24)
    assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == (2868, 1440)


@pytest.mark.asyncio
async def test_minutos_que_llegan_tarde_y_desordenados_con_la_purga_en_marcha(conn, monkeypatch):
    """Faltaban los 40 ultimos; llegan (primero los finales) cuando la purga ya se llevo 31."""
    inicio = d.session_bounds(H24)[0]
    await _fut2v(conn, inicio, 0, 1400, 60)
    await d.compute_session(conn, SYMBOL, WS, H24)
    assert await _purga_futuros(conn, monkeypatch, inicio + timedelta(hours=168, minutes=31)) == 1369
    for desde, cuantas, queda in ((1420, 20, (2800, 1400)), (1400, 20, (2818, 1409))):
        await _fut2v(conn, inicio, desde, cuantas, 60)
        await d.compute_session(conn, SYMBOL, WS, H24)
        assert tuple(await conn.fetchrow(PAR, SYMBOL, H24)) == queda


# --- L15-R1: las demas cifras del mismo upsert, cada una con la cuenta de su fuente -----------

# tabla -> (cadencia, cuenta, columnas que salen de sus filas, correccion de su primera fila)
FUENTES = {
    "ohlcv": (
        MIN, "futures_ohlcv_minutes",
        ("cvd_fut_usd", "volume_usd", "tx_count", "price_open", "price_high", "price_low"),
        "open=700,high=700,low=0.5,close=600,volume=7,buy_volume=5,tx=9",
    ),
    "spot_trades_agg": (
        MIN, "spot_2v_minutes", ("cvd_spot_usd", "inst_delta_usd"), "buy_vol_usd=9,inst_buy_usd=3",
    ),
    "futures_trades_agg": (MIN, "cvd_fut_2v_minutes", ("cvd_fut_2v_usd",), "buy_vol_usd=9"),
    "open_interest": (
        5 * MIN, "oi_5m_samples", ("oi_open", "oi_high", "oi_low"), "oi_open=700,oi_high=700,oi_low=0.5",
    ),
    "funding_rate": (5 * MIN, "funding_5m_samples", ("fr_avg",), "fr_open=9,fr_high=9,fr_low=9,fr_close=9"),
}
SIN_RELOJ = "SELECT to_jsonb(s)-'updated_at'-'created_at' FROM daily_session_agg s WHERE session_date=$1"


async def _sesion_con_los_extremos_al_principio(conn) -> None:
    """Sesion completa: la primera muestra es la apertura y el maximo; la segunda, el minimo."""
    inicio, fin = d.session_bounds(H24)
    await _velas(conn, inicio, fin, 110)
    await _resto_de_fuentes(conn, H24)
    valor = "(CASE ts WHEN $1 THEN 500 WHEN $1::timestamptz+interval '{0}' THEN 1 ELSE 110 END)"
    uno, cinco = valor.format("1 minute"), valor.format("5 minutes")
    for tabla, cambios in (
        ("ohlcv", f"open={uno},high={uno},low={uno},close={uno}"),
        ("open_interest", f"oi_open={cinco},oi_high={cinco},oi_low={cinco},oi_close={cinco}"),
        ("funding_rate", f"fr_open={cinco},fr_high={cinco},fr_low={cinco},fr_close={cinco}"),
    ):
        await conn.execute(f"UPDATE {tabla} SET {cambios}", inicio)  # noqa: S608 - nombres fijos
    await conn.execute(
        "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',123,40)",
        inicio, SYMBOL,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("horas", [1, 12, 24])
async def test_la_purga_por_dias_no_degrada_ninguna_columna(conn, horas):
    """Los DELETE reales de apply_retention sobre las cinco fuentes que purga el propio daily.

    Con 1 h fuera queda el 95,8 %: el parcial pasa el umbral. Hoy el lookback (13) no llega a esa
    edad con 90 dias de retencion; con la configuracion de fabrica (14) solo cabe el cambio de hora."""
    inicio, _fin = d.session_bounds(H24)
    await _sesion_con_los_extremos_al_principio(conn)
    await d.compute_session(conn, SYMBOL, WS, H24)
    antes = json.loads(await conn.fetchval(SIN_RELOJ, H24))
    assert (antes["price_open"], antes["price_low"], antes["oi_high"]) == (500, 1, 500)
    assert (antes["long_liq_usd"], antes["short_liq_usd"]) == (123, 40)
    ahora = inicio + timedelta(days=90, hours=horas)
    for modulo, borradas, extra in (
        (ohlcv, 60, (1500,)), (spot_trades_agg, 60, ()), (open_interest, 12, ()),
        (funding_rate, 12, ()), (liquidations, None, ()),
    ):
        etiqueta = await _con_reloj(conn, ahora, lambda m=modulo, e=extra: m.retencion(conn, 90, *e))
        assert etiqueta == f"DELETE {1 if borradas is None else borradas * horas}"
    # Las liquidaciones no tienen cuenta: las protege su certificado de 74 h, que ya no alcanza la sesion.
    estado, detalle = _liquidation_history_observation(
        {SYMBOL: [{"t": int(ahora.timestamp())}]}, (SYMBOL,), accepted_rows=1,
        source_start=ahora - timedelta(hours=74), source_cutoff=ahora,
    )
    await d.heartbeat(conn, LIQUIDATION_HISTORY_HEARTBEAT, status=estado, detail=detalle)
    for _ in range(2):
        assert await d.compute_session(conn, SYMBOL, WS, H24)
        assert json.loads(await conn.fetchval(SIN_RELOJ, H24)) == antes


@pytest.mark.asyncio
@pytest.mark.parametrize("cambio", ["una_menos", "las_mismas", "una_mas"])
@pytest.mark.parametrize("tabla", list(FUENTES))
async def test_borde_de_la_cuenta_en_cada_fuente(conn, tabla, cambio):
    """Una muestra menos: se queda lo guardado. Las mismas (corregida) o una mas: lo recalculado."""
    cadencia, cuenta, columnas, correccion = FUENTES[tabla]
    inicio, fin = d.session_bounds(H24)
    consulta = f"SELECT {cuenta},{','.join(columnas)} FROM daily_session_agg WHERE session_date=$1"  # noqa: S608
    aparte = f"UPDATE {tabla} SET ts=ts+$2::interval WHERE ts=$1"  # noqa: S608 - nombres fijos
    mes = timedelta(days=30)
    await _sesion_con_los_extremos_al_principio(conn)
    if cambio == "una_mas":  # la primera muestra llega tarde: cambia todas las columnas
        await conn.execute(aparte, inicio, mes)
    await d.compute_session(conn, SYMBOL, WS, H24)
    antes = tuple(await conn.fetchrow(consulta, H24))
    esperadas = int((fin - inicio) / cadencia)
    assert antes[0] == esperadas - (cambio == "una_mas") and None not in antes
    if cambio == "una_menos":
        await conn.execute(f"DELETE FROM {tabla} WHERE ts=$1", inicio)  # noqa: S608
    elif cambio == "las_mismas":
        await conn.execute(f"UPDATE {tabla} SET {correccion} WHERE ts=$1", inicio)  # noqa: S608
    else:
        await conn.execute(aparte, inicio + mes, -mes)
    await d.compute_session(conn, SYMBOL, WS, H24)
    despues = tuple(await conn.fetchrow(consulta, H24))
    await conn.execute("DELETE FROM daily_session_agg")
    await d.compute_session(conn, SYMBOL, WS, H24)
    de_cero = tuple(await conn.fetchrow(consulta, H24))
    assert all(a != b for a, b in zip(antes[1:], de_cero[1:], strict=True) if b != 1), (antes, de_cero)
    assert despues == (antes if cambio == "una_menos" else de_cero)


@pytest.mark.asyncio
async def test_el_cierre_firme_tardio_entra_aunque_la_cuenta_baje(conn, monkeypatch):
    """La vela final llega cuando la purga ya se llevo dos: la apertura se queda y el cierre entra.

    Si price_close siguiera a la cuenta, el resultado no se registraria nunca (L15, D1)."""
    inicio, fin = d.session_bounds(H24)
    await _veredicto(conn, H24 - timedelta(days=7))
    await _sesion_con_los_extremos_al_principio(conn)
    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", fin - MIN)
    _hoy(monkeypatch, H24 + timedelta(days=3))
    assert await _pasada(conn) == 0
    ahora = inicio + timedelta(days=14, minutes=2)
    assert await _con_reloj(conn, ahora, lambda: ohlcv.retencion(conn, 14, 1500)) == "DELETE 2"
    await _velas(conn, fin - MIN, fin, 90)
    assert await _pasada(conn) == 1
    fila = await conn.fetchrow(
        """SELECT price_open,price_high,price_low,price_close,futures_ohlcv_minutes
           FROM daily_session_agg WHERE session_date=$1""", H24,
    )
    assert tuple(fila) == (500, 500, 1, 90, 1439)


@pytest.mark.asyncio
async def test_spot_guarda_la_cuenta_de_la_cifra_que_queda(conn):
    """El gemelo de futuros: 1440 filas de 50 s no traen cifra ni cambian la cuenta de la guardada."""
    inicio, _fin = d.session_bounds(H24)
    await _spot(conn, inicio, 0, 1400, 60)
    await d.compute_session(conn, SYMBOL, WS, H24)
    await _spot(conn, inicio, 1400, 40, 60)
    await conn.execute("UPDATE spot_trades_agg SET covered_seconds=50")
    await d.compute_session(conn, SYMBOL, WS, H24)
    assert tuple(await conn.fetchrow(FLUJO, SYMBOL, H24)) == (1400, 700, None, 1400, 0)
    await conn.execute("UPDATE spot_trades_agg SET covered_seconds=60")
    await d.compute_session(conn, SYMBOL, WS, H24)
    assert tuple(await conn.fetchrow(FLUJO, SYMBOL, H24)) == (1440, 720, None, 1440, 0)
