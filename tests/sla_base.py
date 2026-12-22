"""Lo comun de las pruebas test_sla_*: las tablas de verdad, vacias y solo de esta conexion, y como se siembra el flujo."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

S, W = "BTCUSDT_PERP.A", "BTC"
SEG, MIN = timedelta(seconds=1), timedelta(minutes=1)
CORTE = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)
TABLAS = ("ohlcv", "open_interest", "futures_trades_realtime", "spot_trades_realtime", "futures_trades_agg",
          "spot_trades_agg", "orderbook_snapshot", "liquidations_realtime", "market_feed_health", "metric_baseline",
          "data_gap")
VENUES = (("binance", 1), ("bybit", 1), ("combined", 2))
FUTUROS, CONTADO = ("futures", S, "large"), ("spot", W, "inst")


@asynccontextmanager
async def mercado():
    """Una conexion con esas tablas vacias: cada una tapa a la publica del mismo nombre, con sus columnas y sus CHECK."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        for t in TABLAS:
            await conn.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        yield conn
    finally:
        await conn.close()


def ms(ts: datetime) -> int:
    return round(ts.timestamp() * 1000)


async def cubo(c, ts: datetime, compra: float, venta: float, evento: int | None = None, pata=FUTUROS,
               precio: float = 100) -> None:
    """Un cubo de 5 s en los tres venues, escrito como el colector (lo repetido se reescribe). `evento` en ms; sin el,
    4 s despues de abrir."""
    nombre, simbolo, grande = pata
    await c.executemany(
        f"INSERT INTO {nombre}_trades_realtime (ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,{grande}_buy_usd,"
        f"{grande}_sell_usd,trade_count,last_px,last_event_ms) VALUES ($1,$2,$3,$4,$5,$6,0,0,2,$7,$8)"
        " ON CONFLICT (symbol,exchange,ts) DO UPDATE SET buy_vol_usd=EXCLUDED.buy_vol_usd,"
        " sell_vol_usd=EXCLUDED.sell_vol_usd,last_px=EXCLUDED.last_px,last_event_ms=EXCLUDED.last_event_ms",
        [(ts, simbolo, ex, n, compra, venta, precio, ms(ts) + 4000 if evento is None else evento) for ex, n in VENUES])


async def cubos(c, desde: datetime, hasta: datetime, compra: float, venta: float, pata=FUTUROS) -> None:
    """Cubos de 5 s de `desde` (dentro) a `hasta` (fuera)."""
    ts = desde
    while ts < hasta:
        await cubo(c, ts, compra, venta, pata=pata)
        ts += 5 * SEG


async def minutos(c, desde: datetime, hasta: datetime, compra: float, venta: float, pata=FUTUROS, sin=()) -> None:
    """Minutos del agregado, enteros, de `desde` (dentro) a `hasta` (fuera), menos los de `sin`."""
    nombre, simbolo, _ = pata
    extra = [r["column_name"] for r in await c.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=$1"
        " AND column_name ~ '^(large|inst|mid|retail)_'", f"{nombre}_trades_agg")]
    filas, ts = [], desde
    while ts < hasta:
        if ts not in sin:
            filas += [(ts, simbolo, ex, n, compra, venta) for ex, n in VENUES]
        ts += MIN
    await c.executemany(
        f"INSERT INTO {nombre}_trades_agg (ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,interval,trade_count,"
        f"covered_seconds{''.join(',' + x for x in extra)}) VALUES ($1,$2,$3,$4,$5,$6,'1min',10,60{',0' * len(extra)})",
        filas)


async def perdida(c, desde: datetime, hasta: datetime, *, venue: str = "binance", feed: str = "futures_trades",
                  mercado: str = "perpetual", simbolo: str = S, estado: str = "unresolved", metadatos: str = "{}") -> int:
    """Un hueco declarado en data_gap."""
    return await c.fetchval(
        "INSERT INTO data_gap (feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,"
        "detection_reason,detection_source,status,resolved_at,recovered_at,recovery_metadata) VALUES ($1,'event_stream',"
        "$2,$3,$4,'tick',$5,$6,'disconnect','prueba','prueba',$7::text,CASE WHEN $7::text<>'unresolved' THEN now() END,"
        "CASE WHEN $7::text='recovered' THEN now() END,$8::jsonb) RETURNING id",
        feed, venue, mercado, simbolo, desde, hasta, estado, metadatos)
