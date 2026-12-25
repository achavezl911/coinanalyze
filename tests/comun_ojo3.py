"""Lo comun de las pruebas de OJO-3: las tablas de verdad (tests/slc_base.py `mercado`) y un proveedor que contesta lo que se le diga.
Se corren desde la raiz: PYTHONPATH=.:tests:revision/ojo3, TEST_DATABASE_URL=<base propia>."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from slc_base import mercado

from app import ingest
from app.coinalyze import CoinalyzeError, Historial

BTC, ETH, SOL = SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
M5, HORA = timedelta(minutes=5), timedelta(hours=1)
TABLAS = ("ohlcv", "open_interest", "oi_bybit", "funding_rate", "predicted_funding_rate", "liquidations", "long_short_ratio",
          "data_gap", "metrics_snapshot", "pipeline_heartbeat", "spot_trades_agg", "liquidations_realtime", "market_feed_health",
          "open_interest_daily")
AJUSTES = SimpleNamespace(SYMBOLS=SIMBOLOS, EXTERNAL_MACRO_ENABLED=False)


class Pool:
    def __init__(self, conn) -> None:
        self.conn, self.turno = conn, asyncio.Lock()

    @asynccontextmanager
    async def acquire(self, **_):
        async with self.turno:
            yield self.conn


class Proveedor:
    """El historico entero de cada serie, en su rejilla. `rotos`: los endpoints que dan 500. `hasta`: {endpoint: ultimo instante que
    trae}, como una respuesta corta. `callan`: los que devuelven el simbolo con la lista vacia."""

    def __init__(self, rotos=(), hasta=None, callan=(), cambia=None) -> None:
        self.rotos, self.hasta, self.callan, self.cambia = set(rotos), hasta or {}, set(callan), cambia

    async def history(self, endpoint, symbols, *, interval, start_ts, end_ts, convert_to_usd=None):
        if endpoint in self.rotos:
            raise CoinalyzeError(f"Coinalyze 500 calling {endpoint}")
        paso = {"1min": 60, "5min": 300}[interval]
        fin = min(end_ts, int(self.hasta[endpoint].timestamp()) - 1) if endpoint in self.hasta else end_ts
        marcas = [] if endpoint in self.callan else range(-(-start_ts // paso) * paso, fin + 1, paso)
        r = Historial({s: [self.fila(endpoint, t) for t in marcas] for s in symbols})
        return self.cambia(endpoint, r) if self.cambia else r

    @staticmethod
    def fila(endpoint, t):
        if endpoint == "ohlcv-history":
            return {"t": t, "o": 100.0, "h": 100.0, "l": 100.0, "c": 100.0, "v": 10.0, "bv": 6.0, "tx": 10, "btx": 6}
        if endpoint == "liquidation-history":
            return {"t": t, "l": 1000.0, "s": 500.0}
        if endpoint == "long-short-ratio-history":
            return {"t": t, "l": 60.0, "s": 40.0, "r": 1.5}
        return {"t": t, "o": 1e6, "h": 1e6, "l": 1e6, "c": 1e6}


def arregla(monkeypatch) -> None:
    async def nada(*_a, **_k):
        return None
    monkeypatch.setattr(ingest, "refresh_external_macro", nada)  # sin red

    async def ya(_s):
        return None
    monkeypatch.setattr(ingest.asyncio, "sleep", ya)


def en_punto(ahora: datetime | None = None) -> datetime:
    """Un cierre de 5 min reciente, y 20 s despues: la hora de los ciclos."""
    t = int((ahora or datetime.now(UTC)).timestamp()) // 300 * 300
    return datetime.fromtimestamp(t, UTC)


async def siembra_velas(conn, desde: datetime, hasta: datetime, precio: float = 100.0) -> None:
    for iv, paso in (("1min", "1 minute"), ("5min", "5 minutes")):
        await conn.execute(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
            " SELECT g, s, $3, $4,$4,$4,$4, 10, 6, 10, 6 FROM unnest($5::text[]) s,"
            f" generate_series($1::timestamptz, $2::timestamptz - interval '{paso}', interval '{paso}') g ON CONFLICT DO NOTHING",
            desde, hasta, iv, precio, list(SIMBOLOS))


__all__ = ["AJUSTES", "BTC", "ETH", "HORA", "M5", "SIMBOLOS", "SOL", "TABLAS", "Pool", "Proveedor", "arregla", "en_punto", "mercado",
           "siembra_velas"]
