"""Fase 2 PR 1 · las liquidaciones por evento se conservan 400 dias (C1) y la muerte de una tarea de liquidaciones
no deja el latido «ok» (C5). Sin importar app.liq_canal_mudo: con main estas pruebas caen (C1) o pasan (C5, guarda)
por lo que miden, no por un ImportError.

Base desechable (TEST_DATABASE_URL con sql/schema.sql); cada prueba en su propio esquema, como
tests/test_hueco_liquidaciones_colector.py.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg
import pytest

import app.scalp_collector as scalp
from app.config import Settings

RAIZ = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
HUECOS = ("SELECT exchange, symbol, start_ts, end_ts, evidence_type, detection_source, detection_reason FROM data_gap "
          "WHERE feed='liquidations' ORDER BY exchange, start_ts, symbol")


@pytest.fixture
async def esquema(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"f2pr1_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(dsn)
    await conn.execute(f'CREATE SCHEMA "{nombre}"')
    await conn.execute(f'SET search_path TO "{nombre}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    for s in SIMBOLOS:
        await conn.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", s[:3])
        await conn.execute("INSERT INTO symbols(symbol, base_asset) VALUES($1, $2) ON CONFLICT DO NOTHING", s, s[:3])
    await conn.execute("SELECT ensure_temporal_partitions(now(), 1, 1)")
    monkeypatch.setattr(scalp, "ACTIVE_SYMBOLS", SIMBOLOS)
    monkeypatch.setattr(scalp, "LIQ_FEED_CONNECTED", {"binance": False, "bybit": False})
    monkeypatch.setattr(scalp, "LIQ_HEARTBEAT_BROKEN", {"binance": False, "bybit": False})
    monkeypatch.setattr(scalp, "LIQ_WS", {}, raising=False)
    try:
        yield conn, nombre, dsn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await conn.close()


@pytest.fixture
async def conn(esquema):
    return esquema[0]


def _hora_actual() -> datetime:
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


async def _huecos(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    return [dict(f) for f in await conn.fetch(HUECOS)]


# ---------------------------------------------------------------- C1


def test_c1_la_retencion_por_omision_es_400_y_admite_730() -> None:
    campo = Settings.model_fields["LIQ_REALTIME_RETENTION_DAYS"]
    assert campo.default == 400
    assert Settings(LIQ_REALTIME_RETENTION_DAYS=730).LIQ_REALTIME_RETENTION_DAYS == 730


async def test_c1_con_la_retencion_por_omision_la_poda_no_tira_la_particion_de_hace_31_d(conn, monkeypatch) -> None:
    monkeypatch.setattr(scalp.SETTINGS, "LIQ_REALTIME_RETENTION_DAYS",
                        Settings.model_fields["LIQ_REALTIME_RETENTION_DAYS"].default)
    # el reloj plantado son las edades: la poda corta en statement_timestamp() - retencion
    ahora = await conn.fetchval("SELECT now()")
    edades = {"31d": timedelta(days=31), "401d": timedelta(days=401)}
    for nombre, edad in edades.items():
        await conn.execute("SELECT ensure_temporal_partitions($1, 0, 0)", ahora - edad)
        await conn.execute(
            "INSERT INTO liquidations_realtime(ts, symbol, exchange, side, notional_usd, price, qty, event_id) "
            "VALUES($1, $2, 'binance', 'long', 1000, 100000, 0.01, $3)", ahora - edad, SIMBOLOS[0], nombre)
    await scalp.cleanup_expired_rows(conn)
    quedan = {r["event_id"] for r in await conn.fetch("SELECT event_id FROM liquidations_realtime")}
    p31 = f"liquidations_realtime_p{(ahora - edades['31d']):%Y%m%d}"
    p401 = f"liquidations_realtime_p{(ahora - edades['401d']):%Y%m%d}"
    assert quedan == {"31d"}
    assert await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", p31)
    assert await conn.fetchval("SELECT to_regclass($1) IS NULL", p401)


async def test_c1_el_arranque_dice_la_retencion_efectiva(monkeypatch, caplog) -> None:
    class _Guardia:
        def __init__(self, *a: object, **k: object) -> None: ...
        def arranca(self) -> _Guardia:
            return self
        def cierra(self) -> None: ...

    async def _corre(guardia: object) -> None:
        return None

    monkeypatch.setattr(scalp, "Guardian", _Guardia)
    monkeypatch.setattr(scalp, "_corre", _corre)
    monkeypatch.setattr(scalp.SETTINGS, "LIQ_REALTIME_RETENTION_DAYS", 412)
    with caplog.at_level(logging.INFO, logger=scalp.LOGGER.name):
        await scalp.main()
    assert "liq_realtime_retention_days=412" in [r.getMessage() for r in caplog.records]


# ---------------------------------------------------------------- C5


async def test_c5_una_excepcion_en_la_tarea_de_liquidaciones_deja_el_latido_degradado(monkeypatch) -> None:
    """La tarea no muere: binance_market_loop atrapa la excepcion, pone el feed degradado y reconecta."""
    llamadas: list[tuple[str, str]] = []

    class _Fin(BaseException):
        pass

    class _Conexion:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a: object) -> None:
            return None

        def __aiter__(self):
            return self

        async def __anext__(self) -> str:
            return json.dumps({"stream": "btcusdt@forceOrder", "data": {"e": "forceOrder"}})

    async def _persist(pool: object, exchange: str, status: str, *a: object, **k: object) -> bool:
        llamadas.append((exchange, status))
        if status != "ok":
            raise _Fin
        return True

    async def _rompe(message: dict[str, Any]) -> None:
        raise RuntimeError("plantado")

    monkeypatch.setattr(scalp, "ACTIVE_SYMBOLS", ("BTCUSDT_PERP.A",))
    monkeypatch.setattr(scalp, "LIQ_FEED_CONNECTED", {"binance": False, "bybit": False})
    monkeypatch.setattr(scalp, "LIQ_WS", {}, raising=False)
    monkeypatch.setattr(scalp.websockets, "connect", lambda *a, **k: _Conexion())
    monkeypatch.setattr(scalp, "persist_liquidation_feed_state", _persist)
    monkeypatch.setattr(scalp, "handle_binance", _rompe)
    with pytest.raises(_Fin):
        await scalp.binance_market_loop()
    assert llamadas == [("binance", "ok"), ("binance", "degraded")]
    assert scalp.LIQ_FEED_CONNECTED["binance"] is False
    assert getattr(scalp, "LIQ_WS", {}) == {}


async def test_c5_si_la_tarea_muere_el_proceso_cae_y_el_arranque_declara_el_silencio(conn, monkeypatch) -> None:
    """Lo que escapa del bucle (p. ej. ServiceOwnershipLost) termina el gather: _corre cancela monitor() -que ya no
    refresca el latido- y relanza; systemd (Restart=on-failure) lo arranca y reset_liquidation_feed_health declara."""
    canceladas: list[str] = []

    async def _para_siempre(nombre: str) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            canceladas.append(nombre)
            raise

    async def _muere(*a: object, **k: object) -> None:
        await asyncio.sleep(0)
        raise RuntimeError("tarea de liquidaciones muerta")

    async def _nada(*a: object, **k: object) -> None:
        return None

    class _Cosa:
        async def close(self) -> None: ...

    async def _cosa(*a: object, **k: object) -> _Cosa:
        return _Cosa()

    monkeypatch.setattr(scalp, "acquire_service_lock", _cosa)
    monkeypatch.setattr(scalp, "monitor_service_lock", lambda *a, **k: _para_siempre("lock"))
    monkeypatch.setattr(scalp, "monitor", lambda *a, **k: _para_siempre("monitor"))
    monkeypatch.setattr(scalp, "cleanup", lambda *a, **k: _para_siempre("cleanup"))
    for nombre in ("binance_loop", "bybit_loop", "flush_trades", "flush_books", "flush_liquidations",
                   "persist_scalp_signals"):
        monkeypatch.setattr(scalp, nombre, lambda *a, _n=nombre, **k: _para_siempre(_n))
    monkeypatch.setattr(scalp, "binance_market_loop", _muere)
    monkeypatch.setattr(scalp, "reset_liquidation_feed_health", _nada)
    monkeypatch.setattr(scalp.relevo, "declara", _nada)  # L61: el arranque pregunta a la base si hubo relevo
    monkeypatch.setattr(scalp, "drenar_minutos", _nada)

    class _ConPool(_Cosa):
        @contextlib.asynccontextmanager
        async def acquire(self):
            yield None

    async def _pool(*a: object, **k: object) -> _ConPool:
        return _ConPool()

    monkeypatch.setattr(scalp, "create_pool", _pool)
    with pytest.raises(RuntimeError, match="tarea de liquidaciones muerta"):
        await scalp._corre(object())
    assert "monitor" in canceladas

    # el latido sano quedo atras (monitor ya no lo refresca) y systemd tarda RestartSec=10 + el arranque
    monkeypatch.undo()
    monkeypatch.setattr(scalp, "ACTIVE_SYMBOLS", (SIMBOLOS[0],))
    monkeypatch.setattr(scalp, "LIQ_FEED_CONNECTED", {"binance": False, "bybit": False})
    monkeypatch.setattr(scalp, "LIQ_HEARTBEAT_BROKEN", {"binance": False, "bybit": False})
    await scalp.mark_feed_shard_connected(
        conn, "liquidations", "binance", scalp.SETTINGS.COLLECTOR_SHARD_INDEX,
        scalp.SETTINGS.COLLECTOR_SHARD_COUNT, scalp.LIQUIDATION_HEALTH_SHARDS, "subscription active")
    latido = await conn.fetchval(
        "UPDATE market_feed_health_shard SET updated_at = now() - interval '2 minutes' "
        "WHERE feed='liquidations' AND exchange='binance' RETURNING updated_at")
    await scalp.reset_liquidation_feed_health(conn)
    assert await conn.fetchval(
        "SELECT status FROM market_feed_health_shard WHERE feed='liquidations' AND exchange='binance'") != "ok"
    assert [(f["exchange"], f["start_ts"], f["evidence_type"]) for f in await _huecos(conn)] == \
        [("binance", latido, "collector_outage")]
