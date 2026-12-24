"""L61: lo que las pruebas de la entrega no sujetan. Pasan en 82a58ba7 y cazan los mutantes m1, m4, m13 y m14."""
import asyncio
import signal
from types import SimpleNamespace

import pytest
from base_l61 import BTC, Base, base_propia, con_base, reparto  # noqa: F401
from test_db import _test_settings
from test_l61_reparto_postgres import I2, VENUES, _cubo, _hasta, _late, _toma

from app import db, relevo
from app import scalp_collector as sc
from app import ws_collector as ws
from app.db import acquire_service_lock


def test_a_la_vez_y_sin_fila_previa_entra_uno_y_solo_uno(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        for _ in range(8):
            await b.conn.execute("DELETE FROM service_ownership")
            tomas = await asyncio.gather(
                acquire_service_lock(b.cfg, "ws", 0, 1), acquire_service_lock(b.cfg, "ws", 1, 2), return_exceptions=True)
            duenos = [t for t in tomas if not isinstance(t, BaseException)]
            for d in duenos:
                await d.close()
            assert len(duenos) == 1, tomas
            await asyncio.sleep(0.05)
    con_base(caso)


def test_un_dueno_que_usa_su_sesion_no_vence_por_llevar_mucho_en_marcha(con_base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(db, "ARRIENDO_S", 1.0)

    async def caso(b: Base) -> None:
        viejo = await acquire_service_lock(b.cfg, "ws", 0, 1)
        try:
            for _ in range(8):
                await asyncio.sleep(0.2)
                await viejo.connection.fetchval("SELECT 1")
            with pytest.raises(RuntimeError, match="still active"):
                await acquire_service_lock(b.cfg, "ws", 1, 2)
        finally:
            await viejo.close()
    con_base(caso)


@pytest.mark.parametrize("servicio", ["ws", "scalp"])
def test_cada_venue_cierra_su_hueco_cuando_se_le_oye_a_el(con_base, monkeypatch, reparto, servicio):  # noqa: F811
    """_corre entero, sin red: callados los dos, no se cierra ninguno; oido uno, se cierra el suyo y solo el suyo."""
    monkeypatch.setattr(relevo, "MIRA_CADA_S", 0.02)
    guardia = SimpleNamespace(progreso=lambda: None, intento=lambda *_: None)
    flujo, tabla, symbol = {"ws": (relevo.SPOT, "spot_trades_realtime", "BTC"),
                            "scalp": (relevo.FUTUROS, "futures_trades_realtime", BTC)}[servicio]

    async def calla(*_a, **_k):
        await asyncio.Event().wait()

    async def caso(b: Base) -> None:
        viejo = await _toma(b, 0, 1, servicio)
        ultimo = await b.conn.fetchval("SELECT date_trunc('second', now()) - interval '9 seconds'")
        for venue in VENUES:
            await _cubo(b, tabla, symbol, venue, ultimo)
        await _late(b, servicio, 0, 1)
        await viejo.close()
        await asyncio.sleep(0.2)
        cfg = _test_settings(b.dsn).model_copy(update={"COLLECTOR_SHARD_INDEX": I2, "COLLECTOR_SHARD_COUNT": 2})
        if servicio == "ws":
            oidos = {"binance": 0.0, "bybit": 0.0}
            primero = "binance"
            monkeypatch.setattr(ws, "STORE", ws.BucketStore())
            monkeypatch.setattr(ws, "LAST_EVENT_MONOTONIC", oidos)
            for consumidor in ("binance_consumer", "bybit_consumer"):
                monkeypatch.setattr(ws, consumidor, calla)
            tarea = asyncio.create_task(ws._corre(cfg, guardia))
        else:
            reparto(I2, 2)
            oidos = {(BTC, "binance"): 0.0, (BTC, "bybit"): 0.0}
            primero = (BTC, "binance")
            monkeypatch.setattr(sc, "SETTINGS", cfg)
            monkeypatch.setattr(sc, "LAST_TRADE_EVENT", oidos)
            for bucle in ("binance_loop", "binance_libro_loop", "binance_market_loop", "bybit_loop", "persist_scalp_signals"):
                monkeypatch.setattr(sc, bucle, calla)
            tarea = asyncio.create_task(sc._corre(guardia))

        async def cuenta() -> dict:
            assert not tarea.done(), tarea.exception()
            return {r["exchange"]: r["n"] for r in await b.conn.fetch(
                "SELECT exchange, count(*) AS n FROM data_gap WHERE feed=$1 GROUP BY 1", flujo.feed)}

        async def llega(que: dict) -> None:
            async def mira() -> bool:
                return await cuenta() == que
            await _hasta(mira)

        try:
            await llega({"binance": 1, "bybit": 1})
            await asyncio.sleep(1.0)
            assert await cuenta() == {"binance": 1, "bybit": 1}
            oidos[primero] = 1.0
            await llega({"binance": 2, "bybit": 1})
            await asyncio.sleep(1.0)
            assert await cuenta() == {"binance": 2, "bybit": 1}
        finally:
            signal.raise_signal(signal.SIGTERM)
            await asyncio.wait_for(tarea, 20)
    con_base(caso)
