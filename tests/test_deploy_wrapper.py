"""DATOS B (fable-f4 H1 y fable-f8 F1): el despliegue que se defiende. deploy/140/deploy-coinalyze corrido ENTERO
contra dobles: sus rutas reescritas a un tmp, y systemctl, curl, runuser, pg_dump, psql y chown en el PATH. El curl
doble sirve un healthz por guion, el sha de main de GitHub y su tarball, y apunta su argv: asi se ve que el token no viaja en el
argv. Sin base ni red.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "token-de-prueba-que-no-sale-en-argv"
NUEVO = "a" * 40
VIEJO = "b" * 40

SYSTEMCTL = """#!/usr/bin/env bash
# Doble de systemctl: apunta cada llamada; is-active/is-failed segun el estado que dejan stop/start/restart.
echo "$*" >> "$SB/systemctl.log"
cmd=$1; shift
[ "${1:-}" = --quiet ] && shift
case "$cmd" in
  stop) for u in "$@"; do touch "$SB/parado-$u"; done ;;
  start|restart) for u in "$@"; do rm -f "$SB/parado-$u"; done ;;
  is-failed) [ "${FAILED_UNIT:-}" = "$1" ] ;;
  is-active) [ "${FAILED_UNIT:-}" != "$1" ] && [ ! -e "$SB/parado-$1" ] ;;
  *) exit 0 ;;
esac
"""

# healthz por guion: ESCENA=arranca:N da N respuestas «degraded» con el latido de ingest de antes del reinicio y luego
# «ok»; ESCENA=muerto, siempre «degraded» (el colector no vuelve); ESCENA=error, el latido de ingest en error DESPUES
# del reinicio; ESCENA=marca:N da N respuestas con el latido de ingest DESPUES del reinicio en «degraded» y su compuesto
# de ARRANQUE (el de la foto de 11df0b4), y luego «ok»; ESCENA=marca-sigue, ese arranque siempre.
# LINEA BASE (T3): la captura (`smoke_test.sh --captura`, se reconoce por el argv de quien llama a curl) cuenta aparte,
# en healthz.captura.n, y ve el sistema sano de antes. ESCENA=hueco: siempre, tambien en la captura, el hueco del
# 12-05 (ingest:ohlcv_1m degraded missing=1, latido al dia); ESCENA=hueco-roto, ademas ws en error mientras current
# sea el candidato (NUEVO).
CURL = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$SB/curl.argv"
escena=$ESCENA
captura=""
if tr '\\0' ' ' < "/proc/$PPID/cmdline" | grep -q -- ' --captura '; then
  captura=1
  case "$escena" in hueco*) ;; *) escena=ok ;; esac
fi
url=${!#}
ahora=$(date -u +%FT%TZ)
case "$url" in
  https://api.github.com/*) exec python3 "$SB/bin/github-doble" "$@" ;;
  */api/healthz)
    if [ -n "$captura" ] && [ -n "${CAPTURA_FALLA:-}" ]; then
      # CAPTURA_FALLA=28: el tiempo agotado de --max-time, con el mensaje del curl real.
      [ "$CAPTURA_FALLA" = 28 ] && { echo "curl: (28) Operation timed out after 20001 milliseconds with 0 bytes received" >&2; exit 28; }
      exit 7
    fi
    cuenta="$SB/healthz${captura:+.captura}.n"
    n=$(cat "$cuenta" 2>/dev/null || echo 0); n=$((n+1)); echo "$n" > "$cuenta"
    estado=ok; ingest_ts=$ahora; ingest_st=ok; ingest_det=x; ws_st=ok; extra=""
    marca='collector starting; awaiting successful cycle'
    case "$escena" in
      hueco|hueco-roto)
        estado=degraded
        extra=$(printf ',{"service":"ingest:ohlcv_1m","status":"degraded","updated_at":"%s",' "$ahora")
        extra="$extra\\"detail\\":\\"feed=ohlcv_1m,coverage=4439/4440,missing=1\\"}"
        [ "$escena" = hueco-roto ] && [ "$(basename "$(readlink "$SB/opt/current")")" = "$NUEVO_SHA" ] && ws_st=error ;;
      arranca:*) [ "$n" -le "${ESCENA#arranca:}" ] && { estado=degraded; ingest_ts=1970-01-01T00:00:00Z; } ;;
      muerto) estado=degraded; ingest_ts=1970-01-01T00:00:00Z ;;
      error) estado=degraded; ingest_st=error ;;
      marca:*|marca-sigue)
        if [ "$ESCENA" = marca-sigue ] || [ "$n" -le "${ESCENA#marca:}" ]; then
          estado=degraded; ingest_st=degraded; ingest_det="metrics_5m=degraded:$marca;ohlcv_1m=degraded:$marca"
        fi ;;
    esac
    printf '{"status":"%s","missing_services":[],"missing_symbols":[],"informative_services":[],"symbols":[],' "$estado"
    printf '"services":[{"service":"api","status":"ok","updated_at":"%s"},' "$ahora"
    printf '{"service":"ingest","status":"%s","updated_at":"%s","detail":"%s"},' "$ingest_st" "$ingest_ts" "$ingest_det"
    printf '{"service":"ws","status":"%s","updated_at":"%s"},' "$ws_st" "$ahora"
    printf '{"service":"scalp","status":"ok","updated_at":"%s"}%s]}' "$ahora" "$extra"
    ;;
  */api/symbols) printf '[{"symbol":"BTCUSDT_PERP.A"}]' ;;
  *) printf '{}' ;;
esac
"""

# GitHub, como lo ve curl -f -w: main es GH_MAIN; el arbol de un commit, el que git le da a $SB/fuente (o GH_ARBOL), y el paquete,
# github.tgz. GH_FALLA, no contesta; GH_HTTP=404, contesta eso, solo a las rutas que empiecen por GH_RUTA si se dice, y con las cabeceras
# GH_LIMITE=«quedan|espera»; GH_PRIVADO=<credencial>, 404 a quien no la traiga y 401 a quien traiga otra. Apunta que se le pide y con que.
GITHUB = r"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

sb, env, args = Path(os.environ["SB"]), os.environ, sys.argv[1:]
ruta = args[-1].partition("/repos/achavezl911/coinanalyze/")[2]
trae = sys.stdin.read() if "@-" in args else ""
with (sb / "github.log").open("a") as f:
    print(ruta, "con" if trae else "sin", *["EN EL ENTORNO" for k in env if env.get("GH_PRIVADO") and k != "GH_PRIVADO" and env["GH_PRIVADO"] in env[k]][:1], file=f)


def sale(codigo, cuerpo=""):
    cuerpo = cuerpo if codigo == 200 else ""
    quedan, _, espera = env.get("GH_LIMITE", "59|").partition("|")
    w = args[args.index("-w") + 1] if "-w" in args else ""
    for a, b in ((r"\n", chr(10)), ("%{http_code}", str(codigo)), ("%header{x-ratelimit-remaining}", quedan), ("%header{retry-after}", espera)):
        w = w.replace(a, b)
    print(cuerpo + w, end="")
    sys.exit(0 if codigo < 400 else 22)


def git(*a):
    d = tempfile.mkdtemp(dir=sb / "log")
    try:
        e = {**env, "GIT_DIR": d, "GIT_WORK_TREE": str(sb / "fuente"), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
        for orden in (["init", "-q"], ["add", "-Af", "."], ["write-tree"], a):
            r = subprocess.run(["git", *orden], cwd=sb / "fuente", env=e, capture_output=True, text=True, check=True)
        return r.stdout.strip()
    finally:
        shutil.rmtree(d)


if "GH_FALLA" in env:
    sys.exit(7)
if ruta.startswith("tarball/"):
    if "TARBALL_FALLA" in env or "TARBALL_HTTP" in env:
        sale(int(env.get("TARBALL_HTTP", 502)))
elif env.get("GH_HTTP") and ruta.startswith(env.get("GH_RUTA", "")):
    sale(int(env["GH_HTTP"]))
if env.get("GH_PRIVADO") and trae.strip() != "Authorization: Bearer " + env["GH_PRIVADO"]:
    sale(401 if trae else 404)
que, _, cual = ruta.partition("/")
if ruta == "commits/main":
    sale(200, env["GH_MAIN"])
elif que == "tarball":
    with (sb / "tarball.log").open("a") as f:
        print(args[-1], file=f)
    shutil.copyfile(sb / "github.tgz", args[args.index("-o") + 1])
    sale(200)
elif ruta.startswith("git/commits/"):
    arbol = env.get("GH_ARBOL") or git("write-tree")
    sale(200, json.dumps({"sha": ruta[12:], "message": '"tree": {"sha": "' + "0" * 40 + '"}', "tree": {"sha": arbol}, "parents": []}))
elif ruta.startswith("git/trees/"):
    filas = [x.split(None, 3) for x in git("ls-files", "-sz").split(chr(0)) if x]
    sale(200, json.dumps({"truncated": False, "tree": [{"path": n, "mode": m, "type": "blob", "sha": s} for m, s, _, n in filas]}))
sale(404)
"""

PYTHON3 = f"""#!/usr/bin/env bash
# python3 -m venv DIR: un venv de mentira con un pip que no hace nada. Lo demas, el python de verdad.
if [ "${{1:-}}" = -m ] && [ "${{2:-}}" = venv ]; then
  mkdir -p "$3/bin"; printf '#!/bin/sh\\nexit 0\\n' > "$3/bin/pip"; chmod 755 "$3/bin/pip"; exit 0
fi
exec {sys.executable} "$@"
"""


# runuser -u USUARIO -- CMD...: apunta quien y que, y lo corre (aqui no hay usuario coinalyze).
RUNUSER = """#!/usr/bin/env bash
echo "$*" >> "$SB/runuser.log"
[ "$1" = -u ] && [ "$3" = -- ] || exit 64
shift 3
exec "$@"
"""

# sync sin esperar al disco: falla con lo mismo que el de verdad, lo que no esta y /dev/full. Que se sincroniza y en que orden, en
# test_dsync_corte.py.
SYNC = """#!/bin/sh
[ "$1" != -- ] || shift
for f; do [ -e "$f" ] && [ ! -c "$f" ] || { echo "sync: $f" >&2; exit 1; }; done
"""

# pg_dump en formato plano acaba con esta marca (y en 17.6+ un \unrestrict detras): un volcado sin ella esta a medias.
PG_DUMP_BUENO = "#!/bin/sh\nprintf 'volcado\\n--\\n-- PostgreSQL database dump complete\\n--\\n\\n\\\\unrestrict k\\n'\n"


def _x(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _release(d: Path) -> None:
    for sub in ("app", "static", "sql", "scripts"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (d / "requirements.lock").write_text("", encoding="utf-8")
    (d / "app/__init__.py").touch()  # git no guarda carpetas vacias: la que sirve GitHub siempre trae algo
    (d / "static/.gitkeep").touch()
    (d / "sql" / "schema.sql").write_text("SELECT 1;\n", encoding="utf-8")
    shutil.copy(ROOT / "scripts" / "smoke_test.sh", d / "scripts" / "smoke_test.sh")


# El plazo de humo de las pruebas que tienen que acabar en «ok» tras reintentar: una red, no un margen. Con la CPU llena
# el primer intento ya pasaba de 3 s y el reintento que daba «ok» no llegaba a correr (CI del PR #349, 12-14).
HUMO_RED = 60


# CAP-7: entre orderflow y las otras dos capturas se pregunta si ya oyo un minuto entero. Aqui, que si, salvo que la prueba diga otra cosa.
PSQL_ENTERO = 'case "$*" in *orderflow_cobertura*) echo 1; exit 0 ;; esac\n'


def _banco(tmp_path: Path, *, recupera: bool = False, smoke_max: int = 3) -> dict:
    sb = tmp_path
    bin_ = sb / "bin"
    bin_.mkdir(parents=True)
    _x(bin_ / "systemctl", SYSTEMCTL)
    _x(bin_ / "curl", CURL)
    _x(bin_ / "github-doble", GITHUB)
    _x(bin_ / "python3", PYTHON3)
    _x(bin_ / "pg_dump", PG_DUMP_BUENO)
    _x(bin_ / "psql", f"#!/bin/sh\n{PSQL_ENTERO}echo 0\n")
    _x(bin_ / "chown", "#!/bin/sh\necho \"$*\" >> \"$SB/chown.log\"\n")
    _x(bin_ / "runuser", RUNUSER)
    _x(bin_ / "sync", SYNC)
    app = sb / "opt"
    (app / "releases").mkdir(parents=True)
    _release(app / "releases" / VIEJO)
    (app / "current").symlink_to(app / "releases" / VIEJO)
    units = sb / "units"
    units.mkdir()
    for u in ("coinalyze-api", "coinalyze-ingest", "coinalyze-ws", "coinalyze-scalp", "coinalyze-daily"):
        (units / f"{u}.service").write_text(f"WorkingDirectory={app / 'current'}\n", encoding="utf-8")
    if recupera:
        (units / "coinalyze-recupera.timer").write_text("[Timer]\n", encoding="utf-8")
        (units / "coinalyze-recupera.service").write_text("[Service]\n", encoding="utf-8")
    env_file = sb / "coinalyze.env"
    env_file.write_text(f"PG_USER=u\nPG_DB=d\nAPI_INTERNAL_TOKEN={TOKEN}\nMETRICS_ENABLED=false\n", encoding="utf-8")
    # Lo que serviria GitHub por el commit: el arbol bajo su carpeta de cabeza, con .github/ (el artefacto de hoy no
    # la trae).
    fuente = sb / "fuente"
    _release(fuente)
    (fuente / ".github" / "workflows").mkdir(parents=True)
    (fuente / ".github" / "workflows" / "ci.yml").write_text("on: push\n", encoding="utf-8")
    _tar(fuente, sb / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    rutas = {
        "APP_ROOT": app, "STATE": sb / "deployment.json", "LOGDIR": sb / "log", "ENV_FILE": env_file,
        "BACKUPDIR": sb / "backups", "LOCKFILE": sb / "lock", "UNIT_DIR": units,
        "SMOKE_MAX_WAIT": smoke_max, "SMOKE_SLEEP": 1,
    }
    texto = (ROOT / "deploy" / "140" / "deploy-coinalyze").read_text(encoding="utf-8")
    if re.search(r"^BASELINE_DIR=", texto, flags=re.M):  # el envoltorio de antes de T3 no la tiene
        rutas["BASELINE_DIR"] = sb / "run"  # el banco corre como root en 143: nunca la /run de verdad
    if re.search(r"^LECTURA_FICHERO=", texto, flags=re.M):  # ni el de antes de DSYNC-U la credencial
        rutas |= {"LECTURA_FICHERO": sb / "github-lectura", "LECTURA_DUENO": os.getuid()}
    for k, v in rutas.items():
        texto, n = re.subn(rf"^{k}=.*$", f"{k}={v}", texto, count=1, flags=re.M)
        assert n == 1, k
    # Lo que se espera antes de mirar quien sigue en pie es tiempo muerto aqui: lo vuelve a poner la prueba que lo mide.
    texto = re.sub(r"^ASIENTO=.*$", "ASIENTO=0", texto, count=1, flags=re.M)
    # El envoltorio de antes de R1 aceptaba el tar solo bajo INCOMING: asi se le puede pasar el banco y ver que cae.
    texto = re.sub(r"^INCOMING=.*$", f"INCOMING={sb / 'incoming'}", texto, count=1, flags=re.M)
    texto = texto.replace('[ "$(id -u)" -eq 0 ] ||', "true ||", 1)
    wrapper = sb / "deploy-coinalyze"
    _x(wrapper, texto)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "SB": str(sb), "ESCENA": "arranca:0", "GH_MAIN": NUEVO,
           "NUEVO_SHA": NUEVO}
    env.pop("FAILED_UNIT", None)
    return {"sb": sb, "app": app, "wrapper": wrapper, "env": env}


def _tar(origen: Path, destino: Path, cabeza: str) -> str:
    def ajeno(ti: tarfile.TarInfo) -> tarfile.TarInfo:
        ti.uid, ti.gid, ti.uname, ti.gname = 4242, 4242, "", ""  # el paquete dice de quien son sus ficheros
        return ti

    with tarfile.open(destino, "w:gz") as t:
        t.add(origen, arcname=cabeza, filter=ajeno)
    return hashlib.sha256(destino.read_bytes()).hexdigest()


def _entrega(b: dict, commit: str) -> tuple[str, str]:
    """La fuente como la entrega 143: lo que escribe `git archive --prefix <commit>`, con el commit en la cabecera. Y su suma."""
    (b["sb"] / "incoming").mkdir(exist_ok=True)
    art = b["sb"] / "incoming" / f"coinalyze-{commit}.tar"
    with tarfile.open(art, "w", format=tarfile.PAX_FORMAT, pax_headers={"comment": commit}) as t:
        t.add(b["sb"] / "fuente", arcname=f"coinalyze-{commit}")
    return str(art), hashlib.sha256(art.read_bytes()).hexdigest()


def _despliega(b: dict, commit: str = NUEVO, *, entrega: bool = False, **env: str) -> subprocess.CompletedProcess:
    """`deploy <commit>`; con entrega=True, la firma del workflow, con el paquete delante."""
    args = [*_entrega(b, commit), commit] if entrega else [commit]
    return subprocess.run(["bash", str(b["wrapper"]), "deploy", *args],
                          env={**b["env"], **env}, text=True, capture_output=True, timeout=120, check=False)


def _current(b: dict) -> str:
    return Path(os.readlink(b["app"] / "current")).name


def _log(b: dict, nombre: str) -> str:
    f = b["sb"] / nombre
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_un_degraded_de_arranque_que_pasa_a_ok_no_revierte(tmp_path):
    b = _banco(tmp_path, smoke_max=HUMO_RED)
    r = _despliega(b, ESCENA="arranca:2")
    assert r.returncode == 0, r.stderr[-2000:]
    assert f"DEPLOY_OK {NUEVO}" in r.stdout
    assert _current(b) == NUEVO
    assert int(_log(b, "healthz.n")) == 3  # dos «degraded» de arranque esperados, el tercero «ok»


def test_un_colector_que_no_vuelve_da_degraded_y_revierte(tmp_path):
    b = _banco(tmp_path, smoke_max=3)
    r = _despliega(b, ESCENA="muerto")
    assert r.returncode == 10, r.stderr[-2000:]
    assert "smoke FAILED after 3s" in r.stderr
    assert "restoring previous release" in r.stderr
    assert _current(b) == VIEJO
    assert "restart coinalyze-api" in _log(b, "systemctl.log")
    assert not (b["sb"] / "deployment.json").exists()


def test_un_arranque_de_colector_tras_el_reinicio_que_pasa_a_ok_no_revierte(tmp_path):
    # Despliegue R1: el latido de ingest ya es POSTERIOR al reinicio y dice solo que el colector arranca.
    b = _banco(tmp_path, smoke_max=HUMO_RED)
    r = _despliega(b, ESCENA="marca:2")
    assert r.returncode == 0, r.stderr[-2000:]
    assert f"DEPLOY_OK {NUEVO}" in r.stdout and "definitive" not in r.stderr
    assert _current(b) == NUEVO
    assert int(_log(b, "healthz.n")) == 3


def test_un_arranque_de_colector_que_no_pasa_a_ok_en_el_plazo_revierte(tmp_path):
    b = _banco(tmp_path, smoke_max=3)
    r = _despliega(b, ESCENA="marca-sigue")
    assert r.returncode == 10, r.stderr[-2000:]
    assert "smoke FAILED after 3s (rc=75)" in r.stderr and "definitive" not in r.stderr
    assert "restoring previous release" in r.stderr
    assert _current(b) == VIEJO


def _un_intento_por_humo(b: dict) -> None:
    """«Sin esperar», por el hecho y no por el reloj: el humo del candidato y el de la recuperacion fallan como
    definitivos al primer intento, y ninguno agota su plazo."""
    log = _log(b, "log/deploy.log")
    assert log.count("smoke FAILED (definitive, rc=86)") == 2 and "smoke FAILED after" not in log, log[-1500:]


def test_un_latido_en_error_tras_el_reinicio_revierte_sin_esperar(tmp_path):
    b = _banco(tmp_path, smoke_max=10)  # el plazo no decide: con el bug se agota y _un_intento_por_humo lo dice
    r = _despliega(b, ESCENA="error")
    assert r.returncode == 10, r.stderr[-2000:]
    assert "definitive" in r.stderr and "ingest reported 'error' after the restart" in r.stderr
    _un_intento_por_humo(b)  # no se agota la espera
    assert int(_log(b, "healthz.n")) == 2  # el humo del candidato y el de la recuperacion, una vez cada uno
    assert _current(b) == VIEJO


def test_una_unidad_failed_revierte_sin_esperar(tmp_path):
    b = _banco(tmp_path, smoke_max=10)
    r = _despliega(b, FAILED_UNIT="coinalyze-ingest")
    assert r.returncode == 10, r.stderr[-2000:]
    assert "coinalyze-ingest (failed)" in r.stderr
    _un_intento_por_humo(b)
    assert _current(b) == VIEJO


def test_el_token_no_viaja_en_el_argv_de_curl(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    argv = _log(b, "curl.argv")
    assert "/api/healthz" in argv and "-H @" in argv
    assert TOKEN not in argv and TOKEN not in r.stderr and TOKEN not in _log(b, "log/deploy.log")


def test_el_smoke_corre_todo_smoke_test_sh(tmp_path):
    b = _banco(tmp_path)
    assert _despliega(b).returncode == 0
    argv = _log(b, "curl.argv")
    for ruta in ("/api/symbols", "/api/ai/profiles", "/api/dashboard/state", "/api/external-macro"):
        assert ruta in argv, ruta


def test_el_recuperador_se_para_y_se_arranca_solo_si_esta_instalado(tmp_path):
    b = _banco(tmp_path / "con", recupera=True)
    assert _despliega(b).returncode == 0
    lineas = _log(b, "systemctl.log").splitlines()
    i_opt = lineas.index("stop coinalyze-recupera.timer coinalyze-recupera.service")
    i_app = next(i for i, x in enumerate(lineas) if x.startswith("stop coinalyze-api"))
    i_start = next(i for i, x in enumerate(lineas) if x.startswith("start coinalyze-api"))
    assert i_opt < i_app < i_start < lineas.index("start coinalyze-recupera.timer")

    s = _banco(tmp_path / "sin")
    assert _despliega(s).returncode == 0
    assert "recupera" not in _log(s, "systemctl.log")


def test_un_release_sin_el_contrato_de_smoke_no_pasa(tmp_path):
    b = _banco(tmp_path)
    viejo = b["app"] / "releases" / VIEJO / "scripts" / "smoke_test.sh"
    viejo.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    r = subprocess.run(["bash", str(b["wrapper"]), "status"], env=b["env"], text=True, capture_output=True,
                       timeout=60, check=False)
    assert r.returncode == 1 and "smoke: FAILED" in r.stdout
    assert "no smoke_test.sh with smoke-contract 2" in r.stderr


def test_solo_se_despliega_lo_que_es_main_en_github(tmp_path):
    for i, (env, motivo) in enumerate(((dict(GH_MAIN="c" * 40), "main=" + "c" * 40), (dict(GH_FALLA="1"), "main=unreachable"))):
        b = _banco(tmp_path / str(i))
        r = _despliega(b, **env)
        assert r.returncode == 16, r.stderr[-2000:]
        assert f"is not origin/main on GitHub ({motivo})" in r.stderr
        assert _current(b) == VIEJO and not (b["app"] / "releases" / NUEVO).exists()
        assert _log(b, "systemctl.log") == "" and not (b["sb"] / "backups").exists()  # ni para ni respalda


def test_un_sha_corto_no_se_acepta(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b, commit=NUEVO[:12], GH_MAIN=NUEVO[:12])
    assert r.returncode == 2 and "bad commit sha" in r.stderr


def test_el_venv_lo_construye_el_usuario_del_servicio(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    rel = b["app"] / "releases" / NUEVO
    lineas = _log(b, "runuser.log").splitlines()
    assert any(x.startswith("-u coinalyze -- env HOME=/nonexistent PIP_NO_CACHE_DIR=1 python3 -m venv") for x in lineas)
    assert sum(f"{rel}/.venv/bin/pip install" in x for x in lineas) == 2 and all("-u coinalyze --" in x for x in lineas)
    chown = _log(b, "chown.log").splitlines()
    assert chown == [f"-R coinalyze:coinalyze {rel}", f"-R root:coinalyze {rel}"]  # lo construye el, lo sirve root
    assert (rel / "pyproject.toml").stat().st_uid != 4242  # tar no hace caso del dueno que trae el paquete


# ENVOLTORIO R1 (D-02): el release activo no se reconstruye encima. D-01 decia que el tar de quien llama no cuenta; desde DSYNC-T, por
# decision del operador, es el release: con el repositorio privado 140 no puede bajarlo. Sin entrega, lo baja root de GitHub como siempre.
def _restos(b: dict) -> list[str]:
    return sorted(p.name for p in (b["app"] / "releases").glob(".stage*"))


def test_las_dos_firmas_dejan_el_mismo_release_y_la_entrega_no_baja_nada(tmp_path):
    arboles = []
    for i, entrega in enumerate((False, True)):
        b = _banco(tmp_path / str(i))
        r = _despliega(b, entrega=entrega)
        assert r.returncode == 0, r.stderr[-2000:]
        assert _current(b) == NUEVO and (f"source fetched from GitHub ({NUEVO})" in r.stderr) != entrega
        baja = f"https://api.github.com/repos/achavezl911/coinanalyze/tarball/{NUEVO}\n"
        assert _log(b, "tarball.log") == ("" if entrega else baja)
        rel = b["app"] / "releases" / NUEVO
        assert (rel / ".github" / "workflows" / "ci.yml").is_file()  # sin la carpeta de cabeza: el arbol, a la raiz
        arboles.append({str(p.relative_to(rel)): (p.stat().st_mode, p.read_bytes()) for p in rel.rglob("*") if p.is_file()})
        assert _restos(b) == []
    assert arboles[0] == arboles[1]


def test_un_sha_que_no_es_main_da_16_sin_bajar_nada(tmp_path):
    for i, entrega in enumerate((False, True)):
        b = _banco(tmp_path / str(i))
        r = _despliega(b, entrega=entrega, GH_MAIN="c" * 40)
        assert r.returncode == 16, r.stderr[-2000:]
        assert _current(b) == VIEJO and _log(b, "tarball.log") == "" and _log(b, "systemctl.log") == ""
        assert not (b["sb"] / "backups").exists() and _restos(b) == []


def test_redesplegar_el_activo_da_17_sin_tocar_el_release(tmp_path):
    for i, entrega in enumerate((False, True)):
        b = _banco(tmp_path / str(i))
        marca = b["app"] / "releases" / VIEJO / ".venv" / "bin" / "MARCA"
        marca.parent.mkdir(parents=True)
        marca.write_text("el venv que corre\n", encoding="utf-8")
        r = _despliega(b, VIEJO, entrega=entrega, GH_MAIN=VIEJO)
        assert r.returncode == 17, r.stderr[-2000:]
        assert "already the active release" in r.stderr
        assert marca.exists() and _current(b) == VIEJO
        assert _log(b, "systemctl.log") == "" and _log(b, "tarball.log") == "" and not (b["sb"] / "backups").exists()


def test_github_que_no_sirve_el_tarball_falla_cerrado_sin_parar_servicios(tmp_path):
    for i, env in enumerate(({"TARBALL_FALLA": "1"}, {})):
        b = _banco(tmp_path / str(i))
        if not env:
            (b["sb"] / "github.tgz").write_bytes(b"<html>no es un tar</html>\n")  # llega algo que no es un tar
        r = _despliega(b, **env)
        assert r.returncode == 3, r.stderr[-2000:]
        assert f"could not fetch {NUEVO} from GitHub" in r.stderr
        assert _current(b) == VIEJO and not (b["app"] / "releases" / NUEVO).exists()
        assert _log(b, "systemctl.log") == "" and not (b["sb"] / "backups").exists() and _restos(b) == []


def test_una_firma_que_no_es_ninguna_de_las_dos_no_se_acepta(tmp_path):
    b = _banco(tmp_path)
    for args in ([], ["x", NUEVO], ["x", "y", NUEVO, "z"]):
        r = subprocess.run(["bash", str(b["wrapper"]), "deploy", *args], env=b["env"], text=True,
                           capture_output=True, timeout=60, check=False)
        assert r.returncode == 2 and "usage: deploy <commit>" in r.stderr, args
    assert _log(b, "curl.argv") == "" and _current(b) == VIEJO


def test_el_volcado_nuevo_poda_los_predeploy_previos_y_deja_el_mas_reciente(tmp_path):
    """PODA R1: un dia con 9 despliegues llenaba el disco de 140 (3.3 GB por volcado, podados solo de madrugada)."""
    b = _banco(tmp_path, smoke_max=30)
    bk = b["sb"] / "backups"
    bk.mkdir()
    ahora = time.time()
    previos = []
    for i, dias in enumerate((4, 3, 2, 1)):  # 4 volcados previos, el de hace 1 dia es el del release activo
        f = bk / f"predeploy-{'c' * 39}{i}-2026112{i}000000.sql.gz"
        f.write_text("x", encoding="utf-8")
        os.utime(f, (ahora - dias * 86400, ahora - dias * 86400))
        previos.append(f)
    (bk / f"{previos[0].name}.sha256").write_text("h", encoding="utf-8")
    ajenos = [bk / "coinalyze-full-20261120.sql.gz.enc", bk / "coinalyze-full-20261123.sql.gz.enc"]
    for f in ajenos:
        f.write_text("y", encoding="utf-8")
        os.utime(f, (ahora - 5 * 86400, ahora - 5 * 86400))
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    quedan = sorted(p.name for p in bk.glob("predeploy-*"))
    nuevo = [n for n in quedan if n.startswith(f"predeploy-{NUEVO}-")]
    assert len(quedan) == 2 and len(nuevo) == 1 and previos[-1].name in quedan, quedan
    assert all(f.exists() for f in ajenos) and not (bk / f"{previos[0].name}.sha256").exists()
    assert r.stderr.count("pruned pre-deploy backup:") == 3
    assert sorted(p.name for p in bk.iterdir()) == sorted(quedan + [f.name for f in ajenos])  # PODA R2: ni temporal


# PODA R2 (fable-v45 N4): el volcado que falla dejaba su fichero a medias (un gzip valido) y la poda de ANTES del volcado
# se quedaba con «el mas nuevo por mtime»: con dos fallos seguidos, ese era el de medias y quedaban 0 predeploy enteros.
A_MEDIAS = {
    "pg_dump_cae": "#!/bin/sh\necho 'volcado a med'\nexit 1\n",
    "pg_dump_da_0_sin_la_marca": "#!/bin/sh\necho 'volcado a med'\n",
}


def _previos(bk: Path) -> list[Path]:
    """4 predeploy enteros de hace 4..1 dias; el de hace 1 dia es el del release activo."""
    bk.mkdir()
    ahora = time.time()
    previos = []
    for i, dias in enumerate((4, 3, 2, 1)):
        f = bk / f"predeploy-{'c' * 39}{i}-2026112{i}000000.sql.gz"
        f.write_text("entero", encoding="utf-8")
        os.utime(f, (ahora - dias * 86400, ahora - dias * 86400))
        previos.append(f)
    return previos


# RESPALDO SOLO CON ESQUEMA (12-07): la marca se mira en el mismo flujo (tee -> tail), asi que un gzip que cae despues
# de leerlo todo tambien es un volcado fallido. Este doble deja pasar el `gzip -d` de tar.
GZIP_CAE = '#!/bin/sh\ncase "$1" in -d*) exec {} "$@" ;; esac\ncat > /dev/null\nexit 1\n'


@pytest.mark.parametrize("doble", [*sorted(A_MEDIAS), "gzip_cae"])
def test_un_volcado_fallido_no_deja_el_fichero_a_medias_ni_poda(tmp_path, doble):
    b = _banco(tmp_path)
    if doble == "gzip_cae":
        _x(b["sb"] / "bin" / "gzip", GZIP_CAE.format(shutil.which("gzip")))
    else:
        _x(b["sb"] / "bin" / "pg_dump", A_MEDIAS[doble])
    bk = b["sb"] / "backups"
    previos = _previos(bk)
    r = _despliega(b)
    assert r.returncode == 5, r.stderr[-2000:]
    assert sorted(p.name for p in bk.iterdir()) == sorted(p.name for p in previos), "ni a medias, ni temporal, ni poda"
    assert _current(b) == VIEJO and _log(b, "systemctl.log") == ""
    # Ninguna mutacion: ni linea base (ni su captura del healthz), ni stop, ni switch_to.
    assert not (b["sb"] / "run").exists() and "/api/healthz" not in _log(b, "curl.argv")
    assert "baseline:" not in _log(b, "log/deploy.log")


def test_dos_volcados_fallidos_seguidos_dejan_el_ultimo_predeploy_entero(tmp_path):
    b = _banco(tmp_path)
    _x(b["sb"] / "bin" / "pg_dump", A_MEDIAS["pg_dump_cae"])
    bk = b["sb"] / "backups"
    previos = _previos(bk)
    for _ in range(2):
        r = _despliega(b)
        assert r.returncode == 5, r.stderr[-2000:]
        time.sleep(1.1)  # el nombre lleva la fecha al segundo: dos fallos, dos ficheros
    enteros = [p for p in bk.glob("predeploy-*.sql.gz") if p.read_bytes() == b"entero"]
    assert previos[-1] in enteros, sorted(p.name for p in bk.iterdir())
    assert not list(bk.glob(f"*{NUEVO}*")), sorted(p.name for p in bk.iterdir())


# LINEA BASE (T3, entregas/fable/20261205-2110-diseno-fase1.md B·T3): el healthz de antes de parar nada es la vara.
def _rollback(b: dict, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(b["wrapper"]), "rollback"],
                          env={**b["env"], **env}, text=True, capture_output=True, timeout=120, check=False)


def _resultado(b: dict) -> dict:
    f = b["sb"] / "ultimo-despliegue.json"
    assert f.stat().st_mode & 0o777 == 0o644
    assert [p.name for p in b["sb"].iterdir() if p.name.startswith("ultimo-despliegue.json.")] == []  # sin temporal
    return json.loads(f.read_text(encoding="utf-8"))


def _sin_base_al_salir(b: dict) -> None:
    assert (b["sb"] / "run").is_dir() and not (b["sb"] / "run" / "healthz-antes.json").exists()


HUECO_TOLERADO = "ingest:ohlcv_1m degraded missing 1->1"


def test_caso1_un_hueco_de_antes_del_despliegue_no_lo_revierte(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b, ESCENA="hueco")
    assert r.returncode == 0, _log(b, "log/deploy.log")[-1500:]
    assert _current(b) == NUEVO
    log = _log(b, "log/deploy.log")
    assert f"smoke: tolerated pre-existing: {HUECO_TOLERADO}" in log
    # La base se toma antes de parar o reiniciar nada, y una sola vez.
    assert log.index("baseline: healthz captured before stopping anything") < log.index("current ->")
    assert int(_log(b, "healthz.captura.n")) == 1
    res = _resultado(b)
    assert (res["candidato"], res["anterior"], res["resultado"]) == (NUEVO, VIEJO, "ok")
    assert res["tolerados"] == [HUECO_TOLERADO]
    assert set(json.loads(_log(b, "deployment.json"))) == {
        "commit", "branch", "deployed_at", "previous_commit", "deployment_source"}
    _sin_base_al_salir(b)


def test_caso6_la_recuperacion_con_el_mismo_hueco_de_antes_no_es_critica(tmp_path):
    b = _banco(tmp_path)
    r = _despliega(b, ESCENA="hueco-roto")
    assert r.returncode == 10
    assert _current(b) == VIEJO
    log = _log(b, "log/deploy.log")
    assert "ws reported 'error' after the restart (before the deploy: 'ok')" in log
    assert f"automatic recovery to {VIEJO} OK" in log
    assert "CRITICAL" not in log
    res = _resultado(b)
    assert (res["candidato"], res["anterior"], res["resultado"]) == (NUEVO, VIEJO, "revertido")
    assert res["motivo"].startswith(f"smoke test failed for {NUEVO}: healthz is 'degraded': ws reported 'error'")
    assert res["tolerados"] == [HUECO_TOLERADO]
    _sin_base_al_salir(b)


def test_acabar_peor_que_antes_sigue_siendo_critico(tmp_path):
    b = _banco(tmp_path, smoke_max=2)
    r = _despliega(b, ESCENA="muerto")
    assert r.returncode != 0
    assert f"CRITICAL: automatic recovery smoke FAILED for {VIEJO}" in _log(b, "log/deploy.log")
    res = _resultado(b)
    assert res["resultado"] == "critico" and "recovery: " in res["motivo"]
    _sin_base_al_salir(b)


def test_el_rollback_toma_su_base_y_tolera_el_mismo_hueco(tmp_path):
    b = _banco(tmp_path)
    assert _despliega(b, ESCENA="hueco").returncode == 0
    r = _rollback(b, ESCENA="hueco")
    assert r.returncode == 0, _log(b, "log/deploy.log")[-1500:]
    assert f"ROLLBACK_OK to {VIEJO}" in r.stdout
    assert int(_log(b, "healthz.captura.n")) == 2
    res = _resultado(b)
    assert (res["candidato"], res["anterior"], res["resultado"]) == (VIEJO, NUEVO, "ok")
    assert res["tolerados"] == [HUECO_TOLERADO]
    _sin_base_al_salir(b)


def test_sin_base_el_juicio_es_el_de_siempre(tmp_path):
    # Captura fallida (API caida antes de empezar): no hay base, y el hueco de antes vuelve a condenar como hoy.
    b = _banco(tmp_path)
    r = _despliega(b, ESCENA="hueco", CAPTURA_FALLA="1")
    assert r.returncode == 10
    log = _log(b, "log/deploy.log")
    assert "baseline: none (capture failed" in log
    assert "ingest:ohlcv_1m reported 'degraded' after the restart: feed=ohlcv_1m" in log
    assert f"CRITICAL: automatic recovery smoke FAILED for {VIEJO}" in log
    assert _resultado(b)["resultado"] == "critico"
    _sin_base_al_salir(b)


def test_captura_con_tiempo_agotado_sigue_sin_base(tmp_path):
    # R1: la captura se agota (curl sale 28 solo en ella): el despliegue no cuelga, sigue y acaba como sin base.
    b = _banco(tmp_path)
    r = _despliega(b, CAPTURA_FALLA="28")
    assert r.returncode == 0, r.stderr
    log = _log(b, "log/deploy.log")
    assert "baseline: none (capture failed" in log
    assert "Operation timed out" in log
    assert int(_log(b, "healthz.n")) >= 1  # el humo de despues del reinicio corrio
    res = _resultado(b)
    assert (res["candidato"], res["resultado"]) == (NUEVO, "ok")
    _sin_base_al_salir(b)


def test_un_smoke_sin_la_marca_de_captura_no_recibe_el_argumento(tmp_path):
    # Envoltorio nuevo con un humo de contrato 2 que no sabe capturar: ni --captura ni base; hoy, tal cual.
    b = _banco(tmp_path, smoke_max=HUMO_RED)
    smoke = b["sb"] / "fuente" / "scripts" / "smoke_test.sh"
    smoke.write_text(re.sub(r"^# smoke-captura: 1.*\n", "", smoke.read_text(encoding="utf-8"), flags=re.M),
                     encoding="utf-8")
    _tar(b["sb"] / "fuente", b["sb"] / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    r = _despliega(b, ESCENA="arranca:1")
    assert r.returncode == 0, _log(b, "log/deploy.log")[-1500:]
    assert "baseline: none (the smoke cannot capture one)" in _log(b, "log/deploy.log")
    assert _log(b, "healthz.captura.n") == ""
    assert int(_log(b, "healthz.n")) == 2
