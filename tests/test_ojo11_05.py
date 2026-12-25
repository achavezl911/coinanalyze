"""OJO11-05 · /metrics promete los contadores de perdida del colector de scalp, pero los lee de un detalle cortado a 500 caracteres.

monitor() de verdad (una vuelta) escribe el latido en Postgres y la ruta de verdad lo lee; solo se plantan los contadores y los retrasos."""
# ruff: noqa: F811 - las fixtures de ojo11_base se piden por su nombre
import asyncio
import re
import time
from types import SimpleNamespace

import asyncpg
import pytest
from ojo11_base import base, dsn  # noqa: F401 (las fixtures)

from app import scalp_collector as sc
from app.rutas import operacion

CONTADORES = {"LIQ_DROPPED": ("liquidations_dropped", 3), "TRADESTORE_DROPPED_BUCKETS": ("tradestore_dropped_buckets", 1234),
              "TRADESTORE_DROPPED_TRADES": ("tradestore_dropped_trades", 98765), "BINANCE_BOOK_STALE_TOTAL": ("binance_book_stale", 41),
              "BINANCE_BOOK_RECONNECT_TOTAL": ("binance_book_reconnect", 17)}


class Una(Exception):
    """fin de la primera vuelta de monitor()"""


async def publica(monkeypatch, dsn, simbolos, retraso):
    ahora = time.monotonic()
    pares = [(s, e) for s in simbolos for e in ("binance", "bybit")]
    monkeypatch.setattr(sc, "ACTIVE_SYMBOLS", list(simbolos))
    monkeypatch.setattr(sc, "LAST_TRADE_EVENT", {p: ahora - retraso for p in pares})
    monkeypatch.setattr(sc, "LAST_FLUSH", {k: ahora - retraso for k in sc.LAST_FLUSH})
    monkeypatch.setitem(sc.CANAL_MUDO, "ultima", ahora)
    for nombre, (_, valor) in CONTADORES.items():
        monkeypatch.setattr(sc, nombre, valor)

    async def libros():
        return dict.fromkeys(pares, retraso)

    vueltas = iter([None])

    async def duerme(_):
        try:
            next(vueltas)
        except StopIteration:
            raise Una from None

    monkeypatch.setattr(sc.BOOK_STORE, "symbol_exchange_lags", libros)
    monkeypatch.setattr(sc, "asyncio", SimpleNamespace(**{**vars(asyncio), "sleep": duerme}))
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
    try:
        with pytest.raises(Una):
            await sc.monitor(pool)
        detalle = await pool.fetchval("SELECT detail FROM pipeline_heartbeat WHERE service='scalp'")
        r = await operacion.prometheus_metrics(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=pool))))
    finally:
        await pool.close()
    dichos = {}
    for _nombre, (metrica, valor) in CONTADORES.items():
        m = re.search(rf"^coinalyze_scalp_{metrica}_total (\d+)$", r.body.decode(), re.M)
        dichos[metrica] = (int(m[1]) if m else None, valor)
    return detalle, dichos


TRES = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")


async def test_los_contadores_de_perdida_salen_con_las_tres_monedas(monkeypatch, dsn):
    detalle, dichos = await publica(monkeypatch, dsn, TRES, 1)
    malos = {k: v for k, v in dichos.items() if v[0] != v[1]}
    assert not malos, f"detalle de {len(detalle)} caracteres, acaba en «{detalle[-28:]}»; /metrics dice (dicho, verdad): {malos}"


async def test_un_contador_cortado_por_la_mitad_no_sale_como_cifra(monkeypatch, dsn):
    falsos = {}
    for retraso in (1, 11, 101):
        _, dichos = await publica(monkeypatch, dsn, TRES, retraso)
        falsos |= {(retraso, k): v for k, v in dichos.items() if v[0] not in (None, v[1])}
    assert not falsos, f"/metrics da una cifra cortada (retraso, contador): (dicho, verdad) {falsos}"


async def test_control_con_una_moneda_cabe_y_salen_todos(monkeypatch, dsn):
    detalle, dichos = await publica(monkeypatch, dsn, TRES[:1], 1)
    assert len(detalle) < 500 and all(d == v for d, v in dichos.values()), (detalle, dichos)
