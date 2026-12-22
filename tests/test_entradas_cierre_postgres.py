"""Z2-22 · ninguna fila de entrada_registro se registra antes del cierre de su vela, contra Postgres de verdad.

La regla vive en el disparador, que lee clock_timestamp(). Para probar el borde exacto el reloj se fija: una
clock_timestamp() propia en un esquema que se busca ANTES que pg_catalog. El disparador es el de sql/schema.sql.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app.entradas import registro as G

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SUBE = (ROOT / "sql/migrations/20261221_l51_checks.sql").read_text(encoding="utf-8")
BAJA = (ROOT / "sql/migrations/20261221_l51_checks_down.sql").read_text(encoding="utf-8")
AHORA = datetime(2026, 12, 21, 12, 0, 0, 500_000, tzinfo=UTC)
ESTADOS = ("VIGILANDO", "DISPARADO", "SOMBRA", "CERRADO_SIN_DISPARO")
US = timedelta(microseconds=1)
MS = timedelta(milliseconds=1)


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"cierre_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn)
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(SCHEMA_SQL)
    await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    await c.execute("INSERT INTO symbols(symbol, base_asset) VALUES('BTCUSDT_PERP.A', 'BTC') ON CONFLICT DO NOTHING")
    try:
        yield c, schema
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


async def _fija_reloj(c: asyncpg.Connection, schema: str) -> None:
    await c.execute(f"CREATE FUNCTION \"{schema}\".clock_timestamp() RETURNS timestamptz LANGUAGE sql"
                    f" AS $$ SELECT '{AHORA.isoformat()}'::timestamptz $$")
    await c.execute(f'SET search_path TO "{schema}", pg_catalog, public')
    assert await c.fetchval("SELECT clock_timestamp()") == AHORA


async def _inserta(c: asyncpg.Connection, cierre, estado: str = "DISPARADO", registrado: datetime | None = None):
    h = uuid.uuid4().hex * 2
    return await c.fetchrow(
        "INSERT INTO entrada_registro(version, familia, perfil, lado, symbol, clave, episodio, estado, vela_cierre,"
        " inicio_episodio, caduca_en, tope_retraso_s, huella_familia, huella_comun, huella_calendario,"
        " huella_lectura, huella_papel, codigo_version, huella_codigo, huella_foto, foto, registered_at)"
        " VALUES('v1', 'F1', 'p', 'largo', 'BTCUSDT_PERP.A', $1, $1, $2, $3, '2026-12-21 00:00+00',"
        " '2027-01-01 00:00+00', 10, $1, $1, $1, $1, $1, 'v1', $1, $1, '{}', $4)"
        " RETURNING registered_at, vela_cierre, retraso_s",
        h, estado, cierre, registrado)


@pytest.mark.parametrize("estado", ESTADOS)
async def test_el_instante_igual_y_lo_anterior_entran(conn, estado):
    c, schema = conn
    await _fija_reloj(c, schema)
    for antes, retraso in ((timedelta(0), 0.0), (US, 0.0), (MS, 0.001)):
        fila = await _inserta(c, AHORA - antes, estado)
        assert fila["registered_at"] == AHORA and float(fila["retraso_s"]) == retraso


@pytest.mark.parametrize("estado", ESTADOS)
@pytest.mark.parametrize("adelanto", [US, 400 * US, MS, timedelta(minutes=1)], ids=["1us", "400us", "1ms", "1min"])
async def test_un_cierre_posterior_al_registro_se_rechaza_con_su_motivo(conn, estado, adelanto):
    """1 y 400 microsegundos se guardarian como retraso 0,000: por eso se compara antes de redondear."""
    c, schema = conn
    await _fija_reloj(c, schema)
    with pytest.raises(asyncpg.CheckViolationError, match=f"{estado} antes del cierre de su vela"):
        await _inserta(c, AHORA + adelanto, estado)
    assert await c.fetchval("SELECT count(*) FROM entrada_registro") == 0


async def test_la_hora_que_mande_el_cliente_no_abre_la_puerta(conn):
    c, _ = conn
    cierre = await c.fetchval("SELECT now() + interval '1 minute'")
    with pytest.raises(asyncpg.CheckViolationError):
        await _inserta(c, cierre, registrado=cierre + timedelta(hours=1))


async def test_un_cierre_ausente_o_infinito_no_entra(conn):
    c, _ = conn
    with pytest.raises(asyncpg.NotNullViolationError):  # la comparacion da NULL y lo para el NOT NULL
        await _inserta(c, None)
    with pytest.raises(asyncpg.CheckViolationError):
        await _inserta(c, datetime.max.replace(tzinfo=UTC))


async def test_el_adelanto_no_se_disfraza_de_tardio_y_el_tardio_sigue_igual(conn):
    c, schema = conn
    await _fija_reloj(c, schema)
    with pytest.raises(asyncpg.PostgresError) as adelanto:
        await _inserta(c, AHORA + MS)
    assert adelanto.value.sqlstate not in (G.TARDIO, G.DOS_VIVOS)  # con EN001 el cliente lo haria SOMBRA «tardio»
    assert (await _inserta(c, AHORA - timedelta(seconds=10)))["retraso_s"] == 10
    with pytest.raises(asyncpg.PostgresError) as tarde:
        await _inserta(c, AHORA - timedelta(seconds=10, milliseconds=1))
    assert tarde.value.sqlstate == G.TARDIO


async def test_la_migracion_sube_dos_veces_baja_y_deja_la_funcion_del_esquema(conn):
    c, _ = conn
    fuente = "SELECT prosrc FROM pg_proc WHERE oid = 'entrada_registro_al_insertar'::regproc"
    esquema = await c.fetchval(fuente)
    cierre = await c.fetchval("SELECT now() + interval '1 hour'")
    await c.execute(BAJA)
    await _inserta(c, cierre)  # lo que pasaba antes: el control de que la prueba mide la regla
    for _ in range(2):
        await c.execute(SUBE)
        assert await c.fetchval(fuente) == esquema
        with pytest.raises(asyncpg.CheckViolationError):
            await _inserta(c, cierre)
    # la fila mala que ya estaba sigue ahi: ni se borra ni se repara
    assert await c.fetchval("SELECT count(*) FROM entrada_registro WHERE vela_cierre > registered_at") == 1
