"""K01b restaura la copia DEL ARCHIVO (fase 1, PR 6, T1).

Contrato que fijan estas pruebas (cabecera de harness/checks/K01b-respaldo-cifrado.sh):
  K01B_ORIGEN      directorio con los coinalyze-full-*.tar.gz.enc y su .enc.sha256 (por omision /mnt/k01b/copias)
  K01B_TABLESPACE  directorio de un TABLESPACE de Postgres (por omision /mnt/k01b/ts): la base se crea EN el
  K01B_TMP         donde se extrae el volcado (por omision /mnt/k01b/tmp; nunca /tmp, que es RAM)
  K01B_DESCIFRA    orden: .enc por stdin -> tar.gz por stdout (por omision ssh a 140 con la clave de 140)
  registro         OK|FALLO|SIN JUZGAR ... origen=archivo enc=<nombre> seg_sha= seg_descifra= seg_restaura= seg_compara= tam_gb=

Las que restauran necesitan root, un psql superusuario y (la del espacio) poder montar un tmpfs: en 143 como
root. En la CI (github-runner) se saltan y lo dicen. Ninguna toca 140: el «140» es una base local servida por un
prodsql de mentira, y la clave es de usar y tirar, generada aqui.
Banco: K01B_BANCO (por omision /var/tmp); el directorio se crea y se borra en cada prueba.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from cluster_propio import SUPER, cluster  # noqa: F401 -- la fixture

REPO = Path(__file__).resolve().parents[1]
CHECK = REPO / "harness" / "checks" / "K01b-respaldo-cifrado.sh"
LINEA_B = 'B=/srv/coinanalyze/harness; . "$B/env"'
HOY = dt.datetime.now(dt.UTC).strftime("%Y%m%d")
ENC = f"coinalyze-full-{HOY}T091733Z.tar.gz.enc"
CIFRA = "-aes-256-cbc -pbkdf2 -iter 200000"


def _psql(sql: str, db: str = "postgres") -> subprocess.CompletedProcess:
    return subprocess.run(["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql],
                          capture_output=True, text=True, timeout=120)


def _es_superusuario() -> bool:
    if os.geteuid() != 0 or not shutil.which("psql") or not shutil.which("pg_restore"):
        return False
    try:
        r = _psql("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and r.stdout.strip() == "t"


@pytest.fixture(scope="module")
def servidor(request):
    """Un Postgres en el que se es superusuario: el de la maquina si se corre como root (143), y si no uno propio y desechable (CTL1:
    antes estas seis se saltaban en la CI, y nadie las corria en 143)."""
    if _es_superusuario():
        yield
        return
    c = request.getfixturevalue("cluster")
    with pytest.MonkeyPatch.context() as mp:
        for k in [k for k in os.environ if k.startswith("PG")]:
            mp.delenv(k)
        mp.setenv("PGHOST", str(c.carpeta))
        mp.setenv("PGUSER", SUPER)
        yield


necesita_pg = pytest.mark.usefixtures("servidor")


def _base_existe(nombre: str) -> bool:
    return _psql(f"SELECT count(*) FROM pg_database WHERE datname='{nombre}'").stdout.strip() != "0"


class Banco:
    def __init__(self, raiz: Path):
        self.raiz = raiz
        self.suf = f"{os.getpid()}_{raiz.name[-6:].lower()}".replace(".", "_")
        self.b = raiz / "harness"
        (self.b / "bin").mkdir(parents=True)
        (self.b / "env").write_text("PROD_HOST=127.0.0.9\nPROD_SSH_USER=nadie\nPROD_SSH_KEY=/nonexistent\n"
                                    "PROD_KNOWN_HOSTS=/dev/null\n")
        texto = CHECK.read_text()
        assert LINEA_B in texto, "el sed del banco no muerde: la linea B del check cambio"
        self.chk = raiz / "K01b.sh"
        self.chk.write_text(texto.replace(LINEA_B, f'B={self.b}; . "$B/env"'))
        self.origen = raiz / "copias"
        self.tmp = raiz / "tmp"
        self.ts = raiz / "ts"
        for d in (self.origen, self.tmp, self.ts):
            d.mkdir()
        self.reg = raiz / "reg.tsv"
        self.lock = raiz / "k01b.lock"
        self.meminfo = raiz / "meminfo"
        self.meminfo.write_text("MemTotal:  6291456 kB\nMemAvailable:  6000000 kB\n")
        self.cuenta = raiz / "cuenta-descifra"
        self.base = f"k01b_t_{self.suf}"
        self.extra: dict[str, str] = {}

    def env(self, **extra: str) -> dict[str, str]:
        e = {k: v for k, v in os.environ.items() if not k.startswith("K01B_")}
        e.update(K01B_RESTAURA="1", K01B_REG=str(self.reg), K01B_ORIGEN=str(self.origen),
                 K01B_TABLESPACE=str(self.ts), K01B_TMP=str(self.tmp), K01B_LOCK=str(self.lock),
                 K01B_MEMINFO=str(self.meminfo), K01B_BASE=self.base)
        e.update(self.extra)
        e.update(extra)
        return e

    def corre(self, **extra: str) -> tuple[int, str]:
        r = subprocess.run(["bash", str(self.chk)], env=self.env(**extra), capture_output=True, text=True,
                           timeout=600)
        return r.returncode, r.stdout + r.stderr

    def registro(self) -> list[str]:
        return self.reg.read_text().splitlines() if self.reg.exists() else []


@pytest.fixture
def banco():
    padre = os.environ.get("K01B_BANCO", "/var/tmp")
    raiz = Path(tempfile.mkdtemp(prefix="k01b-", dir=padre))
    raiz.chmod(0o711)  # postgres tiene que llegar a ts/
    yield Banco(raiz)
    subprocess.run(["umount", str(raiz / "ts")], capture_output=True)
    shutil.rmtree(raiz, ignore_errors=True)


class Pg:
    """Fuente -> volcado -> tar.gz -> .enc con clave de prueba; el «140» es una copia de la fuente."""

    def __init__(self, bn: Banco, filas_grande: int):
        self.bn = bn
        self.fuente = f"k01b_tf_{bn.suf}"
        self.prod = f"k01b_tp_{bn.suf}"
        self.tsname = f"k01b_tts_{bn.suf}"
        self.creadas = [self.fuente, self.prod, bn.base]
        for db in (self.fuente, self.prod):
            _psql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        assert _psql(f"CREATE DATABASE {self.fuente}").returncode == 0
        sql = f"""
          CREATE TABLE cuadra_p20260101 (ts timestamptz, v int);
          INSERT INTO cuadra_p20260101 SELECT '2026-01-01T00:00:00Z'::timestamptz + (i||' min')::interval, i
            FROM generate_series(1,50) i;
          CREATE TABLE grande_p20260101 (ts timestamptz, v int, relleno text);
          INSERT INTO grande_p20260101 SELECT '2026-01-01T00:00:00Z'::timestamptz + (i||' ms')::interval, i,
            md5(i::text)||md5((i+1)::text)||md5((i+2)::text) FROM generate_series(1,{filas_grande}) i;
          CREATE TABLE padre (id int PRIMARY KEY);
          CREATE TABLE hija (id int, padre_id int REFERENCES padre(id));
          INSERT INTO padre VALUES (1),(2); INSERT INTO hija VALUES (1,1),(2,2);"""
        r = _psql(sql, self.fuente)
        assert r.returncode == 0, r.stderr
        assert _psql(f"CREATE DATABASE {self.prod} TEMPLATE {self.fuente}").returncode == 0
        raiz = bn.raiz
        (raiz / "plano" / "database").mkdir(parents=True)
        subprocess.run(["pg_dump", "-Fc", "-d", self.fuente, "-f", str(raiz / "plano/database/coinalyze.dump")],
                       check=True)
        subprocess.run(["tar", "czf", str(raiz / "plano.tar.gz"), "-C", str(raiz / "plano"), "database"],
                       check=True)
        self.clave = raiz / "clave-de-prueba"
        self.clave.write_text(os.urandom(32).hex())
        self.clave.chmod(0o600)
        self.enc = bn.origen / ENC
        self.cifra()
        # el descifrador de prueba: cuenta cada llamada y descifra con la clave de prueba (C3: stdin -> stdout)
        desc = raiz / "descifra.sh"
        desc.write_text(f"#!/bin/bash\necho llamado >> {bn.cuenta}\nexec openssl enc -d {CIFRA} "
                        f"-pass file:{self.clave}\n")
        desc.chmod(0o755)
        (bn.b / "bin" / "prodsql").write_text(
            f"#!/bin/bash\nPGOPTIONS='-c timezone=UTC' exec psql -X -A -t -d {self.prod} -c \"$1\"\n")
        (bn.b / "bin" / "prodsql").chmod(0o755)
        bn.extra = {"K01B_DESCIFRA": str(desc), "K01B_SHA140": "/bin/true"}

    def cifra(self) -> None:
        subprocess.run(f"openssl enc {CIFRA} -salt -pass file:{self.clave} -in {self.bn.raiz}/plano.tar.gz -out {self.enc}",
                       shell=True, check=True)
        self.sella()

    def en_trozos(self) -> int:
        """El mismo respaldo con la forma de la NV-2: el volcado en trozos numerados, que tar da seguidos."""
        d = self.bn.raiz / "plano" / "database"
        subprocess.run("split -b 20000 -a 6 --numeric-suffixes=1 coinalyze.dump coinalyze.dump. && rm coinalyze.dump",
                       shell=True, cwd=d, check=True)
        subprocess.run(["tar", "czf", str(self.bn.raiz / "plano.tar.gz"), "-C", str(d.parent), "database", "--sort=name"], check=True)
        self.cifra()
        return len(list(d.iterdir()))

    def sella(self) -> None:
        h = hashlib.sha256(self.enc.read_bytes()).hexdigest()
        Path(f"{self.enc}.sha256").write_text(f"{h}  {self.enc.name}\n")

    def tablespace(self) -> None:
        if os.geteuid() == 0:  # el Postgres propio corre con el usuario de las pruebas
            shutil.chown(self.bn.ts, "postgres", "postgres")
        self.bn.ts.chmod(0o700)
        r = _psql(f"CREATE TABLESPACE {self.tsname} LOCATION '{self.bn.ts}'")
        assert r.returncode == 0, r.stderr

    def limpia(self) -> None:
        for db in self.creadas:
            _psql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        _psql(f"DROP TABLESPACE IF EXISTS {self.tsname}")


@pytest.fixture
def pg(servidor, banco):
    p = Pg(banco, filas_grande=2000)
    p.tablespace()
    yield p
    p.limpia()


def _primera(out: str) -> str:
    return out.splitlines()[0] if out else ""


# --- (d) sin montaje, sin copia, sin memoria: SIN JUZGAR con la orden que falta, nunca FALLO -----------------

def test_sin_montaje_sin_juzgar_con_la_orden(banco):
    rc, out = banco.corre(K01B_ORIGEN=str(banco.raiz / "no-montado"))
    assert rc == 2, out
    assert _primera(out).startswith("SIN JUZGAR"), out
    assert "pct set 143" in out and "instala.sh" not in _primera(out), out
    assert "\tSIN JUZGAR\t" in banco.registro()[-1]
    assert "\tFALLO\t" not in "".join(banco.registro())


def test_sin_copia_en_copias_sin_juzgar(banco):
    rc, out = banco.corre()
    assert rc == 2, out
    assert _primera(out).startswith("SIN JUZGAR"), out
    assert "no hay copia" in _primera(out) and "tarea" in _primera(out), out


def test_memoria_baja_sin_juzgar(banco):
    banco.meminfo.write_text("MemTotal:  6291456 kB\nMemAvailable:  1000000 kB\n")
    rc, out = banco.corre()
    assert rc == 2, out
    assert _primera(out).startswith("SIN JUZGAR") and "MemAvailable" in _primera(out), out


def test_dos_corridas_no_se_pisan(banco):
    with open(banco.lock, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rc, out = banco.corre()
    assert rc == 2, out
    assert "otra corrida" in _primera(out), out


def test_la_costura_no_escribe_en_el_registro_compartido(banco):
    env = banco.env(K01B_DESCIFRA="/bin/cat")
    del env["K01B_REG"]
    r = subprocess.run(["bash", str(banco.chk)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "K01B_REG" in r.stdout, r.stdout


@pytest.mark.parametrize("hora, espera", [("12:00:00", 0), ("12:01:20", 40), ("00:01:00", 60),
                                          ("23:10:30", 2370), ("22:59:59", 0), ("23:50:00", 0)])
def test_ventana_de_las_consultas_a_140(banco, hora, espera):
    t = dt.datetime.fromisoformat(f"2026-12-13T{hora}+00:00").timestamp()
    rc, out = banco.corre(K01B_SOLO_VENTANA=str(int(t)))
    assert rc == 0 and out.strip() == str(espera), out


def test_un_sin_juzgar_no_tapa_un_fallo(banco):
    banco.reg.write_text(f"2026-12-01T00:00:00Z\tOK\t{HOY}\tbien\n"
                         f"2026-12-02T00:00:00Z\tFALLO\t{HOY}\tmal de verdad\n"
                         f"2026-12-03T00:00:00Z\tSIN JUZGAR\t-\tMemAvailable baja\n")
    env = banco.env()
    del env["K01B_RESTAURA"]
    r = subprocess.run(["bash", str(banco.chk)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "mal de verdad" in r.stdout.splitlines()[0], r.stdout


# --- (c) sha distinto: FALLO sin llamar al descifrador ---------------------------------------------------------

@necesita_pg
def test_sha_distinto_falla_sin_descifrar(banco, pg):
    Path(f"{pg.enc}.sha256").write_text("0" * 64 + f"  {pg.enc.name}\n")
    rc, out = banco.corre()
    assert rc == 1, out
    assert _primera(out).startswith("FALLO") and "sha256" in _primera(out), out
    assert not banco.cuenta.exists(), "se llamo al descifrador con un sha que no cuadra"
    assert not _base_existe(banco.base)


@necesita_pg
def test_sha_de_140_distinto_falla_sin_descifrar(banco, pg):
    otro = banco.raiz / "sha140.sh"
    otro.write_text("#!/bin/bash\necho " + "f" * 64 + "  $1\n")
    otro.chmod(0o755)
    rc, out = banco.corre(K01B_SHA140=str(otro))
    assert rc == 1 and "140" in _primera(out) and "sha256" in _primera(out), out
    assert not banco.cuenta.exists()


# --- (a) .enc truncado: FALLO con el motivo en la primera linea, y la base no existe --------------------------

@necesita_pg
def test_enc_truncado_falla_y_no_deja_base(banco, pg):
    datos = pg.enc.read_bytes()
    pg.enc.write_bytes(datos[: len(datos) // 2])
    pg.sella()  # el sha cuadra: el truncado lo tiene que cazar el descifrado, no el sha
    rc, out = banco.corre()
    assert rc == 1, out
    assert _primera(out).startswith("FALLO") and "descifr" in _primera(out), out
    assert banco.cuenta.exists()
    assert not _base_existe(banco.base)
    assert list(banco.tmp.iterdir()) == []
    assert "\tFALLO\t" in banco.registro()[-1] and f"enc={ENC}" in banco.registro()[-1]


# --- (b) tablespace sin espacio: FALLO por espacio, y la base no existe ---------------------------------------

@necesita_pg
def test_tablespace_sin_espacio_falla_y_no_deja_base(banco):
    r = subprocess.run(["mount", "-t", "tmpfs", "-o", "size=12m", "tmpfs", str(banco.ts)], capture_output=True)
    if r.returncode != 0:
        pytest.skip(f"no puedo montar un tmpfs: {r.stderr!r}")
    p = Pg(banco, filas_grande=300000)  # ~40 MB restaurados en 12 MB
    try:
        p.tablespace()
        rc, out = banco.corre()
        assert rc == 1, out
        assert _primera(out).startswith("FALLO") and "sin espacio" in _primera(out), out
        assert not _base_existe(banco.base)
        assert list(banco.tmp.iterdir()) == []
    finally:
        p.limpia()


# --- (e) la corrida buena, de punta a punta, con la costura -------------------------------------------------

@necesita_pg
def test_corrida_buena_ok_con_origen_y_tiempos(banco, pg):
    _psql(f"CREATE DATABASE {banco.base}")  # una base que quedo de una corrida anterior
    _psql("CREATE TABLE resto_de_antes (x int)", banco.base)
    rc, out = banco.corre(K01B_MD5_MAX_BYTES="65536")  # grande_p20260101 pasa por count/min/max
    assert rc == 0, out
    assert _primera(out).startswith("OK"), out
    linea = banco.registro()[-1]
    assert "\tOK\t" in linea, linea
    for campo in ("origen=archivo", f"enc={ENC}", "seg_sha=", "seg_descifra=", "seg_restaura=", "seg_compara=",
                  "tam_gb="):
        assert campo in linea, (campo, linea)
    assert "1 fila a fila por md5" in linea and "1 grande" in linea, linea
    assert list(banco.tmp.iterdir()) == [], "queda algo en tmp/"
    assert not _base_existe(banco.base)
    assert len(banco.cuenta.read_text().splitlines()) == 1
    # y el de la NV-2, que convive meses con el de antes: el mismo veredicto y las mismas particiones
    assert pg.en_trozos() > 2
    rc, out = banco.corre(K01B_MD5_MAX_BYTES="65536")
    assert rc == 0 and _primera(out).startswith("OK"), out
    otra = banco.registro()[-1]
    assert otra.split("\t")[3].split(" · ")[0] == linea.split("\t")[3].split(" · ")[0], (linea, otra)
    assert list(banco.tmp.iterdir()) == [] and not _base_existe(banco.base)


@necesita_pg
def test_particion_grande_que_no_cuadra_falla(banco, pg):
    _psql("INSERT INTO grande_p20260101 VALUES ('2026-01-01T12:00:00Z', -1, 'solo en 140')", pg.prod)
    rc, out = banco.corre(K01B_MD5_MAX_BYTES="65536")
    assert rc == 1, out
    assert _primera(out).startswith("FALLO") and "grande_p20260101(" in _primera(out), out
    assert not _base_existe(banco.base)
