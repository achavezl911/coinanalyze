"""T14a · Release de cada latido, incluida la convivencia con el código anterior."""

import importlib.util
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import asyncpg
import orjson
import pytest
from conftest import _borra, _con_base, _copia

from app import api, db
from app.rutas import operacion as rutas_operacion

RAIZ = Path(__file__).resolve().parents[1]
SHA = "ab" * 20
VIEJO = "INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES ($1,now(),'ok',NULL)"


@pytest.fixture
async def base(plantilla_sql_ascii):
    dsn, plantilla = plantilla_sql_ascii
    nombre = f"latido_{uuid4().hex[:10]}"
    await _copia(dsn, plantilla, nombre)
    try:
        async with asyncpg.create_pool(_con_base(dsn, nombre), min_size=1) as pool:
            yield pool
    finally:
        await _borra(dsn, nombre)


async def test_esquema_dos_veces_y_limites(base):
    # La plantilla ya lleva la primera aplicación.
    assert await base.fetchval("SHOW server_encoding") == "SQL_ASCII"
    await base.execute((RAIZ / "sql/schema.sql").read_text())
    columna = await base.fetchrow("""
        SELECT data_type, is_nullable FROM information_schema.columns
        WHERE table_schema='public' AND table_name='pipeline_heartbeat' AND column_name='release'
    """)
    assert columna and tuple(columna) == ("text", "YES")
    await base.execute(VIEJO, "ws")
    for n in (1, 64):
        assert await base.execute("UPDATE pipeline_heartbeat SET release=$1", "a" * n) == "UPDATE 1"
    for n in (0, 65):
        with pytest.raises(asyncpg.CheckViolationError):
            await base.execute("UPDATE pipeline_heartbeat SET release=$1", "a" * n)


async def test_insert_anterior_deja_release_nulo(base):
    assert await base.execute(VIEJO, "daily") == "INSERT 0 1"
    fila = await base.fetchrow("SELECT * FROM pipeline_heartbeat WHERE service='daily'")
    assert "release" in fila and fila["release"] is None


def _copia_db(destino):
    (destino / "app").mkdir(parents=True)
    shutil.copy(db.__file__, destino / "app/db.py")
    return destino


def _importa(ruta, monkeypatch):
    spec = importlib.util.spec_from_file_location("db_prueba", ruta / "app/db.py")
    modulo = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, modulo)
    spec.loader.exec_module(modulo)
    return modulo


def test_release_se_fija_al_importar_por_current(tmp_path, monkeypatch):
    current = tmp_path / "current"
    current.symlink_to(_copia_db(tmp_path / "releases" / SHA))
    primero = _importa(current, monkeypatch)
    assert primero.RELEASE == SHA
    current.unlink()
    current.symlink_to(_copia_db(tmp_path / "releases" / ("c" * 40)))
    assert _importa(current, monkeypatch).RELEASE == "c" * 40
    assert primero.RELEASE == SHA


def test_release_fuera_de_releases(tmp_path, monkeypatch):
    assert _importa(_copia_db(tmp_path), monkeypatch).RELEASE == "desconocido"


@pytest.mark.parametrize("viejas", [False, True])
async def test_release_en_latidos_y_agregados(base, monkeypatch, viejas):
    servicios = {"daily", "ingest", "ingest:ohlcv_1m", "ws", "ws:0/1"}
    monkeypatch.setattr(db, "RELEASE", SHA, raising=False)
    async with base.acquire() as conn:
        if viejas:
            await conn.executemany(VIEJO, [(s,) for s in servicios])
        await db.heartbeat(conn, "daily")
        await db.heartbeat_component(conn, "ingest", "ohlcv_1m", {"ohlcv_1m": 180})
        await db.heartbeat_shard(conn, "ws", 0, 1)
        filas = await conn.fetch("SELECT * FROM pipeline_heartbeat")
        assert {r["service"]: r.get("release") for r in filas} == dict.fromkeys(servicios, SHA)


async def test_healthz_publica_release_y_null(base, monkeypatch):
    monkeypatch.setattr(api.app.state, "pool", base, raising=False)
    monkeypatch.setattr(db, "RELEASE", SHA, raising=False)
    await base.execute(VIEJO, "daily")
    salud = await rutas_operacion.health(SimpleNamespace(app=api.app))
    assert salud["releases"] == {SHA: ["api"], "sin_release": ["daily"]}
    assert all("release" not in row for row in salud["services"])


async def test_healthz_14_servicios(monkeypatch):
    servicios = [
        "api", "daily", "ingest", "ingest:liquidations_history", "ingest:metrics_5m",
        "ingest:ohlcv_1m", "libro", "orderflow", "scalp", "scalp:0/1", "ws",
        "ws-binance:0/1", "ws-bybit:0/1", "ws:0/1",
    ]
    otro = "cd" * 20
    filas = [
        dict(service=s, updated_at="2026-12-13T12:00:00Z", status="ok", detail=None, lag_seconds=1.0)
        for s in servicios
    ]

    async def consulta(sql):
        if "pipeline_heartbeat" not in sql:
            return []
        if "release" not in sql:
            return filas
        return [dict(row, release=SHA if i < 7 else otro) for i, row in enumerate(filas)]

    pool = MagicMock()
    conn = pool.acquire.return_value.__aenter__.return_value
    conn.fetch = consulta
    conn.fetchval = AsyncMock(return_value=1)
    monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
    latido = AsyncMock()  # PR 27: el parche tiene que caer donde vive la ruta (si no, health() late de verdad)
    monkeypatch.setattr(rutas_operacion, "heartbeat", latido)
    monkeypatch.setattr(rutas_operacion, "db_identity", lambda: None)
    monkeypatch.setattr(rutas_operacion, "SETTINGS", MagicMock(SYMBOLS=()))
    salud = await rutas_operacion.health(SimpleNamespace(app=api.app))
    latido.assert_awaited_once()
    # Mismas filas en origin/main (d6ac279), sin símbolos ni identidad de base.
    bytes_main = 2097
    assert len(orjson.dumps(salud)) <= bytes_main + 400
    assert len(orjson.dumps({k: v for k, v in salud.items() if k != "releases"})) == bytes_main
    assert salud["services"] == filas
    assert salud["releases"] == {SHA: servicios[:7], otro: servicios[7:]}
