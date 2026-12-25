"""CTL1 · banco del barrido: los checks de harness/checks TAL CUAL, con un 140 de mentira que contesta de verdad, y en el que se
hace fallar UNA llamada cada vez (la primera, luego la segunda...).

La maquina que hay detras: bin/prodsql y bin/espejosql son psql contra una base de prueba con un mercado plantado; bin/api pide a
la aplicacion del arbol, servida en local; bin/prod ejecuta la orden aqui, con las rutas de 140 cambiadas por una carpeta y con
systemctl, journalctl y df de mentira; gh contesta un CI bueno. Nada sale a la red: 143, 140 y las bolsas no existen.

Cada llamada se apunta con su numero. FALLA_EN=k hace que la k-esima no conteste, y FALLA_MODO dice como:
  error   rc 7, el motivo por stderr y nada por stdout (ssh que no entra, psql que no llega)
  media   la primera mitad de la respuesta y rc 6: lo que dicen los canales de verdad cuando se cortan (harness/bin/prod)
  nada    rc 0 y nada
"""

from __future__ import annotations

import gzip
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ARNES, REPO = "/srv/coinanalyze/harness", "/srv/coinanalyze/repo"
SHA = "c" * 40
MODOS = ("error", "media", "nada")
NO_COPIA = shutil.ignore_patterns("__pycache__", "node_modules", ".git", ".venv", "tests", "graphify-out", "*.pyc", "ARQUITECTURA")

# sh por fuera: hay ayudantes que llaman al canal con `sh`
PUERTA = """#!/bin/sh
exec "{py}" "{portero}" {canal} "{detras}" "$@"
"""
PORTERO = """import fcntl, os, subprocess, sys
canal, detras, args = sys.argv[1], sys.argv[2], sys.argv[3:]
pide = " ".join(args)
with open(os.environ["CANALES_LOG"], "a+") as f:   # el numero de la llamada, tambien si el check lanza dos a la vez
    fcntl.flock(f, fcntl.LOCK_EX)
    f.seek(0)
    n = sum(1 for _ in f) + 1
    f.write(canal + " " + " ".join(pide.split())[:300] + chr(10))
modo = os.environ.get("FALLA_MODO", "") if str(n) == os.environ.get("FALLA_EN") else ""
if modo == "nada":
    sys.exit(0)
if modo == "error":
    sys.exit(sys.stderr.write(canal + ": respuesta INCOMPLETA: la conexion acabo sin la marca de fin" + chr(10)) and 7)
r = subprocess.run([detras, *args], stdout=subprocess.PIPE, stderr=None if not modo else subprocess.DEVNULL)
if modo == "media":
    sys.stdout.buffer.write(r.stdout[:len(r.stdout) // 2])
    sys.stdout.flush()
    sys.stderr.write(canal + ": respuesta INCOMPLETA" + chr(10))
    sys.exit(6)
sys.stdout.buffer.write(r.stdout)
sys.exit(r.returncode)
"""
PSQL = """#!/bin/sh
exec psql "$CANALES_DSN" -X -A -F'|' -t -q -v ON_ERROR_STOP=1 -c "SET TIME ZONE 'UTC'" -c "SET statement_timeout = '60s'" -c "$1"
"""
API = """#!/bin/sh
d=$(mktemp) || exit 2
c=$(curl -sS --max-time 60 -o "$d" -w '%{http_code}' "$CANALES_API$1") || { rm -f "$d"; exit 7; }
case "$c" in 2*|3*) cat "$d"; rm -f "$d" ;; *) cat "$d" >&2; rm -f "$d"; exit 5 ;; esac
"""
SYSTEMCTL = """#!{py}
import sys
a = sys.argv[1:]
if a and a[0] == "is-active":
    print("active"); sys.exit(0)
props, unidades, valor, i = [], [], False, 1
while i < len(a):
    if a[i] == "-p": props += a[i + 1].split(","); i += 1
    elif a[i].startswith("-p"): props += a[i][2:].split(",")
    elif a[i] == "--value": valor = True
    elif not a[i].startswith("-"): unidades.append(a[i])
    i += 1
D = {{"Restart": "on-failure", "MainPID": "4242", "Result": "success", "ActiveState": "active", "SubState": "running", "LoadState": "loaded",
     "ActiveEnterTimestamp": {arranque!r}, "NRestarts": "0", "NeedDaemonReload": "no", "ExecMainStatus": "0",
     "ExecStart": "{{ path=/opt/coinalyze/current/.venv/bin/python ; argv[]=/opt/coinalyze/current/.venv/bin/python -m app }}"}}
SOBRE = {{"postgresql@17-main.service": "10-restart.conf", "nginx.service": "10-restart.conf"}}
for u in unidades or [""]:
    u = u if "." in u else u + ".service"
    caidas = {{"coinalyze-backup.service": "10-current.conf 20-tope.conf"}}.get(u, SOBRE.get(u, ""))
    d = {{**D, "Id": u, "DropInPaths": " ".join("/etc/systemd/system/" + u + ".d/" + c for c in caidas.split())}}
    for p in props:
        print(d.get(p, "") if valor else p + "=" + d.get(p, ""))
    if not valor:
        print()
"""
JOURNALCTL = """#!{py}
import sys
a = " ".join(sys.argv[1:])
u = a.split("-u ")[1].split()[0] if "-u " in a else "coinalyze-scalp"
u = u.removesuffix(".service")
corto = "-o short-iso " in a + " "
for t in {marcas!r}:
    for que, s in (("Stopping", "50.100000"), ("Stopped", "55.000000"), ("Started", "05.200000")):
        dia, hora = t.split("T")
        h, m = hora.split(":")
        if que == "Started":
            m = "%02d" % (int(m) + 1)
        print(dia + "T" + h + ":" + m + ":" + (s[:2] if corto else s) + "+0000 " + ("" if "--no-hostname" in a else "coin ") + "systemd[1]: "
              + que + " " + u + ".service - " + u + ".")
"""
DF = """#!/bin/sh
echo "1B-blocks Used Available Use% Filesystem"; echo "107374182400 21474836480 85899345920 20% /dev/sda1"
"""
GH = f"""#!/bin/bash
case "$*" in
  *"--log"*) printf 'test\\tPytest\\t===== pruebas saltadas (L18) =====\\ntest\\tPytest\\t0 saltada(s): 0 permitida(s), 0 fallo(s)\\ntest\\tPytest\\t== 19000 passed in 900.00s ==\\n' ;;
  "run list --workflow=ci.yml"*headSha*) echo "555 {SHA}" ;;
  "run list --workflow=ci.yml"*createdAt*) echo "555 success $(date -u +%FT%TZ)" ;;
  "run list --workflow=ci.yml"*) echo 555 ;;
  "run list"*) : ;;
  *"/artifacts"*) echo "arbol-{SHA}" ;;
  *"saltadas-permitidas"*) echo "# nada" ;;
  *) : ;;
esac
"""
LLAMAN = re.compile(r"bin/(prodsql|prod|api|espejosql)\b|\bgh (run|api)\b|HARNESS")


def los_que_preguntan() -> list[str]:
    """Los K*.sh que llaman a un canal, ellos o su ayudante de python."""
    checks = RAIZ / "harness" / "checks"
    return [f.name for f in sorted(checks.glob("K*.sh")) if LLAMAN.search("\n".join(
        x for x in f.read_text(encoding="utf-8").splitlines() if not x.lstrip().startswith("#")))]


def _ejecutable(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    ruta.chmod(0o755)


class Maquina:
    def __init__(self, base: Path, dsn: str, api: str, arbol: Path = RAIZ, ahora: datetime | None = None):
        self.base, self.dsn, self.api, self.ahora = base, dsn, api, ahora or datetime.now(UTC)
        self.repo, self.arnes, self.m140 = base / "repo", base / "harness", base / "140"
        shutil.copytree(arbol, self.repo, ignore=NO_COPIA, symlinks=True)
        _ejecutable(self.repo / ".venv/bin/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        for f in (self.repo / "harness").rglob("*"):
            if f.is_file() and not f.is_symlink() and f.suffix in (".sh", ".py", ".bash", ""):
                try:
                    t = f.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                if "/srv/coinanalyze" in t:
                    f.write_text(t.replace(ARNES, str(self.arnes)).replace(REPO, str(self.repo)), encoding="utf-8")
        shutil.copytree(self.repo / "harness", self.arnes, symlinks=True)
        (self.arnes / "env").write_text(f"API_PROD={api}\nNETRC={base}/netrc\nREPO={self.repo}\n", encoding="utf-8")
        (base / "netrc").write_text("machine 127.0.0.1 login x password y\n", encoding="utf-8")
        (self.arnes / "estado").mkdir(exist_ok=True)
        (base / "portero.py").write_text(PORTERO, encoding="utf-8")
        (self.repo / "tests").mkdir()
        for f in (arbol / "tests").glob("saltadas*"):  # las lee el ayudante de K07
            shutil.copy(f, self.repo / "tests")
        self._monta_140()
        for canal, detras in (("prodsql", PSQL), ("espejosql", PSQL), ("api", API), ("prod", self._prod())):
            _ejecutable(base / "detras" / canal, detras)
            for bin_ in (self.arnes / "bin", self.repo / "harness/bin"):
                _ejecutable(bin_ / canal, PUERTA.format(py=sys.executable, portero=base / "portero.py", canal=canal, detras=base / "detras" / canal))
        _ejecutable(base / "detras/gh", GH)
        _ejecutable(base / "bin/gh", PUERTA.format(py=sys.executable, portero=base / "portero.py", canal="gh", detras=base / "detras/gh"))

    def _monta_140(self) -> None:
        r, ahora = self.m140, self.ahora
        rel = r / "opt/coinalyze/releases" / SHA
        rel.parent.mkdir(parents=True)
        rel.symlink_to(self.repo)
        (r / "opt/coinalyze/current").symlink_to(rel)
        for d in ("etc/coinalyze", "etc/systemd/system", "var/log/nginx", "var/backups/coinalyze", "var/log/coinalyze", "proc/4242", "var/lib/coinalyze/archivo", "usr/local/sbin", "etc/logrotate.d"):
            (r / d).mkdir(parents=True)
        shutil.copy(self.repo / "deploy/140/deploy-coinalyze", r / "usr/local/sbin/deploy-coinalyze")
        ajustes = (self.repo / ".env.example").read_text(encoding="utf-8")
        (r / "etc/coinalyze/coinalyze.env").write_text(ajustes, encoding="utf-8")
        (r / "proc/4242/environ").write_text("\0".join(x for x in ajustes.splitlines() if "=" in x and x[0] != "#"), encoding="utf-8")
        for linea in (self.repo / "deploy/140/unidades.txt").read_text(encoding="utf-8").splitlines():
            if linea.startswith("deploy/"):
                origen, destino = linea.split()
                (r / "etc/systemd/system" / destino).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(self.repo / origen, r / "etc/systemd/system" / destino)
        hoy = ahora.strftime("%d/%b/%Y:%H:%M:%S +0000")
        accesos = "".join(f'10.10.100.9 - dueno [{hoy}] "GET {x}?symbol=BTCUSDT_PERP.A HTTP/1.1" 200 900 "-" "Mozilla/5.0"\n'
                          for x in ("/api/healthz", "/api/scalp/liquidations", "/api/dashboard/state")) * 20
        for n in ("access.log", "access.log.1"):
            (r / "var/log/nginx" / n).write_text(accesos, encoding="utf-8")
        (r / "var/log/nginx/access.log.2.gz").write_bytes(gzip.compress(accesos.encode()))
        (r / "var/backups/coinalyze/predeploy-1.sql.gz").write_bytes(b"x" * 4096)
        (r / "var/log/coinalyze/deploy.log").write_text("", encoding="utf-8")
        marcas = [(ahora - timedelta(hours=11 * k)).strftime("%Y-%m-%dT%H:10") for k in range(13, 0, -1)]
        d = self.base / "bin140"
        _ejecutable(d / "systemctl", SYSTEMCTL.format(py=sys.executable, arranque=(ahora - timedelta(hours=11)).strftime("%a %Y-%m-%d %H:11:05 UTC")))
        _ejecutable(d / "journalctl", JOURNALCTL.format(py=sys.executable, marcas=marcas))
        _ejecutable(d / "df", DF)

    def _prod(self) -> str:
        cambia = " ".join(f"-e 's#\\(^\\|[^A-Za-z0-9_]\\)/{x}#\\1{self.m140}/{x}#g'" for x in (
            "opt/coinalyze", "etc/coinalyze", "etc/systemd/system", "var/log/nginx", "var/log/coinalyze", "var/backups/coinalyze",
            "var/lib/coinalyze", "usr/local/sbin", "etc/logrotate.d", "proc/"))
        # y a la vuelta, el nombre de alli; el rc de la orden no se pasa, como harness/bin/prod
        return (f"#!/bin/bash\ncmd=$(printf '%s' \"$*\" | sed {cambia})\n"
                f"env PATH=\"{self.base}/bin140:$PATH\" sh -c \"$cmd\" 2>&1 < /dev/null | sed -e 's#{self.repo}#/opt/coinalyze/releases/{SHA}#g' -e 's#{self.m140}##g'\nexit 0\n")

    def corre(self, check: str, falla: int = 0, modo: str = "", tope: int = 300, **mas: str) -> tuple[int, str, list[str]]:
        """(rc, lo que dice, las llamadas que hizo). rc 124: paso de `tope` segundos."""
        d = Path(os.environ.get("TMPDIR") or "/dev/shm") / f"canales-{os.getpid()}-{check[:5]}-{falla}-{modo}"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        log = d / "llamadas"
        log.touch()
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG") and not re.match(r"K\d", k)}
        env |= {"PATH": f"{self.base}/bin:{env['PATH']}", "CANALES_LOG": str(log), "CANALES_DSN": self.dsn, "CANALES_API": self.api,
                "FALLA_EN": str(falla), "FALLA_MODO": modo, "REPO": str(self.repo), "TMPDIR": str(d), "HOME": str(d),
                "K01B_REINTENTO_S": "0", "PYTHONDONTWRITEBYTECODE": "1",
                # las bolsas: un puerto donde no escucha nadie y una carpeta vacia
                "K137_VISION": "http://127.0.0.1:9/", "K137_PAUSA": "0", "K136_FUENTES": "http://127.0.0.1:9", "K136_PAUSA_S": "0"}
        env |= mas
        for k in ("API", "PRODSQL", "PROD"):
            env.pop(k, None)
        try:
            r = subprocess.run(["bash", str(self.repo / "harness/checks" / check)], env=env, capture_output=True, text=True, timeout=tope,
                               stdin=subprocess.DEVNULL, check=False, errors="replace")
            rc, sale = r.returncode, r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            rc, sale = 124, str(e.stdout or "")[-500:]
        llamadas = log.read_text(encoding="utf-8").splitlines()
        shutil.rmtree(d, ignore_errors=True)
        return rc, sale, llamadas
