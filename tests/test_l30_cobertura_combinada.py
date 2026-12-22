"""L30 (Z2-24): el combinado no certifica los segundos de un venue cuando la cobertura del otro no se sabe.

MIN(covered_seconds) se salta los NULL: con Binance en 60 y Bybit sin medir, la fila combinada decia 60 y la sesion se
daba por completa. Ahora dice NULL, que los lectores cuentan como 0 segundos (app/metrics.py, segundos_cubiertos_sql).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app import metrics, scalp_collector
from app.datos import spot_trades_agg

VENUES = ("binance", "bybit")
T = datetime(2026, 12, 10, 14, 30, tzinfo=UTC)  # apertura de la sesion NYSE
TABLAS = {
    "spot_trades_agg": ("BTC", "inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd"),
    "futures_trades_agg": ("BTCUSDT_PERP.A", "large_buy_usd,large_sell_usd"),
}


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = c.transaction()
    await tx.start()
    try:
        for tabla in TABLAS:
            await c.execute(f"DELETE FROM {tabla}")
        yield c
    finally:
        await tx.rollback()
        await c.close()


@pytest.fixture(params=sorted(TABLAS))
def tabla(request: pytest.FixtureRequest) -> str:
    return request.param


async def _planta(c: asyncpg.Connection, tabla: str, venue: str, segundos: int | None, ts: datetime = T) -> None:
    simbolo, partes = TABLAS[tabla]
    ceros = ",".join("0" for _ in partes.split(","))
    await c.execute(
        f"INSERT INTO {tabla}(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,{partes},trade_count,"
        f"covered_seconds) VALUES($1,$2,$3,1,'1min',100,40,{ceros},3,$4) "
        "ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET covered_seconds=EXCLUDED.covered_seconds",
        ts, simbolo, venue, segundos,
    )


async def _combina(c: asyncpg.Connection, tabla: str, ts: datetime = T) -> asyncpg.Record | None:
    simbolo = TABLAS[tabla][0]
    if tabla == "spot_trades_agg":
        await spot_trades_agg.escribe_minuto(c, [], [(simbolo, ts)])
    else:
        await scalp_collector._write_combined_minute(
            c, [((simbolo, "binance", int(ts.timestamp())), scalp_collector.TradeBucket())])
    return await c.fetchrow(
        f"SELECT covered_seconds, buy_vol_usd, sell_vol_usd, trade_count, venue_count FROM {tabla} "
        "WHERE exchange='combined' AND symbol=$1 AND ts=$2", simbolo, ts,
    )


@pytest.mark.parametrize(("binance", "bybit", "queda"), [
    (60, None, None), (None, 60, None), (None, None, None), (0, None, None),  # sin saber no hay minimo, tampoco 0
    (60, 60, 60), (59, 60, 59), (60, 1, 1), (0, 60, 0), (60, 0, 0),  # 0 es una medida: se queda en 0
])
async def test_el_minimo_solo_sobre_dos_coberturas_conocidas(conn, tabla, binance, bybit, queda) -> None:
    await _planta(conn, tabla, "binance", binance)
    await _planta(conn, tabla, "bybit", bybit)
    # solo cambia la marca de cobertura: los totales son los de siempre
    assert tuple(await _combina(conn, tabla)) == (queda, 200.0, 80.0, 6, 2)


@pytest.mark.parametrize("presente", VENUES)
async def test_con_un_venue_ausente_no_hay_combinada(conn, tabla, presente) -> None:
    await _planta(conn, tabla, presente, 60)
    assert await _combina(conn, tabla) is None


@pytest.mark.parametrize("orden", [VENUES, VENUES[::-1]], ids=["binance-bybit", "bybit-binance"])
async def test_la_marca_sigue_al_ultimo_dato_en_cualquier_orden_y_repetida(conn, tabla, orden) -> None:
    primero, segundo = orden
    await _planta(conn, tabla, primero, 60)
    assert await _combina(conn, tabla) is None
    await _planta(conn, tabla, segundo, None)
    for _ in range(2):
        assert (await _combina(conn, tabla))["covered_seconds"] is None
    await _planta(conn, tabla, segundo, 57)  # llega la medida que faltaba
    for _ in range(2):
        assert (await _combina(conn, tabla))["covered_seconds"] == 57


async def test_filas_viejas_y_nuevas_en_la_misma_ventana(conn, tabla) -> None:
    """Dos minutos medidos y uno sin saber: la ventana suma 120 de 180 s, no 180."""
    for i, bybit in enumerate((60, 60, None)):
        ts = T + timedelta(minutes=i)
        await _planta(conn, tabla, "binance", 60, ts)
        await _planta(conn, tabla, "bybit", bybit, ts)
        await _combina(conn, tabla, ts)
    cubiertos = await conn.fetchval(
        f"SELECT {metrics.segundos_cubiertos_sql()} FROM {tabla} WHERE exchange='combined' AND ts >= $1", T,
    )
    assert cubiertos == 120
    assert not metrics.cobertura_suficiente(cubiertos, 180) and metrics.cobertura_suficiente(cubiertos, 120)


async def test_la_cvd_de_sesion_no_se_publica_con_un_venue_sin_medir(conn) -> None:
    """El caso de Z2-24: reescribir Binance con 60 s no convierte en completo un minuto en que Bybit no se sabe."""
    corte = T + timedelta(minutes=1)
    assert metrics.current_nyse_start(corte) == T

    def fila(venue: str, segundos: int | None) -> tuple:
        return (T, "BTC", venue, 1, "1min", 100, 0, 0, 0, 0, 0, 100, 0, 1, segundos)

    async def sesion() -> float | None:
        return (await metrics.compute_snapshot(conn, "BTCUSDT_PERP.A", "BTC", corte))["cvd_spot_session"]

    await spot_trades_agg.escribe_minuto(conn, [fila("bybit", None), fila("binance", None)], [("BTC", T)])
    assert await sesion() is None
    await spot_trades_agg.escribe_minuto(conn, [fila("binance", 60)], [("BTC", T)])
    assert await sesion() is None
    await spot_trades_agg.escribe_minuto(conn, [fila("bybit", 60)], [("BTC", T)])
    assert await sesion() == 200.0
