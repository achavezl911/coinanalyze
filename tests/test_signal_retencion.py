import asyncio
import hashlib
import logging
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from doble_sync import DobleSync

from app import daily_agg

TABLAS = ("signal_observation", "signal_outcome", "signal_outcome_final_visibility",
          "signal_research_bundle_visibility", "signal_execution_snapshot",
          "signal_replay_frame", "signal_walk_forward_manifest")
AHORA = datetime(2026, 12, 14, tzinfo=UTC)
CORTE = AHORA - timedelta(days=365)


async def planta(conn, dias):
    ts = AHORA - timedelta(days=dias)
    oid = await conn.fetchval("""
        INSERT INTO signal_observation(
            observed_at, observed_minute, symbol, signal_family, is_periodic, is_transition,
            logic_version, evidence_version, sampling_version, decision_status, direction,
            actionable, state, confidence, reason, long_score, short_score, evidence_coverage_pct,
            collector_shard_index, collector_shard_count, decision_fingerprint, evidence, created_at)
        VALUES ($1,$1,'BTCUSDT_PERP.A','scalp',false,true,'v1',1,1,'not_evaluable','unavailable',
            false,'test','media','test',0,0,0,0,1,repeat('a',64),'{}',$1) RETURNING observation_id
    """, ts)
    outcome = await conn.fetchval("""
        INSERT INTO signal_outcome(observation_id,horizon_minutes,window_start,window_end,
            due_at,next_attempt_at,path_start_delay_seconds,bars_expected,created_at)
        VALUES ($1,1,$2,$2::timestamptz + interval '1 min',$3,$3,0,1,$2) RETURNING outcome_id
    """, oid, ts, ts + timedelta(minutes=2))
    await conn.execute("""INSERT INTO signal_outcome_final_visibility
        VALUES (default,$1,1,1,'evaluated',$2,$2,$2)""", outcome, ts)
    await conn.execute("""INSERT INTO signal_research_bundle_visibility
        VALUES (default,$1,1,6,1,1,1,$2,$2)""", oid, ts)
    await conn.execute("""INSERT INTO signal_execution_snapshot
        (observation_id,snapshot_version,exchange,captured_at,status,created_at)
        VALUES ($1,1,'bybit',$2,'error',$2)""", oid, ts)
    await conn.execute("""INSERT INTO signal_replay_frame
        VALUES (default,$1,1,$2,repeat('a',64),'{}',$2)""", oid, ts)
    await conn.execute("""INSERT INTO signal_walk_forward_manifest
        VALUES (default,1,$1,$2,$3,1,1,1,1,'fixed_kernel_no_selection_v1',md5($1)||md5($1),'{}')
        """, f"m{dias}", ts, ts + timedelta(days=1))


@pytest.fixture
async def base(tmp_path):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL")
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    schema = "ret_" + uuid4().hex
    try:
        await conn.execute(f"CREATE SCHEMA {schema}; SET search_path={schema}, public")
        await conn.execute(Path("sql/schema.sql").read_text())
        for dias in (400, 100):
            await planta(conn, dias)
        path = tmp_path / "MANIFIESTO.tsv"
        path.write_text("".join(
            f"{t}\t{mes}-01T00:00:00Z\t1\t100\t{'a'*64}\t2026-11-01T00:00:00Z\n"
            for mes in ("2025-11", "2026-09") for t in TABLAS))
        yield conn, path
    finally:
        if conn.is_in_transaction():
            await conn.execute("ROLLBACK")
        await conn.execute(f"DROP SCHEMA {schema} CASCADE")
        await conn.close()


async def test_archivado(base, caplog):
    conn, path = base
    caplog.set_level(logging.INFO)
    await daily_agg.retencion_senales(conn, None, CORTE, path)
    for tabla in TABLAS:
        assert [r[0] for r in await conn.fetch(f"SELECT created_at FROM {tabla}")] == [AHORA - timedelta(days=100)]
    assert "2025-11" in caplog.text and "filas=7" in caplog.text


async def test_guardas(base):
    conn, path = base
    assert await conn.fetchval("SELECT signal_retencion($1,10)", CORTE) == 0
    for manual in (False, True):
        if manual:
            await conn.execute("""
                SET app.signal_retencion = 'on';
                SET app.signal_mes_archivado = '2025-11-01';
                SET app.signal_archivado_hasta = '2026-11-01T00:00:00Z'
            """)
        for tabla in TABLAS:
            for sql in (f"DELETE FROM {tabla}", f"UPDATE {tabla} SET created_at=now()", f"TRUNCATE {tabla} CASCADE"):
                with pytest.raises(asyncpg.ObjectNotInPrerequisiteStateError):
                    async with conn.transaction():
                        await conn.execute(sql)
    # Un intento de evaluacion posterior al archivo invalida la copia de esa fila.
    await conn.execute("UPDATE signal_outcome SET last_attempt_at=$1", AHORA)
    await daily_agg.retencion_senales(conn, None, CORTE, path)
    for tabla in TABLAS:
        assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 2


async def test_incompleto(base, caplog):
    conn, path = base
    path.write_text(path.read_text().split("\n", 1)[1])
    await daily_agg.retencion_senales(conn, None, CORTE, path)
    assert "sin_archivar=2025-11" in caplog.text
    for tabla in TABLAS:
        assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 2


async def test_limites(base, caplog, monkeypatch):
    conn, path = base
    caplog.set_level(logging.INFO)
    llamadas = []
    fetchval = asyncpg.Connection.fetchval

    async def mide(self, query, *args, **kwargs):
        n = await fetchval(self, query, *args, **kwargs)
        if "signal_retencion(" in query:
            llamadas.append(n)
        return n

    monkeypatch.setattr(asyncpg.Connection, "fetchval", mide)
    await daily_agg.retencion_senales(conn, None, CORTE, path, segundos=0)
    assert llamadas == []
    assert "lotes=0" in caplog.text
    await daily_agg.retencion_senales(conn, None, CORTE, path, lote=2)
    assert llamadas == [2, 2, 2, 1]
    assert "filas=7 lotes=4" in caplog.text


async def test_corte_minimo(base):
    conn, path = base

    async def llama(dias):
        async with conn.transaction():
            await conn.execute("""SELECT set_config('app.signal_mes_archivado','2025-11-01',true),
                                         set_config('app.signal_archivado_hasta','2026-11-01T00:00:00Z',true)""")
            return await conn.fetchval("SELECT signal_retencion($1,100)", datetime.now(UTC) - timedelta(days=dias))

    for dias in (10, 179):
        with pytest.raises(asyncpg.RaiseError, match=r"posterior a now\(\) - 180 dias"):
            await llama(dias)
        for tabla in TABLAS:
            assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 2
    assert await llama(400) == 7
    for tabla in TABLAS:
        assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 1
    # El 180 vive en un solo sitio del SQL y es el minimo de app/config.py.
    from app.config import Settings
    sql = Path("sql/schema.sql").read_text()
    minimo = [m.ge for m in Settings.model_fields["SIGNAL_RETENTION_DAYS"].metadata if hasattr(m, "ge")]
    assert re.findall(r"minimo_dias CONSTANT int := (\d+);", sql) == [str(m) for m in minimo] == ["180"]
    assert len(re.findall(r"\b180\b", sql[sql.index("FUNCTION signal_retencion("):sql.index("-- <<< T11b")])) == 1


async def planta_mes(conn, ts, n):
    """n observaciones en 10 instantes desde ts (empates en la columna de tiempo) y sus hijas; n/10 manifiestos"""
    await conn.execute("""
        INSERT INTO signal_observation(
            observed_at, observed_minute, symbol, signal_family, is_periodic, is_transition,
            logic_version, evidence_version, sampling_version, decision_status, direction,
            actionable, state, confidence, reason, long_score, short_score, evidence_coverage_pct,
            collector_shard_index, collector_shard_count, decision_fingerprint, evidence, created_at)
        SELECT t,t,'BTCUSDT_PERP.A','scalp',false,true,'v1',1,1,'not_evaluable','unavailable',
            false,'test','media','test',0,0,0,0,1,repeat('a',64),'{}',t
        FROM generate_series(1,$2) g, LATERAL (SELECT $1::timestamptz + (g % 10) * interval '1 hour' AS t) x
    """, ts, n)
    o = "signal_observation o WHERE o.observed_at >= $1 AND o.observed_at < $1::timestamptz + interval '10 hours'"
    hijas = {
        "signal_outcome(observation_id,horizon_minutes,window_start,window_end,due_at,next_attempt_at,"
        "path_start_delay_seconds,bars_expected,created_at)":
            "o.observation_id,h,o.observed_at,o.observed_at + h * interval '1 min',o.observed_at + (h + 1) * interval"
            " '1 min',o.observed_at + (h + 1) * interval '1 min',0,h,o.observed_at FROM unnest('{1,3,5}'::int[]) h,",
        "signal_outcome_final_visibility(outcome_id,visibility_version,outcome_version,source_status,"
        "source_finalized_at,verified_visible_at,created_at)":
            "r.outcome_id,1,1,'evaluated',o.observed_at,o.observed_at,o.observed_at FROM signal_outcome r JOIN",
        "signal_research_bundle_visibility(observation_id,visibility_version,evidence_version,context_version,"
        "outcome_version,execution_snapshot_version,verified_visible_at,created_at)":
            "o.observation_id,1,6,1,1,1,o.observed_at,o.observed_at FROM",
        "signal_execution_snapshot(observation_id,snapshot_version,exchange,captured_at,status,created_at)":
            "o.observation_id,1,'bybit',o.observed_at,'error',o.observed_at FROM",
        "signal_replay_frame(observation_id,context_version,context_as_of,context_hash,context,created_at)":
            "o.observation_id,1,o.observed_at,repeat('a',64),'{}',o.observed_at FROM",
    }
    for tabla, select in hijas.items():
        desde = o.replace(" o WHERE", " o USING(observation_id) WHERE") if select.endswith("JOIN") else o
        await conn.execute(f"INSERT INTO {tabla} SELECT {select} {desde}", ts)
    await conn.execute("""INSERT INTO signal_walk_forward_manifest(manifest_version,manifest_name,created_at,cutoff_at,
            warmup_days,test_days,fold_count,min_group_n,selection_policy,manifest_hash,spec)
        SELECT 1,'p'||g,t,t + interval '1 day',1,1,1,1,'fixed_kernel_no_selection_v1',md5('p'||g)||md5('p'||g),'{}'
        FROM generate_series(1,$2/10) g, LATERAL (SELECT $1::timestamptz + (g % 3) * interval '1 hour' AS t) x
    """, ts, n)
    await conn.execute("ANALYZE")


PARALELO = ("-c max_parallel_workers_per_gather=4 -c parallel_setup_cost=0 -c parallel_tuple_cost=0"
            " -c min_parallel_table_scan_size=0")


def archivador(tmp_path, ahora=None, dsn=None, schema=None, opciones=""):
    """archiva.sh contra un disco de prueba, con pct, sync (y date si `ahora`) falsos; sin dsn, la base esta vacia."""
    raiz = tmp_path / "disco"
    (raiz / "coinalyze").mkdir(parents=True)
    (raiz / ".DISCO-ARCHIVO").touch()
    copia = tmp_path / "archiva.sh"
    copia.write_text(Path("tools/archivo/archiva.sh").read_text().replace("D=/mnt/archivo;", f"D={raiz};", 1))
    falsos = tmp_path / "falsos"
    falsos.mkdir()
    (falsos / "pct").write_text(r"""#!/bin/bash
[ "$1" = exec ] && [ "$4" = sh ] || exit 0
sql=$(printf %s "$6" | grep -oP "printf %s '\K[^']*" | base64 -d)
if [ -n "${FALSO_PG:-}" ]; then printf '%s' "$sql" | psql -X -A -t -q -v ON_ERROR_STOP=1 "$FALSO_PG" -f -; exit; fi
case $sql in "SELECT count"*) echo 0 ;; esac
""")
    if ahora:
        (falsos / "date").write_text(f"""#!/bin/bash
for a in "$@"; do case $a in -d*) exec /usr/bin/date "$@" ;; esac; done
exec /usr/bin/date -d @{int(ahora.timestamp())} "$@"
""")
    for f in falsos.iterdir():
        f.chmod(0o755)
    sync = DobleSync(falsos, raiz / "coinalyze" / "MANIFIESTO.tsv")
    env = {**os.environ, **sync.env, "PATH": f"{falsos}:{os.environ['PATH']}"}
    if dsn:
        env |= {"FALSO_PG": dsn,
                "PGOPTIONS": f"-c search_path={schema},public -c default_transaction_read_only=on {opciones}"}

    def corre(mes):
        p = subprocess.run(["bash", str(copia), "senales", mes], env=env, capture_output=True, text=True, timeout=120)
        sync.revisa(p.stdout)
        return p
    return corre, raiz / "coinalyze"


@pytest.mark.parametrize(("dias", "archiva"), [(10, False), (25, True)])
def test_archiva_madurez(tmp_path, dias, archiva):
    corre, r = archivador(tmp_path, ahora=datetime(2026, 11, 1, tzinfo=UTC) + timedelta(days=dias))
    p = corre("2026-10")
    assert p.returncode == 0, p.stdout + p.stderr
    lineas = (r / "MANIFIESTO.tsv").read_text().splitlines()[1:]
    if archiva:
        assert len(lineas) == 7 and p.stdout.count("ok signal_") == 7
        assert len(list((r / "senales").rglob("*.tsv.gz"))) == 7
    else:
        assert "mes 2026-10 cerrado hace menos de 20 dias: no se archiva" in p.stdout
        assert lineas == [] and not (r / "senales").exists()


async def test_mes_cambiado_tras_archivo(base, tmp_path, caplog):
    conn, _ = base
    caplog.set_level(logging.INFO)
    await planta(conn, 370)  # M = 2025-11 (400 dias), M+1 = 2025-12 (370 dias)
    schema = await conn.fetchval("SELECT current_schema()")
    corre, r = archivador(tmp_path, dsn=os.environ["TEST_DATABASE_URL"], schema=schema)
    for mes in ("2025-11", "2025-12"):
        p = corre(mes)
        assert p.returncode == 0 and p.stdout.count(" 1 filas ") == 7, p.stdout + p.stderr
    manifiesto = r / "MANIFIESTO.tsv"
    v1 = {f: hashlib.sha256(f.read_bytes()).hexdigest() for f in (r / "senales").rglob("*20251101*")}
    assert len(v1) == 7
    await conn.execute("UPDATE signal_outcome SET last_attempt_at=now() WHERE created_at=$1",
                       AHORA - timedelta(days=400))
    corte = datetime.now(UTC) - timedelta(days=365)
    await daily_agg.retencion_senales(conn, None, corte, manifiesto)
    assert "signal_retencion mes 2025-11 cambiado tras el archivo: re-archivar" in caplog.text
    assert "aplazada" not in caplog.text and "meses=['2025-12'] filas=7" in caplog.text
    for tabla in TABLAS:
        assert await conn.fetchval(f"SELECT count(*) FROM {tabla}") == 2
    await asyncio.sleep(1.1)  # el escrito de la version nueva va al segundo: posterior al cambio
    p = corre("2025-11")
    assert p.returncode == 0 and p.stdout.count(" 1 filas ") == 7, p.stdout + p.stderr
    v2 = sorted((r / "senales").rglob("*20251101T00Z.v2.tsv.gz"))
    assert len(v2) == 7
    assert {f: hashlib.sha256(f.read_bytes()).hexdigest() for f in v1} == v1
    lineas = [li.split("\t") for li in manifiesto.read_text().splitlines()[1:]]
    assert len(lineas) == 21
    assert {c[4] for c in lineas if c[1] == "2025-11-01T00:00:00Z"} == set(v1.values()) | {
        hashlib.sha256(f.read_bytes()).hexdigest() for f in v2}
    caplog.clear()
    await daily_agg.retencion_senales(conn, None, corte, manifiesto)
    assert "cambiado" not in caplog.text and "meses=['2025-11'] filas=7" in caplog.text
    for tabla in TABLAS:
        assert [x[0] for x in await conn.fetch(f"SELECT created_at FROM {tabla}")] == [AHORA - timedelta(days=100)]


ORDEN = ("signal_observation", "signal_outcome", "signal_outcome_final_visibility",
         "signal_research_bundle_visibility", "signal_execution_snapshot",
         "signal_replay_frame", "signal_walk_forward_manifest")  # padres antes que hijas


async def foto(conn):
    """filas y sha256 de un SELECT ordenado de cada tabla"""
    out = {}
    for t in TABLAS:
        filas = [r[0] for r in await conn.fetch(f"SELECT x::text FROM {t} x ORDER BY 1")]
        out[t] = (len(filas), hashlib.sha256("\n".join(filas).encode()).hexdigest())
    return out


def restaura(schema, fichero, manifiesto):
    env = {**os.environ, "PGOPTIONS": f"-c search_path={schema},public"}
    return subprocess.run(["bash", "tools/archivo/restaura.sh", str(fichero), os.environ["TEST_DATABASE_URL"],
                           str(manifiesto)], env=env, capture_output=True, text=True, timeout=60)


async def test_restaura_mes(base, tmp_path):
    conn, _ = base
    schema = await conn.fetchval("SELECT current_schema()")
    corre, r = archivador(tmp_path, dsn=os.environ["TEST_DATABASE_URL"], schema=schema)
    manifiesto = r / "MANIFIESTO.tsv"
    corte = datetime.now(UTC) - timedelta(days=365)
    for version in (1, 2):
        if version == 2:
            await conn.execute("UPDATE signal_outcome SET last_attempt_at=now() WHERE created_at=$1",
                               AHORA - timedelta(days=400))
            await asyncio.sleep(1.1)  # el escrito de la v2 va al segundo: posterior al cambio
        p = corre("2025-11")
        assert p.returncode == 0 and p.stdout.count(" 1 filas ") == 7, p.stdout + p.stderr
        antes = await foto(conn)
        await daily_agg.retencion_senales(conn, None, corte, manifiesto)
        assert [n for n, _ in (await foto(conn)).values()] == [1] * 7
        sufijo = "" if version == 1 else ".v2"
        for t in ORDEN:
            f = next((r / "senales").rglob(f"{t}-20251101T00Z{sufijo}.tsv.gz"))
            p = restaura(schema, f, manifiesto)
            assert p.returncode == 0, p.stdout + p.stderr
            assert f"restaurada {t} 2025-11-01T00:00:00Z v{version}: 1 filas" in p.stdout
        assert await foto(conn) == antes
    # Con un sha256 cambiado en el manifiesto no carga nada.
    await daily_agg.retencion_senales(conn, None, corte, manifiesto)
    borrado = await foto(conn)
    texto = manifiesto.read_text()
    v2 = [li for li in texto.splitlines() if li.startswith("signal_observation\t2025-11")][1]
    manifiesto.write_text(texto.replace(v2, v2.replace(v2.split("\t")[4], "0" * 64)))
    p = restaura(schema, next((r / "senales").rglob("signal_observation-20251101T00Z.v2.tsv.gz")), manifiesto)
    assert p.returncode == 1 and "el sha256 no es el del manifiesto" in p.stderr
    assert await foto(conn) == borrado and borrado["signal_observation"][0] == 1


async def test_restaura_mes_sin_ficheros(base, tmp_path):
    """--mes sin manifiesto y sin ningun fichero de ese mes en la carpeta: rc 1 y lo dice (antes salia rc 0 sin cargar)"""
    conn, _ = base
    schema = await conn.fetchval("SELECT current_schema()")
    carpeta = tmp_path / "senales" / "2025-11-01"
    carpeta.mkdir(parents=True)
    (carpeta / "signal_outcome-20251101T00Z.tsv.gz").write_bytes(b"")  # de otra tabla: no cuenta
    antes = await foto(conn)
    env = {**os.environ, "PGOPTIONS": f"-c search_path={schema},public"}
    p = subprocess.run(["bash", "tools/archivo/restaura.sh", "--mes", str(carpeta / "signal_observation-20251101T00Z.tsv.gz"),
                        os.environ["TEST_DATABASE_URL"]], env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == 1, p.stdout + p.stderr
    assert f"ningun fichero de 2025-11 en {carpeta}" in p.stderr and p.stdout == ""
    assert await foto(conn) == antes


async def test_archiva_dos_veces_sin_cambios(base, tmp_path, caplog):
    """(c) re-archivar sin cambios escribe version nueva: un mes «cambiado» cuyo volcado ya traia el cambio se desatasca"""
    conn, _ = base
    caplog.set_level(logging.INFO)
    schema = await conn.fetchval("SELECT current_schema()")
    corre, r = archivador(tmp_path, dsn=os.environ["TEST_DATABASE_URL"], schema=schema)
    manifiesto = r / "MANIFIESTO.tsv"
    corte = datetime.now(UTC) - timedelta(days=365)
    # escrito despues del inicio de la v1 pero ya en su volcado: la noche lo ve cambiado y el volcado no cambia
    await conn.execute("UPDATE signal_outcome SET last_attempt_at=now() + interval '2 s' WHERE created_at=$1",
                       AHORA - timedelta(days=400))
    p = corre("2025-11")
    assert p.returncode == 0 and p.stdout.count("ok signal_") == 7, p.stdout + p.stderr
    await daily_agg.retencion_senales(conn, None, corte, manifiesto)
    assert "mes 2025-11 cambiado tras el archivo: re-archivar" in caplog.text
    await asyncio.sleep(2.1)
    for version in (2, 3):
        p = corre("2025-11")
        assert p.returncode == 0 and p.stdout.count("ok signal_") == 7 and "sin cambios" not in p.stdout, p.stdout
        assert len(list(r.rglob(f"*20251101T00Z.v{version}.tsv.gz"))) == 7
    lineas = [li.split("\t") for li in manifiesto.read_text().splitlines()[1:]]
    assert len(lineas) == 21 and len({c[4] for c in lineas if c[0] == "signal_outcome"}) == 1
    caplog.clear()
    await daily_agg.retencion_senales(conn, None, corte, manifiesto)
    assert "cambiado" not in caplog.text and "meses=['2025-11'] filas=7" in caplog.text


def clave(t):
    p = subprocess.run(["bash", "tools/archivo/archiva.sh", "tramo", t, "2025-11-01T00:00:00Z"],
                       capture_output=True, text=True, check=True)
    return p.stdout.rstrip("\n").split("\t")[4]


async def test_volcado_fijo_en_paralelo(base, tmp_path):
    """(a) el mismo mes, con miles de filas y empates en su columna de tiempo, volcado 3 veces con plan paralelo"""
    conn, _ = base
    await planta_mes(conn, datetime(2025, 11, 3, tzinfo=UTC), 3000)
    schema = await conn.fetchval("SELECT current_schema()")
    shas = {}
    for i in range(3):
        corre, r = archivador(tmp_path / str(i), dsn=os.environ["TEST_DATABASE_URL"], schema=schema, opciones=PARALELO)
        p = corre("2025-11")
        assert p.returncode == 0 and p.stdout.count("ok signal_") == 7, p.stdout + p.stderr
        for f in (r / "senales").rglob("*.tsv.gz"):
            shas.setdefault(f.name, set()).add(hashlib.sha256(f.read_bytes()).hexdigest())
    assert len(shas) == 7 and all(len(s) == 1 for s in shas.values()), shas
    assert await conn.fetchval("SELECT count(*) FROM signal_outcome") == 3 * 3000 + 2
    # el orden es el de la clave primaria de cada tabla
    assert {t: clave(t) for t in TABLAS} == await primarias(conn)


async def primarias(conn):
    return dict(await conn.fetch("""SELECT c.relname, string_agg(a.attname, ',') FROM pg_index i
        JOIN pg_class c ON c.oid = i.indrelid JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY(i.indkey)
        WHERE i.indisprimary AND c.relnamespace = current_schema()::regnamespace AND c.relname = ANY($1)
        GROUP BY 1""", list(TABLAS)))


async def filas(conn, t):
    """{clave primaria: fila como texto} de una tabla"""
    return dict(await conn.fetch(f"SELECT {(await primarias(conn))[t]}, x::text FROM {t} x"))


def sha_ordenado(d):
    return hashlib.sha256("\n".join(d[k] for k in sorted(d)).encode()).hexdigest()


async def test_restaura_mes_noche_parcial(base, tmp_path, monkeypatch):
    """(b) v1, noche que borra parte, cambio en lo que queda, v2 (solo el resto), noche que borra el resto; el mes
    entero restaurado en una base nueva es el de antes de la primera noche con el cambio"""
    conn, _ = base
    await planta_mes(conn, datetime(2025, 11, 3, tzinfo=UTC), 1000)
    schema = await conn.fetchval("SELECT current_schema()")
    corre, r = archivador(tmp_path, dsn=os.environ["TEST_DATABASE_URL"], schema=schema)
    manifiesto = r / "MANIFIESTO.tsv"
    corte = datetime.now(UTC) - timedelta(days=365)
    mes = "observed_at >= '2025-11-01' AND observed_at < '2025-12-01'"
    p = corre("2025-11")
    assert p.returncode == 0 and p.stdout.count("ok signal_") == 7, p.stdout + p.stderr
    antes = {t: await filas(conn, t) for t in TABLAS}
    total = sum(map(len, antes.values()))
    # noche parcial: el limite de tiempo corta tras 2 lotes de 500
    fetchval, llamadas = asyncpg.Connection.fetchval, []

    async def corta(self, query, *args, **kwargs):
        if "signal_retencion(" in query:
            llamadas.append(1)
            if len(llamadas) > 2:
                raise TimeoutError
        return await fetchval(self, query, *args, **kwargs)

    monkeypatch.setattr(asyncpg.Connection, "fetchval", corta)
    await daily_agg.retencion_senales(conn, None, corte, manifiesto, lote=500)
    monkeypatch.undo()
    quedan = sum([len(await filas(conn, t)) for t in TABLAS])
    assert quedan == total - 1000
    oid = await conn.fetchval(f"""SELECT min(outcome_id) FROM signal_outcome JOIN signal_observation USING(observation_id)
                                  WHERE {mes}""")
    await conn.execute("UPDATE signal_outcome SET attempts=7, last_attempt_at=now() WHERE outcome_id=$1", oid)
    cambiada = await conn.fetchval("SELECT x::text FROM signal_outcome x WHERE outcome_id=$1", oid)
    assert cambiada != antes["signal_outcome"][oid]
    antes["signal_outcome"][oid] = cambiada
    await asyncio.sleep(1.1)  # el escrito de la v2 va al segundo: posterior al cambio
    p = corre("2025-11")
    assert p.returncode == 0 and p.stdout.count("ok signal_") == 7, p.stdout + p.stderr
    assert sum(int(li.split("\t")[2]) for li in manifiesto.read_text().splitlines()[8:]) == quedan - 7  # sin 2026-09
    await daily_agg.retencion_senales(conn, None, corte, manifiesto)
    assert await conn.fetchval(f"SELECT count(*) FROM signal_observation WHERE {mes}") == 0
    fuera = {t: (await filas(conn, t)).keys() for t in TABLAS}  # lo que queda: 1 fila de 2026-09 por tabla
    assert [len(k) for k in fuera.values()] == [1] * 7
    nueva = "ret_" + uuid4().hex
    await conn.execute(f"CREATE SCHEMA {nueva}; SET search_path={nueva}, public")
    try:
        await conn.execute(Path("sql/schema.sql").read_text())
        env = {**os.environ, "PGOPTIONS": f"-c search_path={nueva},public"}

        def mes_entero(t):
            f = next((r / "senales").rglob(f"{t}-20251101T00Z.tsv.gz"))
            return subprocess.run(["bash", "tools/archivo/restaura.sh", "--mes", str(f), os.environ["TEST_DATABASE_URL"],
                                   str(manifiesto)], env=env, capture_output=True, text=True, timeout=60)
        # con el sha256 de la v1 cambiado en el manifiesto no entra ninguna version
        texto = manifiesto.read_text()
        v1 = texto.splitlines()[1]
        manifiesto.write_text(texto.replace(v1, v1.replace(v1.split("\t")[4], "0" * 64)))
        p = mes_entero(v1.split("\t")[0])
        assert p.returncode == 1 and "el sha256 no es el del manifiesto" in p.stderr and p.stdout == ""
        assert await conn.fetchval(f"SELECT count(*) FROM {v1.split(chr(9))[0]}") == 0
        manifiesto.write_text(texto)
        for t in ORDEN:
            p = mes_entero(t)
            assert p.returncode == 0, p.stdout + p.stderr
            assert p.stdout.count(f"restaurada {t} 2025-11-01T00:00:00Z v") == 2, p.stdout
        for t in TABLAS:
            esperado = {k: v for k, v in antes[t].items() if k not in fuera[t]}
            restaurado = await filas(conn, t)
            assert len(restaurado) == len(esperado) and sha_ordenado(restaurado) == sha_ordenado(esperado), t
        assert await conn.fetchval("SELECT x::text FROM signal_outcome x WHERE outcome_id=$1", oid) == cambiada
        assert await conn.fetchval("SELECT attempts FROM signal_outcome WHERE outcome_id=$1", oid) == 7
    finally:
        await conn.execute(f"SET search_path={schema}, public; DROP SCHEMA {nueva} CASCADE")


async def test_cerrojo(base, tmp_path, caplog):
    conn, _ = base
    caplog.set_level(logging.INFO)
    await planta(conn, 370)  # M = 2025-11, M+1 = 2025-12
    schema = await conn.fetchval("SELECT current_schema()")
    corre, r = archivador(tmp_path, dsn=os.environ["TEST_DATABASE_URL"], schema=schema)
    for mes in ("2025-11", "2025-12"):
        assert corre(mes).returncode == 0
    otra = await asyncpg.connect(os.environ["TEST_DATABASE_URL"], server_settings={"search_path": schema})
    try:
        await conn.execute("SET lock_timeout = '1s'")  # como el pool (app/db.py)
        tr = otra.transaction()
        await tr.start()
        await otra.execute("SELECT 1 FROM signal_outcome WHERE created_at=$1 FOR UPDATE", AHORA - timedelta(days=400))
        await daily_agg.retencion_senales(conn, None, datetime.now(UTC) - timedelta(days=365), r / "MANIFIESTO.tsv")
        await tr.rollback()
    finally:
        await otra.close()
    assert "signal_retencion mes 2025-11 aplazado: cerrojo 55P03" in caplog.text
    assert "cambiado" not in caplog.text and "meses=['2025-12'] filas=7" in caplog.text
    for tabla in TABLAS:
        assert sorted(x[0] for x in await conn.fetch(f"SELECT created_at FROM {tabla}")) == [
            AHORA - timedelta(days=400), AHORA - timedelta(days=100)]
