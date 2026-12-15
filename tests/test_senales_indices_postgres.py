"""PR 28 · El despliegue conserva los indices antiguos hasta que el dueno los retire."""

from test_estructura_r2_esquema_postgres import (
    INDICES_ANTERIORES,
    SCHEMA_SQL,
    repone_indices,
)
from test_estructura_r2_esquema_postgres import conn as conn

CONSERVADOS = {
    "signal_execution_snapshot_book_ts_brin_idx",
    "signal_execution_snapshot_book_ts_idx",
    "signal_execution_snapshot_observation_id_exchange_key",
    "signal_execution_snapshot_observation_idx",
    "signal_execution_snapshot_pkey",
    "signal_observation_periodic_slot_uidx",
    "signal_observation_pkey",
    "signal_observation_symbol_ts_idx",
    "signal_observation_ts_brin_idx",
    "signal_outcome_due_idx",
    "signal_outcome_final_certify_idx",
    "signal_outcome_final_visibili_outcome_id_visibility_version_key",
    "signal_outcome_final_visibility_outcome_idx",
    "signal_outcome_final_visibility_pkey",
    "signal_outcome_final_visibility_verified_idx",
    "signal_outcome_observation_id_horizon_minutes_key",
    "signal_outcome_observation_idx",
    "signal_outcome_pkey",
    "signal_outcome_status_finalized_idx",
    "signal_replay_frame_asof_brin_idx",
    "signal_replay_frame_asof_idx",
    "signal_replay_frame_observation_id_key",
    "signal_replay_frame_pkey",
    "signal_research_bundle_visibi_observation_id_visibility_ver_key",
    "signal_research_bundle_visibility_observation_idx",
    "signal_research_bundle_visibility_pkey",
    "signal_research_bundle_visibility_verified_idx",
    "signal_walk_forward_manifest_cutoff_idx",
    "signal_walk_forward_manifest_manifest_hash_key",
    "signal_walk_forward_manifest_manifest_name_key",
    "signal_walk_forward_manifest_pkey",
}

async def _indices(conn):
    filas = await conn.fetch("""
        SELECT indexname, indexname::regclass::oid AS oid FROM pg_indexes
        WHERE schemaname = current_schema() AND starts_with(tablename, 'signal_')
    """)
    return {f["indexname"]: f["oid"] for f in filas}


async def _uso(conn):
    nombres = ", ".join(f"'{n}'" for n in INDICES_ANTERIORES)
    return await conn.fetch(f"""
        SELECT indexrelname, idx_scan, last_idx_scan, pg_relation_size(indexrelid) AS bytes
        FROM pg_stat_user_indexes
        WHERE schemaname = current_schema() AND indexrelname IN ({nombres})
        ORDER BY indexrelname;
    """)


async def test_a_base_nueva(conn):
    await conn.execute(SCHEMA_SQL)
    assert set(await _indices(conn)) == CONSERVADOS


async def _actualiza(conn):
    await conn.execute(repone_indices(SCHEMA_SQL))
    originales = await _indices(conn)
    assert originales.keys() == CONSERVADOS | INDICES_ANTERIORES.keys()
    for _ in range(2):
        await conn.execute(SCHEMA_SQL)
        assert await _indices(conn) == originales


async def test_b_dos_despliegues(conn):
    await _actualiza(conn)


async def test_c_retirada_y_redespliegue(conn):
    await _actualiza(conn)
    antes = await _uso(conn)
    assert len(antes) == 3
    assert all(f["idx_scan"] == 0 and f["last_idx_scan"] is None and f["bytes"] > 0 for f in antes)
    await conn.execute("SET lock_timeout = '5s';")
    for nombre in INDICES_ANTERIORES:
        await conn.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {nombre};")
    await conn.execute("RESET lock_timeout;")
    assert await _uso(conn) == []
    await conn.execute(SCHEMA_SQL)
    assert await _uso(conn) == []
    assert set(await _indices(conn)) == CONSERVADOS
