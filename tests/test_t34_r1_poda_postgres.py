"""T34 R1 · la poda horaria de opciones_oi caia por lock_timeout al recrear la particion de AYER de spot_trades_realtime.

En 140 (12-10 21:05Z a 12-11 15:07Z) la poda fallo 17 veces de 18 con LockNotAvailableError a los 3 s, dentro de
SELECT ensure_temporal_partitions(): la retencion de 2 h de spot_trades_realtime (daily_agg) tira la particion de ayer
hacia las 02:00Z y cada apply_temporal_retention, con days_before=1, la recreaba con CREATE ... PARTITION OF, que pide
ACCESS EXCLUSIVE sobre una madre que siempre tiene alguien dentro.

(a) sin la de ayer y con una sesion dentro de spot_trades_realtime, la poda de opciones acaba y no la recrea;
(b) apply_temporal_retention de cada tabla gestionada no recrea un dia pasado y si hoy, +1 y +2;
(c) con una sesion dentro de la propia opciones_oi, la poda se aplaza con WARNING y la vuelta siguiente tira lo viejo.
Con el codigo de main, (a) y (c) lanzan LockNotAvailableError.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import opciones_oi as oo
from app.config import get_settings
from app.partitioning import PARTITIONED_TEMPORAL_TABLES, apply_temporal_retention

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def base():
    schema = f"t34_r1_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(_dsn())
    await conn.execute(f'CREATE SCHEMA "{schema}"')
    await conn.execute(f'SET search_path TO "{schema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    try:
        yield conn, schema
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


class _Adquisicion:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    async def __aenter__(self):
        return self._conexion

    async def __aexit__(self, *_exc) -> bool:
        return False


class _Pool:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    def acquire(self) -> _Adquisicion:
        return _Adquisicion(self._conexion)


async def _hoy(conn: asyncpg.Connection) -> date:
    return await conn.fetchval("SELECT (now() AT TIME ZONE 'UTC')::date")


async def _existe(conn: asyncpg.Connection, tabla: str, dia: date) -> bool:
    """En el esquema de la prueba: la base desechable lleva el esquema tambien en public."""
    return await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text))",
                               f"{tabla}_p{dia:%Y%m%d}") is not None


async def _quita(conn: asyncpg.Connection, tabla: str, dia: date) -> None:
    esquema = await conn.fetchval("SELECT current_schema()")
    await conn.execute(f'DROP TABLE IF EXISTS "{esquema}"."{tabla}_p{dia:%Y%m%d}"')


async def _sesion_dentro(schema: str, tabla: str) -> tuple[asyncpg.Connection, object]:
    """Otra sesion con la tabla abierta: una transaccion con un SELECT sobre ella (ACCESS SHARE hasta que acabe)."""
    otra = await asyncpg.connect(_dsn())
    await otra.execute(f'SET search_path TO "{schema}", public')
    tx = otra.transaction()
    await tx.start()
    await otra.fetchval(f"SELECT count(*) FROM {tabla}")
    return otra, tx


async def test_a_sin_la_de_ayer_y_con_spot_abierta_la_poda_de_opciones_acaba_sin_recrearla(base) -> None:
    conn, schema = base
    ayer = await _hoy(conn) - timedelta(days=1)
    await _quita(conn, "spot_trades_realtime", ayer)  # lo que deja daily a partir de las 02:00Z
    await conn.execute("SET lock_timeout = '300ms'")
    otra, tx = await _sesion_dentro(schema, "spot_trades_realtime")
    try:
        await oo.poda(_Pool(conn), get_settings())  # con main: LockNotAvailableError
        assert not await _existe(conn, "spot_trades_realtime", ayer)
    finally:
        await tx.rollback()
        await otra.close()


@pytest.mark.parametrize("tabla", sorted(PARTITIONED_TEMPORAL_TABLES))
async def test_b_la_retencion_no_recrea_un_dia_pasado_y_si_hoy_mas_1_y_mas_2(base, tabla) -> None:
    conn, _schema = base
    hoy = await _hoy(conn)
    dias = [hoy + timedelta(days=d) for d in (-1, 0, 1, 2)]
    for dia in dias:
        await _quita(conn, tabla, dia)
    assert not any([await _existe(conn, tabla, dia) for dia in dias])
    await apply_temporal_retention(conn, tabla, 24 * 30)
    assert not await _existe(conn, tabla, dias[0])
    assert [await _existe(conn, tabla, dia) for dia in dias[1:]] == [True, True, True]


async def test_c_con_opciones_oi_abierta_la_poda_se_aplaza_y_la_vuelta_siguiente_tira_lo_viejo(base, caplog) -> None:
    conn, schema = base
    s = get_settings()
    vieja = await _hoy(conn) - timedelta(days=s.OPCIONES_OI_RETENTION_DAYS + 1)
    await conn.execute(f"CREATE TABLE opciones_oi_p{vieja:%Y%m%d} PARTITION OF opciones_oi FOR VALUES FROM "
                       f"('{vieja} 00:00+00') TO ('{vieja + timedelta(days=1)} 00:00+00')")
    ts = datetime(vieja.year, vieja.month, vieja.day, 12, 5, tzinfo=UTC)
    await conn.execute("INSERT INTO opciones_oi_foto(ts, estado, filas, saltadas, segundos) "
                       "VALUES ($1, 'ok', 1, 0, 0.1)", ts)
    await conn.execute("SET lock_timeout = '300ms'")
    otra, tx = await _sesion_dentro(schema, "opciones_oi")
    try:
        with caplog.at_level(logging.INFO, logger=oo.LOGGER.name):
            await oo.poda(_Pool(conn), s)  # con main: LockNotAvailableError
        assert await _existe(conn, "opciones_oi", vieja)
        avisos = [r for r in caplog.records if "opciones_oi_retention_aplazada" in r.getMessage()]
        assert [r.levelno for r in avisos] == [logging.WARNING]
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    finally:
        await tx.rollback()
        await otra.close()

    await oo.poda(_Pool(conn), s)
    assert not await _existe(conn, "opciones_oi", vieja)
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi_foto") == 0


async def test_otro_fallo_de_la_poda_no_se_aplaza(base, monkeypatch) -> None:
    conn, _schema = base

    async def rota(*args, **kwargs):
        raise asyncpg.exceptions.UndefinedTableError("relation does not exist")

    monkeypatch.setattr(oo, "apply_temporal_retention", rota)
    with pytest.raises(asyncpg.exceptions.UndefinedTableError):
        await oo.poda(_Pool(conn), get_settings())
