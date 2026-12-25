"""OJO11-06 · /metrics dice coinalyze_service_ok 1 de un colector que lleva tres horas sin latir; /api/healthz lo da por malo."""
# ruff: noqa: F811 - las fixtures de ojo11_base se piden por su nombre
from types import SimpleNamespace

import asyncpg
import pytest
from ojo11_base import base, dsn  # noqa: F401 (las fixtures)

from app.db import heartbeat, required_heartbeat_failures
from app.rutas import operacion


@pytest.mark.parametrize("horas", [pytest.param(3, id="muerto_hace_3h"), pytest.param(0, id="control_vivo")])
async def test_un_colector_muerto_no_sale_como_ok(dsn, horas):
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
    try:
        async with pool.acquire() as conn:
            await heartbeat(conn, "scalp", detail="vivo")
            await conn.execute("UPDATE pipeline_heartbeat SET updated_at = now() - make_interval(hours => $1)", horas)
            filas = await conn.fetch("SELECT service, status, updated_at, extract(epoch FROM now() - updated_at)::float8 AS lag_seconds "
                                     "FROM pipeline_heartbeat")
        umbral = operacion.heartbeat_max_age("scalp", operacion.healthz_required_max_ages())
        malo_en_healthz = bool(required_heartbeat_failures(filas, {"scalp": umbral}))
        r = await operacion.prometheus_metrics(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=pool))))
    finally:
        await pool.close()
    ok = 'coinalyze_service_ok{service="scalp"} 1' in r.body.decode()
    assert malo_en_healthz is (horas > 0)
    assert ok is not malo_en_healthz, f"sin latir {horas} h (limite {umbral:.0f} s): healthz lo da por malo y /metrics dice service_ok 1"
