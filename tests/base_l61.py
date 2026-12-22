"""Lo comun de las pruebas de L61: una base propia (los cerrojos y los relevos confirman de verdad) y un colector scalp
con el reparto que se le pida."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from borra_base import borra_base

from app import scalp_collector as sc
from app.sharding import assigned_symbols

DSN = os.environ.get("TEST_DATABASE_URL")
RAIZ = Path(__file__).resolve().parents[1]
BTC, ETH, SOL = SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
TABLAS = ("service_ownership", "pipeline_heartbeat", "market_feed_health", "market_feed_health_shard", "data_gap",
          "spot_trades_realtime", "spot_trades_agg", "futures_trades_realtime", "futures_trades_agg",
          "liquidations_realtime", "liquidations")


class Base:
    """`cfg` es lo que acquire_service_lock mira de Settings; `pool`, un pool de una conexion ya abierta."""

    def __init__(self, dsn: str, conn: asyncpg.Connection) -> None:
        self.dsn, self.conn = dsn, conn
        self.cfg = SimpleNamespace(pg_dsn=dsn)
        self.pool = SimpleNamespace(acquire=self._presta)
        self._turno = asyncio.Lock()  # la conexion es una: una tarea cada vez

    def _presta(self):
        conn, turno = self.conn, self._turno

        class _Prestada:
            async def __aenter__(self):
                await turno.acquire()
                return conn

            async def __aexit__(self, *_):
                turno.release()
                return False
        return _Prestada()

    async def huecos(self, feed: str) -> list[tuple]:
        async with self._turno:
            return [tuple(f) for f in await self.conn.fetch(
                "SELECT symbol, exchange, start_ts, end_ts, evidence_type, detection_source FROM data_gap "
                "WHERE feed=$1 ORDER BY symbol, exchange, start_ts", feed)]


def _cambia_base(dsn: str, nombre: str) -> str:
    cabeza, _, consulta = dsn.partition("?")
    return cabeza.rsplit("/", 1)[0] + "/" + nombre + ("?" + consulta if consulta else "")


@pytest.fixture(scope="module")
def base_propia():
    if not DSN:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = DSN.partition("?")[0].rsplit("/", 1)[1] + "_l61"
    dsn = _cambia_base(DSN, nombre)

    async def crea() -> None:
        adm = await asyncpg.connect(DSN)
        try:
            await borra_base(adm, nombre)
            await adm.execute(f'CREATE DATABASE "{nombre}"')
        finally:
            await adm.close()
        conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
        try:
            await conn.execute((RAIZ / "sql/schema.sql").read_text(encoding="utf-8"))
        finally:
            await conn.close()

    async def quita() -> None:
        adm = await asyncpg.connect(DSN)
        try:
            await borra_base(adm, nombre)
        finally:
            await adm.close()

    asyncio.run(crea())
    yield dsn
    asyncio.run(quita())


@pytest.fixture
def con_base(base_propia):
    """con_base(caso): corre `await caso(Base)` con las tablas vacias."""
    def corre(caso) -> None:
        async def _():
            conn = await asyncpg.connect(base_propia, server_settings={"timezone": "UTC"})
            try:
                await conn.execute("TRUNCATE " + ", ".join(TABLAS))
                await caso(Base(base_propia, conn))
            finally:
                await conn.close()
        asyncio.run(_())
    return corre


@pytest.fixture
def reparto(monkeypatch):
    """reparto(i, n): un proceso scalp RECIEN arrancado con ese shard; devuelve sus simbolos."""
    def pone(i: int, n: int) -> tuple[str, ...]:
        suyos = assigned_symbols(SIMBOLOS, i, n)
        monkeypatch.setattr(sc, "SETTINGS", sc.SETTINGS.model_copy(
            update={"COLLECTOR_SHARD_INDEX": i, "COLLECTOR_SHARD_COUNT": n}))
        monkeypatch.setattr(sc, "ACTIVE_SYMBOLS", suyos)
        monkeypatch.setattr(sc, "LIQUIDATION_HEALTH_SHARDS",
                            tuple(j for j in range(n) if assigned_symbols(SIMBOLOS, j, n)))
        monkeypatch.setattr(sc, "LIQ_FEED_CONNECTED", {"binance": False, "bybit": False})
        monkeypatch.setattr(sc, "LIQ_HEARTBEAT_BROKEN", {"binance": False, "bybit": False})
        monkeypatch.setattr(sc, "LIQ_HEALTH_LOCK", asyncio.Lock())
        monkeypatch.setattr(sc, "LIQ_QUEUE", asyncio.Queue(maxsize=5000))
        monkeypatch.setattr(sc, "TRADE_STORE", sc.TradeStore())
        monkeypatch.setattr(sc, "BOOK_STORE", sc.BookStore())
        return suyos
    return pone
