"""ESTRUCTURA R2 · bot_evento admite el tipo 'estructura' por el esquema que aplica el despliegue (sin ALTER a mano).

ESTRUCTURA R1 registra cada aviso en sombra como bot_evento tipo 'estructura' (app/bot/servicio.py, evento()), pero
el CHECK de bot_evento.tipo no lo admitia: en 140 el INSERT caia y /estado decia CAUSA=BASE. El despliegue re-aplica
sql/schema.sql (cada orden por esquema_ddl), asi que el cambio va ahi: la lista en el CREATE TABLE (base nueva) y un
paso idempotente que sustituye el CHECK de una base existente solo si no admite ya 'estructura'.
(a) base nueva: el INSERT del bot con tipo 'estructura' entra.
(b) actualizacion: base con el schema.sql de main (b460c4c) y una fila de cada tipo viejo; aplicar el de la rama DOS
    veces: no falla, las filas siguen, la segunda pasada no toca bot_evento y el INSERT 'estructura' entra.
(c) el CHECK viejo con otro nombre: aplicar no rompe, el viejo se va y queda uno solo que admite 'estructura'.
"""

from __future__ import annotations

import os
import re
import subprocess
import uuid
from pathlib import Path

import asyncpg
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
# El schema.sql de main (b460c4c) sale del de la rama: sin el bloque de ESTRUCTURA R2 y con la lista vieja. La CI
# clona con profundidad 1 (sin b460c4c): donde el objeto existe, test_main_es_b460c4c comprueba que son los mismos bytes.
# Tambien sin el bloque final del rol de lectura (F1 X2), posterior a b460c4c.
MAIN_SQL = re.sub(r"-- ESTRUCTURA R2 >>>.*?-- <<< ESTRUCTURA R2\n", "", SCHEMA_SQL, flags=re.S).replace(
    "'validacion', 'vigia', 'estructura')),", "'validacion', 'vigia')),")
MAIN_SQL = re.sub(r"\n\n-- ROL LECTURA >>>.*?-- <<< ROL LECTURA\n", "", MAIN_SQL, flags=re.S)
# Y sin el flujo por minuto (N1): su bloque y su linea en las cuatro listas de tablas gestionadas.
MAIN_SQL = re.sub(r"-- N1 >>>\n.*?-- <<< N1\n\n", "", MAIN_SQL, flags=re.S).replace("        'orderflow_minuto',\n", "")
# Y sin la escalera por minuto (T35).
MAIN_SQL = re.sub(r"-- T35 >>>\n.*?-- <<< T35\n\n", "", MAIN_SQL, flags=re.S).replace("        'libro_minuto',\n", "")
# Y sin la reposicion del libro (L67): igual que T35.
MAIN_SQL = re.sub(r"-- L67 >>>\n.*?-- <<< L67\n\n", "", MAIN_SQL, flags=re.S).replace("        'libro_reposicion',\n", "")
# Y sin el OI de opciones (T34): igual que N1.
MAIN_SQL = re.sub(r"-- T34 >>>\n.*?-- <<< T34\n\n", "", MAIN_SQL, flags=re.S).replace("        'opciones_oi',\n", "")
# Y sin las ordenes grandes (T41 PR-1): igual que N1.
MAIN_SQL = re.sub(r"-- T41 >>>\n.*?-- <<< T41\n\n", "", MAIN_SQL, flags=re.S).replace("        'orderflow_orden',\n", "")
# Y sin el ratio de posiciones (T41 PR-4): no particionada, solo su bloque.
MAIN_SQL = re.sub(r"-- T41PR4 >>>\n.*?-- <<< T41PR4\n\n", "", MAIN_SQL, flags=re.S)
# Y sin el histograma de tamanos y el umbral (T41 PR-2): no particionadas, solo su bloque.
MAIN_SQL = re.sub(r"-- T41PR2 >>>\n.*?-- <<< T41PR2\n\n", "", MAIN_SQL, flags=re.S)
MAIN_SQL = re.sub(r"-- T14A >>>\n.*?-- <<< T14A\n", "", MAIN_SQL, flags=re.S)
# Y sin los derivados en vivo (T30a): igual que N1.
MAIN_SQL = re.sub(r"-- T30A >>>\n.*?-- <<< T30A\n\n", "", MAIN_SQL, flags=re.S).replace("        'derivados_vivo',\n", "")
# Y sin el uso de las rutas marcadas (T20): no particionada, solo su bloque.
MAIN_SQL = re.sub(r"-- T20 >>>\n.*?-- <<< T20\n\n", "", MAIN_SQL, flags=re.S)
# Y sin la copia de las cifras reparadas a mano (LREP): su bloque, y el certificado de liquidaciones sin la version 2.
MAIN_SQL = re.sub(r"-- LREP >>>\n.*?-- <<< LREP\n\n", "", MAIN_SQL, flags=re.S).replace(
    "AND liquidation_coverage_version IS NOT NULL AND liquidation_coverage_version IN (1,2)\n", "AND liquidation_coverage_version = 1\n").replace(
    "proves the whole session; 2=rebuilt later from our own 5 minute series (reparacion_diaria), not certified.'",
    "proves the whole session.'")
# Y sin la segunda hora del libro combinado (L31): una columna, solo su bloque.
MAIN_SQL = re.sub(r"-- L31 >>>\n.*?-- <<< L31\n", "", MAIN_SQL, flags=re.S)
# PR 28: b460c4c aun creaba los tres indices de senales.
INDICES_ANTERIORES = {
    "signal_outcome_horizon_status_idx": """SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_horizon_status_idx
    ON signal_outcome(horizon_minutes,status,finalized_at DESC)$ddl$);""",
    "signal_observation_actionable_idx": """SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_observation_actionable_idx
    ON signal_observation(symbol, direction, observed_at DESC)
    WHERE actionable$ddl$);""",
    "signal_observation_state_ts_idx": """SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_observation_state_ts_idx
    ON signal_observation(signal_family, state, observed_at DESC)$ddl$);""",
}


def repone_indices(sql):
    for nombre, orden in INDICES_ANTERIORES.items():
        sql = re.sub(rf"^-- PR 28: indice {nombre},.*$", orden, sql, flags=re.M)
    return sql


MAIN_SQL = repone_indices(MAIN_SQL)
MAIN_SQL = re.sub(r"-- T11b >>>.*?-- <<< T11b\n\n", "", MAIN_SQL, flags=re.S)
MAIN_SQL = re.sub(r"-- T11b guarda >>>.*?-- <<< T11b guarda\n", "", MAIN_SQL, flags=re.S)
# Y sin la regla del cierre de la vela en el disparador de entrada_registro (L51, Z2-22).
MAIN_SQL = re.sub(r" {4}-- L51 cierre >>>\n.*?-- <<< L51 cierre\n", "", MAIN_SQL, flags=re.S)
# Y sin la cadencia positiva de data_gap (L51, Z2-23).
MAIN_SQL = re.sub(r"-- L51 cadencia >>>\n.*?-- <<< L51 cadencia\n\n", "", MAIN_SQL, flags=re.S)
# Y sin la lista de swing_components en daily_verdict (L26-V).
MAIN_SQL = re.sub(r"-- L26V componentes >>>\n.*?-- <<< L26V componentes\n\n", "", MAIN_SQL, flags=re.S)
# Y sin daily-verdict-v5 ni v6 en el CHECK de procedencia del veredicto (L26-V): la lista, la pareja y su comentario.
MAIN_SQL = re.sub(r" {4}-- L26-V: .*?\n( {4}OR \()", r"\1", MAIN_SQL, count=1, flags=re.S)
for _nuevo, _viejo in (
    ("'daily-verdict-v4','daily-verdict-v5','daily-verdict-v6')\n", "'daily-verdict-v4')\n"),
    ("    -- PAN1-N1: v6 nace con el regimen 3 y no tiene filas con el 2: esa pareja se rechaza.\n", ""),
    ("(logic_version <> 'daily-verdict-v6' AND regime_logic_version IS NOT DISTINCT FROM 2)", "regime_logic_version IS NOT DISTINCT FROM 2"),
    ("logic_version IN ('daily-verdict-v4','daily-verdict-v5','daily-verdict-v6') AND", "logic_version = 'daily-verdict-v4' AND"),
    ("'Daily verdict v2/v3 requires regime logic v2, v4/v5 requires v2 or v3, v6 requires v3, or a completely",
     "'Daily verdict v2/v3/v4 requires regime logic v2 or a completely"),
):
    MAIN_SQL = MAIN_SQL.replace(_nuevo, _viejo)
VIEJOS = ("rafaga", "clase", "stop", "liquidacion", "sin_stop", "bybit", "arranque", "parte", "informe", "validacion",
          "vigia")
# La sentencia de app/bot/servicio.py (evento), tal cual
INSERTA = ("INSERT INTO bot_evento (tipo, symbol, minuto, lado, clase, enviada, detalle)"
           " VALUES ($1, $2, to_timestamp($3::bigint * 60), $4, $5, $6, $7::jsonb) ON CONFLICT DO NOTHING")


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"estructura_r2_{uuid.uuid4().hex}"
    admin = await asyncpg.connect(_dsn())
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    c = await asyncpg.connect(_dsn())
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    try:
        yield c
    finally:
        await c.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def _aplica(c: asyncpg.Connection, sql: str) -> list[str]:
    avisos: list[str] = []

    def oye(_c, m):
        avisos.append(m.message)

    c.add_log_listener(oye)
    try:
        await c.execute(sql)
    finally:
        c.remove_log_listener(oye)
    return avisos


async def _estructura(c: asyncpg.Connection) -> None:
    await c.execute(INSERTA, "estructura", None, None, None, None, False,
                    '{"modo": "sombra", "generated_at": "2026-11-26T18:00:00Z", "texto": "giro"}')
    assert await c.fetchval("SELECT detalle->>'modo' FROM bot_evento WHERE tipo = 'estructura'") == "sombra"


async def _checks_de_tipo(c: asyncpg.Connection) -> list[tuple[str, str]]:
    filas = await c.fetch("SELECT conname, pg_get_constraintdef(oid) AS d FROM pg_constraint"
                          " WHERE conrelid = 'bot_evento'::regclass AND contype = 'c' ORDER BY conname")
    return [(f["conname"], f["d"]) for f in filas if re.search(r"\btipo\b", f["d"])]


# L56-R: la version 2 del resultado (la siembra y el brazo de la visibilidad 3 en los dos CHECK, sus dos sitios cada uno).
def sin_l56r(sql: str) -> str:
    sql = re.sub(r"-- L56-E guarda >>>.*?-- <<< L56-E guarda\n\n", "", sql, flags=re.S)
    sql = re.sub(r"-- L56-R: la siembra corre UNA vez.*?ON CONFLICT DO NOTHING\.\n", "", sql, flags=re.S)
    sql = sql.replace("  2\nFROM signal_observation AS obs", "  1\nFROM signal_observation AS obs")
    sql = re.sub(r"WHERE \((obs\.is_periodic OR \(.*?\))\)\n  AND NOT EXISTS \(SELECT 1 FROM signal_outcome\)\n", r"WHERE \1\n", sql)
    sql = re.sub(r" +-- L56-R: la v3 es [^\n]*\n", "", sql).replace("NOT IN (1, 2, 3)", "NOT IN (1, 2)")
    sql = re.sub(r" +OR \(\n +visibility_version = 3\n.*?\n +\)\n", "", sql, flags=re.S)
    sql = re.sub(r" +OR \(visibility_version = 3 AND outcome_version = 2\)\n", "", sql)
    return sql.replace("; v3 freezes evidence 7 with outcome 2.", ".").replace("; v3 certifies only outcome_version 2;", ";")


MAIN_SQL = sin_l56r(MAIN_SQL)
# Y sin lo que el bot lee para vigilar sus fuentes (VIG-1). Letra por letra, sin comodin: con una tabla o un permiso de mas en
# ese GRANT el bloque ya no casa, no se quita, y caen test_el_grant_de_vig1 (tambien en la CI, sin historia) y test_main_es_b460c4c.
VIG1 = """        -- VIG-1: lo que leen el vigia y /estado para decir que una fuente informativa calla (app/bot/informativas.py).
        -- Sin esto no avisan de ninguna: las cuatro son de solo lectura para el bot, y K119 no las mira.
        GRANT SELECT ON pipeline_heartbeat, orderflow_cobertura, libro_cobertura, derivados_vivo TO "coinalyze-ai";
"""
MAIN_SQL = MAIN_SQL.replace(VIG1, "")


def test_el_grant_de_vig1_es_solo_lectura_y_de_cuatro_tablas():
    assert SCHEMA_SQL.count(VIG1) == 1, "ha cambiado el GRANT de VIG-1: si es a proposito, cambialo tambien aqui"


def test_main_es_b460c4c():
    r = subprocess.run(["git", "-C", str(ROOT), "show", "b460c4c:sql/schema.sql"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("b460c4c no esta en este clon (la CI clona con profundidad 1)")
    assert r.stdout == MAIN_SQL


async def test_a_base_nueva_admite_estructura(conn):
    await _aplica(conn, SCHEMA_SQL)
    await _estructura(conn)
    assert [n for n, _ in await _checks_de_tipo(conn)] == ["bot_evento_tipo_check"]


async def test_b_actualizacion_desde_main_dos_veces(conn):
    await _aplica(conn, MAIN_SQL)
    for i, t in enumerate(VIEJOS):
        await conn.execute(INSERTA, t, "BTCUSDT" if t in ("rafaga", "clase") else None,
                           29_000_000 + i if t in ("rafaga", "clase") else None, None, None, True, f'{{"i": {i}}}')
    with pytest.raises(asyncpg.CheckViolationError):  # main: el INSERT del bot cae, como en 140
        await conn.execute(INSERTA, "estructura", None, None, None, None, False, "{}")
    antes = [tuple(f) for f in await conn.fetch("SELECT tipo, symbol, minuto, detalle FROM bot_evento ORDER BY tipo")]
    assert len(antes) == len(VIEJOS)

    primera = await _aplica(conn, SCHEMA_SQL)
    segunda = await _aplica(conn, SCHEMA_SQL)
    assert any("ADD CONSTRAINT bot_evento_tipo_check" in a for a in primera), primera
    assert not [a for a in segunda if a.startswith("esquema_ddl: aplica")], segunda  # idempotente: no ejecuta nada

    assert [tuple(f) for f in await conn.fetch("SELECT tipo, symbol, minuto, detalle FROM bot_evento ORDER BY tipo")] == antes
    await _estructura(conn)
    checks = await _checks_de_tipo(conn)
    assert [n for n, _ in checks] == ["bot_evento_tipo_check"] and "'estructura'::text" in checks[0][1]
    with pytest.raises(asyncpg.CheckViolationError):  # la lista sigue cerrada
        await conn.execute(INSERTA, "otro", None, None, None, None, False, "{}")


async def test_c_check_viejo_con_otro_nombre(conn):
    await _aplica(conn, MAIN_SQL)
    await conn.execute(INSERTA, "vigia", None, None, None, None, True, "{}")
    await conn.execute("ALTER TABLE bot_evento RENAME CONSTRAINT bot_evento_tipo_check TO bot_evento_tipo_viejo")
    await _aplica(conn, SCHEMA_SQL)
    await _aplica(conn, SCHEMA_SQL)
    await _estructura(conn)
    assert [n for n, _ in await _checks_de_tipo(conn)] == ["bot_evento_tipo_check"]
    assert await conn.fetchval("SELECT count(*) FROM bot_evento") == 2
