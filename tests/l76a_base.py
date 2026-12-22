"""Lo comun de test_l76a_tope y test_l76a_archivo: UN esquema por fichero (sql/schema.sql tarda) y K04 entero contra el."""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]


def ayer() -> int:
    """Las 00:00Z de ayer (el lienzo tiene particiones alrededor de hoy). Se llama en cada prueba, no al importar."""
    return int(time.time()) // 86400 * 86400 - 86400


def _psql(orden: str) -> None:
    subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", os.environ["TEST_DATABASE_URL"]], input=orden, text=True,
                   check=True, capture_output=True)


@pytest.fixture(scope="module")
def nombre():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    n = f"l76a_{uuid.uuid4().hex}"
    _psql(f'CREATE SCHEMA "{n}";\nSET search_path TO "{n}", public;\nSET TIME ZONE \'UTC\';\n'
          + (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
          + "\nINSERT INTO market_assets(base_asset) VALUES('BTC'),('ETH') ON CONFLICT DO NOTHING;"
            "\nINSERT INTO symbols(symbol,base_asset) VALUES('BTCUSDT_PERP.A','BTC'),('ETHUSDT_PERP.A','ETH') ON CONFLICT DO NOTHING;")
    yield n
    _psql(f'DROP SCHEMA IF EXISTS "{n}" CASCADE')


@pytest.fixture
async def esquema(nombre):
    """(esquema, conexion), con las tablas vacias."""
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"],
                              server_settings={"search_path": f"{nombre},public", "timezone": "UTC"})
    try:
        tablas = await c.fetch("SELECT c.relname FROM pg_class c WHERE c.relnamespace = $1::regnamespace AND c.relkind IN ('r','p') "
                               "AND NOT c.relispartition AND c.relname ~ '^(data_gap|orderflow_|liquidations|pipeline_heartbeat|ohlcv)'",
                               nombre)
        await c.execute("TRUNCATE " + ", ".join(f'"{t["relname"]}"' for t in tablas) + " RESTART IDENTITY")
        yield nombre, c
    finally:
        await c.close()


@pytest.fixture
def k04(nombre, tmp_path):
    prodsql = tmp_path / "bin/prodsql"
    prodsql.parent.mkdir()
    prodsql.write_text('#!/bin/sh\nexec psql -X -q -At -v ON_ERROR_STOP=1 -d "$TEST_DATABASE_URL" -c "$1"\n')
    prodsql.chmod(0o755)

    def corre() -> tuple[int, str]:
        p = subprocess.run(["bash", str(RAIZ / "harness/checks/K04-huecos.sh")], capture_output=True, text=True, env={
            **os.environ, "K04_HARNESS": str(tmp_path), "PGOPTIONS": f"-c search_path={nombre},public -c timezone=UTC"})
        return p.returncode, p.stdout + p.stderr
    return corre
