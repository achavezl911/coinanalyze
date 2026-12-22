"""Apoyo de las pruebas de L62: un esquema desechable, un proveedor de mentira detras del cliente REAL y la captura."""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

import scripts.recupera_huecos as R
from app.coinalyze import CoinalyzeClient
from app.data_gaps import record_data_gap

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
BTC, ETH, SOL = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"
P5 = timedelta(minutes=5)
S = timedelta(seconds=1)
OI, PREVISTO, FUNDING = "open-interest-history", "predicted-funding-rate-history", "funding-rate-history"


def dsn() -> str:
    d = os.environ.get("TEST_DATABASE_URL")
    if not d:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return d


async def conecta(esquema: str) -> asyncpg.Connection:
    return await asyncpg.connect(dsn(), server_settings={"search_path": f'"{esquema}", public', "timezone": "UTC"})


@asynccontextmanager
async def esquema_nuevo():
    """(conexion, nombre) sobre un esquema propio con sql/schema.sql; se borra al salir."""
    nombre = f"l62_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(dsn())
    await conn.execute(f'CREATE SCHEMA "{nombre}"')
    await conn.execute(f'SET search_path TO "{nombre}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    for s in (BTC, ETH, SOL):
        await conn.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", s[:3])
        await conn.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,$2) ON CONFLICT DO NOTHING", s, s[:3])
    try:
        yield conn, nombre
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await conn.close()


class Proveedor:
    """Sirve una fila por bucket en [from, to), con el cliente real delante. `salta`: buckets que no publica; `nulas`: los
    manda como null; `mudos`: endpoints que contestan vacio; `caidos`: endpoints que dan 404; `corta`: a partir de ahi,
    nada. Cada conjunto lleva instantes o (endpoint, instante). Apunta lo que se le pide."""

    def __init__(self, *, valor=1000.0, salta=(), nulas=(), mudos=(), caidos=(), corta=None):
        self.valor, self.salta, self.nulas = valor, set(salta), set(nulas)
        self.mudos, self.caidos, self.corta = set(mudos), set(caidos), corta
        self.pedidas: list[tuple[str, str, datetime, datetime]] = []
        self.unidades: list[tuple[str, str | None]] = []
        real = CoinalyzeClient.__new__(CoinalyzeClient)

        async def adquirir(_unidades):
            return None

        real._limiter = SimpleNamespace(acquire=adquirir)
        real._client = SimpleNamespace(get=self._sirve)
        self.history = real.history

    def _fila(self, endpoint: str, t: datetime):
        if t in self.nulas or (endpoint, t) in self.nulas:
            return None
        v = self.valor(endpoint, t) if callable(self.valor) else self.valor
        if endpoint == "long-short-ratio-history":
            return {"t": int(t.timestamp()), "l": 50, "s": 50, "r": 1}
        if endpoint == "liquidation-history":
            return {"t": int(t.timestamp()), "l": 0, "s": 0}
        return {"t": int(t.timestamp()), "o": v, "h": v, "l": v, "c": v, "v": 2, "bv": 1, "tx": 2, "btx": 1}

    async def _sirve(self, ruta: str, params: dict):
        endpoint = ruta.lstrip("/")
        ini, fin = (datetime.fromtimestamp(params[k], UTC) for k in ("from", "to"))
        paso = {"1min": P5 / 5, "5min": P5}[params["interval"]]
        self.unidades.append((endpoint, params.get("convert_to_usd")))
        cuerpo = []
        for simbolo in params["symbols"].split(","):
            self.pedidas.append((endpoint, simbolo, ini, fin))
            filas, t = [], R._techo(ini, paso)
            while t < fin and endpoint not in self.mudos and (self.corta is None or t < self.corta):
                if t not in self.salta and (endpoint, t) not in self.salta:
                    filas.append(self._fila(endpoint, t))
                t += paso
            cuerpo.append({"symbol": simbolo, "history": filas})
        if endpoint in self.caidos:
            return SimpleNamespace(status_code=404, text="caida de mentira")
        return SimpleNamespace(status_code=200, json=lambda: cuerpo)


async def hueco(conn, ini: datetime, fin: datetime | None = None, *, feed: str = "open_interest_5min", symbol: str = BTC,
                exchange: str = "binance", granularity: str = "5min", cadencia: timedelta = P5, fuente: str = "prueba") -> int:
    return await record_data_gap(
        conn, feed=feed, feed_class="cadence", exchange=exchange, market="perpetual", symbol=symbol,
        granularity=granularity, start=ini, end=fin or ini + cadencia, evidence_type="missing_interval",
        detection_reason="prueba", detection_source=fuente, expected_cadence=cadencia)


async def corre(conn, cliente, ahora: datetime, *, permitidos=(BTC,), **k) -> dict:
    return await R.recupera(conn, cliente, ahora=ahora, permitidos=frozenset(permitidos), **k)


async def fila(conn, gid: int) -> dict:
    return dict(await conn.fetchrow("SELECT * FROM data_gap WHERE id=$1", gid))


async def foto(conn, *tablas: str) -> dict:
    """Todas las filas de las tablas, con sus marcas de tiempo: para «no cambio nada»."""
    return {t: await conn.fetchval(f"SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY to_jsonb(x)::text), '[]')::text FROM {t} x")
            for t in tablas}
