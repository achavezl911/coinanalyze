"""data_gap de derivados con un solo modulo escritor (F2 lote 3): el mismo hueco escrito dos veces por app/derivados.py
(se inserta y luego se alarga en su misma fila) y la parada anterior dejan las MISMAS filas de data_gap que antes de
pasar el SQL a app/datos/data_gap.py. Las filas esperadas son las que daba fdf4a79 (GAP_SQL en app/derivados.py).
"""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import asyncpg
import pytest

from app import derivados as d

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
COLUMNAS = ("feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, expected_cadence, evidence_type,"
            " detection_reason, detection_source, status, resolved_at IS NOT NULL AS resuelta, recovered_at, recovered_by,"
            " recovery_attempts, last_recovery_attempt_at, resolution_reason, recovery_metadata::text")
RAZON = "decision T30a: un derivado en vivo que no se leyo no se rellena (el REST solo da el valor de ahora)"
META = '{"tabla": "derivados_vivo", "method": "derivados_sin_muestra"}'


@pytest.fixture
async def base():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"t30a_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    await conn.execute(f'CREATE SCHEMA "{schema}"; SET search_path TO "{schema}", public; SET TIME ZONE \'UTC\'')
    await conn.execute(SCHEMA_SQL)
    try:
        yield conn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


class Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self, timeout=None):
        yield self.conn


def ts(s: float) -> datetime:
    return datetime.fromtimestamp(s, UTC)


async def test_mismo_hueco_dos_veces_y_parada(base):
    t0 = datetime.now(UTC).replace(minute=0, second=0, microsecond=0).timestamp() - 3600
    col = d.Colector(None, t0)  # type: ignore[arg-type]
    col.huecos[("binance_usdm", "ETH", t0 + 10)] = (t0 + 30, "source_failure", "prueba " + "x" * 600)
    await d.escribe(Pool(base), None, col)
    col.huecos[("binance_usdm", "ETH", t0 + 10)] = (t0 + 70, "source_failure", "otra razon")  # el mismo, alargado
    await d.escribe(Pool(base), None, col)
    col.huecos[("binance_usdm", "ETH", t0 + 10)] = (t0 + 50, "source_failure", "mas corto")  # no lo acorta
    await d.escribe(Pool(base), None, col)
    col.huecos[("bybit_linear", "SOL", t0 + 10)] = (t0 + 10, "queue_full", "vacio")  # desde == hasta: nada
    await d.escribe(Pool(base), None, col)
    m = d.Muestra("bybit_linear", "SOL", int((t0 + 100) * 1000), t0 + 100, Decimal("1000.5"), Decimal("47385.6"),
                  Decimal("47405.14"), Decimal("0.00001806"), 1797235200000)
    await base.execute(d.FILA_SQL, *m.fila())
    assert await d.declara_parada_anterior(Pool(base), None, t0 + 400) == 1
    assert await d.declara_parada_anterior(Pool(base), None, t0 + 500) == 1  # la misma parada, alargada
    filas = [tuple(f) for f in await base.fetch(f"SELECT {COLUMNAS} FROM data_gap ORDER BY id")]
    assert filas == [
        ("derivados", "event_stream", "binance_usdm", "perp", "ETH", "5s", ts(t0 + 10), ts(t0 + 70), None,
         "source_failure", ("prueba " + "x" * 600)[:500], "app.derivados", "unrecoverable", True, None, None, 0, None,
         RAZON, META),
        ("derivados", "event_stream", "bybit_linear", "perp", "SOL", "5s", ts(t0 + 100), ts(t0 + 500), None,
         "collector_outage", "derivados: el servicio no corria; nadie leyo esta serie", "app.derivados",
         "unrecoverable", True, None, None, 0, None, RAZON, META),
    ]
