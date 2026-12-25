"""CAB-1 · PAN1-N1: el CHECK del veredicto diario no nombraba daily-verdict-v6 y sus filas entraban sin decir con que regimen se
escribieron. v6 se escribe solo con el regimen 3; el esquema entra sobre las filas v1 a v5 que hay en produccion y no toca ninguna."""

from __future__ import annotations

import os
import uuid
from datetime import date

import asyncpg
import pytest

from app import daily_agg
from app.metrics import REGIME_LOGIC_VERSION
from tests.test_l26v_veredicto_postgres import (
    BTC,
    DIA,
    SCHEMA_SQL,
    V4,
    V5,
    V6,
    _aplica,
    _con_regimen,
)
from tests.test_l26v_veredicto_postgres import conn as conn_veredicto  # noqa: F401 (la fixture)

V1, V2, V3 = (f"daily-verdict-v{n}" for n in (1, 2, 3))
REGLA = "daily_verdict_snapshot_pr24_regime_provenance_check"
T0 = date(2026, 10, 1)


def _esquema_de_antes() -> str:
    """El de la base de CAB-1: v6 en ninguna de las dos listas, y su comentario."""
    sql = SCHEMA_SQL
    for ahora, antes in (
        ("'daily-verdict-v5','daily-verdict-v6')\n", "'daily-verdict-v5')\n"),
        ("(logic_version <> 'daily-verdict-v6' AND regime_logic_version IS NOT DISTINCT FROM 2)", "regime_logic_version IS NOT DISTINCT FROM 2"),
        ("'daily-verdict-v5','daily-verdict-v6') AND regime", "'daily-verdict-v5') AND regime"),
        ("v4/v5 requires v2 or v3, v6 requires v3, or", "v4/v5 requires v2 or v3, or"),
    ):
        assert sql.count(ahora) == 1, ahora
        sql = sql.replace(ahora, antes)
    return sql


@pytest.mark.parametrize(("version", "regimen", "nota", "entra"), [
    (V6, 3, 10.0, True), (V6, None, None, True),  # la que se escribe hoy, y la de un dia sin regimen
    (V6, 2, 10.0, False), (V6, None, 10.0, False), (V6, 1, 10.0, False), (V6, 4, 10.0, False),
    (V5, 2, 10.0, True), (V4, 2, 10.0, True), (V3, 2, 10.0, True), (V2, 2, 10.0, True), (V1, None, 10.0, True),  # CONTROL: lo de antes, igual
    (V5, 3, 10.0, True), (V3, 3, 10.0, False), (V5, None, 10.0, False),
])
async def test_cada_version_con_el_regimen_con_que_se_pudo_escribir(conn_veredicto, version, regimen, nota, entra):  # noqa: F811
    c = conn_veredicto
    if entra:
        await _con_regimen(c, T0, version, regimen, nota)
        assert await c.fetchval("SELECT count(*) FROM daily_verdict_snapshot") == 1
        return
    try:
        async with c.transaction():
            await _con_regimen(c, T0, version, regimen, nota)
    except asyncpg.CheckViolationError as e:
        assert e.constraint_name == REGLA
    else:
        raise AssertionError(f"{version} entra con el regimen {regimen} y la nota {nota}")


def test_la_version_que_se_escribe_tiene_su_pareja_en_el_esquema() -> None:
    """Al subir cualquiera de las dos, esto recuerda la otra."""
    assert (daily_agg.DAILY_VERDICT_LOGIC_VERSION, REGIME_LOGIC_VERSION) == (V6, 3)
    regla = SCHEMA_SQL[SCHEMA_SQL.index(f"ADD CONSTRAINT {REGLA}"):]
    assert regla[:regla.index("$ddl$")].count(f"'{daily_agg.DAILY_VERDICT_LOGIC_VERSION}'") == 3


async def test_entra_sobre_las_versiones_1_a_5_sin_tocar_una_fila_y_dos_veces_es_una() -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"cab1_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn, server_settings={"search_path": f"{schema}, public", "timezone": "UTC"})
    filas = "SELECT xmin::text,ctid::text,* FROM daily_verdict_snapshot ORDER BY snapshot_id"
    nodo = "SELECT relfilenode FROM pg_class WHERE oid='daily_verdict_snapshot'::regclass"
    try:
        await c.execute(f'CREATE SCHEMA "{schema}"')
        await _aplica(c, _esquema_de_antes())
        await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
        await c.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", BTC)
        # lo que puede haber en produccion: v1 sin regimen, v2 y v3 con el 2, v4 con los dos, v5 con el 3, y dias sin regimen
        hay = [(V1, None, 5.0), (V1, None, None), (V2, 2, 5.0), (V3, 2, 5.0), (V3, None, None), (V4, 2, 5.0), (V4, 3, 5.0), (V5, 3, 5.0), (V5, None, None)]
        for n, (version, regimen, nota) in enumerate(hay):
            await _con_regimen(c, T0 + n * DIA, version, regimen, nota)
        foto, sitio = await c.fetch(filas), await c.fetchval(nodo)
        pasos = await _aplica(c, SCHEMA_SQL)
        assert len(pasos) == 2 and all(REGLA in p for p in pasos), pasos  # la regla y su comentario, nada mas
        assert await c.fetchval(f"SELECT convalidated FROM pg_constraint WHERE conrelid='daily_verdict_snapshot'::regclass AND conname='{REGLA}'")
        assert (await c.fetch(filas), await c.fetchval(nodo)) == (foto, sitio)
        assert await _aplica(c, SCHEMA_SQL) == []
        await _con_regimen(c, T0 + 20 * DIA, V6, 3, 5.0)
        assert len(await _aplica(c, _esquema_de_antes())) == 2  # vuelta atras con una v6 ya escrita
        assert len(await c.fetch(filas)) == len(hay) + 1
    finally:
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()
