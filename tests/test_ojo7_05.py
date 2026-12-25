"""OJO-7 · 05 · la copia diaria de 143 se hace a las 00:50Z, antes de la reposicion de las 02:45Z, y no se rehace nunca.

coin-copia-dato.sh da por copiado un dia que tiene fichero. Lo que coinalyze-cinta repone despues en ese mismo dia (es su trabajo: mira los
tres ultimos dias cerrados) no llega a la copia, que guarda para siempre las cifras cortas con su sha256 bueno. El guion de verdad lee la
base de verdad; la reposicion son las sentencias de app/orderflow.py que corre scripts/orderflow_repone.py."""

from __future__ import annotations

import asyncio
import gzip
import os
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import pytest

from app import orderflow as OF

GUION = Path(__file__).resolve().parents[1] / "deploy/143/coin-copia-dato.sh"
VENUE, BTC = "binance_usdm", "BTC"


@pytest.fixture(scope="module", autouse=True)
def _hoy():
    """El dia de las pruebas, leido al empezarlas y no al importar el fichero (tests/test_reloj_al_importar.py)."""
    global HOY, AYER, MINUTO
    HOY = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    AYER = HOY - timedelta(days=1)
    MINUTO = AYER + timedelta(hours=5, minutes=7)


def _celda(usd: int) -> dict[Decimal, list]:
    base = Decimal(usd) / 100_000
    return dict([(Decimal(100_000), [base, Decimal(0), Decimal(usd), Decimal(0), 1, 0])])


async def _repone(usd: int) -> None:
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"], server_settings=dict(timezone="UTC"))
    try:
        async with c.transaction():
            await OF.repone_minuto(c, BTC, MINUTO, VENUE, _celda(usd), 1, [])
    finally:
        await c.close()


async def _limpia() -> None:
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    await c.execute("SELECT ensure_temporal_partitions()")
    await c.execute("DELETE FROM orderflow_celda; DELETE FROM orderflow_cobertura")
    await c.close()


@pytest.fixture
def copia(tmp_path):
    asyncio.run(_limpia())
    (tmp_path / "prodsql").write_text(f'#!/bin/sh\nPGTZ=UTC exec psql -X -q -At -v ON_ERROR_STOP=1 -d "{os.environ["TEST_DATABASE_URL"]}" -c "$1"\n')
    (tmp_path / "prodsql").chmod(0o755)
    texto = GUION.read_text().replace("/srv/coinanalyze/harness/bin/prodsql", f"{tmp_path}/prodsql").replace("=/mnt/k01b/", f"={tmp_path}/k01b/")
    (tmp_path / "copia.sh").write_text(texto)

    def corre() -> float:
        r = subprocess.run(["bash", str(tmp_path / "copia.sh"), "flujo-minuto", f"{AYER:%F}"], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        with gzip.open(tmp_path / f"k01b/copia-dato/flujo-minuto/flujo-minuto-{AYER:%F}.psv.gz", "rt") as f:
            return sum(float(x.split("|")[3]) for x in f)
    yield corre
    asyncio.run(_limpia())


def test_control_repuesto_antes_de_copiar(copia):
    asyncio.run(_repone(40_000))
    asyncio.run(_repone(1_000_000))
    assert copia() == 1_000_000


def test_repuesto_despues_de_copiar(copia):
    asyncio.run(_repone(40_000))  # lo que se oyo: un minuto corto
    assert copia() == 40_000  # 00:50Z
    asyncio.run(_repone(1_000_000))  # 02:45Z
    assert copia() == 1_000_000  # cualquier corrida de despues, tambien a mano
