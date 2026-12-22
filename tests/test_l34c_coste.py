"""L34-C · ninguna ruta de app/rutas/series.py lee mas historia que la que pide su ventana.

Se corre la ruta de verdad y a cada consulta suya se le hace EXPLAIN ANALYZE: se cuentan las filas que salen de cada
tabla, que es lo que crecia con lo guardado. Con plan a medida y con el generico, el que asyncpg usa desde la 6.ª llamada.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app.rutas import series

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
DIAS = 20
# ruta, intervalo, limite, y por tabla cuantas filas caben en lo pedido: los minutos (o cubos de 5 min) de su ventana
CASOS = [
    ("cvd_divergence", "5min", 100, {"ohlcv": 500, "spot_trades_agg": 500}),
    ("cvd_divergence", "1min", 300, {"ohlcv": 300, "spot_trades_agg": 300}),
    ("ohlcv", "5min", 100, {"ohlcv": 500}),
    ("cvd", "5min", 100, {"ohlcv": 500}),
    ("cvd_spot", "5min", 100, {"spot_trades_agg": 500}),
    ("oi", "15min", 100, {"open_interest": 300}),
    ("liquidation_series", "1hour", 100, {"liquidations": 1200}),
    ("whale_delta", "15min", 100, {"spot_trades_agg": 1500}),
]


@pytest.fixture(scope="module")
def historia():
    """Un esquema con DIAS dias de cada serie, dos simbolos mezclados como llegan, y las estadisticas al dia."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"l34c_{uuid.uuid4().hex}"
    serie = f"generate_series(date_trunc('hour', now()) - interval '{DIAS} days', now() - interval '{{0}}', interval '{{0}}') m"
    pares = "(VALUES ('BTCUSDT_PERP.A','BTC'),('ETHUSDT_PERP.A','ETH')) p(perp, activo)"

    async def corre(*ordenes):
        c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
        try:
            for orden in ordenes:
                await c.execute(orden)
        finally:
            await c.close()

    asyncio.run(corre(
        f'CREATE SCHEMA "{nombre}"', f'SET search_path TO "{nombre}", public', SCHEMA_SQL,
        "INSERT INTO market_assets(base_asset) VALUES('BTC'),('ETH') ON CONFLICT DO NOTHING",
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
        f" SELECT m,perp,'1min',1,1,1,1,9,4,1,1 FROM {serie.format('1 minute')}, {pares} ORDER BY 1",
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
        f" SELECT m,perp,'5min',1,1,1,1,9,4,1,1 FROM {serie.format('5 minutes')}, {pares} ORDER BY 1",
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
        "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)"
        " SELECT m,activo,e,CASE e WHEN 'combined' THEN 2 ELSE 1 END,'1min',5,4,0,0,0,0,0,0,1,60"
        f" FROM {serie.format('1 minute')}, {pares}, unnest(ARRAY['binance','bybit','combined']) e ORDER BY 1",
        "INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)"
        f" SELECT m,perp,'5min',1,1,1,1 FROM {serie.format('5 minutes')}, {pares} ORDER BY 1",
        "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq)"
        f" SELECT m,perp,'5min',1,1 FROM {serie.format('5 minutes')}, {pares} ORDER BY 1",
        "ANALYZE ohlcv", "ANALYZE spot_trades_agg", "ANALYZE open_interest", "ANALYZE liquidations",
    ))
    yield dsn, nombre
    asyncio.run(corre(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE'))


class Explica:
    """Una conexion que, por cada consulta de la ruta, apunta las filas que lee de cada tabla y su coste estimado."""

    def __init__(self, conn):
        self.conn, self.leidas, self.coste = conn, {}, 0.0

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)

    async def fetch(self, consulta, *args):
        plan = json.loads(await self.conn.fetchval("EXPLAIN (ANALYZE, FORMAT JSON) " + consulta, *args))[0]["Plan"]
        self.coste = max(self.coste, plan["Total Cost"])
        nodos = [plan]
        while nodos:
            nodo = nodos.pop()
            nodos += nodo.get("Plans", [])
            if "Relation Name" in nodo:
                filas = (nodo["Actual Rows"] + nodo.get("Rows Removed by Filter", 0)) * nodo["Actual Loops"]
                self.leidas[nodo["Relation Name"]] = self.leidas.get(nodo["Relation Name"], 0) + filas
        return await self.conn.fetch(consulta, *args)


@pytest.mark.parametrize("plan", ["force_custom_plan", "force_generic_plan"])
@pytest.mark.parametrize("ruta,intervalo,limite,caben", CASOS, ids=lambda v: v if isinstance(v, str) else "")
async def test_la_ruta_lee_solo_su_ventana(historia, ruta, intervalo, limite, caben, plan) -> None:
    dsn, esquema = historia
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC", "search_path": f"{esquema}, public",
                                                    "plan_cache_mode": plan})
    espia = Explica(c)

    class Prestada:
        async def __aenter__(self):
            return espia

        async def __aexit__(self, *_exc):
            return False

    try:
        peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=Prestada))))
        r = await getattr(series, ruta)(peticion, "BTC", intervalo, limite)
        umbral = float(await c.fetchval("SHOW jit_above_cost"))
    finally:
        await c.close()
    assert len(r["rows"]) == limite
    for tabla, filas in caben.items():
        # cada cubo puede costar ademas una sonda por el indice, y la ventana, unos saltos para fijarla
        assert filas - 65 <= espia.leidas[tabla] <= filas + limite + 65, (tabla, espia.leidas)
    assert espia.coste < umbral, "con este coste el servidor compilaria la consulta (JIT) en cada llamada"
