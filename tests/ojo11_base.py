"""OJO-11 · una base propia ojo11_* por prueba, con el esquema de verdad; se tira al acabar."""
import asyncio
import os
import subprocess
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import asyncpg
import pytest
from borra_base import borra_base

RAIZ = Path(__file__).resolve().parents[1]
SOCKET = parse_qs(urlsplit(os.environ.get("TEST_DATABASE_URL", "")).query).get("host", ["/var/run/postgresql"])[0]  # el de la prueba


def psql(base, *args, env=None):
    return subprocess.run(["psql", "-X", "-h", SOCKET, "-d", base, "-v", "ON_ERROR_STOP=1", *args],
                          capture_output=True, text=True, env={**os.environ, **(env or {})})


def tira(nombre):
    async def fuera():
        adm = await asyncpg.connect(f"postgresql:///postgres?host={SOCKET}")
        try:
            await borra_base(adm, nombre)
        finally:
            await adm.close()

    asyncio.run(fuera())


@pytest.fixture
def base():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"ojo11_{uuid.uuid4().hex[:10]}"
    subprocess.run(["createdb", "-h", SOCKET, nombre], check=True)
    try:
        r = psql(nombre, "-q", "-f", str(RAIZ / "sql/schema.sql"))
        assert r.returncode == 0, r.stderr[-500:]
        yield nombre
    finally:
        tira(nombre)


@pytest.fixture
def dsn(base):
    return f"postgresql:///{base}?host={SOCKET}"
