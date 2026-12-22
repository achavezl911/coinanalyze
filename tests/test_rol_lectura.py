"""F1 X2 · el arnes consulta 140 con un rol que NO PUEDE escribir, y lo privado del dueno no le es legible.

Dos mitades. La de la base: una base propia, un dueno de banco y un rol de lectura de banco con nombre unico (los roles
son de todo el cluster; el bloque final de sql/schema.sql lee el nombre de `coinalyze.rol_lectura`, que solo ponen
estas pruebas). Se aplica el esquema COMO EL DUENO, como hace deploy-coinalyze (apply_schema con PG_USER), y se mira
lo que el rol puede. La de prodsql: dobles de ssh (ejecuta el remoto aqui), runuser, id y psql; sin 140 y sin
usuarios del sistema. Base y roles se borran al acabar.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import urllib.parse
import uuid
from pathlib import Path

import asyncpg
import pytest
from borra_base import borra_base

RAIZ = Path(__file__).resolve().parents[1]
ESQUEMA = (RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8")
NADA = ("operacion_contexto", "operacion_cierre")  # T51: ni una columna, tampoco la hora
PRIVADAS = ("bot_evento", "bot_operacion", "bot_llamada", "bot_crudo", "bot_evaluacion", *NADA)
VOLCADO = """
    SELECT 'T ' || c.relname || ' ' || coalesce(c.relacl::text, '-') FROM pg_class c
     WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
    UNION ALL
    SELECT 'C ' || a.attrelid::regclass || '.' || a.attname || ' ' || a.attacl::text FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid WHERE a.attacl IS NOT NULL AND c.relnamespace = 'public'::regnamespace
    UNION ALL
    SELECT 'D ' || d.defaclrole::regrole || ' ' || d.defaclobjtype::text || ' ' || d.defaclacl::text FROM pg_default_acl d
    UNION ALL
    SELECT 'S ' || coalesce(nspacl::text, '-') FROM pg_namespace WHERE nspname = 'public'
    ORDER BY 1"""


def _con_base(dsn: str, base: str) -> str:
    p = urllib.parse.urlsplit(dsn)
    return f"{p.scheme}://{p.netloc}/{base}" + (f"?{p.query}" if p.query else "")


def _corre(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def banco():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    suf = uuid.uuid4().hex[:10]
    ro, du, base = f"ro_{suf}", f"du_{suf}", f"rol_lectura_{suf}"
    # Solo se borra lo que se creo: en PostgreSQL 16+ DROP ROLE IF EXISTS pide CREATEROLE aunque el rol no exista,
    # y donde no se pueden crear roles (la CI) el borrado incondicional convertia el skip en ERROR at setup.
    roles: list[str] = []
    bases: list[str] = []

    async def crea() -> str | None:
        adm = await asyncpg.connect(dsn)
        try:
            await adm.execute(f"CREATE ROLE {du} NOLOGIN NOSUPERUSER")
            roles.append(du)
            await adm.execute(f"CREATE ROLE {ro} NOLOGIN NOSUPERUSER")
            roles.append(ro)
            await adm.execute(f"CREATE DATABASE {base} OWNER {du} TEMPLATE template0")
            bases.append(base)
        except asyncpg.InsufficientPrivilegeError as e:
            return f"el rol de las pruebas no puede crear roles ni bases: {e}"
        finally:
            await adm.close()
        c = await asyncpg.connect(_con_base(dsn, base))
        try:
            await c.execute(f"SET coinalyze.rol_lectura = '{ro}'")
            await c.execute(f"SET ROLE {du}")
            await c.execute(ESQUEMA)
        finally:
            await c.close()
        return None

    async def borra() -> None:
        if not roles and not bases:
            return
        adm = await asyncpg.connect(dsn)
        try:
            quedan = [b for b in bases if not await borra_base(adm, b)]
            for r in reversed(roles if not quedan else []):  # los roles son duenos de la base que sobra
                await adm.execute(f"DROP ROLE IF EXISTS {r}")
        finally:
            await adm.close()

    try:
        motivo = _corre(crea())
        if motivo:
            pytest.skip(motivo)
        yield {"dsn": _con_base(dsn, base), "ro": ro, "du": du}
    finally:
        _corre(borra())


async def _como(b: dict, rol: str, *sql: str, guc: str | None = None):
    """Ejecuta las sentencias como {rol} (SET ROLE) y devuelve el resultado de la ultima."""
    c = await asyncpg.connect(b["dsn"])
    try:
        if guc is not None:
            await c.execute(f"SET coinalyze.rol_lectura = '{guc}'")
        await c.execute(f"SET ROLE {rol}")
        for s in sql[:-1]:
            await c.execute(s)
        return await c.fetch(sql[-1])
    finally:
        await c.close()


def _volcado(b: dict) -> list[str]:
    return [r[0] for r in _corre(_como(b, b["du"], VOLCADO))]


def test_a_es_frontera_no_freno(banco):
    """(a) Quitar el freno con SET no da escritura: 42501 con el rol de lectura; el dueno, con el mismo SQL, BORRA."""
    _corre(_como(banco, banco["du"], "INSERT INTO pipeline_heartbeat VALUES ('banco-a', now(), 'ok', NULL)"))
    with pytest.raises(asyncpg.InsufficientPrivilegeError) as e:
        _corre(_como(banco, banco["ro"], "SET default_transaction_read_only = off", "DELETE FROM pipeline_heartbeat"))
    assert e.value.sqlstate == "42501", e.value.sqlstate
    r = _corre(_como(banco, banco["du"], "SET default_transaction_read_only = off",
                     "WITH b AS (DELETE FROM pipeline_heartbeat RETURNING 1) SELECT count(*) FROM b"))
    assert r[0][0] >= 1


def test_b_particion_posterior_legible(banco):
    """(b) Una particion que el dueno crea DESPUES del bloque (ensure_temporal_partitions) es legible por el rol."""
    antes = {r[0] for r in _corre(_como(banco, banco["du"], "SELECT inhrelid::regclass::text FROM pg_inherits"))}
    _corre(_como(banco, banco["du"], "SELECT ensure_temporal_partitions(now() + interval '40 days', 0, 0)"))
    despues = _corre(_como(banco, banco["du"], """SELECT i.inhrelid::regclass::text FROM pg_inherits i
        JOIN pg_class c ON c.oid = i.inhrelid WHERE c.relkind IN ('r', 'p')"""))
    nuevas = sorted({r[0] for r in despues} - antes)
    assert nuevas, "ensure_temporal_partitions no creo ninguna particion"
    for t in nuevas:
        assert _corre(_como(banco, banco["ro"], f"SELECT count(*) FROM {t}"))[0][0] == 0, t


def test_c_lo_privado_no_es_legible(banco):
    """(c) `detalle` de bot_evento no se lee; count(*) y las columnas que citan los checks, si."""
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        _corre(_como(banco, banco["ro"], "SELECT detalle FROM bot_evento LIMIT 1"))
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        _corre(_como(banco, banco["ro"], "SELECT * FROM bot_operacion LIMIT 1"))
    assert _corre(_como(banco, banco["ro"], "SELECT count(*) FROM bot_evento"))[0][0] == 0
    _corre(_como(banco, banco["ro"], "SELECT ts, tipo, symbol, minuto, lado, clase FROM bot_evento LIMIT 1"))
    _corre(_como(banco, banco["ro"], "SELECT ts, coste_usd, tope_usd FROM bot_llamada LIMIT 1"))
    r = _corre(_como(banco, banco["ro"], f"""SELECT count(*) FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace
        AND c.relname IN {PRIVADAS!r} AND has_table_privilege(c.oid, 'SELECT')"""))
    assert r[0][0] == 0
    r = _corre(_como(banco, banco["ro"], """SELECT count(*) FROM pg_class c WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
        AND c.relnamespace = 'public'::regnamespace AND has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')"""))
    assert r[0][0] == 0


@pytest.mark.parametrize("tabla", NADA)
def test_c2_el_registro_de_operaciones_ni_se_cuenta(banco, tabla):
    """T51: de las dos tablas de operaciones el rol de lectura no lee ni cuantas hay, ni la hora, ni una columna suelta."""
    for q in ("count(*)", "*", "posicion", "registrada_en", "version"):
        with pytest.raises(asyncpg.InsufficientPrivilegeError) as e:
            _corre(_como(banco, banco["ro"], f"SELECT {q} FROM {tabla}"))
        assert e.value.sqlstate == "42501", q
    assert _corre(_como(banco, banco["du"], f"SELECT count(*) FROM {tabla}"))[0][0] == 0
    assert _corre(_como(banco, banco["du"], f"""SELECT count(*) FROM pg_attribute WHERE attrelid = '{tabla}'::regclass
        AND attacl::text LIKE '%{banco["ro"]}%'"""))[0][0] == 0


def test_d_aplicar_dos_veces_no_cambia_los_privilegios(banco):
    """(d) Volcado de relacl, attacl, pg_default_acl y el ACL de public antes y despues de otra aplicacion: iguales."""
    antes = _volcado(banco)
    assert any(banco["ro"] in ln for ln in antes)
    _corre(_como(banco, banco["du"], ESQUEMA, "SELECT 1", guc=banco["ro"]))
    assert _volcado(banco) == antes


def test_e_sin_el_rol_el_bloque_no_hace_nada(banco):
    """(e) Con un rol que no existe, el esquema entero se aplica sin error y ningun privilegio cambia."""
    antes = _volcado(banco)
    fantasma = f"no_existe_{uuid.uuid4().hex[:8]}"
    _corre(_como(banco, banco["du"], ESQUEMA, "SELECT 1", guc=fantasma))
    despues = _volcado(banco)
    assert despues == antes
    assert not any(fantasma in ln for ln in despues)


def test_e2_las_posiciones_abiertas_si_y_bot_crudo_no(banco):
    """(e2) BOT, posiciones (2026-12-07): el rol lee estado->'posiciones' de bot_estado (lo que publica el bot) y sigue
    sin leer bot_crudo.detalle. Datos de mentira."""
    p = '{"leida": "2026-12-07T00:00:05Z", "lista": [{"symbol": "BTCUSDT", "lado": "largo", "stop": 98000.0}]}'
    _corre(_como(banco, banco["du"], "INSERT INTO bot_crudo (tipo, symbol, detalle) VALUES ('posicion', 'BTCUSDT', '{}')",
                 f"""INSERT INTO bot_estado VALUES ('bot', now(), jsonb_build_object('posiciones', '{p}'::jsonb))
                     ON CONFLICT (clave) DO UPDATE SET estado = excluded.estado RETURNING 1"""))
    r = _corre(_como(banco, banco["ro"], "SELECT estado->'posiciones' FROM bot_estado WHERE clave = 'bot'"))
    assert json.loads(r[0][0]) == json.loads(p)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        _corre(_como(banco, banco["ro"], "SELECT detalle FROM bot_crudo LIMIT 1"))


# ---- (f) prodsql: dobles, sin 140 ----------------------------------------------------------------------------------
PRODSQL = RAIZ / "harness" / "bin" / "prodsql"
DOBLES = {
    # ejecuta aqui el remoto (el ultimo argumento): asi corre el payload de verdad
    "ssh": '#!/bin/sh\nfor a; do r=$a; done\nexec sh -c "$r"\n',
    "runuser": '#!/bin/sh\nprintf \'%s\\n\' "$@" > "$HOME/runuser.args"\n'
               'while [ $# -gt 0 ] && [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n',
    "id": '#!/bin/sh\n[ "$1 $2" = "-u coinalyze_ro" ] || exec /usr/bin/id "$@"\n[ -z "$SIN_USUARIO" ] || exit 1\necho 996\n',
    "psql": """#!/bin/sh
{ printf '%s\\n' "$@"; echo "PGUSER=${PGUSER-} PGPASSWORD=${PGPASSWORD-} PGHOST=${PGHOST-}"; } > "$HOME/psql.args"
cat > "$HOME/psql.sql"
case "$PSQL_MODO" in
  sinrol) echo 'psql: error: connection to server on socket "/run/postgresql/.s.PGSQL.5432" failed: FATAL:  role "coinalyze_ro" does not exist' >&2; exit 2 ;;
  permiso) echo 'psql:<stdin>:1: ERROR:  permission denied for table bot_evaluacion' >&2; exit 3 ;;
  *) echo 1 ;;
esac
""",
}


def _prodsql(tmp: Path, **extra: str) -> subprocess.CompletedProcess:
    srv = tmp / "srv"
    b = srv / "harness" / "bin"
    b.mkdir(parents=True)
    for p in PRODSQL.parent.iterdir():
        if p.is_file():
            (b / p.name).write_text(p.read_text(errors="replace").replace("/srv/coinanalyze", str(srv)))
            (b / p.name).chmod(0o755)
    (srv / "harness" / "env").write_text(f"PROD_HOST=h\nPROD_SSH_USER=u\nPROD_SSH_KEY={tmp}/clave\n"
                                         f"PROD_KNOWN_HOSTS={tmp}/kh\nPROD_PG_DB=coinalyze\nMAX_BYTES=8000\n")
    fb = tmp / "fakebin"
    fb.mkdir()
    for n, t in DOBLES.items():
        (fb / n).write_text(t)
        (fb / n).chmod(0o755)
    # el entorno de quien llama trae un rol y una clave: el payload no debe llevarselos a psql
    env = {"PATH": f"{fb}:/usr/bin:/bin", "HOME": str(tmp), "PGUSER": "coinalyze", "PGPASSWORD": "no-se-usa",
           "PSQL_MODO": "", "SIN_USUARIO": "", **extra}
    return subprocess.run(["sh", str(b / "prodsql"), "SELECT 1"], capture_output=True, text=True, env=env,
                          timeout=60, input="", cwd=tmp)


def test_f_prodsql_entra_como_coinalyze_ro(tmp_path):
    r = _prodsql(tmp_path)
    assert r.returncode == 0 and r.stdout.strip() == "1", (r.returncode, r.stderr)
    assert (tmp_path / "runuser.args").read_text().splitlines()[:2] == ["-u", "coinalyze_ro"]
    a = (tmp_path / "psql.args").read_text().splitlines()
    assert a[a.index("-U"):a.index("-U") + 2] == ["-U", "coinalyze_ro"], a
    assert a[-1] == "PGUSER= PGPASSWORD= PGHOST=", a[-1]
    assert (tmp_path / "psql.sql").read_text() == "SELECT 1"


def test_f_prodsql_sin_usuario_del_sistema(tmp_path):
    r = _prodsql(tmp_path, SIN_USUARIO="1")
    assert r.returncode != 0 and "falta el usuario del sistema coinalyze_ro" in r.stderr, (r.returncode, r.stderr)
    assert not (tmp_path / "psql.args").exists(), "sin el usuario, prodsql no debe llegar a psql por otro camino"


@pytest.mark.parametrize("modo,pista", [("sinrol", "falta el rol coinalyze_ro"),
                                        ("permiso", "los GRANT de sql/schema.sql")])
def test_f_prodsql_dice_que_falta(tmp_path, modo, pista):
    r = _prodsql(tmp_path, PSQL_MODO=modo)
    assert r.returncode != 0 and pista in r.stderr, (r.returncode, r.stderr)
    assert "-U\ncoinalyze_ro" in (tmp_path / "psql.args").read_text()


def test_f_prodsql_sin_entorno_de_la_aplicacion_ni_rol_dueno():
    t = PRODSQL.read_text()
    assert t.count("coinalyze.env") == 0
    codigo = "\n".join(ln for ln in t.splitlines() if not ln.lstrip().startswith("#"))
    assert "PROD_PG_USER" not in codigo
