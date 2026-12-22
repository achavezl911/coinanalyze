"""Z2-23 · un hueco de cadencia exige su cadencia positiva EN LA BASE, y la migracion que lo pone (L51).

El CHECK de clase de data_gap da NULL sin cadencia, y un CHECK que da NULL deja pasar la fila. record_data_gap() ya
lo rechaza en Python; esto es lo que queda cuando el que escribe no pasa por ahi.
"""

from __future__ import annotations

import asyncio
import itertools
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
CREA = (ROOT / "sql/migrations/20260809_data_gap_integrity.sql").read_text(encoding="utf-8")
SUBE = (ROOT / "sql/migrations/20261221_l51_checks.sql").read_text(encoding="utf-8")
BAJA = (ROOT / "sql/migrations/20261221_l51_checks_down.sql").read_text(encoding="utf-8")
MARCAS = ("-- L51 cadencia >>>\n", "-- <<< L51 cadencia\n")
NOMBRE = "data_gap_cadencia_positiva_check"
T0 = datetime(2026, 12, 15, 10, tzinfo=UTC)
CLASES = ("cadence", "event_stream")
PRUEBAS = ("missing_interval", "queue_full", "disconnect", "sequence_discontinuity", "collector_outage",
           "source_failure")
US = timedelta(microseconds=1)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


async def _sesion(schema: str) -> asyncpg.Connection:
    c = await asyncpg.connect(_dsn(), server_settings={"search_path": f"{schema}, public", "timezone": "UTC"})
    return c


@pytest.fixture
async def vieja():
    """Una base como las de antes: data_gap con el DDL de su migracion y sin la restriccion nueva."""
    schema = f"cadencia_{uuid.uuid4().hex}"
    admin = await asyncpg.connect(_dsn())
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    c = await _sesion(schema)
    await c.execute(CREA)
    try:
        yield c, schema
    finally:
        await c.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def _inserta(c: asyncpg.Connection, cadencia: timedelta | None, *, clase: str = "cadence",
                   prueba: str = "missing_interval", inicio: datetime = T0) -> int:
    return await c.fetchval(
        "INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts,"
        " expected_cadence, evidence_type, detection_reason, detection_source)"
        " VALUES('funding_rate', $1, 'binance', 'perpetual', 'BTCUSDT_PERP.A', '5min', $2, $3, $4, $5,"
        " 'sin muestra', 'serie') RETURNING id",
        clase, inicio, inicio + timedelta(minutes=5), cadencia, prueba)


async def _estado(c: asyncpg.Connection) -> tuple[str, bool] | None:
    f = await c.fetchrow("SELECT pg_get_constraintdef(oid) AS d, convalidated AS v FROM pg_constraint"
                         " WHERE conrelid = 'data_gap'::regclass AND conname = $1", NOMBRE)
    return (f["d"], f["v"]) if f else None


async def _aplica(c: asyncpg.Connection, sql: str) -> list[str]:
    avisos: list[str] = []

    def oye(_c, m):
        if m.severity == "WARNING":
            avisos.append(m.message)

    c.add_log_listener(oye)
    try:
        await c.execute(sql)
    finally:
        c.remove_log_listener(oye)
    return avisos


@pytest.mark.parametrize("cadencia", [None, -US, timedelta(0), -timedelta(minutes=5)],
                         ids=["ausente", "-1us", "cero", "-5min"])
async def test_sin_cadencia_positiva_no_entra(vieja, cadencia):
    c, _ = vieja
    await c.execute(SUBE)
    with pytest.raises(asyncpg.CheckViolationError):
        await _inserta(c, cadencia)
    assert await _inserta(c, US)
    assert await _inserta(c, timedelta(minutes=5), inicio=T0 + timedelta(hours=1))


async def test_solo_entra_lo_que_dice_la_regla_y_el_check_nuevo_nunca_da_null(vieja):
    """Las 48 combinaciones de clase, prueba y cadencia: antes entraba una de mas, y era la del hallazgo."""
    c, _ = vieja
    combos = list(itertools.product(CLASES, PRUEBAS, (None, -US, timedelta(0), US)))

    async def entran() -> set:
        dentro = set()
        for clase, prueba, cadencia in combos:
            tx = c.transaction()
            await tx.start()
            try:
                await _inserta(c, cadencia, clase=clase, prueba=prueba)
                dentro.add((clase, prueba, cadencia))
            except asyncpg.CheckViolationError:
                pass
            finally:
                await tx.rollback()
        return dentro

    buenas = {("cadence", "missing_interval", US)} | {("event_stream", p, None) for p in PRUEBAS[1:]}
    assert await entran() == buenas | {("cadence", "missing_interval", None)}
    await c.execute(SUBE)
    assert await entran() == buenas
    expresion = await c.fetchval("SELECT pg_get_expr(conbin, conrelid) FROM pg_constraint WHERE conname = $1"
                                 " AND conrelid = 'data_gap'::regclass", NOMBRE)
    for clase, prueba, cadencia in combos:  # ella sola, sin el CHECK viejo: True o False, nunca None
        mala = (clase, prueba) == ("cadence", "missing_interval") and cadencia != US
        assert await c.fetchval(f"SELECT {expresion} FROM (SELECT $1::text AS feed_class, $2::text AS evidence_type,"
                                " $3::interval AS expected_cadence) f",
                                clase, prueba, cadencia) is (not mala), (clase, prueba, cadencia)


async def test_base_vieja_y_base_nueva_acaban_igual_y_repetir_no_cambia_nada(vieja):
    c, _ = vieja
    assert await _estado(c) is None
    assert await _aplica(c, SUBE) == []
    migrada = await _estado(c)
    oid = "SELECT oid FROM pg_constraint WHERE conrelid = 'data_gap'::regclass AND conname = $1"
    primera = await c.fetchval(oid, NOMBRE)
    assert await _aplica(c, SUBE) == []
    assert await c.fetchval(oid, NOMBRE) == primera  # no se quita y se vuelve a poner
    nueva = f"cadencia_nueva_{uuid.uuid4().hex}"
    await c.execute(f'CREATE SCHEMA "{nueva}"')
    n = await _sesion(nueva)
    try:
        for _ in range(2):
            await n.execute(SCHEMA_SQL)
            assert await _estado(n) == migrada
        assert migrada[1] is True and "NOT VALID" not in migrada[0]
        todas = ("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'data_gap'::regclass"
                 " ORDER BY conname")
        assert [tuple(f) for f in await n.fetch(todas)] == [tuple(f) for f in await c.fetch(todas)]
    finally:
        await n.close()
        await c.execute(f'DROP SCHEMA "{nueva}" CASCADE')


async def test_con_una_fila_vieja_mala_no_falla_la_cuenta_y_valida_cuando_se_corrige(vieja):
    c, _ = vieja
    mala = await _inserta(c, None)
    await _inserta(c, timedelta(minutes=5), inicio=T0 + timedelta(hours=1))
    for _ in range(2):  # repetir vuelve a avisar, y no falla
        avisos = await _aplica(c, SUBE)
        assert len(avisos) == 1 and "L51: 1 huecos" in avisos[0] and f"{{{mala}}}" in avisos[0], avisos
        definicion, validada = await _estado(c)
        assert not validada and definicion.endswith("NOT VALID")
    assert await c.fetchval("SELECT count(*) FROM data_gap") == 2  # ni se borra ni se repara
    with pytest.raises(asyncpg.CheckViolationError):  # las nuevas ya no entran
        await _inserta(c, None, inicio=T0 + timedelta(hours=2))
    with pytest.raises(asyncpg.CheckViolationError):  # y la vieja no admite UPDATE mientras siga mala
        await c.execute("UPDATE data_gap SET recovery_attempts = 1 WHERE id = $1", mala)
    await c.execute("UPDATE data_gap SET expected_cadence = interval '5 minutes' WHERE id = $1", mala)
    assert await _aplica(c, SUBE) == []
    assert (await _estado(c))[1] is True


async def test_al_dia_no_espera_a_nadie_y_sin_poner_se_rinde_a_los_diez_segundos(vieja):
    """Con la tabla tomada por otra sesion (ACCESS EXCLUSIVE): validada, repetir solo mira el catalogo."""
    c, schema = vieja
    otra = await _sesion(schema)
    bloque = SUBE[SUBE.index(MARCAS[0]):]
    corto = bloque.replace("lock_timeout = '10s'", "lock_timeout = '200ms'")
    assert corto.count("200ms") == 2
    try:
        async with otra.transaction():
            await otra.execute("LOCK TABLE data_gap IN ACCESS SHARE MODE")  # un lector cualquiera
            with pytest.raises(asyncpg.LockNotAvailableError):
                await c.execute(corto)
            await c.execute("ROLLBACK")
        assert await _estado(c) is None
        await c.execute(bloque)
        async with otra.transaction():
            await otra.execute("LOCK TABLE data_gap IN ACCESS EXCLUSIVE MODE")
            await asyncio.wait_for(c.execute(corto), timeout=30)
    finally:
        await otra.close()


async def test_validar_deja_leer_y_escribir(vieja):
    c, schema = vieja
    mala = await _inserta(c, None)
    await _aplica(c, SUBE)
    await c.execute("DELETE FROM data_gap WHERE id = $1", mala)
    assert (await _estado(c))[1] is False
    otra = await _sesion(schema)
    try:
        async with c.transaction():
            await c.execute(f"ALTER TABLE data_gap VALIDATE CONSTRAINT {NOMBRE}")
            await otra.execute("SET lock_timeout = '200ms'")
            assert await otra.fetchval("SELECT count(*) FROM data_gap") == 0
            assert await _inserta(otra, timedelta(minutes=5))
    finally:
        await otra.close()


async def test_la_vuelta_atras_quita_solo_lo_nuevo(vieja):
    c, _ = vieja
    antes = await c.fetch("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"
                          " WHERE conrelid = 'data_gap'::regclass ORDER BY conname")
    await c.execute(SUBE)
    for _ in range(2):
        await c.execute(BAJA)
        assert await _estado(c) is None
    assert await c.fetch("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"
                         " WHERE conrelid = 'data_gap'::regclass ORDER BY conname") == antes


def test_el_esquema_lleva_el_mismo_bloque_que_la_migracion():
    def bloque(sql: str) -> str:
        assert sql.count(MARCAS[0]) == sql.count(MARCAS[1]) == 1
        return sql[sql.index(MARCAS[0]):sql.index(MARCAS[1])]

    assert bloque(SCHEMA_SQL) == bloque(SUBE)
