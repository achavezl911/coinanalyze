"""T35 · la foto de cierre y la poda, en un esquema desechable de la base de pruebas."""

import asyncio
import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.db import ServiceOwnership

ESQUEMA = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
DIA = timedelta(days=1)
HORA = timedelta(hours=1)


@pytest.fixture
async def base():
    if not (dsn := os.getenv("TEST_DATABASE_URL")):
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    nombre = f"minuto_{uuid4().hex}"
    try:
        await c.execute(f'CREATE SCHEMA "{nombre}"')
        await c.execute(f'SET search_path TO "{nombre}"')
        await c.execute("SET TIME ZONE 'UTC'")
        await c.execute(ESQUEMA)
        yield c, await c.fetchval("SELECT date_trunc('day', now())")
    finally:
        await c.execute(f'DROP SCHEMA "{nombre}" CASCADE')
        await c.close()


async def test_a_ultima_por_venue_y_activo_solo_en_minutos_cerrados(base):
    c, hoy = base
    await c.execute("""
        INSERT INTO libro_foto
        SELECT $1::timestamptz + s * interval '1 second', v, a, $1::timestamptz - s * interval '1 second',
               100+s, 101+s, 1, 100+s, ARRAY[s,0,5], 101+s, ARRAY[7,s], 90+s, 110+s
          FROM (VALUES (2,'okx_spot','BTC'), (59,'okx_spot','BTC'), (9,'okx_swap','BTC'),
                       (4,'okx_spot','ETH'), (121,'okx_spot','BTC'), (180,'okx_spot','BTC')) f(s,v,a)
    """, hoy)
    assert await c.fetchval("SELECT to_regclass('libro_minuto')")
    from app.libro_minuto import Copiador

    ahora = hoy + timedelta(seconds=195)
    esperadas = await c.fetch("""
        SELECT f.*, date_trunc('minute', ts) AS minuto FROM libro_foto f
         WHERE compra IN (159,109,104,221) ORDER BY ts
    """)
    assert len(esperadas) == 4
    for n in (4, 0):
        copia = Copiador()
        assert await copia.vuelta(c, ahora, 400) == n
        assert await c.fetch("SELECT * FROM libro_minuto ORDER BY ts") == esperadas

    # Vuelco tardio a ambos lados de medianoche. El repaso completa el hueco y mejora una foto.
    await c.execute("""
        INSERT INTO libro_foto
        SELECT $1::timestamptz + s * interval '1 second', 'okx_spot', 'BTC', $1, 100, 101, 1,
               100, ARRAY[3], 101, ARRAY[4], 90, 110 FROM unnest(ARRAY[-1,125]) s
    """, hoy)
    assert await copia.vuelta(c, hoy + timedelta(minutes=30), 400) == 3  # tambien cerro el de :03
    assert await c.fetchval("SELECT count(*) FROM libro_minuto") == 6
    assert await c.fetchval("SELECT min(ts) FROM libro_minuto") == hoy - timedelta(seconds=1)
    assert await c.fetchval("SELECT ts FROM libro_minuto WHERE minuto=$1", hoy + timedelta(minutes=2)) == (
        hoy + timedelta(seconds=125))


async def test_b_tres_dias_una_hora_por_vuelta(base):
    c, hoy = base
    # El despliegue crea ayer en destino. Los otros dos dias solo existen en origen.
    for edad in (3, 2):
        dia = (hoy - edad * DIA).date()
        await c.execute(f"CREATE TABLE libro_foto_p{dia:%Y%m%d} PARTITION OF libro_foto "
                        f"FOR VALUES FROM ('{dia}') TO ('{dia + DIA}')")
    inicio = hoy - 3 * DIA
    await c.execute("""
        INSERT INTO libro_foto
        SELECT t, 'okx_spot', 'BTC', t, 100, 101, 1, 100, ARRAY[1], 101, ARRAY[2], 90, 110
          FROM generate_series($1::timestamptz, $2::timestamptz - interval '30 seconds', interval '30 seconds') t
    """, inicio, hoy)
    assert await c.fetchval("SELECT to_regclass('libro_minuto')")
    from app.libro_minuto import Copiador

    await c.execute("INSERT INTO service_ownership(service,shard_index,shard_count,generation) VALUES ('ingest',0,1,1)")
    titular = ServiceOwnership(c, "ingest", 0, 1, 1)
    copia = Copiador()
    for i in range(72):
        consultas = []
        with c.query_logger(consultas.append):
            assert await copia.vuelta(c, hoy, 400, titular) == 60
        await asyncio.sleep(0)  # asyncpg entrega el registro con call_soon
        # BEGIN, titular, hija, INSERT, COMMIT. Al crear hija +2. Al arrancar +1 de inicio y +4 de poda.
        assert len(consultas) == {0: 12, 24: 7}.get(i, 5)
        inserciones = [q for q in consultas if "INSERT INTO libro_minuto" in q.query]
        assert len(inserciones) == 1
        assert inserciones[0].args[:2] == (inicio + i * HORA, inicio + (i + 1) * HORA)
        assert await c.fetchval("SELECT count(*) FROM libro_minuto") == 60 * (i + 1)
    assert await c.fetchval("SELECT bool_and(ts = minuto + interval '30 seconds') FROM libro_minuto")


async def test_c_poda_por_dia_y_esquema_dos_veces(base):
    c, hoy = base
    await c.execute(ESQUEMA)
    assert await c.fetchval("SELECT to_regclass('libro_minuto')")
    from app.libro_minuto import Copiador

    assert Settings().LIBRO_MINUTO_RETENTION_DAYS == 400
    assert Settings(LIBRO_MINUTO_RETENTION_DAYS=3650).LIBRO_MINUTO_RETENTION_DAYS == 3650
    with pytest.raises(ValidationError):
        Settings(LIBRO_MINUTO_RETENTION_DAYS=3651)
    vieja, viva = (hoy - 401 * DIA, hoy - 399 * DIA)
    for dia in (vieja, viva):
        await c.execute("SELECT ensure_temporal_partitions($1,0,0)", dia)
        assert await c.fetchval("SELECT to_regclass($1)", f"libro_minuto_p{dia:%Y%m%d}")
    assert await Copiador().vuelta(c, hoy, 400) == 0
    assert await c.fetchval("SELECT to_regclass($1)", f"libro_minuto_p{vieja:%Y%m%d}") is None
    assert await c.fetchval("SELECT to_regclass($1)", f"libro_minuto_p{viva:%Y%m%d}")
