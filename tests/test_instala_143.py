"""DATOS B (fable-f8 F3): lo que root ejecuta en 143 sale de una copia congelada de main, no del arbol de trabajo.
deploy/143/instala.sh corrido ENTERO contra un repo git de tmp y dobles de systemctl, crontab y chown; sus rutas
reescritas a un tmp. Sin red y sin tocar 143.
"""

from __future__ import annotations

import fcntl
import http.server
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEL_ARBOL = ("/srv/coinanalyze/repo", "/srv/coinanalyze/harness/bin")
COPIADOS = (
    "deploy/143/coinalyze-bot-semanal.service", "deploy/143/coinalyze-bot-semanal.timer",
    "deploy/143/coinalyze-libretas.service", "deploy/systemd/coinalyze-libretas.timer",
    "harness/bin/capta-healthz", "harness/bin/respalda-libretas", "tools/bot/semanal.py",
    "deploy/143/coinalyze-diario-cuarto.service", "deploy/143/coinalyze-diario-cuarto.timer",
    "deploy/143/coinalyze-diario-dia.service", "deploy/143/coinalyze-diario-dia.timer",
    "deploy/143/coinalyze-vigia143.service", "deploy/143/coinalyze-vigia143.timer", "tools/vigia143.py",
    "deploy/143/coinalyze-k01b.service", "deploy/143/coinalyze-k01b.timer",
    "deploy/143/coinalyze-copia-fuera.service", "deploy/143/coinalyze-copia-fuera.timer", "tools/copia_fuera.py",
    "deploy/143/coinalyze-verify-noche.service", "deploy/143/coinalyze-verify-noche.timer", "tools/verify_noche.py",
    "deploy/143/coin-copia-dato.service", "deploy/143/coin-copia-dato.timer", "deploy/143/coin-copia-dato.sh",
    "deploy/143/coin-liq-evento.service", "deploy/143/coin-liq-evento.timer", "deploy/143/coin-liq-evento.sh",
    "harness/panel/package.json", "harness/panel/package-lock.json",
    "harness/bin/verify", "requirements.lock", "pyproject.toml", ".gitignore",
)
DIARIO = ("coinalyze-diario-cuarto.service", "coinalyze-diario-cuarto.timer",
          "coinalyze-diario-dia.service", "coinalyze-diario-dia.timer")
CANALES = ("api", "prod", "prodsql", "espejosql", "leer")
CORTA_SUYO = '"$(dirname "$(readlink -f "$0")")/_corta"'

CRONTAB = """#!/usr/bin/env bash
# crontab -l -u root | crontab -u root FICHERO, sobre $SB/crontab
if [ "$1" = -l ]; then cat "$SB/crontab"; else cp "$3" "$SB/crontab"; fi
"""

# PY de instala.sh (T18b): `-m venv DIR` hace un venv DE VERDAD (sin pip, con copias: corre dentro del banco de montaje) y
# le pone un pip que solo apunta; todo en $SB/orden.log, con chown, para ver el orden. Sin red.
PY_DOBLE = f"""#!/usr/bin/env bash
[ "$1" = -m ] && [ "$2" = venv ] || exit 64
echo "venv $3" >> "$SB/orden.log"
{sys.executable} -c 'import sys, venv; venv.create(sys.argv[1], symlinks=False, with_pip=False)' "$3" || exit 1
printf '#!/bin/sh\\necho "pip $*" >> "$SB/orden.log"\\n' > "$3/bin/pip"
chmod 755 "$3/bin/pip"
"""


# npm y runuser de instala.sh (L76-B, item 17). El npm de verdad pide red: este deja el jsdom que copia_buena exige, con su
# enlace en .bin, y apunta que habia en su directorio. Corre con `env -i`: lleva $SB escrito.
NPM_DOBLE = """#!/bin/sh
SB='{sb}'
p=; for a in "$@"; do [ "$p" = toma ] && p=$a; [ "$a" = --prefix ] && p=toma; done
echo "npm $* | HOME=$HOME | $(ls -A "$p" | tr '\\n' ' ')" >> "$SB/orden.log"
[ -e "$SB/npm-falla" ] && {{ echo 'npm error network request to https://registry.npmjs.org failed' >&2; exit 1; }}
cp "$p/package-lock.json" "$SB/lock-visto"
mkdir -p "$p/node_modules/.bin" "$p/node_modules/jsdom"
[ -e "$SB/npm-sin-jsdom" ] || echo '{{"name": "jsdom"}}' > "$p/node_modules/jsdom/package.json"
ln -s ../jsdom/package.json "$p/node_modules/.bin/algo"
"""
RUNUSER_DOBLE = """#!/bin/sh
echo "runuser $1 $2" >> "$SB/orden.log"
[ "$1" = -u ] && [ "$3" = -- ] || exit 64
shift 3
exec "$@"
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def _x(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _banco(tmp_path: Path, extra: dict | None = None) -> dict:
    """repo = el ORIGEN (main y una rama campana); instala.sh lo trae a SU clon (ROOT_GIT). extra: rel -> texto (755)."""
    sb = tmp_path
    repo = sb / "repo"
    for rel in COPIADOS:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, repo / rel)
    for rel, texto in (extra or {}).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        _x(repo / rel, texto)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "main")
    main = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "refs/remotes/origin/main", main)
    _git(repo, "checkout", "-q", "-b", "campana")
    (repo / "harness/bin/capta-healthz").write_text("#!/bin/sh\necho RAMA\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "rama")
    rama = _git(repo, "rev-parse", "HEAD")
    (repo / "harness/bin/capta-healthz").write_text("#!/bin/sh\necho SIN COMMITEAR\n", encoding="utf-8")
    bin_ = sb / "bin"
    bin_.mkdir()
    _x(bin_ / "systemctl", '#!/bin/sh\necho "$*" >> "$SB/systemctl.log"\n')
    _x(bin_ / "chown", '#!/bin/sh\necho "chown $*" >> "$SB/orden.log"\n')
    _x(bin_ / "python3-venv", PY_DOBLE)
    _x(bin_ / "npm", NPM_DOBLE.format(sb=sb))
    _x(bin_ / "runuser", RUNUSER_DOBLE)
    _x(bin_ / "crontab", CRONTAB)
    # T1: el TABLESPACE de K01b NUNCA contra el Postgres de 143 ni sobre /mnt/k01b (son del operador): psql es un doble
    # que anota y, si existe $SB/ts-creado, contesta que ya hay uno.
    _x(bin_ / "psql", '#!/bin/sh\necho "$*" >> "$SB/psql.log"\n'
                      'case "$*" in *"SELECT spcname"*) [ -f "$SB/ts-creado" ] && echo k01b ;; esac\nexit 0\n')
    (sb / "crontab").write_text("MAILTO=\"\"\n* * * * * /srv/coinanalyze/harness/bin/capta-healthz\n"
                                "0 3 * * * /usr/local/bin/otra-cosa\n", encoding="utf-8")
    units = sb / "units"
    units.mkdir()
    rutas = {"ORIGEN": repo, "ROOT_GIT": sb / "var-lib-143/main.git", "PY": bin_ / "python3-venv",
             "BASE": sb / "opt143", "UNIT_DIR": units, "CRON_FILE": sb / "cron.d-capta",
             "AVISO_ENV": sb / "etc143/aviso.env", "K01B_TS": sb / "k01b-ts",
             "COPIA_CONF": sb / "etc-copia"}
    texto = (ROOT / "deploy/143/instala.sh").read_text(encoding="utf-8")
    for k, v in rutas.items():
        texto, n = re.subn(rf"^{k}=.*$", f"{k}={v}", texto, count=1, flags=re.M)
        assert n == 1, k
    texto = texto.replace('[ "$(id -u)" -eq 0 ] ||', "true ||", 1)
    guion = sb / "instala.sh"
    _x(guion, texto)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "SB": str(sb)}
    return {"sb": sb, "guion": guion, "env": env, "main": main, "rama": rama, "units": units, **rutas}


def _corre(b: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(b["guion"]), *args], env=b["env"], text=True, capture_output=True,
                          timeout=60, check=False)


def test_instala_desde_la_copia_congelada_de_main(tmp_path):
    b = _banco(tmp_path)
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    copia = b["BASE"] / b["main"]
    assert os.readlink(b["BASE"] / "current") == b["main"]
    # lo commiteado en main: ni la rama sacada ni lo que hay sin commitear en el arbol
    assert (copia / "harness/bin/capta-healthz").read_bytes() == (ROOT / "harness/bin/capta-healthz").read_bytes()
    for p in [copia, *copia.rglob("*")]:  # los enlaces del .venv (lib64 -> lib) no tienen modo propio
        assert p.is_symlink() or not p.lstat().st_mode & (stat.S_IWGRP | stat.S_IWOTH), p
    for u in ("coinalyze-bot-semanal.service", "coinalyze-bot-semanal.timer",
              "coinalyze-libretas.service", "coinalyze-libretas.timer", *DIARIO):
        texto = "\n".join(x for x in (b["units"] / u).read_text(encoding="utf-8").splitlines() if not x.startswith("#"))
        assert not any(x in texto for x in DEL_ARBOL), u
    assert "/opt/coinalyze-143/current/tools/bot/semanal.py" in (b["units"] / "coinalyze-bot-semanal.service").read_text()
    assert "/opt/coinalyze-143/current/harness/bin/respalda-libretas" in (b["units"] / "coinalyze-libretas.service").read_text()
    # L17-R2: el informe semanal sigue instalado (arriba) pero ya no se enciende (test_l17r2_...)
    assert "enable --now coinalyze-libretas.timer coinalyze-diario-cuarto.timer" in (b["sb"] / "systemctl.log").read_text()
    assert "coinalyze-diario-cuarto.timer coinalyze-diario-dia.timer" in (b["sb"] / "systemctl.log").read_text()
    for u, orden in (("coinalyze-diario-cuarto.service", "cuarto"), ("coinalyze-diario-dia.service", "diario")):
        texto = (b["units"] / u).read_text(encoding="utf-8")
        assert "WorkingDirectory=/opt/coinalyze-143/current\n" in texto, u
        assert f"ExecStart=/usr/bin/python3 -E -s -m app.diario {orden}\n" in texto, u  # sin el venv del arbol
    cron = b["CRON_FILE"].read_text(encoding="utf-8")
    assert f"* * * * * root {b['BASE']}/current/harness/bin/capta-healthz" in cron
    crontab = (b["sb"] / "crontab").read_text(encoding="utf-8")
    assert "capta-healthz" not in crontab and "otra-cosa" in crontab and "MAILTO" in crontab


def test_instala_el_vigia143_con_su_timer_y_aviso_env_sin_guion(tmp_path):
    """PR 4 (T5 B): la unidad y el timer del vigia de 143 quedan instalados desde la copia y el timer, habilitado; la
    unidad carga aviso.env SIN «-» (sin el fichero, failed: P19) y instala.sh dice que falta."""
    b = _banco(tmp_path)
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    srv = (b["units"] / "coinalyze-vigia143.service").read_text(encoding="utf-8")
    tim = (b["units"] / "coinalyze-vigia143.timer").read_text(encoding="utf-8")
    assert srv == (ROOT / "deploy/143/coinalyze-vigia143.service").read_text(encoding="utf-8")
    lineas = srv.splitlines()
    assert "EnvironmentFile=/etc/coinalyze-143/aviso.env" in lineas
    assert not any(x.startswith("EnvironmentFile=-") for x in lineas)
    assert "ExecStart=/usr/bin/python3 -I /opt/coinalyze-143/current/tools/vigia143.py" in lineas
    assert not any(a in x for x in lineas if not x.startswith("#") for a in DEL_ARBOL)
    for dura in ("DynamicUser=yes", "NoNewPrivileges=yes", "ProtectSystem=strict", "StateDirectory=coinalyze-vigia143"):
        assert dura in lineas, dura
    assert "OnCalendar=*:2/5:30" in tim.splitlines() and "Unit=coinalyze-vigia143.service" in tim.splitlines()
    assert "coinalyze-vigia143.timer" in (b["sb"] / "systemctl.log").read_text(encoding="utf-8")
    assert "falta" in r.stdout and "aviso.env" in r.stdout
    (b["AVISO_ENV"]).parent.mkdir()
    b["AVISO_ENV"].write_text("", encoding="utf-8")
    assert "falta" not in _corre(b).stdout


@pytest.mark.parametrize("u", ["coin-copia-dato", "coin-liq-evento"])
def test_cer2_las_dos_copias_diarias_se_instalan_y_se_encienden(tmp_path, u):
    """Vivian solo en 143. La unidad es la que habia (misma hora, mismo montaje, sin tope) y corre el guion de la copia congelada."""
    b = _banco(tmp_path)
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    srv = (b["units"] / f"{u}.service").read_text(encoding="utf-8").splitlines()
    guion = f"deploy/143/{u}.sh"
    assert f"ExecStart=/opt/coinalyze-143/current/{guion}" in srv and "RequiresMountsFor=/mnt/k01b" in srv and "Type=oneshot" in srv
    copia = b["BASE"] / b["main"] / guion
    assert os.access(copia, os.X_OK) and copia.read_bytes() == (ROOT / guion).read_bytes()
    tim = (b["units"] / f"{u}.timer").read_text(encoding="utf-8").splitlines()
    assert {"coin-copia-dato": "OnCalendar=*-*-* 00:50:00 UTC", "coin-liq-evento": "OnCalendar=*-*-* 00:40:00 UTC"}[u] in tim
    assert "Persistent=true" in tim
    enciende = [x for x in (b["sb"] / "systemctl.log").read_text().splitlines() if x.startswith("enable --now")]
    assert f"{u}.timer" in " ".join(enciende).split()


def test_instala_k01b_y_su_tablespace_solo_si_hay_montaje(tmp_path):
    """FASE 1 · PR 6 (T1): la unidad y el timer de K01b, desde la copia; el TABLESPACE solo si el directorio del montaje
    existe, una vez (idempotente), y sin el montaje lo dice y sigue."""
    b = _banco(tmp_path)
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "no existe" in r.stdout and "SIN JUZGAR" in r.stdout
    assert not (b["sb"] / "psql.log").exists()
    srv = (b["units"] / "coinalyze-k01b.service").read_text(encoding="utf-8").splitlines()
    tim = (b["units"] / "coinalyze-k01b.timer").read_text(encoding="utf-8").splitlines()
    assert "ExecStart=/bin/bash /opt/coinalyze-143/current/harness/checks/K01b-respaldo-cifrado.sh" in srv
    for linea in ("Environment=K01B_RESTAURA=1", "Nice=10", "IOSchedulingClass=idle", "SuccessExitStatus=2"):
        assert linea in srv, linea
    assert "OnCalendar=Sun *-*-* 19:30:00 UTC" in tim and "Unit=coinalyze-k01b.service" in tim
    assert "coinalyze-k01b.timer" in (b["sb"] / "systemctl.log").read_text(encoding="utf-8")
    b["K01B_TS"].mkdir()
    r = _corre(b)
    assert r.returncode == 0 and "TABLESPACE k01b creado" in r.stdout, r.stdout + r.stderr[-2000:]
    assert f"CREATE TABLESPACE k01b LOCATION '{b['K01B_TS']}'" in (b["sb"] / "psql.log").read_text(encoding="utf-8")
    (b["sb"] / "ts-creado").touch()
    (b["sb"] / "psql.log").unlink()
    r = _corre(b)
    assert r.returncode == 0 and "ya esta sobre" in r.stdout, r.stdout
    assert "CREATE TABLESPACE" not in (b["sb"] / "psql.log").read_text(encoding="utf-8")


def test_instala_la_copia_fuera_y_avisa_si_falta_su_conf(tmp_path):
    """FASE 1 · PR 7 (T2): la unidad y el timer de la copia fuera del nodo, desde la copia; sin destino.conf o ftp.cred
    lo dice (SIN JUZGAR) y sigue; con los dos, calla. El contenido no lo lee."""
    b = _banco(tmp_path)
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "no hay " + str(b["COPIA_CONF"] / "destino.conf") in r.stdout and "ftp.cred" in r.stdout
    srv = (b["units"] / "coinalyze-copia-fuera.service").read_text(encoding="utf-8").splitlines()
    tim = (b["units"] / "coinalyze-copia-fuera.timer").read_text(encoding="utf-8").splitlines()
    assert "ExecStart=/usr/bin/python3 -I /opt/coinalyze-143/current/tools/copia_fuera.py sube" in srv
    assert "SuccessExitStatus=2" in srv and not any(x.startswith("User=") for x in srv)
    for linea in ("OnCalendar=*-*-* 01:45:00 UTC", "OnCalendar=*-*-* 13:45:00 UTC", "Persistent=true"):
        assert linea in tim, linea
    assert "coinalyze-copia-fuera.timer" in (b["sb"] / "systemctl.log").read_text(encoding="utf-8")
    b["COPIA_CONF"].mkdir()
    for f in ("destino.conf", "ftp.cred"):
        (b["COPIA_CONF"] / f).write_text("", encoding="utf-8")
    r = _corre(b)
    assert r.returncode == 0 and "etc-copia" not in r.stdout, r.stdout


# Doble de systemctl con estado: enable --now / disable --now encienden y apagan unidades en $SB/encendidos (una por
# linea); lo demas solo se anota, como el doble de _banco.
SYSTEMCTL_CON_ESTADO = r"""#!/bin/sh
echo "$*" >> "$SB/systemctl.log"
touch "$SB/encendidos"
case "$1 $2" in
  "enable --now") shift 2; for u in "$@"; do grep -qxF "$u" "$SB/encendidos" || echo "$u" >> "$SB/encendidos"; done ;;
  "disable --now") shift 2; for u in "$@"; do grep -vxF "$u" "$SB/encendidos" > "$SB/encendidos.n" || true
                     mv "$SB/encendidos.n" "$SB/encendidos"; done ;;
esac
"""
SEMANAL = "coinalyze-bot-semanal.timer"


def test_l17r2_el_informe_semanal_se_instala_pero_queda_apagado_y_reinstalar_no_lo_enciende(tmp_path):
    """L17-R2 (orden del dueno 2026-12-21): instala.sh instala los dos ficheros de coinalyze-bot-semanal, NO enciende su
    timer y lo apaga (disable --now) despues del enable; idempotente: ni una segunda instalacion ni un 143 donde alguien
    lo encendio a mano lo dejan encendido."""
    b = _banco(tmp_path)
    _x(b["sb"] / "bin/systemctl", SYSTEMCTL_CON_ESTADO)
    encendidos = b["sb"] / "encendidos"
    otros = {"coinalyze-libretas.timer", "coinalyze-diario-cuarto.timer", "coinalyze-diario-dia.timer",
             "coinalyze-vigia143.timer", "coinalyze-k01b.timer", "coinalyze-copia-fuera.timer",
             "coinalyze-verify-noche.timer", "coin-copia-dato.timer", "coin-liq-evento.timer"}
    for vuelta, antes in (("primera", ""), ("segunda", None), ("encendido a mano", SEMANAL + "\n")):
        if antes is not None:
            encendidos.write_text(antes, encoding="utf-8")
        (b["sb"] / "systemctl.log").write_text("", encoding="utf-8")
        r = _corre(b)
        assert r.returncode == 0, (vuelta, r.stderr[-2000:])
        for u in ("coinalyze-bot-semanal.service", SEMANAL):
            assert (b["units"] / u).read_bytes() == (ROOT / "deploy/143" / u).read_bytes(), (vuelta, u)
        log = (b["sb"] / "systemctl.log").read_text(encoding="utf-8").splitlines()
        enables = [x for x in log if x.startswith("enable")]
        assert enables and not any(SEMANAL in x for x in enables), (vuelta, enables)
        apaga = [i for i, x in enumerate(log) if x == f"disable --now {SEMANAL}"]
        assert len(apaga) == 1 and apaga[0] > log.index(enables[-1]), (vuelta, log)
        assert set(encendidos.read_text(encoding="utf-8").split()) == otros, vuelta
        assert f"{SEMANAL} APAGADO" in r.stdout, vuelta
    # el comentario fechado dice como volver a encenderlo
    texto = (ROOT / "deploy/143/instala.sh").read_text(encoding="utf-8")
    assert "2026-12-21 (dueno): informe semanal APAGADO hasta que el bot quede arreglado" in texto


def test_un_sha_que_no_esta_en_main_no_se_instala(tmp_path):
    b = _banco(tmp_path)
    r = _corre(b, b["rama"])
    assert r.returncode == 1 and "no esta en origin/main" in r.stderr
    assert not b["BASE"].exists() and not any(b["units"].iterdir()) and not b["CRON_FILE"].exists()
    assert "capta-healthz" in (b["sb"] / "crontab").read_text(encoding="utf-8")


def test_lo_de_143_no_ejecuta_el_arbol_de_trabajo():
    # L17-R2: coinalyze-bot-semanal se queda en la lista: apagado, pero instalado y a una orden de encenderse
    for u in ("coinalyze-bot-semanal.service", "coinalyze-libretas.service", "coinalyze-verify-noche.service"):
        execs = [x for x in (ROOT / "deploy/143" / u).read_text().splitlines() if x.startswith("ExecStart=")]
        assert execs and not any(a in x for x in execs for a in DEL_ARBOL), u
    # T18b: verify corre los checks por /srv/coinanalyze/{harness,repo}; en su espacio, ese repo ES la copia de /opt (solo
    # lectura) sobre un /srv/coinanalyze de root. Fuera de ese montaje, ninguna linea viva nombra el arbol.
    vivas = [x for x in (ROOT / "deploy/143/coinalyze-verify-noche.service").read_text().splitlines()
             if x and not x.startswith("#")]
    montaje = "BindReadOnlyPaths=/opt/coinalyze-143/current:/srv/coinanalyze/repo"
    assert montaje in vivas and "TemporaryFileSystem=/srv/coinanalyze:mode=0755" in vivas
    assert not any(a in x for x in vivas if x != montaje for a in DEL_ARBOL)
    # instala.sh no lee NADA del arbol de devops: ni el sha, ni origin/main, ni el contenido
    vivas = [x for x in (ROOT / "deploy/143/instala.sh").read_text().splitlines() if not x.lstrip().startswith("#")]
    assert not any("/srv/coinanalyze" in x for x in vivas)
    # semanal.py llama a prod/prodsql de SU arbol: desde la copia congelada, a los congelados
    semanal = (ROOT / "tools/bot/semanal.py").read_text(encoding="utf-8")
    assert 'H = os.path.join(RAIZ, "harness", "bin")' in semanal and '"/srv/coinanalyze/harness/bin"' not in semanal


def test_el_repo_no_trae_ganchos_de_claude_code():
    assert not (ROOT / ".claude" / "settings.json").exists()


def test_e01a_los_canales_de_la_copia_corren_su_propio_corta(tmp_path):
    """E-01a: harness/bin/prod en una copia, con un _corta plantado en el «arbol»: corre el de la copia."""
    for c in CANALES:
        texto = (ROOT / "harness/bin" / c).read_text(encoding="utf-8")
        assert '"$B/bin/_corta"' not in texto and CORTA_SUYO in texto, c
    texto = (ROOT / "harness/bin/prod").read_text(encoding="utf-8")
    # el env, por _entorno (COPIA R3): en la copia, el _entorno con la ruta del dia apuntando al «arbol»
    assert texto.count('. "$(dirname "$(readlink -f "$0")")/_entorno"') == 1 and "/srv/coinanalyze/harness" not in texto
    entorno = (ROOT / "harness/bin/_entorno").read_text(encoding="utf-8")
    entorno = entorno.replace("/srv/coinanalyze/harness", f"{tmp_path}/arbol/harness").replace(
        "/etc/coinalyze-143", f"{tmp_path}/etc-sin")
    for d in ("copia/harness/bin", "arbol/harness/bin", "bin"):
        (tmp_path / d).mkdir(parents=True)
    _x(tmp_path / "copia/harness/bin/prod", texto)
    _x(tmp_path / "copia/harness/bin/_entorno", entorno)
    _x(tmp_path / "copia/harness/bin/_corta", "#!/bin/sh\ncat\n")
    _x(tmp_path / "arbol/harness/bin/_corta", '#!/bin/sh\ntouch "$(dirname "$0")/testigo"\ncat\n')
    (tmp_path / "arbol/harness/env").write_text("PROD_SSH_USER=x\nPROD_HOST=x\nPROD_SSH_KEY=/dev/null\n"
                                                "PROD_KNOWN_HOSTS=/dev/null\n", encoding="utf-8")
    _x(tmp_path / "bin/ssh", "#!/bin/sh\necho ssh-doble\n")
    r = subprocess.run(["sh", str(tmp_path / "copia/harness/bin/prod"), "echo hola"], capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin"}, timeout=30, check=False)
    assert r.stdout.strip() == "ssh-doble", (r.returncode, r.stdout, r.stderr)
    assert not (tmp_path / "arbol/harness/bin/testigo").exists()


def test_e01b_velas_de_la_copia_llama_al_api_de_la_copia(tmp_path, monkeypatch):
    """E-01b: app/diario/velas.py en una copia toma H de su propio arbol, no de /srv/coinanalyze ni del entorno."""
    import importlib.util
    monkeypatch.setenv("DIARIO_HARNESS", str(tmp_path / "ajeno"))
    v = tmp_path / "copia/app/diario/velas.py"
    v.parent.mkdir(parents=True)
    shutil.copy(ROOT / "app/diario/velas.py", v)
    (tmp_path / "copia/harness/bin").mkdir(parents=True)
    _x(tmp_path / "copia/harness/bin/api", 'touch "$(dirname "$0")/testigo"\n'
                                           'printf \'{"symbol":"BTCUSDT_PERP.A","interval":"5min","rows":[]}\'\n')
    spec = importlib.util.spec_from_file_location("velas_copia", v)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert str(tmp_path / "copia/harness/bin") == mod.H
    assert mod.pide("BTC", "5min") == {} and (tmp_path / "copia/harness/bin/testigo").exists()


# ---- FASE 2 · PR 32 (T18b): la copia de root, de SU clon, con SU .venv; y verify cada noche desde ella ----
def _orden(b: dict) -> list[str]:
    return (b["sb"] / "orden.log").read_text(encoding="utf-8").splitlines()


def test_h_la_copia_es_de_un_clon_de_root_con_su_venv_y_el_verify_noche_queda_instalado(tmp_path):
    b = _banco(tmp_path)
    viejo = b["BASE"] / b["main"]  # una copia de antes (git archive, sin .git ni .venv): se rehace
    (viejo / "tools").mkdir(parents=True)
    (viejo / "tools/verify_noche.py").write_text("print('vieja')\n", encoding="utf-8")
    r = _corre(b)
    assert r.returncode == 0, r.stdout + r.stderr[-2000:]
    copia = b["BASE"] / b["main"]
    assert _git(copia, "rev-parse", "HEAD") == b["main"] and _git(copia, "status", "--porcelain") == ""
    assert _git(copia, "rev-parse", "HEAD^{tree}") == _git(b["ORIGEN"], "rev-parse", "main^{tree}")
    assert (copia / "tools/verify_noche.py").read_bytes() == (ROOT / "tools/verify_noche.py").read_bytes()
    assert [p.name.split(".")[1] for p in b["BASE"].glob(".vieja.*")] == ["vieja"]
    # el clon es de root y lo trajo instala.sh de ORIGEN; la copia sale de el (su origin), no del arbol de devops
    assert _git(b["ROOT_GIT"], "rev-parse", "main") == b["main"] and _git(copia, "remote", "get-url", "origin") == str(b["ROOT_GIT"])
    # el .venv: lo construye instala.sh desde los requirements de ESA copia, ANTES del chown -R root:root y el chmod
    o = _orden(b)
    assert o[0] == f"chown -R root:root {b['ROOT_GIT']}"  # su clon, antes de nada
    o = o[next(i for i, x in enumerate(o) if x.startswith("venv ")):]
    tmp = o[0].split()[1].removesuffix("/.venv")
    assert o[0] == f"venv {tmp}/.venv" and Path(tmp).parent == b["BASE"] and Path(tmp).name.startswith(".nueva.")
    assert f"-r {tmp}/requirements.lock" in o[1] and o[1].startswith("pip install")
    assert o[2].startswith("pip install") and o[2].endswith(f"{tmp}[dev]")
    assert f"chown -R root:root {tmp}" in o[3:]
    assert (copia / ".venv/bin/python").is_file() and not (copia / ".venv/bin/python").is_symlink()
    # unidad y timer, desde la copia; el timer habilitado; 06:20:00 UTC y SIN Persistent
    for u in ("coinalyze-verify-noche.service", "coinalyze-verify-noche.timer"):
        assert (b["units"] / u).read_bytes() == (ROOT / "deploy/143" / u).read_bytes(), u
    tim = [x for x in (b["units"] / "coinalyze-verify-noche.timer").read_text().splitlines() if not x.startswith("#")]
    assert "OnCalendar=*-*-* 06:20:00 UTC" in tim and not any("Persistent" in x for x in tim)
    assert "coinalyze-verify-noche.timer" in (b["sb"] / "systemctl.log").read_text(encoding="utf-8").split()
    srv = (b["units"] / "coinalyze-verify-noche.service").read_text(encoding="utf-8").splitlines()
    for linea in ("Type=oneshot", "WorkingDirectory=/run/coinalyze-verify-noche-vacio", "Environment=HOME=/root",
                  "ExecStart=/usr/bin/python3 -I /opt/coinalyze-143/current/tools/verify_noche.py",
                  "TimeoutStartSec=2h45min", "BindPaths=/srv/coinanalyze/harness"):
        assert linea in srv, linea
    assert not any(x.startswith(("Nice=", "User=", "DynamicUser=")) for x in srv)
    # otra vez con el mismo sha: la copia buena se queda (ni venv ni pip nuevos)
    antes = len(_orden(b))
    assert _corre(b).returncode == 0
    assert not [x for x in _orden(b)[antes:] if x.startswith(("venv ", "pip ")) or ".nueva." in x]


def test_h_un_sha_de_una_rama_o_un_origin_main_falso_de_devops_no_se_instala(tmp_path):
    b = _banco(tmp_path)
    # el arbol de devops puede tener un origin/main que apunte a su rama: instala.sh ni lo mira
    _git(b["ORIGEN"], "update-ref", "refs/remotes/origin/main", b["rama"])
    r = _corre(b, b["rama"])
    assert r.returncode == 1 and "no esta en origin/main" in r.stderr, r.stderr
    assert not b["BASE"].exists() and not any(b["units"].iterdir())
    r = _corre(b)
    assert r.returncode == 0 and os.readlink(b["BASE"] / "current") == b["main"], r.stderr[-2000:]


# ---- PR 32 R1 (T18b, remate) · E2: repo privado. Sin red, un bundle en un camino de root con el sha COMPLETO ----
def _origen(b: dict, url: str) -> None:
    texto, n = re.subn(r"^ORIGEN=.*$", f"ORIGEN={url}", b["guion"].read_text(encoding="utf-8"), count=1, flags=re.M)
    assert n == 1
    b["guion"].write_text(texto, encoding="utf-8")


def test_r3_f_sin_red_el_bundle_con_el_sha_de_40_instala_y_un_sha_corto_main_u_otro_no(tmp_path):
    b = _banco(tmp_path)
    bundle = tmp_path / "root" / "main.bundle"
    bundle.parent.mkdir()
    _git(b["ORIGEN"], "bundle", "create", str(bundle), "main")
    _origen(b, "https://127.0.0.1:9/coinanalyze.git")  # sin red
    for ref, dice in ((b["main"][:12], "40 caracteres"), ("main", "40 caracteres"), (b["rama"], "no esta en")):
        r = _corre(b, ref, "--bundle", str(bundle))
        assert r.returncode == 1 and dice in r.stderr, (ref, r.stderr)
        assert not b["BASE"].exists() and not any(b["units"].iterdir()), ref
    bundle.parent.chmod(0o777)  # un camino que otro puede cambiar
    r = _corre(b, b["main"], "--bundle", str(bundle))
    assert r.returncode == 1 and "camino de root" in r.stderr and not b["BASE"].exists()
    bundle.parent.chmod(0o755)
    r = _corre(b, b["main"], "--bundle", str(bundle))
    assert r.returncode == 0, r.stderr[-2000:]
    copia = b["BASE"] / b["main"]
    assert os.readlink(b["BASE"] / "current") == b["main"] and _git(copia, "rev-parse", "HEAD") == b["main"]
    assert _git(copia, "rev-parse", "HEAD^{tree}") == _git(b["ORIGEN"], "rev-parse", "main^{tree}")
    assert _git(copia, "status", "--porcelain") == "" and "coinalyze-verify-noche.timer" in (
        b["sb"] / "systemctl.log").read_text(encoding="utf-8")
    assert not _git(b["ROOT_GIT"], "for-each-ref", "refs/bundle/")  # las refs del bundle no se quedan


class _Pide401(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (el repo privado: pide usuario)
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="privado"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


def _con_terminal(b: dict, tmp_path: Path) -> tuple[int | None, float, str]:
    """instala.sh contra un repo PRIVADO (401) y CON terminal de control (un pty): git preguntaria el usuario y se
    quedaria esperando. -> (rc o None si a los 5 s seguia, segundos, lo que salio por el terminal)."""
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Pide401)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _origen(b, f"http://127.0.0.1:{srv.server_address[1]}/coinanalyze.git")
    (tmp_path / "home").mkdir(exist_ok=True)
    env = {k: x for k, x in b["env"].items() if "ASKPASS" not in k and not k.startswith("GIT_")}
    env.update(HOME=str(tmp_path / "home"), XDG_CONFIG_HOME=str(tmp_path / "home"), GIT_CONFIG_NOSYSTEM="1")
    maestro, esclavo = os.openpty()

    def terminal():  # el pty, terminal de control del proceso
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    try:
        t0 = time.monotonic()
        p = subprocess.Popen(["bash", str(b["guion"])], stdin=esclavo, stdout=esclavo, stderr=esclavo, env=env,
                             preexec_fn=terminal)  # noqa: PLW1509
        try:
            rc = p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            rc = None
        dura = time.monotonic() - t0
        os.set_blocking(maestro, False)
        try:
            salida = os.read(maestro, 65536).decode("utf-8", "replace")
        except OSError:
            salida = ""
    finally:
        srv.shutdown()
        os.close(maestro)
        os.close(esclavo)
    return rc, dura, salida


def test_r3_f_sin_red_y_sin_bundle_rc_1_en_menos_de_5_s_sin_preguntar(tmp_path):
    b = _banco(tmp_path)
    _origen(b, "https://127.0.0.1:9/coinanalyze.git")  # sin red
    t0 = time.monotonic()
    r = _corre(b)
    assert r.returncode == 1 and time.monotonic() - t0 < 5 and "--bundle" in r.stderr, r.stderr
    rc, dura, salida = _con_terminal(b, tmp_path)  # en 35c21712: «Username for ...» y a los 5 s sigue esperando
    assert rc == 1 and dura < 5 and "terminal prompts disabled" in salida, (rc, dura, salida)  # no pregunta
    assert "no pude traer main" in salida and not b["BASE"].exists()


# ---- PR 32 R2 (T18b) · O1: las etiquetas del bundle no entran · O2: pip que falla no deja .nueva.* ----
def test_r4_c_un_bundle_con_etiquetas_no_deja_ninguna_en_el_clon_de_root(tmp_path):
    b = _banco(tmp_path)
    _git(b["ORIGEN"], "tag", "ligera", b["main"])
    _git(b["ORIGEN"], "tag", "-a", "-m", "anotada", "anotada", b["main"])
    _git(b["ORIGEN"], "tag", "en-rama", b["rama"])
    bundle = tmp_path / "root" / "main.bundle"
    bundle.parent.mkdir()
    _git(b["ORIGEN"], "bundle", "create", str(bundle), "main", "--tags")
    assert len(_git(b["ORIGEN"], "bundle", "list-heads", str(bundle)).splitlines()) == 4
    _origen(b, "https://127.0.0.1:9/coinanalyze.git")  # sin red
    r = _corre(b, b["main"], "--bundle", str(bundle))
    assert r.returncode == 0, r.stderr[-2000:]
    assert _git(b["ROOT_GIT"], "tag", "-l") == "" and _git(b["BASE"] / b["main"], "tag", "-l") == ""
    assert _git(b["ROOT_GIT"], "for-each-ref", "--format=%(refname)") == f"refs/heads/instala/{b['main']}"


def test_r4_d_si_pip_falla_rc_distinto_de_0_y_no_queda_ninguna_nueva(tmp_path):
    b = _banco(tmp_path)
    pip_anota = '"$SB/orden.log"\\n\' >'  # el pip del doble: anota y sale 0; este anota y sale 1 (sin red)
    assert PY_DOBLE.count(pip_anota) == 1
    _x(b["PY"], PY_DOBLE.replace(pip_anota, '"$SB/orden.log"\\nexit 1\\n\' >'))
    r = _corre(b)
    assert r.returncode != 0 and "pip: requirements.lock" in r.stderr, r.stderr[-2000:]
    assert "pip install" in (b["sb"] / "orden.log").read_text(encoding="utf-8")  # pip SI se llego a correr
    assert [x.name for x in b["BASE"].iterdir()] == [] and not (b["BASE"] / "current").exists()


# ---- L76-B item 17 (MED-6): la copia trae el jsdom del panel, o K31, K72 y K99 salen NO MEDIDO cada noche ----
def _orden(b: dict) -> list[str]:
    return (b["sb"] / "orden.log").read_text(encoding="utf-8").splitlines()


def _sin_restos(b: dict) -> None:
    assert not [x.name for x in b["BASE"].iterdir() if x.name.startswith((".nueva", ".panel"))]


def test_l76b_el_jsdom_lo_instala_npm_ci_sin_ser_root_y_antes_del_chown(tmp_path):
    b = _banco(tmp_path)
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    copia, orden = b["BASE"] / b["main"], _orden(b)
    panel = copia / "harness/panel"
    assert (panel / "node_modules/jsdom/package.json").is_file()
    assert (b["sb"] / "lock-visto").read_bytes() == (ROOT / "harness/panel/package-lock.json").read_bytes()
    (npm,) = [x for x in orden if x.startswith("npm ")]
    assert npm.startswith("npm ci --prefix ") and " --ignore-scripts " in npm
    assert npm.split(" | ")[2].split() == ["package-lock.json", "package.json"]  # nada mas del arbol a su alcance
    donde = npm.split()[3]
    assert f"HOME={donde}" in npm and donde.startswith(f"{b['BASE']}/.panel.")
    i = orden.index(npm)
    assert orden[i - 2:i] == [f"chown -R nobody {donde}", "runuser -u nobody"]
    assert any(re.fullmatch(r"chown -R root:root \S+/\.nueva\.\w+", x) for x in orden[i + 1:])  # lo que root sirve, de root
    assert _git(copia, "status", "--porcelain") == ""
    _sin_restos(b)


def _segundo_sha(b: dict) -> str:
    _git(b["ORIGEN"], "stash", "-q")
    _git(b["ORIGEN"], "checkout", "-q", "main")
    (b["ORIGEN"] / "nuevo.txt").write_text("otro main\n", encoding="utf-8")
    _git(b["ORIGEN"], "add", "nuevo.txt")
    _git(b["ORIGEN"], "commit", "-q", "-m", "main 2")
    return _git(b["ORIGEN"], "rev-parse", "HEAD")


@pytest.mark.parametrize(("averia", "dice"), [
    ("npm-falla", "npm ci: harness/panel de"), ("npm-sin-jsdom", "no quedo limpia tras el .venv y node_modules")])
def test_l76b_sin_red_falla_diciendolo_y_deja_la_copia_anterior(tmp_path, averia, dice):
    b = _banco(tmp_path)
    assert _corre(b).returncode == 0
    antes = sorted(x.name for x in b["BASE"].iterdir())
    systemctl = (b["sb"] / "systemctl.log").read_text(encoding="utf-8")
    sha = _segundo_sha(b)
    (b["sb"] / averia).touch()
    r = _corre(b)
    assert r.returncode == 1 and dice in r.stderr, r.stderr[-2000:]
    assert os.readlink(b["BASE"] / "current") == b["main"]
    assert sorted(x.name for x in b["BASE"].iterdir()) == antes  # ni la nueva ni restos
    assert (b["BASE"] / b["main"] / "harness/panel/node_modules/jsdom/package.json").is_file()
    assert (b["sb"] / "systemctl.log").read_text(encoding="utf-8") == systemctl  # no llego a tocar las unidades
    (b["sb"] / averia).unlink()  # vuelve la red: la misma orden instala
    assert _corre(b).returncode == 0 and os.readlink(b["BASE"] / "current") == sha


def test_l76b_sin_npm_lo_dice(tmp_path):
    b = _banco(tmp_path)
    b["guion"].write_text(b["guion"].read_text(encoding="utf-8").replace("command -v npm ", "command -v npm-que-no-hay "),
                          encoding="utf-8")
    r = _corre(b)
    assert r.returncode == 1 and "no hay npm en 143" in r.stderr and not (b["BASE"] / "current").exists()
    _sin_restos(b)


def test_l76b_una_copia_sin_node_modules_no_es_buena_y_se_rehace(tmp_path):
    """El caso del 143 de hoy: el sha vigente ya tiene su copia, sin jsdom. Repetir la instalacion la rehace; con el, no."""
    b = _banco(tmp_path)
    assert _corre(b).returncode == 0
    assert _corre(b).returncode == 0 and len([x for x in _orden(b) if x.startswith("npm ")]) == 1
    shutil.rmtree(b["BASE"] / b["main"] / "harness/panel/node_modules")
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert (b["BASE"] / b["main"] / "harness/panel/node_modules/jsdom/package.json").is_file()
    assert len([x for x in b["BASE"].iterdir() if x.name.startswith(".vieja.")]) == 1
    _sin_restos(b)
