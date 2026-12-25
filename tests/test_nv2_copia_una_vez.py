"""NV-2 punto 1: el respaldo diario escribe sus bytes una vez, cifrados, y se recupera con openssl, tar y pg_restore.

Se corre scripts/backup.sh ENTERO (tests/copia_banco.py). Con la base de antes caen los que miran que se escribe
y como: tres escrituras, dos de ellas en claro.
"""
from __future__ import annotations

import os
import random
import shutil
import signal
import socket
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest

from tests import copia_banco as cb
from tests.copia_banco import TROZO, Banco
from tools import copia_fuera

OPERACIONES = cb.RAIZ / "docs/OPERATIONS.md"
VIEJO = "20261101T031500Z"


@pytest.fixture
def banco(tmp_path: Path) -> Banco:
    b = Banco(tmp_path)
    cb.puebla(b.raiz)
    return b


def _uno(b: Banco) -> Path:
    r = b.corre()
    assert r.returncode == 0, r.stderr
    [enc] = b.respaldos()
    assert r.stdout == f"{enc}\n"
    return enc


# ---- lo que hay dentro -----------------------------------------------------------------------------------------------

def test_va_todo_menos_lo_excluido_y_el_manifiesto_lo_nombra_todo(banco, tmp_path):
    with socket.socket(socket.AF_UNIX) as s:
        os.chdir(banco.raiz / "opt/coinalyze")
        s.bind("un.sock")
        os.chdir(cb.RAIZ)
        abierta = cb.pon_state_db(banco.raiz)
        enc = _uno(banco)
    assert banco.quedan() == [enc.name, f"{enc.name}.sha256"] and banco.suma_cuadra(enc)
    assert enc.stat().st_mode & 0o777 == 0o600 and Path(f"{enc}.sha256").stat().st_mode & 0o777 == 0o600
    d = tmp_path / "abierto"
    manifiesto = banco.abre(enc, d)
    ficheros = {str(p.relative_to(d)) for p in d.rglob("*") if p.is_file() and not p.is_symlink()}
    assert {n.replace("\\\\", "\\") for n in manifiesto} == ficheros - {"MANIFEST.sha256"}
    o, e = "rootfs/opt/coinalyze", "rootfs/etc"
    assert ficheros == {
        "RESTORE.txt", "MANIFEST.sha256", "metadata/versions.txt", "metadata/piezas.txt", "metadata/habilitadas.txt",  # OPE1-N4
        *(f"database/coinalyze.dump.{i:06d}" for i in (1, 2, 3, 4)),
        f"{o}/releases/aaaa/app/uno.py", f"{o}/releases/aaaa/app/ñandú con espacio.txt", f"{o}/releases/aaaa/vacio",
        f"{o}/justo.bin", f"{o}/grande.bin", f"{o}/otro-nombre.py", "rootfs/opt/coinalyze-ai-bridge/puente.py",
        f"{e}/coinalyze/coinalyze.env", f"{e}/coinalyze-ai-bridge/puente.env", f"{e}/nginx/sites-available/coinalyze",
        f"{e}/systemd/system/coinalyze-api.service", f"{e}/systemd/system/coinalyze-raro\\x2duno.service",
        f"{e}/systemd/system/coinalyze-backup.service.d/10-current.conf", "rootfs/var/lib/coinalyze-ai-bridge/state.db",
        # CER-2: las piezas de la maquina
        f"{e}/postgresql/17/main/pg_hba.conf", f"{e}/sudoers.d/coinalyze", f"{e}/systemd/system/nginx.service.d/10-restart.conf",
        f"{e}/systemd/system/postgresql@17-main.service.d/10-restart.conf", "rootfs/var/lib/coinalyze/deployment.json",
        "rootfs/var/lib/coinalyze/repone-cinta/L1/minutos.tsv"}
    for n in ficheros:
        if n.startswith("rootfs/") and "state.db" not in n:
            suyo = banco.raiz / n.removeprefix("rootfs/")
            assert (d / n).read_bytes() == suyo.read_bytes(), n
            assert ((d / n).stat().st_mode, int((d / n).stat().st_mtime)) == (suyo.stat().st_mode, int(suyo.stat().st_mtime)), n
    assert os.readlink(d / o / "current") == "releases/aaaa" and (d / o / "carpeta-vacia").is_dir()
    assert os.readlink(d / e / "nginx/sites-enabled/coinalyze") == "/etc/nginx/sites-available/coinalyze"
    assert b"".join((d / f"database/coinalyze.dump.{i:06d}").read_bytes() for i in (1, 2, 3, 4)) == (tmp_path / "volcado").read_bytes()
    versiones = (d / "metadata/versions.txt").read_text().splitlines()
    assert [v.split("=")[0] for v in versiones] == ["generated_at", "hostname", "dashboard_version", "bridge_version", "postgres_version"]
    abierta.close()


@pytest.mark.parametrize("pagina", [1024, 4096, 8192])
def test_state_db_sale_por_la_copia_de_sqlite_con_lo_que_sigue_en_el_wal(banco, tmp_path, pagina):
    abierta = cb.pon_state_db(banco.raiz, pagina)
    banco.abre(_uno(banco), tmp_path / "abierto")
    f = tmp_path / "abierto/rootfs/var/lib/coinalyze-ai-bridge/state.db"
    assert f.stat().st_mode & 0o777 == 0o600 and [p.name for p in f.parent.iterdir()] == ["state.db"]
    c = sqlite3.connect(f)
    assert c.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert c.execute("SELECT * FROM t").fetchall() == abierta.execute("SELECT * FROM t").fetchall()
    c.close()
    abierta.close()


@pytest.mark.parametrize("bytes_", [1, TROZO - 1, TROZO, TROZO + 1, 2 * TROZO, 11 * TROZO + 5])
def test_el_borde_de_los_trozos(tmp_path, bytes_):
    b = Banco(tmp_path, os.urandom(bytes_))
    b.abre(_uno(b), tmp_path / "abierto")
    trozos = sorted((tmp_path / "abierto/database").iterdir())
    assert [t.stat().st_size for t in trozos] == [TROZO] * (bytes_ // TROZO) + [bytes_ % TROZO] * (bytes_ % TROZO > 0)
    assert b"".join(t.read_bytes() for t in trozos) == (tmp_path / "volcado").read_bytes()
    assert (tmp_path / "pg_dump.args").read_text().split()[-2:] == ["--format=custom", "--compress=9"]


# ---- una escritura, y nada en claro ------------------------------------------------------------------------------------

def test_en_el_disco_solo_se_escribe_el_cifrado(banco, tmp_path):
    """Al acabar de cifrar se mira el disco: un .tmp y nada mas, ni en el directorio de respaldos ni en TMPDIR."""
    real = shutil.which("openssl")
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    abierta = cb.pon_state_db(banco.raiz)
    banco.shim("openssl", f'#!/bin/bash\n"{real}" "$@" || exit $?\nif [[ " $* " == *" -salt "* ]]; then '
                          f'find "{banco.dir}" "{tmp}" -mindepth 1 -printf "%P %s\\n" > "{tmp_path}/visto"; fi\n')
    assert banco.corre(TMPDIR=str(tmp)).returncode == 0
    [visto] = (tmp_path / "visto").read_text().splitlines()
    [enc] = banco.respaldos()
    assert visto == f"{enc.name}.tmp {enc.stat().st_size}"
    abierta.close()


# ---- se publica solo lo que se ha releido entero -------------------------------------------------------------------------

def _corrompe(b: Banco, donde: str) -> None:
    real = shutil.which("openssl")
    b.shim("openssl", f"""#!/bin/bash
"{real}" "$@" || exit $?
[[ " $* " == *" -salt "* ]] || exit 0
f=$(ls "{b.dir}"/*.enc.tmp); n=$(stat -c %s "$f"); p=$(({donde}))
v=$(od -An -tu1 -j "$p" -N1 "$f"); printf "\\\\x$(printf %02x $((v ^ 1)))" | dd of="$f" bs=1 seek="$p" conv=notrunc status=none
""")


@pytest.mark.parametrize("donde", ["0", "8", "16", "n / 3", "n / 2", "n - 17", "n - 1"])
def test_un_byte_cambiado_no_se_publica_y_el_de_ayer_sigue(banco, tmp_path, donde):
    ayer = banco.viejo(VIEJO, tmp_path / "volcado")
    _corrompe(banco, donde)
    r = banco.corre()
    assert r.returncode != 0 and "no se publica" in r.stderr, r
    assert banco.quedan() == [ayer.name, f"{ayer.name}.sha256"]


@pytest.mark.parametrize("roto", ["sin_un_trozo", "trozo_cambiado", "sin_manifiesto", "un_fichero_de_mas"])
def test_lo_que_se_descifra_bien_pero_no_es_lo_guardado_tampoco(banco, tmp_path, roto):
    """El cifrado, el CRC y el tar estan bien: solo el manifiesto dice que lo de dentro no es lo que salio de pg_dump."""
    sabotea = {
        "sin_un_trozo": "tar --delete -f $T database/coinalyze.dump.000002",
        "trozo_cambiado": "tar xf $T -C $D database/coinalyze.dump.000003; printf z >> $D/database/coinalyze.dump.000003; "
                          "tar --delete -f $T database/coinalyze.dump.000003 MANIFEST.sha256 --occurrence; tar xOf $M MANIFEST.sha256 > $D/MANIFEST.sha256; "
                          "tar rf $T -C $D database/coinalyze.dump.000003 MANIFEST.sha256",
        "sin_manifiesto": "tar --delete -f $T MANIFEST.sha256",
        "un_fichero_de_mas": "tar xf $T -C $D MANIFEST.sha256; tar --delete -f $T MANIFEST.sha256; echo x > $D/mas; tar rf $T -C $D mas MANIFEST.sha256",
    }[roto]
    real = shutil.which("gzip")
    banco.shim("gzip", f"""#!/bin/bash
[[ $1 == -1 ]] || exec "{real}" "$@"
T="{tmp_path}/s.tar" M="{tmp_path}/m.tar" D="{tmp_path}/s"; mkdir -p $D; cat > $T; cp $T $M
{{ {sabotea}; }} >&2
exec "{real}" -1 < $T
""")
    r = banco.corre()
    assert r.returncode != 0 and "no se publica" in r.stderr and banco.quedan() == [], r


@pytest.mark.parametrize("muere,rc", [("0", "1"), ("70000", "1"), ("70000", "KILL"), (str(3 * TROZO + 17), "1"), ("0", "0")])
def test_pg_dump_que_muere_no_deja_nada(banco, muere, rc):
    """A medias, matado, con todos sus bytes pero rc 1, y uno que no dio ni un byte y sale 0."""
    r = banco.corre(PG_MUERE=muere, PG_RC=rc)
    assert r.returncode != 0 and "pg_dump acabo mal" in r.stderr and banco.quedan() == [], r


def test_un_volcado_que_pg_restore_no_lee_no_se_publica(banco):
    banco.shim("pg_restore", "#!/bin/bash\ncat > /dev/null; echo 'pg_restore: error: no vale' >&2; exit 1\n")
    r = banco.corre()
    assert r.returncode != 0 and "pg_restore --list" in r.stderr and banco.quedan() == []


@pytest.mark.parametrize("llave", ["falta", "vacia", "desaparece"])
def test_sin_llave_no_hay_respaldo(banco, llave):
    if llave == "falta":
        banco.llave.unlink()
    elif llave == "vacia":
        banco.llave.write_text("")
    else:  # la guarda la vio y openssl ya no
        banco.shim("hostname", f"#!/bin/bash\nrm -f '{banco.llave}'; echo h\n")
    r = banco.corre()
    assert r.returncode != 0 and banco.quedan() == [], r


def test_un_fichero_grande_que_encoge_mientras_se_copia_no_se_publica(banco):
    """El tamano ya va escrito en el tar: rellenar lo que falta seria inventarlo."""
    f = banco.raiz / "opt/coinalyze/grande.bin"
    t = banco.guion.read_text()
    a = "                f.seek(0)\n"
    assert t.count(a) == 1
    banco.guion.write_text(t.replace(a, a + f"                os.truncate({str(f)!r}, 10)\n"))
    r = banco.corre()
    assert r.returncode != 0 and "encogio" in r.stderr and banco.quedan() == []


# ---- quien los lee: K01b (la restauracion entera, en test_k01b_archivo.py) y la copia fuera -------------------------------------

@pytest.mark.parametrize("forma", ["nueva", "vieja"])
def test_k01b_saca_el_mismo_volcado_de_las_dos_formas(banco, tmp_path, forma):
    enc = _uno(banco) if forma == "nueva" else banco.viejo(VIEJO, tmp_path / "volcado")
    k01b = (cb.RAIZ / "harness/checks/K01b-respaldo-cifrado.sh").read_text()
    ini = k01b.index('    mkdir "$SP/database" "$SP/piezas"\n')
    saca = k01b[ini:k01b.index("\n    }\n", ini) + 7]
    (tmp_path / "sp").mkdir()
    env = {**os.environ, "SP": str(tmp_path / "sp"), "enc": str(enc),
           "DESCIFRA": f"openssl enc -d {' '.join(cb.CIFRA)} -pass file:{banco.llave}"}
    r = subprocess.run(["bash", "-c", f"set -uo pipefail\n{saca}descifra; cat $SP/descifra.rc"], env=env, capture_output=True, text=True)
    assert r.stdout == "0 0\n", r
    assert (tmp_path / "sp/database/coinalyze.dump").read_bytes() == (tmp_path / "volcado").read_bytes()
    assert copia_fuera.ultima([enc.name, f"{enc.name}.sha256", f"{enc.name}.parcial"]) == enc.name


# ---- disco lleno y muertes -------------------------------------------------------------------------------------------------

def test_disco_lleno_no_deja_nada_y_el_de_ayer_sigue(tmp_path):
    """Un tmpfs de 2 MB como directorio de respaldos si se puede montar aqui; si no, el limite de tamano de fichero."""
    b = Banco(tmp_path, os.urandom(3 << 20))
    ayer = b.viejo(VIEJO, Path(__file__))
    dentro = (f"mount -t tmpfs -o size=2m t '{b.dir}' && cp -a '{tmp_path}'/ayer/* '{b.dir}/' && {{ bash '{b.guion}'; echo rc=$?; "
              f"ls -A '{b.dir}'; }}")
    (tmp_path / "ayer").mkdir()
    for f in (ayer, Path(f"{ayer}.sha256")):
        shutil.copy2(f, tmp_path / "ayer")
    r = subprocess.run(["unshare", "-Urm", "bash", "-c", dentro], env=b.entorno(), capture_output=True, text=True, timeout=120)
    if "rc=" not in r.stdout:  # sin espacios de nombres para el usuario
        r = subprocess.run(["bash", "-c", f"ulimit -f 2048; bash '{b.guion}'; echo rc=$?; ls -A '{b.dir}'"], env=b.entorno(),
                           capture_output=True, text=True, timeout=120)
    rc, *quedan = r.stdout.splitlines()
    assert rc != "rc=0" and quedan == [ayer.name, f"{ayer.name}.sha256"], r


SEMILLA = 20261223
LENTO = {"PG_LENTO": "0.08", "PG_LENTO_AL_LEER": "0.8"}  # que escribir y releer duren algo


@pytest.fixture(scope="module")
def lo_que_tarda(tmp_path_factory) -> float:
    b = Banco(tmp_path_factory.mktemp("tarda"))
    cb.puebla(b.raiz)
    t0 = time.monotonic()
    assert b.corre(**LENTO).returncode == 0
    return time.monotonic() - t0


@pytest.mark.parametrize("n", range(12))
def test_matado_en_doce_puntos_al_azar(banco, tmp_path, lo_que_tarda, n):
    """TERM o KILL, al guion solo o a todo el grupo, repartidos por la corrida. Lo que tenga nombre de respaldo esta entero
    y con su suma; el de ayer sigue; y la corrida siguiente barre lo que quedara y sale bien."""
    azar = random.Random(SEMILLA + n)
    ayer = banco.viejo(VIEJO, tmp_path / "volcado")
    huella = ayer.read_bytes()
    t0 = time.monotonic()
    p = banco.lanza(**LENTO)
    espera = lo_que_tarda * (n + azar.random()) / 12  # un punto en cada doceava parte de la corrida
    try:
        p.wait(espera)
    except subprocess.TimeoutExpired:
        pass
    senal = [signal.SIGTERM, signal.SIGKILL][n % 2]
    try:
        (os.kill if n % 3 else os.killpg)(p.pid, senal)
    except ProcessLookupError:
        pass
    p.communicate(timeout=60)
    print(f"punto {n}: {senal.name} a los {time.monotonic() - t0:.2f} s, rc {p.returncode}, quedan {banco.quedan()}")
    for enc in banco.respaldos():
        assert banco.suma_cuadra(enc)
    assert ayer.read_bytes() == huella
    for i, enc in enumerate(e for e in banco.respaldos() if e != ayer):  # muerto despues de publicar: esta, y entero
        banco.abre(enc, tmp_path / f"abierto-{i}")
    if senal == signal.SIGTERM:
        assert banco.quedan() == sorted(n for e in banco.respaldos() for n in (e.name, f"{e.name}.sha256"))
    fin = time.monotonic() + 30
    while (r := banco.corre()).returncode and "Otro respaldo" in r.stderr and time.monotonic() < fin:
        time.sleep(0.2)
    assert r.returncode == 0, r.stderr
    assert banco.quedan() == sorted(n for e in banco.respaldos() for n in (e.name, f"{e.name}.sha256"))
    assert ayer in banco.respaldos() and len(banco.respaldos()) >= 2


@pytest.mark.parametrize("antes_de", ['mv "$FINAL_PATH.sha256.tmp"', 'mv "$FINAL_PATH.tmp"', 'sync "$BACKUP_DIR"'])
def test_matado_entre_los_dos_nombres(banco, antes_de):
    """El .enc es lo ultimo que toma su nombre: nunca hay un respaldo sin su .sha256 al lado."""
    t = banco.guion.read_text()
    assert t.count(f"\n{antes_de}") == 1
    banco.guion.write_text(t.replace(f"\n{antes_de}", f"\nkill -9 $$\n{antes_de}"))
    assert banco.corre().returncode == -9
    for enc in banco.respaldos():
        assert banco.suma_cuadra(enc)
    assert len(banco.respaldos()) == (antes_de.startswith("sync"))
    banco.monta()
    time.sleep(1.1)  # otro sello
    assert banco.corre().returncode == 0
    assert banco.quedan() == sorted(n for e in banco.respaldos() for n in (e.name, f"{e.name}.sha256"))


def test_todo_esta_en_el_disco_antes_de_tomar_su_nombre(banco, tmp_path):
    """Un corte de luz justo despues: sin el fsync del .enc.tmp quedaba un respaldo con su nombre y sin sus bytes."""
    d = tmp_path / "espia"
    d.mkdir()
    (d / "sitecustomize.py").write_text(f"""import os
_fsync = os.fsync
def fsync(fd):
    _fsync(fd)
    with open({str(d / 'orden')!r}, 'a') as f:
        f.write('sync ' + os.readlink(f'/proc/self/fd/{{fd}}') + chr(10))
os.fsync = fsync
""")
    for n in ("sync", "mv"):
        banco.shim(n, f'#!/bin/bash\n"{shutil.which(n)}" "$@" && echo "{n} ${{@: -1}}" >> "{d}/orden"\n')
    r = banco.corre(PYTHONPATH=str(d))
    assert r.returncode == 0, r.stderr
    [enc] = banco.respaldos()
    assert (d / "orden").read_text().splitlines() == [
        f"sync {enc}.tmp", f"sync {enc}.sha256.tmp", f"mv {enc}.sha256", f"mv {enc}", f"sync {banco.dir}"]


def test_los_restos_de_una_corrida_matada_se_barren_y_lo_ajeno_no(banco, tmp_path):
    ayer = banco.viejo(VIEJO, tmp_path / "volcado")
    (banco.dir / ".stage-20261030T031500Z.abc/database").mkdir(parents=True)
    (banco.dir / ".stage-20261030T031500Z.abc/database/coinalyze.dump").write_text("en claro")
    for n in ("coinalyze-full-20261030T031500Z.tar.gz.enc.tmp", "coinalyze-full-20261030T031500Z.tar.gz.enc.sha256"):
        (banco.dir / n).write_text("resto")
    ajenos = [".predeploy-aaaa.sql.gz.part", "coinalyze-full-LEEME.tmp", "notas.enc.tmp"]
    for n in ajenos:
        (banco.dir / n).write_text("ajeno")
    r = banco.corre()
    assert r.returncode == 0 and r.stderr.count("barro lo que dejo") == 3, r.stderr
    assert banco.quedan() == sorted([*ajenos, *(n for e in banco.respaldos() for n in (e.name, f"{e.name}.sha256"))])
    assert ayer in banco.respaldos()


def test_dos_a_la_vez_no(banco):
    p = banco.lanza(PG_LENTO="0.2")
    while not list(banco.dir.glob("*.tmp")):
        assert p.poll() is None
        time.sleep(0.02)
    r = banco.corre()
    assert r.returncode == 1 and "Otro respaldo en marcha" in r.stderr
    p.communicate(timeout=60)
    assert p.returncode == 0 and len(banco.respaldos()) == 1 and len(banco.quedan()) == 2


# ---- con Postgres de verdad: se recupera con las ordenes escritas -----------------------------------------------------------

HUELLAS = """SELECT format('SELECT %L || count(*) || '':'' || coalesce(md5(string_agg(md5(x::text), '''' ORDER BY md5(x::text))), ''-'')
 FROM %I.%I x', n.nspname || '.' || c.relname || ' ', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%' ORDER BY 1 \\gexec"""
FORMA = """SELECT 'columna', table_schema || '.' || table_name || '.' || column_name, data_type FROM information_schema.columns
 WHERE table_schema NOT IN ('pg_catalog', 'information_schema') UNION ALL SELECT 'indice', indexname, indexdef FROM pg_indexes
 WHERE schemaname NOT IN ('pg_catalog', 'information_schema') UNION ALL SELECT 'regla', conrelid::regclass || '.' || conname,
 pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid <> 0 ORDER BY 1, 2, 3"""


@pytest.fixture(scope="module")
def base():
    """Una base con todo sql/schema.sql y datos en varias tablas, y donde recuperarla."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    pg = cb.parametros_pg(dsn)
    env = {**os.environ, "PGHOST": pg["PG_HOST"], "PGPORT": pg["PG_PORT"], "PGUSER": pg["PG_USER"], "PGPASSWORD": pg["PG_PASSWORD"]}
    pg["PG_DB"] = f"nv2_{os.getpid()}"

    def psql(db: str, *args: str, entrada: str | None = None) -> str:
        r = subprocess.run(["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-d", db, *args], env=env, input=entrada,
                           capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def quita(db: str) -> None:
        psql(pg["PG_DB"] if db != pg["PG_DB"] else urldb, "-c", f'DROP DATABASE IF EXISTS "{db}"')

    urldb = cb.parametros_pg(dsn)["PG_DB"]
    psql(urldb, "-c", f'CREATE DATABASE "{pg["PG_DB"]}"')
    try:
        psql(pg["PG_DB"], "-f", str(cb.RAIZ / "sql/schema.sql"))
        psql(pg["PG_DB"], entrada="""
          CREATE TABLE ruido AS SELECT i, sha256(i::text::bytea) || sha256((-i)::text::bytea) AS b, 'ñ' || i AS t,
            CASE WHEN i % 7 = 0 THEN NULL ELSE i / 3.0 END AS n FROM generate_series(1, 6000) i;
          CREATE TABLE de_dias (ts timestamptz, v int) PARTITION BY RANGE (ts);
          CREATE TABLE de_dias_p20261101 PARTITION OF de_dias FOR VALUES FROM ('2026-11-01T00:00Z') TO ('2026-11-02T00:00Z');
          CREATE TABLE de_dias_p20261102 PARTITION OF de_dias FOR VALUES FROM ('2026-11-02T00:00Z') TO ('2026-11-03T00:00Z');
          INSERT INTO de_dias SELECT '2026-11-01T00:00Z'::timestamptz + i * interval '1 minute', i FROM generate_series(0, 2000) i;""")
        yield pg, env, psql, quita
    finally:
        psql(urldb, "-c", f'DROP DATABASE IF EXISTS "{pg["PG_DB"]}"')


@pytest.mark.parametrize("de_donde,forma", [("RESTORE.txt", "nueva"), ("OPERATIONS.md", "nueva"), ("OPERATIONS.md", "vieja")])
def test_las_ordenes_escritas_devuelven_la_misma_base(tmp_path, base, de_donde, forma):
    pg, env, psql, quita = base
    b = Banco(tmp_path, pg=pg)
    cb.puebla(b.raiz)
    if forma == "nueva":
        enc = _uno(b)
        assert len([n for n in b.abre(enc, tmp_path / "abierto") if n.startswith("database/")]) > 3
    else:
        subprocess.run(["pg_dump", "-Fc", "-Z9", "-d", pg["PG_DB"], "-f", str(tmp_path / "viejo.dump")], env=env, check=True)
        enc = b.viejo(VIEJO, tmp_path / "viejo.dump")
    texto = (tmp_path / "abierto/RESTORE.txt" if de_donde == "RESTORE.txt" else OPERACIONES).read_text()
    destino = f"nv2_r_{os.getpid()}"
    guion = cb.con_valores(cb.ordenes(texto), COPIA=str(enc), LLAVE=str(b.llave), BASE=destino)
    (tmp_path / "sitio").mkdir()
    # Quien prueba no es root y ya tiene su rol: la orden que se lo da a root se apunta y no se corre.
    b.shim("runuser", f'#!/bin/bash\necho "$*" >> "{tmp_path}/runuser.args"\n')
    env = {**env, "PATH": f"{b.falso}:{env['PATH']}"}
    try:
        r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", guion], cwd=tmp_path / "sitio", env=env, capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stderr
        assert (tmp_path / "runuser.args").read_text() == "-u postgres -- createuser --superuser root\n"
        assert {(tmp_path / "sitio" / v).stat().st_mode & 0o777 for v in ("volcado.dump", "solo.dump")} == {0o600}
        assert (tmp_path / "sitio/volcado.dump").read_bytes() == (tmp_path / "sitio/solo.dump").read_bytes()
        antes, despues = (psql(d, entrada=HUELLAS) for d in (pg["PG_DB"], destino))
        assert antes == despues
        filas = dict(ln.rsplit(" ", 1) for ln in antes.splitlines())
        assert [filas[f"public.{t}"].split(":")[0] for t in ("ruido", "de_dias_p20261101", "de_dias_p20261102")] == ["6000", "1440", "561"]
        assert psql(pg["PG_DB"], "-c", FORMA) == psql(destino, "-c", FORMA)
    finally:
        quita(destino)


def test_las_ordenes_son_las_mismas_en_los_dos_sitios():
    assert cb.ordenes(OPERACIONES.read_text(encoding="utf-8")) == cb.ordenes(cb.BACKUP.read_text(encoding="utf-8"))
