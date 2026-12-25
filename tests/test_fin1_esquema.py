"""FIN1-N1 · un sql/schema.sql que se para en CUALQUIER orden deja funciones de particiones que gestionan, al menos, las tablas
particionadas que hay. Antes la copia de la migracion incrustada confirmaba una lista de cinco y la de verdad venia 1.270 lineas despues.

Se mide por lo que hacen, no por su texto: para cada tabla particionada del catalogo, la particion de dentro de tres dias y el
portero de la retencion. Lo que hay tras un corte dentro de una transaccion es lo de su ultimo COMMIT: se mira tras cada orden que
no deja ninguna abierta (eso son todos los cortes) y, ademas, once ficheros cortados de verdad pasan por psql."""
import asyncio
import re
import subprocess

import asyncpg
import pytest
from ojo11_base import RAIZ, SOCKET, base, dsn, psql, tira  # noqa: F401 (las fixtures)

from app.partitioning import PARTITIONED_TEMPORAL_TABLES, ensure_temporal_partitions

# ruff: noqa: F811 - las fixtures se piden por su nombre
ESQUEMA = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
MIGRACION = (RAIZ / "sql/migrations/20260809_temporal_partitioning.sql").read_text(encoding="utf-8")
PIEZA = re.compile(r"--[^\n]*|'(?:[^']|'')*'|(\$[a-zA-Z_]*\$).*?\1|;", re.S)
PARTICIONADAS = "SELECT relname::text FROM pg_class WHERE relkind='p' AND relnamespace='public'::regnamespace ORDER BY 1"


def ordenes(texto: str) -> list[str]:
    """Las ordenes de un guion SQL: un «;» fuera de comentarios, comillas y dolares."""
    fuera, desde = [], 0
    for m in PIEZA.finditer(texto):
        if m[0] == ";":
            fuera.append(texto[desde:m.end()])
            desde = m.end()
    assert not re.sub(r"--[^\n]*", "", texto[desde:]).strip()
    return fuera


async def _lo_que_no_gestiona(conn) -> dict[str, list[str]]:
    """{funcion: tablas particionadas que no lleva}. No deja nada en la base."""
    tablas = [r[0] for r in await conn.fetch(PARTICIONADAS)]
    falta: dict[str, list[str]] = {}
    if not tablas:
        return falta
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute("SELECT ensure_temporal_partitions(now() + interval '3 days', 0, 0)")
        for t in tablas:
            if await conn.fetchval("SELECT to_regclass($1 || '_p' || to_char((now() + interval '3 days') AT TIME ZONE 'UTC', 'YYYYMMDD')) IS NULL", t):
                falta.setdefault("ensure", []).append(t)
            try:
                async with conn.transaction():
                    await conn.fetchval("SELECT drop_expired_temporal_partitions($1, '-infinity')", t)
            except asyncpg.RaiseError:
                falta.setdefault("drop", []).append(t)
    finally:
        await tx.rollback()
    return falta


async def _recorre(dsn: str) -> tuple[dict[str, dict], int]:
    """Aplica el esquema orden a orden y mira tras cada una que no deja una transaccion abierta."""
    malos, cortes = {}, 0
    conn = await asyncpg.connect(dsn)
    try:
        for n, orden in enumerate(ordenes(ESQUEMA)):
            await conn.execute(orden)
            if conn.is_in_transaction():
                continue
            cortes += 1
            if falta := await _lo_que_no_gestiona(conn):
                malos[f"orden {n}"] = falta
    finally:
        await conn.close()
    return malos, cortes


def _huella(base: str) -> str:
    """Tablas, columnas, restricciones, indices, disparadores, funciones, ficheros en disco y filas de las semillas."""
    r = psql(base, "-At", "-c", """
        SELECT 'c', c.relname, c.oid, c.relfilenode, c.relkind::text FROM pg_class c WHERE c.relnamespace='public'::regnamespace
        UNION ALL SELECT 'a', c.relname, a.attnum, a.atttypid, a.attname || a.attnotnull FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
                   WHERE c.relnamespace='public'::regnamespace AND a.attnum > 0
        UNION ALL SELECT 'k', conname, oid, conrelid, pg_get_constraintdef(oid) || convalidated FROM pg_constraint WHERE connamespace='public'::regnamespace
        UNION ALL SELECT 't', tgname, t.oid, tgrelid, pg_get_triggerdef(t.oid) FROM pg_trigger t
        UNION ALL SELECT 'f', proname, oid, 0, prosrc FROM pg_proc WHERE pronamespace='public'::regnamespace
        UNION ALL SELECT 's', symbol, xmin::text::bigint, 0, paso::text FROM orderflow_paso
        UNION ALL SELECT 'm', name, xmin::text::bigint, 0, '' FROM schema_migration
        ORDER BY 1, 2, 3, 4""")
    assert r.returncode == 0, r.stderr[-400:]
    return r.stdout


@pytest.fixture
def vacia(base):
    """Otra base al lado de la que ya tiene el esquema, sin nada."""
    nombre = f"{base}_v"
    subprocess.run(["createdb", "-h", SOCKET, nombre], check=True)
    try:
        yield nombre
    finally:
        tira(nombre)


def _pon_las_de_cinco(base: str) -> None:
    """La base que dejo un corte del esquema de antes: las dos funciones, con la lista de cinco de la migracion."""
    i = MIGRACION.index("CREATE OR REPLACE FUNCTION ensure_temporal_partitions(")
    r = psql(base, "-q", "-c", MIGRACION[i: MIGRACION.index("CREATE OR REPLACE FUNCTION apply_temporal_retention(")])
    assert r.returncode == 0, r.stderr[-400:]


def test_ningun_corte_deja_una_tabla_sin_gestionar_en_una_base_vacia(vacia):
    malos, cortes = asyncio.run(_recorre(f"postgresql:///{vacia}?host={SOCKET}"))
    assert cortes >= ESQUEMA.count("\nCOMMIT;\n") > 15 and not malos, malos


def test_ningun_corte_encoge_la_lista_de_una_base_que_ya_funciona(base, dsn):
    malos, cortes = asyncio.run(_recorre(dsn))
    assert cortes >= ESQUEMA.count("\nCOMMIT;\n") > 15 and not malos, malos


def test_una_base_ya_a_medias_se_cura_en_la_primera_transaccion(base, dsn):
    _pon_las_de_cinco(base)

    async def corre():
        conn = await asyncpg.connect(dsn)
        try:
            antes = await _lo_que_no_gestiona(conn)
            await conn.execute(ESQUEMA[: ESQUEMA.index("\nCOMMIT;\n") + len("\nCOMMIT;\n")])
            return antes, await _lo_que_no_gestiona(conn)
        finally:
            await conn.close()

    antes, luego = asyncio.run(corre())
    assert len(antes["ensure"]) == len(antes["drop"]) == len(PARTITIONED_TEMPORAL_TABLES) - 5  # el control: el medidor lo ve
    assert luego == {}


@pytest.mark.parametrize("sobre", ["vacia", "con_esquema"])
def test_once_ficheros_cortados_y_despues_entero(sobre, base, vacia):
    """psql con el fichero cortado de verdad (el corte cae casi siempre dentro de una transaccion) y, encima, el fichero entero."""
    destino = vacia if sobre == "vacia" else base
    todas = ordenes(ESQUEMA)

    async def mira():
        conn = await asyncpg.connect(f"postgresql:///{destino}?host={SOCKET}")
        try:
            if await conn.fetchval("SELECT to_regproc('ensure_temporal_partitions') IS NOT NULL"):
                await ensure_temporal_partitions(conn)  # el release que sigue activo arranca (app/db.py)
            return await _lo_que_no_gestiona(conn)
        finally:
            await conn.close()

    for k in range(1, 12):
        n = len(todas) * k // 12 + k
        r = subprocess.run(["psql", "-X", "-q", "-h", SOCKET, "-d", destino, "-v", "ON_ERROR_STOP=1"], input="".join(todas[:n]),
                           capture_output=True, text=True, check=False)
        assert r.returncode == 0, (n, r.stderr[-300:])
        assert asyncio.run(mira()) == {}, f"cortado tras la orden {n} de {len(todas)}"
    assert psql(destino, "-q", "-f", str(RAIZ / "sql/schema.sql")).returncode == 0
    r = psql(destino, "-At", "-c", PARTICIONADAS)
    assert set(r.stdout.split()) == PARTITIONED_TEMPORAL_TABLES


def test_una_segunda_pasada_entera_no_cambia_nada(base):
    antes = _huella(base)
    assert psql(base, "-q", "-f", str(RAIZ / "sql/schema.sql")).returncode == 0
    assert _huella(base) == antes and antes.count("\n") > 1000


def _k16(base: str, tmp_path) -> subprocess.CompletedProcess:
    canal = tmp_path / "prodsql"
    canal.write_text(f'#!/bin/sh\nexec psql -X -A -F"|" -t -q -v ON_ERROR_STOP=1 -h {SOCKET} -d {base} -c "$1"\n')
    canal.chmod(0o755)
    return subprocess.run(["bash", str(RAIZ / "harness/checks/K16-particiones.sh")], capture_output=True, text=True, check=False,
                          env={"PATH": "/usr/bin:/bin", "REPO": str(RAIZ), "K16_PRODSQL": str(canal)})


def test_k16_mira_todas_las_tablas_del_catalogo(base, tmp_path):
    r = _k16(base, tmp_path)
    assert r.returncode == 0 and f"gestionan las {len(PARTITIONED_TEMPORAL_TABLES)} tablas particionadas" in r.stdout, r.stdout + r.stderr


def test_k16_enrojece_con_la_base_a_medias_de_antes(base, tmp_path):
    _pon_las_de_cinco(base)
    r = _k16(base, tmp_path)
    fuera = PARTITIONED_TEMPORAL_TABLES - {"futures_trades_realtime", "spot_trades_realtime", "orderbook_snapshot", "liquidations_realtime",
                                           "scalp_signal_snapshot"}
    assert r.returncode == 1, r.stdout + r.stderr
    assert {t for t in PARTITIONED_TEMPORAL_TABLES if f"ensure_temporal_partitions no gestiona {t}:" in r.stdout} == fuera
    assert {t for t in PARTITIONED_TEMPORAL_TABLES if f"drop_expired_temporal_partitions no gestiona {t}:" in r.stdout} == fuera


@pytest.mark.parametrize(("orden", "rc", "dice"), [
    ("CREATE TABLE orderflow_nueva (ts timestamptz) PARTITION BY RANGE (ts)", 1, "no gestiona orderflow_nueva"),
    ("CREATE TABLE orderflow (ts timestamptz) PARTITION BY RANGE (ts)", 1, "no gestiona orderflow:"),  # un trozo de otro nombre no vale
    ("DROP TABLE libro_honda", 0, "la funcion nombra tablas que 140 no tiene .*: libro_honda\n"),
    ("ALTER FUNCTION drop_expired_temporal_partitions(text, timestamptz) RENAME TO otra", 1, "drop_expired_temporal_partitions no gestiona libro_foto"),
], ids=["una_tabla_nueva", "un_nombre_dentro_de_otro", "un_nombre_sin_tabla", "sin_la_de_la_retencion"])
def test_k16_en_los_bordes(base, tmp_path, orden, rc, dice):
    assert psql(base, "-q", "-c", orden).returncode == 0
    r = _k16(base, tmp_path)
    assert r.returncode == rc and re.search(dice, r.stdout), r.stdout + r.stderr


def test_k16_no_lee_un_nombre_en_un_comentario(base, tmp_path):
    cuerpo = psql(base, "-At", "-c", "SELECT pg_get_functiondef('ensure_temporal_partitions'::regproc)").stdout
    assert psql(base, "-q", "-c", cuerpo.replace("        'libro_minuto',", "        -- 'libro_minuto',")).returncode == 0
    r = _k16(base, tmp_path)
    assert r.returncode == 1 and "ensure_temporal_partitions no gestiona libro_minuto:" in r.stdout, r.stdout + r.stderr


def test_el_control_de_k16_pasa():
    r = subprocess.run(["bash", str(RAIZ / "harness/checks/K16-control.bash")], capture_output=True, text=True, check=False,
                       env={"PATH": "/usr/bin:/bin", "REPO": str(RAIZ)})
    assert r.returncode == 0 and re.search(r"(?m)^(\d+) de \1 pasan", r.stdout), r.stdout[-1500:]
