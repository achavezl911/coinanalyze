"""PR 17 (T10b) · LA CERTIFICACION LEE SOLO LO NECESARIO, CON EL MISMO RESULTADO.

En 140 (pg_stat_statements, 12-14..12-16) la busqueda de salidas finales sin certificar (S1,
app/signal_visibility.py) era la sentencia mas cara de la base (5,2 s por llamada, 218 M bloques leidos) y la de
bundles pendientes (S2) la siguiente en bloques (150 M): las dos recorrian sus tablas enteras en cada pasada para
dar las pocas filas nuevas de la cola. Ahora empiezan en un CURSOR (CertificationCursor) y S1 lee el heap solo por
pk. Aqui:

  (a) con 200 y con 3.000 filas sin certificar plantadas sobre una base sintetica, y el mundo moviendose entre
      pasadas (salidas que pasan a final fuera del orden de id, observaciones nuevas), el certificador de antes (el
      SQL de f8dfb64, aqui como control) y el de ahora certifican LAS MISMAS filas en cada pasada y dejan cada tabla
      igual (salvo los relojes de los certificados);
  (b) bloques tocados (hit + read) de S1 y S2 antes y despues sobre la base sintetica, con sus cifras;
  (c) (P16) el plan de las sentencias que el modulo ejecuta no trae el patron caro; el SQL de antes, si (control);
  (d) el margen del cursor: una observacion cuya transaccion sigue abierta mientras pasa el certificador se certifica
      al confirmarse; con margen 0 (control) se perderia.

La base sintetica (senales_a_escala) planta las 6 tablas signal_* con el reparto de 140 a la escala pedida; escala=1
da su volumen (1,06 M observaciones, ~6,4 M salidas) y es la que miden las cifras de la entrega.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

import app.signal_visibility as sv
from app.signal_visibility import run_certification_cycle

# P16: en la base (f8dfb64) no hay cursor; asi la prueba de plan (c) corre igual alli y cae por el PLAN, no por un
# import (la pasada va sin cursor, como entonces).
CertificationCursor = getattr(sv, "CertificationCursor", None) or (lambda **_: SimpleNamespace(
    observation_id=0, outcome_id=0))
_CON_CURSOR = "cursor" in inspect.signature(run_certification_cycle).parameters


async def _ciclo(c, lote: int, cursor) -> None:
    await run_certification_cycle(c, batch_size=lote, **({"cursor": cursor} if _CON_CURSOR else {}))

ESQUEMA_SQL = (Path(__file__).resolve().parents[1] / "sql" / "schema.sql").read_text(encoding="utf-8")
MARCA = "sintetico-pr17"

# ------------------------------------------------------------------------------------------- la base A ESCALA
# 130 dias de observaciones a paso fijo en 6 simbolos (cada simbolo, >= 60 s entre dos: el indice unico del minuto
# periodico no choca), 3 de cada 4 periodicas (8 salidas cada una), el 10 % primero de evidencia 6 (certificados v1
# y, al final de su tramo, salidas pendientes para siempre, como el apagon de 08-28) y el resto de evidencia 7.
# ESTADO ESTACIONARIO: todo final y certificado salvo la cola (salidas que aun no vencen, finales de los ultimos
# 10 min sin certificar y bundles de los ultimos 2 min sin certificar). Determinista: solo reloj y escala.
_ESCALA_SQL = (
    """INSERT INTO signal_observation (observed_at, observed_minute, symbol, signal_family, is_periodic,
         is_transition, logic_version, evidence_version, sampling_version, decision_status, direction, actionable,
         state, confidence, reason, long_score, short_score, evidence_coverage_pct, collector_shard_index,
         collector_shard_count, decision_fingerprint, evidence, created_at)
       SELECT t, date_trunc('minute', t), s.sym[1 + i % 6], 'scalp', i % 4 <> 0, i % 4 = 0, $3,
              CASE WHEN i <= $2 / 10 THEN 6 ELSE 7 END, 1, 'evaluable', (ARRAY['long','short','neutral'])[1 + i % 3],
              i % 3 <> 2, 'estado', 'media', $3, 50, 50, 90, 0, 1, md5(i::text) || md5($3 || i),
              jsonb_build_object('marca', $3, 'i', i, 'relleno', repeat('x', 600)), t + interval '1 second'
       FROM generate_series(1, $2) AS i,
            LATERAL (SELECT $1::timestamptz - interval '130 days'
                            + make_interval(secs => i * 130 * 86400.0 / $2) AS t) AS g,
            (SELECT ARRAY(SELECT symbol FROM symbols ORDER BY symbol LIMIT 6) AS sym) AS s
       ORDER BY i""",
    """INSERT INTO signal_replay_frame (observation_id, context_version, context_as_of, context_hash, context,
         created_at)
       SELECT observation_id, 1, observed_at, md5(observation_id::text) || md5($3), jsonb_build_object('marca', $3),
              created_at + interval '1 second'
       FROM signal_observation WHERE logic_version = $3 ORDER BY observation_id""",
    """INSERT INTO signal_execution_snapshot (observation_id, snapshot_version, exchange, captured_at, status, reason,
         created_at)
       SELECT observation_id, 1, x, observed_at, 'unavailable', $3, created_at + interval '1 second'
       FROM signal_observation, unnest(ARRAY['binance','bybit']) AS x
       WHERE logic_version = $3 ORDER BY observation_id, x""",
    """INSERT INTO signal_outcome (observation_id, horizon_minutes, window_start, window_end, due_at,
         next_attempt_at, path_start_delay_seconds, bars_expected, bars_found, status, attempts, last_attempt_at,
         finalized_at, final_reason, entry_reference_price, end_price, max_high, min_low, market_return_pct,
         up_excursion_pct, down_excursion_pct, created_at)
       SELECT o.observation_id, h, ws, ws + make_interval(mins => h), due, due, 55, h,
              CASE WHEN est = 'evaluated' THEN h ELSE 0 END, est, (est <> 'pending')::int,
              CASE WHEN est <> 'pending' THEN due + interval '1 minute' END,
              CASE WHEN est <> 'pending' THEN due + interval '1 minute' END,
              CASE WHEN est = 'not_evaluable' THEN $3 END,
              e.v, e.v * 1.001, e.v * 1.002, e.v * 0.999, e.r, e.r * 2, -e.r, o.created_at + interval '1 second'
       FROM signal_observation AS o
       CROSS JOIN unnest(ARRAY[1,3,5,15,30,60,120,240]) AS h
       CROSS JOIN LATERAL (SELECT o.observed_minute + interval '1 minute' AS ws,
                                  o.observed_minute + make_interval(mins => h + 43) AS due) AS w
       CROSS JOIN LATERAL (SELECT CASE
                  WHEN w.due + interval '2 minutes' > $1 THEN 'pending'
                  WHEN o.evidence_version = 6 AND o.observation_id > (
                      SELECT max(observation_id) FROM signal_observation WHERE evidence_version = 6
                        AND logic_version = $3) - greatest(1, $2 / 3600) * 4 / 3 THEN 'pending'
                  WHEN o.observation_id % 10 = 0 THEN 'not_evaluable'
                  ELSE 'evaluated' END AS est) AS s
       CROSS JOIN LATERAL (SELECT CASE WHEN s.est = 'evaluated' THEN 100.0 END AS v,
                                  CASE WHEN s.est = 'evaluated' THEN 0.1 END AS r) AS e
       WHERE o.logic_version = $3 AND o.is_periodic
       ORDER BY o.observation_id, h""",
    """INSERT INTO signal_outcome_final_visibility (outcome_id, visibility_version, outcome_version, source_status,
         source_finalized_at, verified_visible_at, created_at)
       SELECT so.outcome_id, CASE WHEN o.evidence_version = 6 THEN 1 ELSE 2 END, 1, so.status, so.finalized_at,
              so.finalized_at + interval '30 seconds', so.finalized_at + interval '30 seconds'
       FROM signal_outcome AS so JOIN signal_observation AS o USING (observation_id)
       WHERE o.logic_version = $3 AND so.status <> 'pending'
         AND (o.evidence_version = 6 OR so.finalized_at + interval '10 minutes' <= $1)
       ORDER BY so.outcome_id""",
    """INSERT INTO signal_research_bundle_visibility (observation_id, visibility_version, evidence_version,
         context_version, outcome_version, execution_snapshot_version, verified_visible_at, created_at)
       SELECT observation_id, evidence_version - 5, evidence_version, 1, 1, 1, created_at + interval '1 minute',
              created_at + interval '1 minute'
       FROM signal_observation
       WHERE logic_version = $3 AND is_periodic
         AND (evidence_version = 6 OR created_at + interval '2 minutes' <= $1)
       ORDER BY observation_id""",
)
TABLAS = ("signal_observation", "signal_replay_frame", "signal_execution_snapshot", "signal_outcome",
          "signal_outcome_final_visibility", "signal_research_bundle_visibility")


async def senales_a_escala(c, reloj: datetime, escala: float = 1.0) -> dict[str, int]:
    """Planta las 6 tablas signal_* a escala del volumen de 140 y da sus filas."""
    n = max(40, round(1_060_000 * escala))
    async with c.transaction():
        for sql in _ESCALA_SQL:
            usados = sorted(set(re.findall(r"\$([123])", sql)))  # PostgreSQL no admite parametros sin usar
            await c.execute(re.sub(r"\$([123])", lambda m, u=usados: f"${u.index(m[1]) + 1}", sql),
                            *({"1": reloj, "2": n, "3": MARCA}[k] for k in usados))
    return {t: await c.fetchval(f"SELECT count(*) FROM {t}") for t in TABLAS}


# ------------------------------------------------------------------------- EL SQL DE ANTES (control, f8dfb64)
ANTES_S2 = """
        WITH pendientes AS MATERIALIZED (
          SELECT obs.observation_id
          FROM signal_observation AS obs
          WHERE obs.signal_family='scalp'
            AND obs.is_periodic
            AND obs.evidence_version=$1
            AND NOT EXISTS (
              SELECT 1 FROM signal_research_bundle_visibility AS v
              WHERE v.observation_id=obs.observation_id
                AND v.visibility_version=$2
            )
          ORDER BY obs.observation_id
          LIMIT $10
        )
        SELECT p.observation_id
        FROM pendientes AS p
        WHERE EXISTS (
            SELECT 1 FROM signal_replay_frame AS frame
            WHERE frame.observation_id=p.observation_id
              AND frame.context_version=$3
          )
          AND (
            SELECT COUNT(DISTINCT out.horizon_minutes)
            FROM signal_outcome AS out
            WHERE out.observation_id=p.observation_id
              AND out.outcome_version=$4
              AND out.horizon_minutes=ANY($5::integer[])
          ) = $6
          AND (
            SELECT COUNT(DISTINCT snap.exchange)
            FROM signal_execution_snapshot AS snap
            WHERE snap.observation_id=p.observation_id
              AND snap.snapshot_version=$7
              AND snap.exchange=ANY($8::text[])
          ) = $9
        ORDER BY p.observation_id
        LIMIT $11
        """
ANTES_S1 = """
        SELECT out.outcome_id, out.status, out.finalized_at
        FROM signal_outcome AS out
        WHERE out.outcome_id IN (
          SELECT fin.outcome_id
          FROM signal_outcome AS fin
          JOIN signal_observation AS obs
            ON obs.observation_id=fin.observation_id
          WHERE fin.outcome_version=$1
            AND fin.status IN ('evaluated','not_evaluable')
            AND obs.evidence_version=$2
            AND NOT EXISTS (
              SELECT 1 FROM signal_outcome_final_visibility AS v
              WHERE v.outcome_id=fin.outcome_id
                AND v.visibility_version=$3
            )
          ORDER BY fin.outcome_id
          LIMIT $4
        )
        ORDER BY out.outcome_id
        """


def _args_s2(lote: int) -> tuple:
    return (7, 2, 1, 1, [1, 3, 5, 15, 30, 60, 120, 240], 8, 1, ["binance", "bybit"], 2, lote * 4, lote)


def _args_s1(lote: int) -> tuple:
    return (1, 7, 2, lote)


async def _pasada_antes(c, lote: int) -> tuple[list[int], list[int]]:
    """El certificador de f8dfb64: sus dos busquedas y las mismas inserciones."""
    async with c.transaction():
        bundles = [int(r[0]) for r in await c.fetch(ANTES_S2, *_args_s2(lote))]
        if bundles:
            await c.execute(
                """INSERT INTO signal_research_bundle_visibility(observation_id,visibility_version,evidence_version,
                     context_version,outcome_version,execution_snapshot_version,verified_visible_at)
                   SELECT t, 2, 7, 1, 1, 1, clock_timestamp() FROM unnest($1::bigint[]) AS t""", bundles)
    async with c.transaction():
        filas = await c.fetch(ANTES_S1, *_args_s1(lote))
        if filas:
            await c.execute(
                """INSERT INTO signal_outcome_final_visibility(outcome_id,visibility_version,outcome_version,
                     source_status,source_finalized_at,verified_visible_at)
                   SELECT t.i, 2, 1, t.s, t.f, clock_timestamp()
                   FROM unnest($1::bigint[], $2::text[], $3::timestamptz[]) AS t(i, s, f)""",
                [r[0] for r in filas], [r[1] for r in filas], [r[2] for r in filas])
    return bundles, [int(r[0]) for r in filas]


async def _pasada_ahora(c, lote: int, cursor: CertificationCursor) -> tuple[list[int], list[int]]:
    b0 = await c.fetchval("SELECT coalesce(max(bundle_visibility_id), 0) FROM signal_research_bundle_visibility")
    f0 = await c.fetchval("SELECT coalesce(max(final_visibility_id), 0) FROM signal_outcome_final_visibility")
    await run_certification_cycle(c, batch_size=lote, cursor=cursor)
    bundles = await c.fetch("SELECT observation_id FROM signal_research_bundle_visibility"
                            " WHERE bundle_visibility_id > $1 ORDER BY 1", b0)
    finales = await c.fetch("SELECT outcome_id FROM signal_outcome_final_visibility"
                            " WHERE final_visibility_id > $1 ORDER BY 1", f0)
    return [int(r[0]) for r in bundles], [int(r[0]) for r in finales]


# ------------------------------------------------------------------------------------------------ utilidades
def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


async def _esquema() -> tuple[asyncpg.Connection, str]:
    esquema = f"test_pr17_{uuid.uuid4().hex[:12]}"
    c = await asyncpg.connect(_dsn())
    await c.execute(f'CREATE SCHEMA "{esquema}"')
    await c.execute(f'SET search_path TO "{esquema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(ESQUEMA_SQL)
    # plantar = quitar certificados y mover salidas: las guardas de solo-anadir fuera, solo en este esquema
    for t in ("signal_outcome_final_visibility", "signal_research_bundle_visibility"):
        await c.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER")
    return c, esquema


async def _fuera(c: asyncpg.Connection, esquema: str) -> None:
    await c.execute("SET search_path TO public")
    await c.execute(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE')
    await c.close()


async def _reloj(c) -> datetime:
    return (await c.fetchval("SELECT date_trunc('minute', clock_timestamp())")).replace(second=0, microsecond=0)


async def _planta(c, n: int) -> None:
    """n salidas finales de evidencia 7 sin certificado, repartidas por todo el rango de ids (no solo la cola), y
    n // 8 bundles de evidencia 7 sin certificado, repartidos igual."""
    await c.execute(
        """DELETE FROM signal_outcome_final_visibility WHERE final_visibility_id IN (
             SELECT final_visibility_id FROM (
               SELECT v.final_visibility_id, row_number() OVER (ORDER BY v.outcome_id) AS k, count(*) OVER () AS t
               FROM signal_outcome_final_visibility v WHERE v.visibility_version = 2) x
             WHERE k % greatest(1, t / $1) = 0 ORDER BY k LIMIT $1)""", n)
    await c.execute(
        """DELETE FROM signal_research_bundle_visibility WHERE bundle_visibility_id IN (
             SELECT bundle_visibility_id FROM (
               SELECT v.bundle_visibility_id, row_number() OVER (ORDER BY v.observation_id) AS k,
                      count(*) OVER () AS t
               FROM signal_research_bundle_visibility v WHERE v.visibility_version = 2) x
             WHERE k % greatest(1, t / $1) = 0 ORDER BY k LIMIT $1)""", max(1, n // 8))


async def _mueve_el_mundo(c, paso: int) -> None:
    """Lo que hace el recolector entre dos pasadas, igual en las dos bases: 37 salidas pendientes de evidencia 7
    pasan a final en un orden que NO es el de id (md5 del id: como el vencimiento, que deja la de 240 min de una
    observacion vieja para despues de la de 1 min de una nueva) y, en las 20
    primeras, entra una observacion nueva con su bundle entero y sus 8 salidas pendientes."""
    await c.execute(
        """UPDATE signal_outcome AS so SET status = 'evaluated', bars_found = bars_expected, attempts = 1,
             last_attempt_at = $1::timestamptz + make_interval(secs => outcome_id),
             finalized_at = $1::timestamptz + make_interval(secs => outcome_id), entry_reference_price = 100, end_price = 100.1,
             max_high = 100.2, min_low = 99.9, market_return_pct = 0.1, up_excursion_pct = 0.2,
             down_excursion_pct = -0.1
           WHERE so.outcome_id IN (
             SELECT p.outcome_id FROM signal_outcome p JOIN signal_observation o USING (observation_id)
             WHERE p.status = 'pending' AND o.evidence_version = 7
             ORDER BY md5(p.outcome_id::text) LIMIT 37)""", PASADO)
    if paso < 20:
        await _nueva_observacion(c, paso, FUTURO + timedelta(minutes=paso))


FUTURO = datetime(2027, 1, 1, tzinfo=UTC)  # las observaciones nuevas de (a): mismo created_at en las dos bases
PASADO = datetime(2026, 1, 1, tzinfo=UTC)  # y su finalized_at, anterior al certificado (CHECK)


async def _nueva_observacion(c, paso: int, en: datetime | None) -> int:
    """Una observacion de evidencia 7 con su bundle entero (marco, dos bolsas, 8 salidas pendientes). Con `en`,
    todos sus instantes salen de ahi (deterministas); sin el, created_at es el reloj de la base, como en 140."""
    t = en or await c.fetchval("SELECT clock_timestamp()")
    creada = "$1::timestamptz + interval '1 second'" if en else "clock_timestamp()"
    obs = await c.fetchval(
        f"""INSERT INTO signal_observation (observed_at, observed_minute, symbol, signal_family, is_periodic,
             is_transition, logic_version, evidence_version, sampling_version, decision_status, direction, actionable,
             state, confidence, reason, long_score, short_score, evidence_coverage_pct, collector_shard_index,
             collector_shard_count, decision_fingerprint, evidence, created_at)
           VALUES ($1, date_trunc('minute', $1::timestamptz) + make_interval(mins => $3), 'BTCUSDT_PERP.A', 'scalp',
             true, false, $2, 7, 1, 'evaluable', 'neutral', false, 'estado', 'media', $2, 50, 50, 90, 0, 1,
             md5($2) || md5($3::text), '{{}}', {creada})
           RETURNING observation_id""",
        t, MARCA, paso)
    await c.execute(f"INSERT INTO signal_replay_frame (observation_id, context_version, context_as_of, context_hash,"
                    f" context, created_at) VALUES ($1::bigint, 1, $2, md5($1::bigint::text) || md5('x'), '{{}}', {creada.replace('$1', '$2')})",
                    obs, t)
    await c.execute(f"INSERT INTO signal_execution_snapshot (observation_id, snapshot_version, exchange, captured_at,"
                    f" status, reason, created_at) SELECT $1, 1, x, $2, 'unavailable', 'x', {creada.replace('$1', '$2')}"
                    f" FROM unnest(ARRAY['binance','bybit']) x ORDER BY x", obs, t)
    await c.execute(
        f"""INSERT INTO signal_outcome (observation_id, horizon_minutes, window_start, window_end, due_at,
             next_attempt_at, path_start_delay_seconds, bars_expected, created_at)
           SELECT $1, h, $2::timestamptz, $2::timestamptz + make_interval(mins => h),
                  $2::timestamptz + make_interval(mins => h + 42), $2::timestamptz + make_interval(mins => h + 42), 5,
                  h, {creada.replace('$1', '$2')}
           FROM unnest(ARRAY[1,3,5,15,30,60,120,240]) h ORDER BY h""",
        obs, t)
    return int(obs)


async def _estado(c) -> dict[str, list]:
    """Cada tabla entera, salvo los relojes que pone el certificador (verified_visible_at y created_at)."""
    fuera = {"verified_visible_at", "created_at"}
    estado = {}
    for t in TABLAS:
        cols = [r[0] for r in await c.fetch(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema()"
            " AND table_name = $1 ORDER BY ordinal_position", t)]
        lista = ", ".join(x for x in cols if x not in fuera or not t.endswith("visibility"))
        estado[t] = [tuple(r) for r in await c.fetch(f"SELECT {lista} FROM {t} ORDER BY 1")]
    return estado


# ----------------------------------------------------------------------------------------------------- (a)
@pytest.mark.asyncio
@pytest.mark.parametrize("plantadas", [200, 3000])
async def test_a_mismas_filas_certificadas_que_antes(plantadas):
    a, ea = await _esquema()
    b, eb = await _esquema()
    try:
        reloj = await _reloj(a)
        for c in (a, b):
            await senales_a_escala(c, reloj, 0.01)
            await _planta(c, plantadas)
        assert await _estado(a) == await _estado(b)
        sin = await a.fetchval("SELECT count(*) FROM signal_outcome so JOIN signal_observation o USING"
                               " (observation_id) WHERE so.status <> 'pending' AND o.evidence_version = 7 AND"
                               " NOT EXISTS (SELECT 1 FROM signal_outcome_final_visibility v WHERE"
                               " v.outcome_id = so.outcome_id AND v.visibility_version = 2)")
        assert sin >= plantadas
        cursor = CertificationCursor()
        lote, total_b, total_f, avances = 64, 0, 0, set()
        for paso in range(400):
            antes = await _pasada_antes(a, lote)
            ahora = await _pasada_ahora(b, lote, cursor)
            assert ahora == antes, f"pasada {paso}"
            total_b, total_f = total_b + len(ahora[0]), total_f + len(ahora[1])
            avances.add((cursor.observation_id, cursor.outcome_id))
            pendientes = await a.fetchval("SELECT count(*) FROM signal_outcome so JOIN signal_observation o USING"
                                          " (observation_id) WHERE so.status = 'pending' AND o.evidence_version = 7")
            if not antes[0] and not antes[1] and not pendientes:
                break
            for c in (a, b):
                await _mueve_el_mundo(c, paso)
        else:
            pytest.fail("no se vacio en 400 pasadas")
        assert await _estado(a) == await _estado(b)
        assert total_f >= plantadas and total_b >= plantadas // 8
        # el cursor se movio de verdad (si no, esto no probaria nada nuevo)
        assert len(avances) > 3 and cursor.outcome_id > 0 and cursor.observation_id > 0
        print(f"\n(a) {plantadas} plantadas: {paso + 1} pasadas, {total_f} salidas y {total_b} bundles certificados;"
              f" cursor final obs={cursor.observation_id} salida={cursor.outcome_id}")
    finally:
        await _fuera(a, ea)
        await _fuera(b, eb)


# ----------------------------------------------------------------------------------------------- (b) y (c)
class _Graba:
    """La conexion, grabando las SELECT que el modulo lanza (texto y argumentos) para explicarlas despues."""

    def __init__(self, c):
        self._c, self.sentencias = c, []

    def __getattr__(self, nombre):
        return getattr(self._c, nombre)

    async def fetch(self, sql, *args):
        self.sentencias.append((sql, args))
        return await self._c.fetch(sql, *args)

    async def fetchval(self, sql, *args):
        self.sentencias.append((sql, args))
        return await self._c.fetchval(sql, *args)


async def _plan(c, sql: str, args: tuple) -> dict:
    async with c.transaction():
        return json.loads(await c.fetchval(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", *args))[0]["Plan"]


def _nodos(plan: dict):
    yield plan
    for hijo in plan.get("Plans", []):
        yield from _nodos(hijo)


def _bloques(plan: dict) -> int:
    return int(plan.get("Shared Hit Blocks", 0)) + int(plan.get("Shared Read Blocks", 0))


# EL PATRON CARO, medido sobre la base sintetica a escala (entrega): un recorrido SIN cota de una tabla de senales
# o de su indice (el Seq Scan del hash semi join de S1 sobre signal_outcome; el Index Scan de la pk de
# signal_observation y el Index Only Scan de signal_outcome_final_certify_idx desde el principio), o un bucle
# anidado contra un recorrido entero.
_TABLAS_GRANDES = {"signal_outcome", "signal_observation", "signal_replay_frame", "signal_execution_snapshot"}


def _caros(plan: dict) -> list[str]:
    caros = []
    for n in _nodos(plan):
        tipo, rel = n.get("Node Type", ""), n.get("Relation Name")
        if rel not in _TABLAS_GRANDES:
            continue
        if tipo == "Seq Scan":
            caros.append(f"Seq Scan {rel}")
        elif tipo in ("Index Scan", "Index Only Scan", "Index Scan Backward") and "Index Cond" not in n:
            caros.append(f"{tipo} {n.get('Index Name')} sin cota")
    return caros


async def _sentencias_de_una_pasada(c, cursor: CertificationCursor, lote: int) -> list[tuple[str, tuple]]:
    """Las SELECT de una pasada de run_certification_cycle, con el cursor ya caliente; la pasada se deshace."""
    g = _Graba(c)
    tr = c.transaction()
    await tr.start()
    try:
        await _ciclo(g, lote, CertificationCursor(observation_id=cursor.observation_id, outcome_id=cursor.outcome_id))
    finally:
        await tr.rollback()
    return [(s, a) for s, a in g.sentencias
            if s.split(None, 1)[0].upper() in ("SELECT", "WITH") and "clock_timestamp()" not in s.strip()[:40]]


@pytest.mark.asyncio
async def test_b_c_bloques_y_plan_de_s1_y_s2():
    c, esquema = await _esquema()
    try:
        reloj = await _reloj(c)
        await senales_a_escala(c, reloj, 0.02)
        await c.execute("ANALYZE")
        lote = sv.DEFAULT_CERTIFICATION_BATCH_SIZE
        # El estado estacionario de 140: el certificador lleva tiempo corriendo (cursor caliente) y le llega la cola.
        cursor = CertificationCursor()
        await _ciclo(c, lote, cursor)
        await _mueve_el_mundo(c, 0)
        await c.execute("ANALYZE")
        antes = {"S1": await _plan(c, ANTES_S1, _args_s1(lote)), "S2": await _plan(c, ANTES_S2, _args_s2(lote))}
        ahora = await _sentencias_de_una_pasada(c, cursor, lote)
        planes = [(s, await _plan(c, s, a)) for s, a in ahora]
        s1 = [p for s, p in planes if "signal_outcome_final_visibility" in s]
        s2 = [p for s, p in planes if "signal_research_bundle_visibility" in s]
        assert len(s1) == 1 and len(s2) == 1, [s[:80] for s, _ in ahora]
        # (c) el control: el SQL de antes SI trae el patron caro
        assert _caros(antes["S1"]), antes["S1"]
        assert _caros(antes["S2"]), antes["S2"]
        # (c) P16: ninguna sentencia de la pasada lo trae (las de cursor tambien)
        for s, p in planes:
            assert not _caros(p), (s, _caros(p))
        assert cursor.outcome_id > 0 and cursor.observation_id > 0
        # (b) bloques: S1 y S2 tocan menos de la decima parte; la pasada ENTERA (con las del cursor), menos de un tercio
        b_antes = {k: _bloques(v) for k, v in antes.items()}
        b_ahora = {"S1": _bloques(s1[0]), "S2": _bloques(s2[0]), "pasada": sum(_bloques(p) for _, p in planes)}
        print(f"\n(b) bloques (hit+read) antes {b_antes} ahora {b_ahora}")
        assert b_ahora["S1"] * 10 < b_antes["S1"] and b_ahora["S2"] * 10 < b_antes["S2"], (b_antes, b_ahora)
        assert b_ahora["pasada"] * 3 < b_antes["S1"] + b_antes["S2"], (b_antes, b_ahora)
    finally:
        await _fuera(c, esquema)


# ----------------------------------------------------------------------------------------------------- (d)
async def _con_transaccion_abierta(margen: int, monkeypatch) -> bool:
    """Una observacion x reparte su id y NO confirma; otra y, despues, si. Pasa el certificador; x confirma; pasa
    otra vez. Da si x quedo certificada."""
    monkeypatch.setattr(sv, "_CURSOR_MARGEN_SEGUNDOS", margen)
    c, esquema = await _esquema()
    otra = await asyncpg.connect(_dsn())
    try:
        await senales_a_escala(c, await _reloj(c), 0.001)
        cursor = CertificationCursor()
        await run_certification_cycle(c, cursor=cursor)
        await otra.execute(f'SET search_path TO "{esquema}", public')
        tr = otra.transaction()
        await tr.start()
        x = await _nueva_observacion(otra, 1, None)  # x: su id es menor que el de y
        await _nueva_observacion(c, 2, None)  # y
        await run_certification_cycle(c, cursor=cursor)
        await tr.commit()
        await run_certification_cycle(c, cursor=cursor)
        return bool(await c.fetchval("SELECT count(*) FROM signal_research_bundle_visibility"
                                     " WHERE observation_id = $1 AND visibility_version = 2", x))
    finally:
        await otra.close()
        await _fuera(c, esquema)


@pytest.mark.asyncio
async def test_d_transaccion_abierta_no_se_pierde(monkeypatch):
    assert await _con_transaccion_abierta(sv._CURSOR_MARGEN_SEGUNDOS, monkeypatch)


@pytest.mark.asyncio
async def test_d_control_sin_margen_se_perderia(monkeypatch):
    assert not await _con_transaccion_abierta(0, monkeypatch)
