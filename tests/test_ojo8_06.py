"""OJO-8 · 06: al parar el colector de futuros, las liquidaciones oidas y aun sin escribir se tiran y nadie lo dice.

app/scalp_collector.py _corre(): el `finally` vacia los minutos (drenar_minutos) y nada mas. LIQ_QUEUE y el `buffer` local de
flush_liquidations se van con la cancelacion, y un paro de menos de 90 s no declara ningun hueco de liquidaciones."""

from __future__ import annotations

import asyncio
import os
import signal
import time
from types import SimpleNamespace

import pytest
from ojo8_util import Base

from app import scalp_collector as sc


def _forzada(i: int) -> dict:
    t = int(time.time() * 1000)
    return {"stream": "btcusdt@forceOrder", "data": {"e": "forceOrder", "E": t, "o": {
        "s": "BTCUSDT", "S": "SELL", "o": "LIMIT", "f": "IOC", "q": f"0.{i + 100:03d}", "p": "81000", "ap": "81010", "X": "FILLED", "T": t - 20}}}


@pytest.mark.parametrize("caso", ["control", "tabla_ocupada_un_momento", "rafaga_justo_antes"])
async def test_lo_oido_antes_de_parar_se_escribe_o_se_declara(caso, monkeypatch):
    oidas = 300

    async def quieta(*_a, **_k):
        await asyncio.Event().wait()

    async def nada(*_a, **_k):
        return None

    async with Base() as base:
        c = base.conn
        for s in sc.ACTIVE_SYMBOLS:
            await c.execute("INSERT INTO symbols SELECT (jsonb_populate_record(s, jsonb_build_object('symbol', $1::text))).* FROM symbols s "
                            "ON CONFLICT DO NOTHING", s)
        hay = await c.fetchval("SELECT count(*) FROM symbols WHERE symbol = $1", sc.PAIR_SYMBOL_MAP["BTCUSDT"])
        assert hay == 1
        monkeypatch.setattr(sc, "LIQ_QUEUE", asyncio.Queue(maxsize=sc.LIQ_QUEUE.maxsize))
        monkeypatch.setattr(sc, "acquire_service_lock", lambda *_a: _da(SimpleNamespace(close=nada, generation=1)))
        monkeypatch.setattr(sc, "create_pool", lambda *_a, **_k: base.pool())
        monkeypatch.setattr(sc, "fenced_transaction", lambda conn, _own: conn.transaction())
        monkeypatch.setattr(sc, "owns_global_cleanup", lambda _i: False)
        for n in ("monitor_service_lock", "monitor", "binance_loop", "binance_libro_loop", "bybit_loop", "flush_trades", "flush_books",
                  "persist_scalp_signals"):
            monkeypatch.setattr(sc, n, quieta)
        monkeypatch.setattr(sc, "minutos_enteros", lambda: SimpleNamespace(siempre=quieta))
        monkeypatch.setattr(sc.relevo, "declara", nada)
        monkeypatch.setattr(sc, "reset_liquidation_feed_health", nada)

        async def liquidaciones(*_a):
            await asyncio.sleep(0.3)
            otra = await asyncio.wait_for(_abre(base), 5)
            if caso == "tabla_ocupada_un_momento":  # lo que tiene la retencion o un ALTER: 2 s
                tr = otra.transaction()
                await tr.start()
                await otra.execute("LOCK TABLE liquidations_realtime IN ACCESS EXCLUSIVE MODE")
                asyncio.get_running_loop().call_later(2.0, lambda: asyncio.ensure_future(tr.rollback()))
            for i in range(oidas):
                await sc.handle_binance(_forzada(i))  # el lector de verdad
            if caso == "control":
                await asyncio.sleep(1.5)
            elif caso == "tabla_ocupada_un_momento":
                await asyncio.sleep(0.5)
            os.kill(os.getpid(), signal.SIGTERM)
            await asyncio.Event().wait()

        monkeypatch.setattr(sc, "binance_market_loop", liquidaciones)
        await asyncio.wait_for(sc._corre(None), 40)
        await asyncio.sleep(2.0)
        n = await c.fetchval("SELECT count(*) FROM liquidations_realtime")
        g = await c.fetchval("SELECT count(*) FROM data_gap WHERE feed = 'liquidations'")
    assert n == oidas or g, f"oidas {oidas}, guardadas {n}, huecos declarados {g}, tiradas segun el contador {sc.LIQ_DROPPED}"


async def _da(x):
    return x


async def _abre(base):
    import asyncpg
    k = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    await k.execute(f'SET search_path TO "{base.esquema}", public')
    return k
