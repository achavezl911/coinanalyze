"""L34 · cuatro lecturas de app/rutas/series.py que contaban mal (Z4-08, Z4-09, Z4-17, Z4-19).

Contra Postgres de verdad y con el esquema del repo: se llama a la ruta, no se copia su SELECT.
"""

from __future__ import annotations

import os
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app.rutas import series

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
PERP, ACTIVO = "BTCUSDT_PERP.A", "BTC"
MIN = timedelta(minutes=1)
T = datetime(2026, 12, 10, 12, tzinfo=UTC)


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"l34_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn)
    await c.execute(f'CREATE SCHEMA "{esquema}"')
    await c.execute(f'SET search_path TO "{esquema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(SCHEMA_SQL)
    await c.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", ACTIVO)
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE')
        await c.close()


def peticion(conn):
    class Prestada:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *_exc):
            return False

    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=Prestada))))


async def hueco(conn, feed, exchange, market, symbol, desde, hasta):
    await conn.execute(
        "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,"
        "evidence_type,detection_reason,detection_source)"
        " VALUES($1,'cadence',$2,$3,$4,'1min',$5,$6,interval '1 minute','missing_interval','prueba','prueba')",
        feed, exchange, market, symbol, desde, hasta,
    )


# --- Z4-08 · /api/cvd/divergence -------------------------------------------------------------------------------------
# 1000 USD por minuto en cada pata, de 11:50 a 13:01: con limit=12 y 5min se sirven 12:00..12:55 (60 minutos); los
# dos cubos de delante quedan fuera por el limite y el de 13:00 todavia no ha cerrado.
MINUTOS = range(-10, 62)
FUT = ("cvd_fut", "cvd_diff")
SPOT = ("cvd_spot", "cvd_diff")


async def futuro(conn, minutos):
    await conn.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
        " VALUES($1,$2,'1min',1000,1000,1000,1000,1,1,1,1)"
        " ON CONFLICT (symbol,interval,ts) DO UPDATE SET close=EXCLUDED.close",
        [(T + m * MIN, PERP) for m in minutos],
    )


async def contado(conn, minutos, compra=0.0, venta=0.0):
    """Un minuto combinado de contado: 1000 USD al por menor mas lo que se pida en operaciones grandes."""
    await conn.executemany(
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
        "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)"
        " VALUES($1,$2,'combined',2,'1min',1000+$3::float8,$4,$3,$4,0,0,1000,0,10,60)"
        " ON CONFLICT (symbol,exchange,interval,ts) DO UPDATE SET buy_vol_usd=EXCLUDED.buy_vol_usd,"
        "sell_vol_usd=EXCLUDED.sell_vol_usd,inst_buy_usd=EXCLUDED.inst_buy_usd,inst_sell_usd=EXCLUDED.inst_sell_usd",
        [(T + m * MIN, ACTIVO, compra, venta) for m in minutos],
    )


async def divergencia(conn, interval="5min", limit=12):
    return await series.cvd_divergence(peticion(conn), ACTIVO, interval, limit)


async def quita(conn, tabla, *minutos):
    n = await conn.execute(f"DELETE FROM {tabla} WHERE ts = ANY($1)", [T + m * MIN for m in minutos])
    assert n == f"DELETE {len(minutos)}", "la adulteracion tiene que haber ocurrido"


def cuentas(respuesta):
    v = respuesta["coverage"]["served_window"]
    return {k: (p["expected_buckets"], p["observed_buckets"]) for k, p in v["sources"].items()}, v["complete"]


async def test_divergencia_con_todo_presente_es_la_de_siempre(conn) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    r = await divergencia(conn)
    assert r["rows"] == [
        {"bucket": T + 5 * i * MIN, "cvd_fut": 5000.0 * (i + 1), "cvd_spot": 5000.0 * (i + 1), "cvd_diff": 0.0}
        for i in range(12)
    ]
    # Minutos nativos, no cubos de 5 min: 60 por pata.
    assert cuentas(r) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 60)}, True)
    assert r["coverage"]["served_window"]["expected_buckets"] == 120
    assert set(r) == {"symbol", "interval", "rows", "coverage"}


@pytest.mark.parametrize("minuto", [0, 32, 59], ids=["primero", "interior", "ultimo"])
@pytest.mark.parametrize("patas", [("fut",), ("spot",), ("fut", "spot")], ids=["futuros", "contado", "las-dos"])
async def test_divergencia_con_un_minuto_ausente(conn, patas, minuto) -> None:
    """Desde el cubo del minuto ausente hasta el final no se sabe el acumulado; la otra pata sigue sirviendose."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    entero = (await divergencia(conn))["rows"]
    nulas = set()
    if "fut" in patas:
        await quita(conn, "ohlcv", minuto)
        nulas |= set(FUT)
    if "spot" in patas:
        await quita(conn, "spot_trades_agg", minuto)
        nulas |= set(SPOT)
    r = await divergencia(conn)
    roto = minuto // 5
    assert r["rows"][:roto] == entero[:roto]
    assert r["rows"][roto:] == [{k: None if k in nulas else v for k, v in f.items()} for f in entero[roto:]]
    assert cuentas(r) == (
        {"ohlcv_1min": (60, 60 - ("fut" in patas)), "spot_trades": (60, 60 - ("spot" in patas))}, False,
    )


@pytest.mark.parametrize("pata", ["fut", "spot"])
async def test_divergencia_da_lo_mismo_con_y_sin_fila_en_data_gap(conn, pata) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    identidad = {"fut": ("ohlcv_1min", "binance", "perpetual", PERP),
                 "spot": ("spot_trades", "combined", "spot", ACTIVO)}[pata]
    async with conn.transaction():
        await quita(conn, {"fut": "ohlcv", "spot": "spot_trades_agg"}[pata], 32)
        sin_declarar = await divergencia(conn)
        await hueco(conn, *identidad, T + 32 * MIN, T + 33 * MIN)
        declarado = await divergencia(conn)
        assert sin_declarar == declarado
        await conn.execute("DELETE FROM data_gap")
        await futuro(conn, [32])
        await contado(conn, [32])
        # El enmascarado de referencia: el de un hueco declarado con los minutos en la tabla.
        await hueco(conn, *identidad, T + 32 * MIN, T + 33 * MIN)
        assert (await divergencia(conn))["rows"] == sin_declarar["rows"]


async def test_divergencia_borde_de_la_ventana(conn) -> None:
    """Un minuto a cada lado: el 11:59 queda fuera de lo servido y no anula nada; el 12:00 lo anula todo."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    entero = await divergencia(conn)
    await quita(conn, "spot_trades_agg", -1)
    assert await divergencia(conn) == entero
    # El 13:00 tampoco: su cubo no se sirve.
    await quita(conn, "spot_trades_agg", 60)
    assert await divergencia(conn) == entero
    await quita(conn, "spot_trades_agg", 0)
    assert all(f["cvd_spot"] is None and f["cvd_diff"] is None for f in (await divergencia(conn))["rows"])


async def test_divergencia_la_cola_que_no_ha_llegado_no_es_un_hueco(conn) -> None:
    """Si a la pata lenta le falta el final, el cubo no se sirve (complete_until): ni null ni minuto ausente."""
    await futuro(conn, MINUTOS)
    await contado(conn, range(-10, 59))
    r = await divergencia(conn)
    assert [r["rows"][0]["bucket"], r["rows"][-1]["bucket"]] == [T - 5 * MIN, T + 50 * MIN]
    assert r["rows"][-1]["cvd_diff"] == 0 and r["coverage"]["served_window"]["complete"] is True


async def test_divergencia_tarde_repetido_y_desordenado(conn) -> None:
    desorden = list(MINUTOS)
    random.Random(34).shuffle(desorden)
    await futuro(conn, desorden)
    await contado(conn, desorden)
    entero = await divergencia(conn)
    assert entero["coverage"]["served_window"]["complete"] is True and entero["rows"][-1]["cvd_spot"] == 60000
    await quita(conn, "spot_trades_agg", 32)
    assert (await divergencia(conn))["rows"][-1]["cvd_diff"] is None
    await contado(conn, [32])  # llega tarde: la serie vuelve entera
    assert await divergencia(conn) == entero
    await contado(conn, [32, 32, 33])  # repetido: ni suma dos veces ni tapa el que falta
    assert await divergencia(conn) == entero
    await quita(conn, "spot_trades_agg", 40)
    await contado(conn, [32, 33])
    assert [f["cvd_diff"] is None for f in (await divergencia(conn))["rows"]] == [False] * 8 + [True] * 4


@pytest.mark.parametrize("interval,limit,filas", [("1min", 60, 59), ("3min", 20, 19), ("15min", 4, 4)])
async def test_divergencia_a_otras_escalas(conn, interval, limit, filas) -> None:
    """La cobertura son minutos a cualquier escala; a 1min el minuto ausente ni siquiera tiene fila."""
    await futuro(conn, range(0, 62))
    await contado(conn, range(0, 62))
    await quita(conn, "spot_trades_agg", 0 if interval == "15min" else 30)
    r = await divergencia(conn, interval, limit)
    ventana = r["coverage"]["served_window"]
    esperados = (datetime.fromisoformat(ventana["window_end"])
                 - datetime.fromisoformat(ventana["window_start"])) / MIN
    assert cuentas(r) == ({"ohlcv_1min": (esperados, esperados), "spot_trades": (esperados, esperados - 1)}, False)
    desde = T if interval == "15min" else T + 30 * MIN
    assert all((f["cvd_diff"] is None) == (f["bucket"] >= desde) for f in r["rows"])


async def test_divergencia_cubo_entero_sin_una_pata(conn) -> None:
    """El cubo sin fila en una pata se cae del JOIN: lo que viene detras no puede seguir como si nada."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await quita(conn, "spot_trades_agg", *range(30, 35))
    r = await divergencia(conn, limit=11)
    assert T + 30 * MIN not in [f["bucket"] for f in r["rows"]]
    assert all((f["cvd_spot"] is None) == (f["bucket"] > T + 30 * MIN) for f in r["rows"])
    assert r["rows"][-1]["cvd_fut"] == 60000, "la pata sana acumula tambien el cubo que no llega a ser fila"
    assert cuentas(r) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 55)}, False)


async def test_divergencia_sin_filas(conn) -> None:
    r = await divergencia(conn)
    assert (r["rows"], r["coverage"]) == ([], {"served_window": None, "status": "no_data"})
