"""FIN1-N6 · coinalyze_service_ok de /metrics es el juicio de /api/healthz: la palabra guardada de un colector muerto no caduca sola."""
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest
from ojo11_base import base, dsn  # noqa: F401 (las fixtures)

from app.db import (
    healthz_required_max_ages,
    heartbeat,
    heartbeat_max_age,
    required_heartbeat_failures,
)
from app.rutas import operacion

# ruff: noqa: F811 - las fixtures se piden por su nombre


async def _metrics(pool):
    r = await operacion.prometheus_metrics(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=pool))))
    return {m[1]: int(m[2]) for m in re.finditer(r'(?m)^coinalyze_service_ok\{service="([^"]+)"\} (\d)$', r.body.decode())}


@pytest.mark.parametrize("servicio", ["scalp", "scalp:0/1", "daily", "ingest:metrics_5m", "orderflow", "uno_nuevo"])
async def test_service_ok_es_el_juicio_de_healthz_en_el_borde(dsn, servicio):
    """Cada servicio con SU limite, un segundo a cada lado; y el que no dice «ok», tampoco recien latido."""
    tope = heartbeat_max_age(servicio, healthz_required_max_ages())
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
    try:
        for status, edad, sano in (("ok", tope - 1, 1), ("ok", tope + 1, 0), ("degraded", 0, 0), ("error", 0, 0), ("ok", 0, 1)):
            await heartbeat(pool, servicio, status=status)
            await pool.execute("UPDATE pipeline_heartbeat SET updated_at = now() - make_interval(secs => $1)", edad)
            assert await _metrics(pool) == {servicio: sano}, (status, edad)
            fila = {"service": servicio, "status": status, "updated_at": datetime.now(UTC) - timedelta(seconds=edad)}
            assert bool(required_heartbeat_failures([fila], {servicio: tope})) is not bool(sano)
    finally:
        await pool.close()
