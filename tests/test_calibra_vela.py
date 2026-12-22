"""calibrate_signals: el precio de cada horizonte es el de SU vela de 1 min, o ninguno (Z5-10). Las dos tablas son
temporales de la sesion (tapan a las de la base): no escribe nada en ella."""
from __future__ import annotations

import os
from datetime import timedelta

import asyncpg
import pytest
import pytest_asyncio

from scripts.calibrate_signals import fetch_rows, summarize

SIM = "BTCUSDT_PERP.A"
HORIZONTES = {"entry_px": timedelta(0), "px_1h": timedelta(hours=1), "px_4h": timedelta(hours=4), "px_1d": timedelta(days=1)}
S = timedelta(seconds=1)


@pytest_asyncio.fixture
async def db():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        await conn.execute("""
            CREATE TEMP TABLE ohlcv (ts timestamptz, symbol text, interval text, close double precision,
                                     PRIMARY KEY (symbol, interval, ts));
            CREATE TEMP TABLE scalp_signal_snapshot (ts timestamptz, symbol text, state text, confidence text,
                                                     long_score double precision, short_score double precision);
        """)
        yield conn
    finally:
        await conn.close()


async def _hora(db):
    """Una hora en punto de hace dos dias largos: caben los cuatro horizontes."""
    return await db.fetchval("SELECT date_trunc('hour', now()) - interval '50 hours'")


async def _senal(db, ts, state="Long"):
    await db.execute("INSERT INTO scalp_signal_snapshot VALUES ($1,$2,$3,'alta',80,10)", ts, SIM, state)


async def _velas(db, velas, interval="1min", sim=SIM):
    await db.executemany("INSERT INTO ohlcv VALUES ($1,$2,$3,$4)", [(t, sim, interval, p) for t, p in velas])


async def _precios(db):
    return [{k: f[k] for k in HORIZONTES} for f in await fetch_rows(db, 5)]


@pytest.mark.asyncio
async def test_un_hueco_no_convierte_el_retorno_de_4_h_en_el_de_1_h(db):
    t = await _hora(db)
    await _senal(db, t)
    await _velas(db, [(t, 100.0), (t + timedelta(hours=4), 110.0)])
    ret = next(iter(summarize(await fetch_rows(db, 5)).values()))["forward"]
    assert ret["1h"]["n"] == 0 and ret["1d"]["n"] == 0
    assert ret["4h"]["n"] == 1 and ret["4h"]["avg"] == pytest.approx(10)


@pytest.mark.asyncio
@pytest.mark.parametrize("horizonte", HORIZONTES)
@pytest.mark.parametrize("desfase, vale", [(-1, False), (0, True), (59, True), (60, False), (61, False)])
async def test_borde_exacto_de_una_vela(db, horizonte, desfase, vale):
    # la vela abre `desfase` segundos despues del instante buscado: vale de 0 a 59; una entera mas tarde, no
    t = await _hora(db) - desfase * S
    await _senal(db, t)
    await _velas(db, [(t + d + (desfase * S if h == horizonte else timedelta(0)), 100.0 + i)
                      for i, (h, d) in enumerate(HORIZONTES.items())])
    f = (await _precios(db))[0]
    assert f == {h: (100.0 + i if h != horizonte or vale else None) for i, h in enumerate(HORIZONTES)}


@pytest.mark.asyncio
async def test_sin_vela_de_entrada_no_cuenta_ningun_horizonte(db):
    t = await _hora(db)
    await _senal(db, t)
    await _velas(db, [(t + 5 * timedelta(minutes=1), 100.0)] + [(t + d, 110.0) for d in list(HORIZONTES.values())[1:]])
    g = next(iter(summarize(await fetch_rows(db, 5)).values()))["forward"]
    assert {h: v["n"] for h, v in g.items()} == {"1h": 0, "4h": 0, "1d": 0}


@pytest.mark.asyncio
async def test_otro_marco_u_otro_simbolo_no_rellenan_el_hueco(db):
    t = await _hora(db)
    await _senal(db, t)
    await _velas(db, [(t, 50.0)], interval="5min")
    await _velas(db, [(t, 50.0)], sim="ETHUSDT_PERP.A")
    assert (await _precios(db))[0]["entry_px"] is None


@pytest.mark.asyncio
async def test_con_todas_las_velas_es_la_primera_desde_el_instante(db):
    # datos completos y señales a cualquier segundo: el mismo precio que daba la busqueda sin cota
    t = await _hora(db)
    velas = [(t + timedelta(minutes=m), 100.0 + (m * 7919 % 1000) / 10) for m in range(1500)]
    await _velas(db, reversed(velas))                       # el orden de llegada no importa
    senales = [t, t + S, t + 30 * S, t + 59 * S, t + 60 * S, t + 1801 * S]
    for ts in reversed(senales):
        await _senal(db, ts)
    precio = dict(velas)
    esperado = []
    for ts in senales:
        fila = {}
        for h, d in HORIZONTES.items():
            m = -(-(ts + d - t) // timedelta(minutes=1))   # techo al minuto
            fila[h] = precio[t + timedelta(minutes=m)]
        esperado.append(fila)
    assert await _precios(db) == esperado
