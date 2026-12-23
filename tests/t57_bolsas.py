"""T57 · la historia de pagos de las tres bolsas, con el formato y el paginado de cada una.

El sobre y cada fila son los GRABADOS de las bolsas (tests/fixtures/t57_bolsas_20261222.json, recortados): aqui solo se les
cambia la moneda, la hora y la tasa. El orden, de Binance /fapi/v1/fundingRate, de vieja a nueva con startTime/endTime
incluidos; de Bybit /v5/market/funding/history y OKX /api/v5/public/funding-rate-history, de nueva a vieja, y en OKX `after`
no entra y la pagada es realizedRate."""

from __future__ import annotations

import copy
import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import httpx
import pytest

H = timedelta(hours=1)
GRABADAS = json.loads((Path(__file__).parent / "fixtures/t57_bolsas_20261222.json").read_text(encoding="utf-8"))
CASA = {"fapi.binance.com": "binance_usdm", "api.bybit.com": "bybit_linear", "www.okx.com": "okx_swap"}


def ms(ts: datetime) -> int:
    return int(ts.timestamp() * 1000)


def serie(hasta: datetime, n: int, cada: int = 8, tasa: str = "0.0001") -> dict[datetime, str]:
    """n pagos, el ultimo en `hasta`, cada `cada` horas."""
    return {hasta - k * cada * H: tasa for k in range(n)}


def responde(venue: str, activo: str, pagos: dict[datetime, str], q: dict[str, str]):
    filas, sobre = sorted(pagos.items()), copy.deepcopy(GRABADAS["historia"][venue])
    if venue == "binance_usdm":
        a, z, n = int(q["startTime"]), int(q["endTime"]), int(q["limit"])
        return [{**sobre[0], "symbol": f"{activo}USDT", "fundingTime": ms(t) + 5, "fundingRate": x}
                for t, x in filas if a <= ms(t) + 5 <= z][:n]
    if venue == "bybit_linear":
        a, z, n = int(q["startTime"]), int(q["endTime"]), int(q["limit"])
        sobre["result"]["list"] = [{**sobre["result"]["list"][0], "symbol": f"{activo}USDT", "fundingRate": x,
                                    "fundingRateTimestamp": str(ms(t))} for t, x in reversed(filas) if a <= ms(t) <= z][:n]
        return sobre
    sobre["data"] = [{**sobre["data"][0], "instId": f"{activo}-USDT-SWAP", "fundingRate": "0.0099", "realizedRate": x,  # la prevista, otra
                      "fundingTime": str(ms(t))} for t, x in reversed(filas) if ms(t) < int(q["after"])][:int(q["limit"])]
    return sobre


class Bolsas:
    """El transporte: `pagos[venue, activo]` es lo que cada bolsa publica hoy; `cae[venue]`, el estado con el que contesta."""

    def __init__(self) -> None:
        self.pagos: dict[tuple[str, str], dict[datetime, str]] = {}
        self.cae: dict[str, int] = {}
        self.pedidas: list[tuple[str, str, dict[str, str]]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        venue, q = CASA[req.url.host], dict(req.url.params)
        activo = (q.get("symbol") or q["instId"])[:3]
        self.pedidas.append((venue, activo, q))
        if venue in self.cae:
            return httpx.Response(self.cae[venue], headers={"Retry-After": "120"} if self.cae[venue] == 429 else {})
        return httpx.Response(200, json=responde(venue, activo, self.pagos.get((venue, activo), {}), q))

    def cliente(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


async def planta(conn, venue: str, activo: str, pagos: dict[datetime, str], *, horas: int | None = 8,
                 recibido: datetime | None = None) -> None:
    """Pagos ya guardados, sin pasar por la bolsa; recibidos a los 90 s de su hora si no se dice otra."""
    await conn.executemany(
        "INSERT INTO funding_pago(venue, symbol, ts, tasa, intervalo_h, recibido) VALUES ($1,$2,$3,$4,$5,$6)",
        [(venue, activo, t, Decimal(x), horas, recibido or t + timedelta(seconds=90)) for t, x in sorted(pagos.items())])


def en_punto(t: datetime) -> datetime:
    """El ultimo pago de 8 h a esa hora o antes."""
    t = t.astimezone(UTC)
    return t.replace(hour=t.hour // 8 * 8, minute=0, second=0, microsecond=0)


def dsn() -> str:
    valor = os.getenv("TEST_DATABASE_URL")
    if not valor:
        pytest.skip("TEST_DATABASE_URL is required")
    return valor


@asynccontextmanager
async def base_que_se_deshace():
    """Una conexion dentro de una transaccion que siempre se deshace."""
    c = await asyncpg.connect(dsn(), server_settings={"timezone": "UTC"})
    t = c.transaction()
    await t.start()
    try:
        yield c
    finally:
        await t.rollback()
        await c.close()


class Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self, timeout=None):
        yield self.conn
