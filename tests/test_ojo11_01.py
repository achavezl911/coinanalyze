"""OJO11-01 · sql/schema.sql a medias deja en la base la version de 5 tablas de ensure_temporal_partitions (la que trae la
migracion incrustada, confirmada por su COMMIT) y el release viejo vuelve a arrancar con ella: a los tres dias no hay particion
para la cinta, los minutos, el libro ni los derivados.

La averia es la corriente: el release que entra cambia un CHECK de derivados_vivo (lo hizo L68) y otro rol esta leyendo la tabla
(el archivador, el vigia: wait_db_quiet solo mira las sesiones del rol de la aplicacion). lock_timeout -> «schema apply failed»."""
# ruff: noqa: F811 - las fixtures de ojo11_base se piden por su nombre
import asyncio
import subprocess
from datetime import timedelta

import asyncpg
from ojo11_base import RAIZ, SOCKET, base, dsn, psql  # noqa: F401 (las fixtures)

from app.partitioning import PARTITIONED_TEMPORAL_TABLES, ensure_temporal_partitions


async def _escena(dsn, base, lector):
    c, otro = await asyncpg.connect(dsn), await asyncpg.connect(dsn)
    try:
        # la base de un release anterior: el CHECK de derivados_vivo de antes
        await c.execute("ALTER TABLE derivados_vivo DROP CONSTRAINT derivados_vivo_symbol_check")
        await c.execute("ALTER TABLE derivados_vivo ADD CONSTRAINT derivados_vivo_symbol_check CHECK (symbol IN ('BTC','ETH','SOL'))")
        tx = otro.transaction()
        await tx.start()
        if lector:
            await otro.fetch("SELECT count(*) FROM derivados_vivo")
        # como apply_schema() de deploy-coinalyze, con la espera corta
        r = await asyncio.to_thread(psql, base, "-f", str(RAIZ / "sql/schema.sql"),
                                    env={"PGOPTIONS": "-c lock_timeout=1s -c statement_timeout=300s"})
        await tx.rollback()
        await ensure_temporal_partitions(c)  # el release viejo arranca (app/db.py)
        ahora = await c.fetchval("SELECT now()")
        luego = ahora + timedelta(days=3)
        await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 0, 2)", luego)  # y la poda de cada hora, a los tres dias
        sin = sorted([t for t in PARTITIONED_TEMPORAL_TABLES if await c.fetchval("SELECT to_regclass($1) IS NULL", f"{t}_p{luego:%Y%m%d}")])
        return r, sin
    finally:
        await otro.close()
        await c.close()


def _k16(base):
    """El oraculo vivo de K16 («la funcion viva gestiona las tablas»), con su misma lista."""
    guion = (RAIZ / "harness/checks/K16-particiones.sh").read_text(encoding="utf-8")
    lista = next(x for x in guion.splitlines() if x.startswith("GESTIONADAS=")).split('"')[1].split()
    cuerpo = subprocess.run(["psql", "-X", "-At", "-h", SOCKET, "-d", base, "-c",
                             "SELECT pg_get_functiondef(oid) FROM pg_proc WHERE proname='ensure_temporal_partitions'"],
                            capture_output=True, text=True, check=True).stdout
    return all(t in cuerpo for t in lista), len(lista)


def test_control_el_esquema_entero_gestiona_las_16(base, dsn):
    r, sin = asyncio.run(_escena(dsn, base, lector=False))
    assert r.returncode == 0, r.stderr[-300:]
    assert sin == [] and _k16(base)[0]


def test_un_esquema_a_medias_no_encoge_la_lista_de_particiones(base, dsn):
    r, sin = asyncio.run(_escena(dsn, base, lector=True))
    assert r.returncode != 0 and "lock timeout" in r.stderr
    verde, mira = _k16(base)
    assert sin == [], f"psql rc={r.returncode}; a los 3 dias, {len(sin)} de 16 tablas sin particion ({', '.join(sin)}); K16 verde={verde}, mira {mira}"
