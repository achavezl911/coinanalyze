"""Contrato 5 de la mesa. El reloj y las velas se fijan antes de llamar a la API."""

import os
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest

from app import api

RUTA = "/api/estructura/cerrada"
DIEZ = datetime(2026, 12, 9, 10, tzinfo=UTC)
MIN = timedelta(minutes=1)
REGLA = {
    "texto": "la tesis sigue viva mientras la ultima vela cerrada no cierre mas alla del SL; "
    "maximos y minimos de las 3 ultimas cerradas",
    "estado": "sin_calibrar",
}


@pytest.fixture
async def mesa(monkeypatch):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("CREATE TEMP TABLE ohlcv (LIKE public.ohlcv INCLUDING ALL)")
        pool = SimpleNamespace(acquire=lambda: nullcontext(conn))
        monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
        ajustes = SimpleNamespace(
            API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=(), SYMBOLS=("BTCUSDT_PERP.A",)
        )
        monkeypatch.setattr(api, "SETTINGS", ajustes)
        reloj = AsyncMock(return_value=DIEZ + 15 * MIN)
        monkeypatch.setattr(api, "resolve_matrix_as_of", reloj)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app),
            base_url="http://localhost",
            headers={"X-Internal-Token": "t"},
        ) as cliente:
            yield conn, cliente, reloj
    finally:
        await conn.close()


async def plantar(conn, intervalo, filas):
    await conn.executemany(
        """INSERT INTO ohlcv (symbol, interval, ts, open, high, low, close, volume, buy_volume, tx, btx)
           VALUES ('BTCUSDT_PERP.A', $1, $2, $3, $4, $5, $6, 1, 0, 1, 0)""",
        [(intervalo, DIEZ + m * MIN, *precios) for m, *precios in filas],
    )


async def leer(cliente, **params):
    respuesta = await cliente.get(RUTA, params={"symbol": "BTC", **params})
    assert respuesta.status_code == 200
    assert respuesta.headers["cache-control"] == "no-store"
    marcos = respuesta.json()["tf"]
    assert set(marcos) == set(params.get("tf", "15m,4h").split(","))
    for marco in marcos.values():
        assert marco["regla"] == REGLA
    return marcos


@pytest.mark.parametrize("falta", [10, 5, 0])
async def test_a_cierre_y_huecos(mesa, falta):
    conn, cliente, reloj = mesa
    await plantar(
        conn,
        "5min",
        [
            (-15, 90, 96, 89, 95),
            (-10, 95, 99, 94, 98),
            (-5, 98, 101, 97, 100),
            (0, 100, 105, 99, 103),
            (5, 103, 120, 93, 107),
            (10, 107, 111, 101, 109),
        ],
    )
    reloj.return_value = DIEZ + 15 * MIN - timedelta(seconds=1)
    antes = (await leer(cliente, tf="15m", n=1))["15m"]
    assert datetime.fromisoformat(antes["cerrada_hasta"]) == DIEZ
    assert antes["edad_s"] == 899
    assert [datetime.fromisoformat(v["ts"]) for v in antes["velas"]] == [DIEZ - 15 * MIN]

    reloj.return_value += timedelta(seconds=1)
    justo = (await leer(cliente, tf="15m,4h", n=3))["15m"]
    assert datetime.fromisoformat(justo["cerrada_hasta"]) == DIEZ + 15 * MIN
    assert justo["edad_s"] == 0
    assert justo["velas"][:1] == antes["velas"]
    ultima = justo["velas"][1]
    assert datetime.fromisoformat(ultima["ts"]) == DIEZ
    assert ultima == {"ts": ultima["ts"], "abre": 100, "max": 120, "min": 93, "cierra": 109}

    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", DIEZ + falta * MIN)
    hueco = (await leer(cliente, tf="15m", n=1))["15m"]
    assert hueco == {**antes, "edad_s": 900}


async def test_b_cuatro_horas(mesa):
    conn, cliente, _ = mesa
    await plantar(
        conn,
        "4hour",
        [(m, p, p + 2, p - 1, p + 1) for p, m in enumerate((-1080, -840, -600, -360, -120), 100)],
    )
    marco = (await leer(cliente, tf="4h", n=3))["4h"]
    assert datetime.fromisoformat(marco["cerrada_hasta"]) == DIEZ - 120 * MIN
    assert marco["edad_s"] == 8100
    assert [datetime.fromisoformat(v["ts"]) for v in marco["velas"]] == [
        DIEZ - m * MIN for m in (840, 600, 360)
    ]
    assert [v["cierra"] for v in marco["velas"]] == [102, 103, 104]


async def test_c_sin_dato_y_parametros(mesa):
    _, cliente, _ = mesa
    for marco in (await leer(cliente, n=20)).values():
        assert marco["velas"] == []
        assert marco["edad_s"] is None and marco["cerrada_hasta"] is None
    for params in ({"symbol": "XYZ"}, {"n": 0}, {"n": 21}, {"tf": "15m,1h"}):
        respuesta = await cliente.get(RUTA, params={"symbol": "BTC", **params})
        assert 400 <= respuesta.status_code < 500
