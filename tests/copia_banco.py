"""Banco de scripts/backup.sh: el guion ENTERO, con openssl, gzip y tar de verdad y una llave de usar y tirar (NV-2).

Del texto del guion se cambian cuatro cosas, y si alguna deja de estar el banco se niega: la guarda de root, la raiz de la
que salen /opt, /etc y /var, el tamano de los trozos y el sitio que se le deja a la base. pg_dump y pg_restore son de mentira
salvo con `pg`, que son los de verdad contra la base de TEST_DATABASE_URL.
"""
from __future__ import annotations

import getpass
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BACKUP = RAIZ / "scripts/backup.sh"
TROZO = 64 * 1024
CIFRA = ["-aes-256-cbc", "-pbkdf2", "-iter", "200000"]
GUARDA = "if [[ $EUID -ne 0 ]]; then"
RAIZ_DE = "\nRAIZ=/\n"
TROZO_DE = "\nTROZO_BYTES=$((32 * 1024 * 1024))\n"
SITIO_DE = "\nSITIO_DESHACER=$((2 * 1024 * 1024 * 1024))\n"

# El volcado de mentira es lo que haya en $VOLCADO. PG_MUERE: cuantos bytes da antes de acabar con PG_RC (o de matarse).
PG_DUMP = """#!/bin/bash
[[ ${1:-} == --version ]] && { echo 'pg_dump de mentira'; exit 0; }
printf '%s\\n' "$@" > "$BANCO/pg_dump.args"
for a; do [[ $a == --file=* ]] && exec > "${a#--file=}"; done
if [[ -n ${PG_MUERE:-} ]]; then head -c "$PG_MUERE" "$BANCO/volcado"; [[ $PG_RC == KILL ]] && kill -9 $$; exit "$PG_RC"; fi
if [[ -n ${PG_LENTO:-} ]]; then while IFS= read -r -N 20000 b; do printf %s "$b"; sleep "$PG_LENTO"; done < "$BANCO/volcado"; exit 0; fi
exec cat "$BANCO/volcado"
"""
PG_RESTORE = """#!/bin/bash
sleep "${PG_LENTO_AL_LEER:-0}"
[[ -f ${2:-} ]] && exec < "$2"
n=$(head -c 20 | wc -c); [[ $n -gt 0 ]] || { echo 'pg_restore: error: input file is too short' >&2; exit 1; }
"""


def parametros_pg(dsn: str) -> dict[str, str]:
    u = urllib.parse.urlsplit(dsn)
    q = dict(urllib.parse.parse_qsl(u.query))
    return {"PG_HOST": q.get("host") or u.hostname or "/var/run/postgresql", "PG_PORT": str(u.port or q.get("port") or 5432),
            "PG_USER": urllib.parse.unquote(u.username or "") or getpass.getuser(),
            "PG_PASSWORD": urllib.parse.unquote(u.password or "") or "sin-clave", "PG_DB": u.path.lstrip("/")}


class Banco:
    def __init__(self, d: Path, volcado: bytes = b"", pg: dict[str, str] | None = None):
        self.d, self.dir, self.raiz = d, d / "respaldos", d / "raiz"
        self.dir.mkdir()
        self.raiz.mkdir()
        self.llave = d / "backup.key"
        self.llave.write_text("llave de usar y tirar, no la de 140\n")
        (d / "volcado").write_bytes(volcado or os.urandom(3 * TROZO + 17))
        self.falso = d / "falso"
        self.falso.mkdir()
        self.pg = pg
        if pg is None:
            self.shim("pg_dump", PG_DUMP)
            self.shim("pg_restore", PG_RESTORE)
        self.guion = d / "backup.sh"
        self.monta()

    def shim(self, nombre: str, texto: str) -> None:
        (self.falso / nombre).write_text(texto)
        (self.falso / nombre).chmod(0o755)

    def monta(self, trozo: int = TROZO) -> None:
        t = BACKUP.read_text(encoding="utf-8")
        for a, b in ((GUARDA, "if false; then"), (RAIZ_DE, f"\nRAIZ={self.raiz}\n"), (TROZO_DE, f"\nTROZO_BYTES={trozo}\n"),
                     (SITIO_DE, "\nSITIO_DESHACER=0\n")):
            assert t.count(a) == 1, f"el banco no muerde: {a!r}"
            t = t.replace(a, b)
        self.guion.write_text(t)

    def entorno(self, **extra: str) -> dict[str, str]:
        base = self.pg or {"PG_HOST": "h", "PG_PORT": "1", "PG_USER": "u", "PG_DB": "b", "PG_PASSWORD": "c"}
        return {"PATH": f"{self.falso}:{os.environ['PATH']}", "BANCO": str(self.d), "BACKUP_DIR": str(self.dir),
                "BACKUP_ENCRYPTION_KEY_FILE": str(self.llave), "LC_ALL": "C.UTF-8", **base, **extra}

    def lanza(self, **extra: str) -> subprocess.Popen:
        return subprocess.Popen(["bash", str(self.guion)], env=self.entorno(**extra), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, start_new_session=True)

    def corre(self, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(self.guion)], env=self.entorno(**extra), capture_output=True, text=True, timeout=300)

    # lo que queda
    def quedan(self) -> list[str]:
        return sorted(p.name for p in self.dir.iterdir())

    def respaldos(self) -> list[Path]:
        return sorted(self.dir.glob("coinalyze-full-*.tar.gz.enc"))

    def suma_cuadra(self, enc: Path) -> bool:
        return Path(f"{enc}.sha256").read_text() == f"{hashlib.sha256(enc.read_bytes()).hexdigest()}  {enc.name}\n"

    def abre(self, enc: Path, destino: Path) -> dict[str, str]:
        """Con openssl y tar. -> el manifiesto {nombre: sha256}, ya comprobado con sha256sum."""
        destino.mkdir()
        subprocess.run(f"set -o pipefail; openssl enc -d {' '.join(CIFRA)} -pass 'file:{self.llave}' -in '{enc}' | tar -xzpf - "
                       f"-C '{destino}'", shell=True, check=True, executable="/bin/bash")
        r = subprocess.run(["sha256sum", "--quiet", "--strict", "-c", "MANIFEST.sha256"], cwd=destino, capture_output=True, text=True)
        assert (r.returncode, r.stdout) == (0, ""), r
        lineas = (destino / "MANIFEST.sha256").read_text().splitlines()
        return {ln.lstrip("\\")[66:]: ln.lstrip("\\")[:64] for ln in lineas}

    def viejo(self, sello: str, volcado: Path) -> Path:
        """Un respaldo con la forma de antes de la NV-2: un solo database/coinalyze.dump."""
        d = self.d / f"viejo-{sello}"
        (d / "database").mkdir(parents=True)
        (d / "rootfs/etc").mkdir(parents=True)
        shutil.copy(volcado, d / "database/coinalyze.dump")
        (d / "rootfs/etc/uno").write_text("uno\n")
        enc = self.dir / f"coinalyze-full-{sello}.tar.gz.enc"
        subprocess.run("find database rootfs -type f -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256; tar -czf ../v.tar.gz "
                       "database rootfs MANIFEST.sha256", shell=True, cwd=d, check=True)
        subprocess.run(["openssl", "enc", *CIFRA, "-salt", "-pass", f"file:{self.llave}", "-in", str(self.d / "v.tar.gz"),
                        "-out", str(enc)], check=True)
        Path(f"{enc}.sha256").write_text(f"{hashlib.sha256(enc.read_bytes()).hexdigest()}  {enc.name}\n")
        return enc


def puebla(raiz: Path) -> None:
    """/opt, /etc y /var como los de 140, con lo que se excluye y lo que cuesta: enlaces, vacios, nombres raros, SQLite."""
    def pon(ruta: str, datos: bytes = b"x\n", modo: int = 0o640) -> Path:
        p = raiz / ruta
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(datos)
        p.chmod(modo)
        return p

    pon("opt/coinalyze/releases/aaaa/app/uno.py", b"uno = 1\n")
    pon("opt/coinalyze/releases/aaaa/app/ñandú con espacio.txt", "ñ".encode())
    pon("opt/coinalyze/releases/aaaa/vacio", b"")
    pon("opt/coinalyze/justo.bin", os.urandom(TROZO))
    pon("opt/coinalyze/grande.bin", os.urandom(TROZO + 1))
    (raiz / "opt/coinalyze/current").symlink_to("releases/aaaa")
    (raiz / "opt/coinalyze/carpeta-vacia").mkdir()
    os.link(raiz / "opt/coinalyze/releases/aaaa/app/uno.py", raiz / "opt/coinalyze/otro-nombre.py")
    for fuera in (".venv/bin/python", ".pytest_cache/x", ".ruff_cache/x", "app/__pycache__/uno.cpython.pyc", "app/dos.pyc", "build/lib.py"):
        pon(f"opt/coinalyze/releases/aaaa/{fuera}")
    pon("opt/coinalyze-ai-bridge/puente.py")
    pon("etc/coinalyze/coinalyze.env", b"TOKEN=no-es-un-secreto\n", 0o600)
    pon("etc/coinalyze/backup.key", b"LA-LLAVE-DEL-RESPALDO\n", 0o600)
    pon("etc/coinalyze-ai-bridge/puente.env")
    pon("etc/nginx/sites-available/coinalyze")
    (raiz / "etc/nginx/sites-enabled").mkdir()
    (raiz / "etc/nginx/sites-enabled/coinalyze").symlink_to("/etc/nginx/sites-available/coinalyze")
    pon("etc/nginx/ajeno.conf")
    pon("etc/systemd/system/coinalyze-api.service")
    pon("etc/systemd/system/coinalyze-raro\\x2duno.service")
    pon("etc/systemd/system/coinalyze-backup.service.d/10-current.conf")
    pon("etc/systemd/system/ajeno.service")
    (raiz / "var/lib/coinalyze-ai-bridge").mkdir(parents=True)
    # CER-2: lo que hace falta para rehacer la maquina, y al lado lo del bot, que no va
    pon("etc/postgresql/17/main/pg_hba.conf")
    pon("etc/sudoers.d/coinalyze", modo=0o440)
    pon("etc/systemd/system/postgresql@17-main.service.d/10-restart.conf")
    pon("etc/systemd/system/nginx.service.d/10-restart.conf")
    pon("var/lib/coinalyze/deployment.json", b"{}\n")
    pon("var/lib/coinalyze/repone-cinta/L1/minutos.tsv", b"uno\n")
    pon("etc/coinalyze-bot/bot.env", b"CLAVE-DEL-BOT\n", 0o600)
    pon("var/lib/coinalyze-bot/diario.json", b"DATO-DEL-BOT\n", 0o600)


def pon_state_db(raiz: Path, pagina: int = 4096, filas: int = 500) -> sqlite3.Connection:
    """En WAL y con lo ultimo aun sin volcar al fichero: copiarlo a pelo lo perderia. Se devuelve abierta."""
    c = sqlite3.connect(raiz / "var/lib/coinalyze-ai-bridge/state.db", isolation_level=None)
    c.execute(f"PRAGMA page_size={pagina}")
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA wal_autocheckpoint=0")
    c.execute("CREATE TABLE t (i INTEGER PRIMARY KEY, x TEXT)")
    c.executemany("INSERT INTO t (x) VALUES (?)", [(f"fila {i}",) for i in range(filas)])
    return c


def ordenes(texto: str) -> str:
    """Las ordenes de recuperar, de «COPIA=» a la de «Solo la base», tal como estan escritas."""
    m = re.search(r"^COPIA=.*?^openssl enc [^\n]* > solo\.dump$", texto, re.M | re.S)
    assert m, "faltan las ordenes de recuperar"
    return m.group(0)


def con_valores(orden: str, **valores: str) -> str:
    """Los valores que pone la persona; el resto, letra por letra."""
    for k, v in valores.items():
        orden, n = re.subn(rf"^{k}=.*$", f"{k}={v}", orden, flags=re.M)
        assert n == 1, k
    return orden
