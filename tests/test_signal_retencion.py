import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

from app import daily_agg

TABLAS = ("signal_observation", "signal_outcome", "signal_outcome_final_visibility",
          "signal_research_bundle_visibility", "signal_execution_snapshot",
          "signal_replay_frame", "signal_walk_forward_manifest")
AHORA = datetime(2026, 12, 14, tzinfo=UTC)
CORTE = AHORA - timedelta(days=365)


@pytest.fixture
async def base(tmp_path):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL")
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    schema = "ret_" + uuid4().hex
    try:
        await conn.execute(f"CREATE SCHEMA {schema}; SET search_path={schema}, public")
        await conn.execute(Path("sql/schema.sql").read_text())
        for dias in (400, 100):
            ts = AHORA - timedelta(days=dias)
            oid = await conn.fetchval("""
                INSERT INTO signal_observation(
                    observed_at, observed_minute, symbol, signal_family, is_periodic, is_transition,
                    logic_version, evidence_version, sampling_version, decision_status, direction,
                    actionable, state, confidence, reason, long_score, short_score, evidence_coverage_pct,
                    collector_shard_index, collector_shard_count, decision_fingerprint, evidence, created_at)
                VALUES ($1,$1,'BTCUSDT_PERP.A','scalp',false,true,'v1',1,1,'not_evaluable','unavailable',
                    false,'test','media','test',0,0,0,0,1,repeat('a',64),'{}',$1) RETURNING observation_id
            """, ts)
            outcome = await conn.fetchval("""
                INSERT INTO signal_outcome(observation_id,horizon_minutes,window_start,window_end,
                    due_at,next_attempt_at,path_start_delay_seconds,bars_expected,created_at)
                VALUES ($1,1,$2,$2::timestamptz + interval '1 min',$3,$3,0,1,$2) RETURNING outcome_id
            """, oid, ts, ts + timedelta(minutes=2))
            await conn.execute("""INSERT INTO signal_outcome_final_visibility
                VALUES (default,$1,1,1,'evaluated',$2,$2,$2)""", outcome, ts)
            await conn.execute("""INSERT INTO signal_research_bundle_visibility
                VALUES (default,$1,1,6,1,1,1,$2,$2)""", oid, ts)
            await conn.execute("""INSERT INTO signal_execution_snapshot
                (observation_id,snapshot_version,exchange,captured_at,status,created_at)
                VALUES ($1,1,'bybit',$2,'error',$2)""", oid, ts)
            await conn.execute("""INSERT INTO signal_replay_frame
                VALUES (default,$1,1,$2,repeat('a',64),'{}',$2)""", oid, ts)
            await conn.execute("""INSERT INTO signal_walk_forward_manifest
                VALUES (default,1,$1,$2,$3,1,1,1,1,'fixed_kernel_no_selection_v1',md5($1)||md5($1),'{}')
                """, f"m{dias}", ts, ts + timedelta(days=1))
        path = tmp_path / "MANIFIESTO.tsv"
        path.write_text("".join(
            f"{t}\t{mes}-01T00:00:00Z\t1\t100\t{'a'*64}\t2026-11-01T00:00:00Z\n"
            for mes in ("2025-11", "2026-09") for t in TABLAS))
        yield conn, path
    finally:
        if conn.is_in_transaction():
            await conn.execute("ROLLBACK")
        await conn.execute(f"DROP SCHEMA {schema} CASCADE")
        await conn.close()


async def test_archivado(base, caplog):
    conn, path = base
    caplog.set_level(logging.INFO)
    await daily_agg.retencion_senales(conn, None, CORTE, path)
    for tabla in TABLAS:
        assert [r[0] for r in await conn.fetch(f"SELECT created_at FROM {tabla}")] == [AHORA - timedelta(days=100)]
    assert "2025-11" in caplog.text and "filas=7" in caplog.text


async def test_guardas(base):
    conn, path = base
    assert await conn.fetchval("SELECT signal_retencion($1,10)", CORTE) == 0
    for manual in (False, True):
        if manual:
            await conn.execute("""
                SET app.signal_retencion = 'on';
                SET app.signal_mes_archivado = '2025-11-01';
                SET app.signal_archivado_hasta = '2026-11-01T00:00:00Z'
            """)
        for tabla in TABLAS:
            for sql in (f"DELETE FROM {tabla}", f"UPDATE {tabla} SET created_at=now()", f"TRUNCATE {tabla} CASCADE"):
                with pytest.raises(asyncpg.ObjectNotInPrerequisiteStateError):
                    async with conn.transaction():
                        await conn.execute(sql)
    # Un intento de evaluacion posterior al archivo invalida la copia de esa fila.
    await conn.execute("UPDATE signal_outcome SET last_attempt_at=$1", AHORA)
    await daily_agg.retencion_senales(conn, None, CORTE, path)
    for tabla in TABLAS:
        assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 2


async def test_incompleto(base, caplog):
    conn, path = base
    path.write_text(path.read_text().split("\n", 1)[1])
    await daily_agg.retencion_senales(conn, None, CORTE, path)
    assert "sin_archivar=2025-11" in caplog.text
    for tabla in TABLAS:
        assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 2


async def test_limites(base, caplog, monkeypatch):
    conn, path = base
    caplog.set_level(logging.INFO)
    llamadas = []
    fetchval = asyncpg.Connection.fetchval

    async def mide(self, query, *args, **kwargs):
        n = await fetchval(self, query, *args, **kwargs)
        if "signal_retencion(" in query:
            llamadas.append(n)
        return n

    monkeypatch.setattr(asyncpg.Connection, "fetchval", mide)
    await daily_agg.retencion_senales(conn, None, CORTE, path, segundos=0)
    assert llamadas == []
    assert "lotes=0" in caplog.text
    await daily_agg.retencion_senales(conn, None, CORTE, path, lote=2)
    assert llamadas == [2, 2, 2, 1]
    assert "filas=7 lotes=4" in caplog.text
