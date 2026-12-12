"""T41 PR-2 · P1: segundos de suma_tamanos por (activo, dia) sobre horas sinteticas del tamano de las de 140.

No es una prueba (pytest no lo recoge): una medida. Uso, con una base desechable que ya tenga sql/schema.sql:
    TEST_DATABASE_URL=postgresql:///<base>?host=/var/run/postgresql .venv/bin/python -m tests.p1_orderflow_tamano [filas]
Siembra HORAS horas de cinta por activo al principio de un dia cerrado (BTC `filas`, ETH 5/8 y SOL 1/4; 400 mil por
defecto, el tope de 140) con la siembra de tests/p1_orderflow_orden.py, en un esquema propio que borra al acabar. Mide
cada trozo de una hora (TAMANO_HORA_SQL) y el dia entero por suma_tamanos (HORAS llenas y el resto vacias): el dia
de 140 se ESCALA a 24 x la hora.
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
from tests.p1_orderflow_orden import ACTIVOS, SIEMBRA_SQL, _Pool

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
HORAS = 3
DIA = datetime(2026, 12, 20, tzinfo=UTC)


async def main(filas: int) -> None:
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    schema = f"p1_{uuid.uuid4().hex}"
    await conn.execute(f'CREATE SCHEMA "{schema}"')
    await conn.execute(f'SET search_path TO "{schema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    try:
        await conn.execute(SCHEMA_SQL)
        await conn.execute("SELECT ensure_temporal_partitions($1, 1, 1)", DIA)
        t = time.perf_counter()
        for h in range(HORAS):
            for activo, (fraccion, precio) in ACTIVOS.items():
                await conn.execute(SIEMBRA_SQL, DIA + h * timedelta(hours=1), activo, precio, int(filas * fraccion))
        for activo in ACTIVOS:  # la cinta empieza a las 00:00Z en punto: el dia esta entero
            await conn.execute("INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) "
                               "VALUES ($1,'okx_swap',$2,1,1,1,true,'cero')", DIA, activo)
        await conn.execute("ANALYZE orderflow_cinta")
        total = await conn.fetchval("SELECT count(*) FROM orderflow_cinta")
        print(f"sembradas {total} filas en {time.perf_counter() - t:.1f} s", flush=True)
        horas: dict[str, list[float]] = {a: [] for a in ACTIVOS}
        for h in range(HORAS):
            for activo in ACTIVOS:
                t = time.perf_counter()
                async with conn.transaction():
                    await conn.execute(of.ORDEN_TIMEOUT)
                    r = await conn.fetch(of.TAMANO_HORA_SQL, activo, DIA + h * timedelta(hours=1))
                horas[activo].append(time.perf_counter() - t)
                print(f"{activo} hora {h} {horas[activo][-1]:.2f} s {sum(x['n'] for x in r)} ordenes {len(r)} celdas",
                      flush=True)
        for activo, dia, segundos, n in await of.suma_tamanos(_Pool(conn), None, 10,
                                                              ahora=DIA + timedelta(days=1, minutes=30)):
            ss = horas[activo]
            print(f"{activo} {dia} suma_tamanos {segundos:.1f} s ({HORAS} h llenas) filas_dia={n} "
                  f"filas/hora={int(filas * ACTIVOS[activo][0])} hora_max_s={max(ss):.2f} "
                  f"hora_media_s={sum(ss) / len(ss):.2f} dia_escalado_s={24 * max(ss):.0f}", flush=True)
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 400_000))
