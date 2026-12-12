"""T41 PR-1 · P1: segundos de suma_ordenes por (activo, hora) sobre horas sinteticas del tamano de las de 140.

No es una prueba (pytest no lo recoge): una medida. Uso, con una base desechable que ya tenga sql/schema.sql:
    TEST_DATABASE_URL=postgresql:///<base>?host=/var/run/postgresql .venv/bin/python -m tests.p1_orderflow_orden [filas]
Siembra HORAS horas cerradas de cinta por activo (BTC `filas`, ETH 5/8 y SOL 1/4 de eso; 400 mil por defecto, el tope
de 140) en un esquema propio que borra al acabar, y suma una (activo, hora) por llamada.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg

from app import orderflow as of

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
HORAS = 3
# Filas de una hora por activo, como fraccion de las de BTC; precio de referencia.
ACTIVOS = {"BTC": (1.0, 80000), "ETH": (0.625, 3000), "SOL": (0.25, 150)}
# Una hora de cinta: ms al azar, un 10 % en 2000 rafagas (varias ejecuciones en el mismo ms), usd log-uniforme
# de 10 a 2 millones, los nueve venues.
SIEMBRA_SQL = """
INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)
SELECT $1::timestamptz + make_interval(secs => (CASE WHEN random() < 0.1 THEN (random() * 2000)::int * 1800
                                                      ELSE (random() * 3599999)::int END) / 1000.0),
       (ARRAY['binance_spot','binance_usdm','bybit_spot','bybit_linear','okx_spot','okx_swap','coinbase_spot',
              'bitget_usdt','deribit_perp'])[1 + floor(random() * 9)::int],
       $2, $3::numeric, round(u / $3, 8) + 1e-8, u, random() < 0.5, g::text
  FROM generate_series(1, $4) g, LATERAL (SELECT round(exp(ln(10) + random() * (ln(2e6) - ln(10)))::numeric, 2) + g * 0 AS u) x
"""


class _Adquisicion:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    async def __aenter__(self):
        return self._conexion

    async def __aexit__(self, *_exc) -> bool:
        return False


class _Pool:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    def acquire(self) -> _Adquisicion:
        return _Adquisicion(self._conexion)


async def main(filas: int) -> None:
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    schema = f"p1_{uuid.uuid4().hex}"
    await conn.execute(f'CREATE SCHEMA "{schema}"')
    await conn.execute(f'SET search_path TO "{schema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    try:
        await conn.execute(SCHEMA_SQL)
        h3 = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        await conn.execute("SELECT ensure_temporal_partitions(now(), 1, 2)")
        t = time.perf_counter()
        for k in range(HORAS, 0, -1):
            for activo, (fraccion, precio) in ACTIVOS.items():
                await conn.execute(SIEMBRA_SQL, h3 - k * timedelta(hours=1), activo, precio, int(filas * fraccion))
        await conn.execute("ANALYZE orderflow_cinta")
        total = await conn.fetchval("SELECT count(*) FROM orderflow_cinta")
        print(f"sembradas {total} filas en {time.perf_counter() - t:.1f} s", flush=True)
        medidas: dict[str, list[float]] = {a: [] for a in ACTIVOS}
        while hechas := await of.suma_ordenes(_Pool(conn), None, 1, ahora=h3 + timedelta(minutes=30)):
            for activo, hora, segundos, n in hechas:
                medidas[activo].append(segundos)
                print(f"{activo} {hora:%H}h {segundos:.2f} s {n} ordenes", flush=True)
        for activo, ss in medidas.items():
            print(f"{activo} filas/hora={int(filas * ACTIVOS[activo][0])} max_s={max(ss):.2f} media_s={sum(ss) / len(ss):.2f}")
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 400_000))
