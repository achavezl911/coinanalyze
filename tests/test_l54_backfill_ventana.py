"""L54 (Z5-11) · backfill_ohlcv escribe solo dentro de [inicio, fin), devuelva lo que devuelva el proveedor.

upsert_ohlcv es el del ciclo vivo: admite una vela antes del inicio y la que empieza en el final. Una respuesta con las
vecinas les cambiaba el precio, y el recuento de cobertura (que solo mira dentro) no lo decia.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest

from scripts import backfill_ohlcv as relleno

ROOT = Path(__file__).resolve().parents[1]
S = "BTCUSDT_PERP.A"
INICIO = datetime(2026, 10, 10, 9, tzinfo=UTC)
FIN = INICIO + timedelta(minutes=15)
M = timedelta(minutes=1)


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"l54b_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


async def corre(conn, monkeypatch, marcas, interval: str = "5min", inicio=INICIO, fin=FIN, precio: float = 101.0):
    """relleno.run con un proveedor que devuelve velas a `precio` en esas marcas (o la respuesta entera, si es un dict)."""
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    pool.close = AsyncMock()
    respuesta = marcas if isinstance(marcas, dict) else {
        S: [{"t": int(t.timestamp()), "o": precio, "h": precio, "l": precio, "c": precio, "v": 1, "bv": 1} for t in marcas]}
    cliente = MagicMock()
    cliente.return_value.__aenter__.return_value.history = AsyncMock(return_value=respuesta)
    monkeypatch.setattr(relleno, "CoinalyzeClient", cliente)
    monkeypatch.setattr(relleno, "create_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(relleno, "get_settings", lambda: SimpleNamespace(
        COINALYZE_BASE_URL="", API_KEY="", COINALYZE_RATE_LIMIT_UNITS=35))
    (r,) = await relleno.run(interval, inicio, fin, [S])
    return r


async def planta(conn, marcas, interval: str = "5min") -> None:
    await conn.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
        "VALUES ($1,$2,$3,100,100,100,100,1,1,1,1)", [(t, S, interval) for t in marcas])


async def cierres(conn) -> dict[datetime, float]:
    return {r["ts"]: r["close"] for r in await conn.fetch("SELECT ts, close FROM ohlcv ORDER BY ts")}


@pytest.mark.parametrize(("interval", "paso"), [("5min", 5 * M), ("1min", M)])
async def test_las_vecinas_de_los_dos_lados_no_se_tocan(conn, monkeypatch, interval, paso):
    """El borde exacto: `inicio` entra y `fin` no. Y la de un paso antes, que upsert_ohlcv admitia, tampoco."""
    dentro = [INICIO + k * paso for k in range(int((FIN - INICIO) / paso))]
    fuera = [INICIO - 2 * paso, INICIO - paso, FIN, FIN + paso]
    await planta(conn, fuera, interval)
    antes = await conn.fetch("SELECT xmin::text, * FROM ohlcv ORDER BY ts")
    r = await corre(conn, monkeypatch, sorted(dentro + fuera), interval)
    assert await cierres(conn) == dict.fromkeys(fuera, 100) | dict.fromkeys(dentro, 101)
    assert await conn.fetch("SELECT xmin::text, * FROM ohlcv WHERE close = 100 ORDER BY ts") == antes  # ni reescritas igual
    assert (r["devueltas"], r["escritas"], r["almacenados_antes"], r["almacenados_despues"], r["siguen_ausentes"]) == (
        len(dentro) + 4, len(dentro), 0, len(dentro), 0)


async def test_las_vecinas_que_no_teniamos_no_se_crean(conn, monkeypatch):
    r = await corre(conn, monkeypatch, [INICIO - 5 * M, INICIO, FIN])
    assert await cierres(conn) == {INICIO: 101} and r["siguen_ausentes"] == 2


async def test_solo_vecinas_es_no_haber_traido_nada(conn, monkeypatch):
    r = await corre(conn, monkeypatch, [INICIO - 5 * M, FIN])
    assert await cierres(conn) == {} and (r["devueltas"], r["escritas"], r["siguen_ausentes"]) == (2, 0, 3)


async def test_un_inicio_fuera_de_la_rejilla_no_toca_la_vela_que_empezo_antes(conn, monkeypatch):
    """[09:02, 09:12): la de 09:00 empieza antes de lo pedido."""
    await planta(conn, [INICIO])
    await corre(conn, monkeypatch, [INICIO, INICIO + 5 * M, INICIO + 10 * M], inicio=INICIO + 2 * M, fin=INICIO + 12 * M)
    assert await cierres(conn) == {INICIO: 100, INICIO + 5 * M: 101, INICIO + 10 * M: 101}


async def test_desordenadas_y_repetidas_dejan_lo_mismo(conn, monkeypatch):
    marcas = [FIN, INICIO + 10 * M, INICIO - 5 * M, INICIO, INICIO + 5 * M, INICIO]
    await corre(conn, monkeypatch, marcas)
    primera = await cierres(conn)
    r = await corre(conn, monkeypatch, marcas)  # otra corrida igual
    assert await cierres(conn) == primera == {INICIO + 5 * k * M: 101 for k in range(3)}
    assert (r["almacenados_antes"], r["almacenados_despues"]) == (3, 3)


@pytest.mark.parametrize("respuesta", [{}, {S: []}, {"OTRO": [{"t": int(INICIO.timestamp())}]},
                                       {S: [{"o": 1}, {"t": None}, {"t": "x"}, {"t": float("nan")}]}])
async def test_sin_datos_o_sin_marca_legible_no_se_escribe_nada(conn, monkeypatch, respuesta):
    r = await corre(conn, monkeypatch, respuesta)
    assert await cierres(conn) == {} and (r["escritas"], r["siguen_ausentes"]) == (0, 3)
