"""CAP-9 · 2: toda liquidacion oida queda escrita o declarada, tambien al parar, sin repetir ninguna. Con PostgreSQL de verdad."""

from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
from cap9_util import Base, Corte

from app import scalp_collector as sc

BTC, ETH = sc.PAIR_SYMBOL_MAP["BTCUSDT"], sc.PAIR_SYMBOL_MAP["ETHUSDT"]


@pytest.fixture(autouse=True)
def _limpio(monkeypatch):
    monkeypatch.setattr(sc, "LIQ_QUEUE", asyncio.Queue(maxsize=5000))
    for nombre, vacio in (("LIQ_BUFFER", list), ("LIQ_GAP_PENDING", set), ("LIQ_ILEGIBLES", set), ("LIQ_LOSS_PENDING", dict)):
        monkeypatch.setattr(sc, nombre, vacio())
    monkeypatch.setattr(sc, "fenced_transaction", lambda conn, _own: conn.transaction())


def _liqs(n: int, atras: float = 60.0) -> list[tuple]:
    t = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=atras)
    return [(t + timedelta(milliseconds=i), ETH if i % 3 == 0 else BTC, "bybit" if i % 2 else "binance", "long", 100.0, 10.0, 10.0, f"x:{i}", None)
            for i in range(n)]


async def _cuenta(c) -> tuple[int, list]:
    return (await c.fetchval("SELECT count(*) FROM liquidations_realtime"),
            [tuple(f) for f in await c.fetch("SELECT symbol, exchange, start_ts, end_ts, evidence_type, detection_reason FROM data_gap "
                                             "WHERE feed='liquidations' ORDER BY 1, 2, 3")])


@pytest.mark.parametrize("n", [0, 1, 300, 5000, 5100])
async def test_la_parada_escribe_todo_lo_pendiente(n):
    """5.100: la cola llena y un lote a medias. Sin nada pendiente ni se abre una conexion."""
    async with Base() as base:
        pool = await base.pool()
        filas = _liqs(n)
        sc.LIQ_BUFFER.extend(filas[:max(0, n - 5000)])
        for f in filas[max(0, n - 5000):]:
            sc.LIQ_QUEUE.put_nowait(f)
        t = time.monotonic()
        assert await sc.drenar_liquidaciones(pool if n else None) == n
        assert time.monotonic() - t < (sc.LIQ_PARADA_S if n else 0.05)
        assert await _cuenta(base.conn) == (n, []) and not sc.LIQ_BUFFER and sc.LIQ_QUEUE.empty()
        await pool.close()


@pytest.mark.parametrize("salta", [0, 1])
@pytest.mark.parametrize("como", ["antes", "despues"])
async def test_un_commit_cortado_ni_pierde_ni_repite(como, salta):
    async with Base() as base, Corte() as cable:
        pool = await cable.pool(base)
        for f in _liqs(2500):
            sc.LIQ_QUEUE.put_nowait(f)
        cable.arma(como, salta)
        assert await sc.drenar_liquidaciones(pool) == 2500 and cable.cortados == 1
        assert await _cuenta(base.conn) == (2500, [])
        await pool.close()


async def test_con_la_tabla_cerrada_mas_del_plazo_se_declara_de_la_primera_a_la_ultima(monkeypatch):
    monkeypatch.setattr(sc, "LIQ_PARADA_S", 1.5)
    async with Base() as base:
        pool = await base.pool()
        otra = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        await otra.execute(f'SET search_path TO "{base.esquema}", public')
        tr = otra.transaction()
        await tr.start()
        await otra.execute("LOCK TABLE liquidations_realtime IN ACCESS EXCLUSIVE MODE")
        filas = _liqs(300)
        for f in filas:
            sc.LIQ_QUEUE.put_nowait(f)
        t = time.monotonic()
        assert await sc.drenar_liquidaciones(pool) == 0
        assert time.monotonic() - t < 4
        await tr.rollback()
        n, huecos = await _cuenta(base.conn)
        assert n == 0 and [h[:2] for h in huecos] == sorted({(f[1], f[2]) for f in filas})
        for s, e, desde, hasta, evidencia, motivo in huecos:
            suyas = [f[0] for f in filas if f[1:3] == (s, e)]
            assert (desde, hasta) == (min(suyas), max(suyas) + timedelta(microseconds=1))
            assert evidencia == "collector_outage" and "when the collector stopped" in motivo
        await otra.close()
        await pool.close()


async def test_sin_base_no_se_calla(monkeypatch, caplog):
    monkeypatch.setattr(sc, "LIQ_PARADA_S", 0.5)

    class Muerta:
        def acquire(self):
            raise ConnectionRefusedError

    for f in _liqs(3):
        sc.LIQ_QUEUE.put_nowait(f)
    with pytest.raises(ConnectionRefusedError):
        await sc.drenar_liquidaciones(Muerta())
    assert "liquidation_stop_lost n=3" in caplog.text


async def test_el_lote_a_medias_sobrevive_a_la_cancelacion():
    """La tarea se corta con el INSERT esperando, o con su COMMIT ya confirmado y sin respuesta: el lote sigue en LIQ_BUFFER."""
    async with Base() as base, Corte() as cable:
        pool = await cable.pool(base)
        cable.arma("colgado")
        for f in _liqs(10):
            sc.LIQ_QUEUE.put_nowait(f)
        t = asyncio.create_task(sc.flush_liquidations(pool))
        await asyncio.wait_for(cable.visto.wait(), 10)
        t.cancel()
        await asyncio.sleep(0.2)
        cable.suelta.set()
        await asyncio.wait_for(asyncio.gather(t, return_exceptions=True), 10)
        assert len(sc.LIQ_BUFFER) == 10
        await sc.drenar_liquidaciones(pool)
        assert await _cuenta(base.conn) == (10, [])
        await asyncio.wait_for(pool.close(), 10)


async def test_las_que_no_cupieron_en_la_cola_se_declaran_aunque_el_proceso_pare():
    """monitor() las declara cada 30 s: las de la ultima media vuelta se iban con el proceso."""
    async with Base() as base:
        pool = await base.pool()
        for f in _liqs(5002):
            await sc.safe_liq_put(f)
        assert len(sc.LIQ_GAP_PENDING) == 2
        assert await sc.drenar_liquidaciones(pool) == 5000
        n, huecos = await _cuenta(base.conn)
        assert n == 5000 and [h[4] for h in huecos] == ["queue_full"] * 2 and not sc.LIQ_GAP_PENDING
        await pool.close()


def _binance(**o) -> dict:
    t = int(time.time() * 1000)
    base = {"s": "BTCUSDT", "S": "SELL", "o": "LIMIT", "f": "IOC", "q": "0.014", "p": "81000", "ap": "81010", "X": "FILLED", "T": t}
    return {"stream": "btcusdt@forceOrder", "data": {"e": "forceOrder", "E": t, "s": "BTCUSDT", "o": {**base, **o}}}


def _bybit(**x) -> dict:
    t = int(time.time() * 1000)
    return {"topic": "allLiquidation.BTCUSDT", "type": "snapshot", "ts": t,
            "data": [{"T": t, "s": "BTCUSDT", "S": "Sell", "v": "0.2", "p": "81000", **x}, {"T": t, "s": "BTCUSDT", "S": "Buy", "v": "0.1", "p": "81001"}]}


MALAS = {"sin_precio": {"p": "", "ap": ""}, "cantidad_rota": {"q": "x", "v": "x"}, "tarde": {"T": -121_000}, "sin_fecha": {"T": "ayer"}}


@pytest.mark.parametrize("caso", MALAS)
@pytest.mark.parametrize("exchange", ["binance", "bybit"])
async def test_la_que_no_se_puede_guardar_se_declara_en_su_segundo(exchange, caso):
    """Sospecha 1 de la revision, probada: se tiraba sin contarla ni declararla. Las otras del mismo mensaje entran."""
    campos = dict(MALAS[caso])
    ahora = int(time.time() * 1000)
    if isinstance(campos.get("T"), int):
        campos["T"] += ahora
    await (sc.handle_binance(_binance(**campos)) if exchange == "binance" else sc.handle_bybit(_bybit(**campos)))
    assert sc.LIQ_QUEUE.qsize() == (0 if exchange == "binance" else 1)
    async with Base() as base:
        await sc.persist_liquidation_health_snapshot(base.conn)
        _, huecos = await _cuenta(base.conn)
        salud = await base.conn.fetchval("SELECT count(*) FROM market_feed_health WHERE feed='liquidations' AND last_loss_at IS NOT NULL")
    (s, e, desde, hasta, evidencia, _), = huecos
    assert (s, e, evidencia, hasta - desde) == (BTC, exchange, "source_failure", timedelta(seconds=1)) and not sc.LIQ_GAP_PENDING
    suya = ahora / 1000 - (121 if caso == "tarde" else 0)
    assert abs(desde.timestamp() - suya) <= 2 and salud == 0


async def test_un_lado_que_no_se_entiende_tambien_se_declara_y_lo_que_no_quita_nada_no():
    await sc.handle_bybit(_bybit(S="Hold"))
    assert len(sc.LIQ_GAP_PENDING) == 1
    sc.LIQ_GAP_PENDING.clear()
    await sc.handle_binance(_binance(q="0"))
    await sc.handle_binance(_binance(T=int(time.time() * 1000) - 119_000))  # el borde: aun se admite
    assert not sc.LIQ_GAP_PENDING and sc.LIQ_QUEUE.qsize() == 2  # la otra de Bybit y esta


async def test_mil_ilegibles_del_mismo_segundo_son_una_fila_por_moneda():
    m = _binance(q="x")
    for _ in range(1000):
        await sc.handle_binance(m)
    assert len(sc.LIQ_GAP_PENDING) == len(sc.LIQ_ILEGIBLES) == 1
