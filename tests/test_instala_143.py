"""DATOS B (fable-f8 F3): lo que root ejecuta en 143 sale de una copia congelada de main, no del arbol de trabajo.
deploy/143/instala.sh corrido ENTERO contra un repo git de tmp y dobles de systemctl, crontab y chown; sus rutas
reescritas a un tmp. Sin red y sin tocar 143.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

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
)
DIARIO = ("coinalyze-diario-cuarto.service", "coinalyze-diario-cuarto.timer",
          "coinalyze-diario-dia.service", "coinalyze-diario-dia.timer")
CANALES = ("api", "prod", "prodsql", "espejosql", "leer")
CORTA_SUYO = '"$(dirname "$(readlink -f "$0")")/_corta"'

CRONTAB = """#!/usr/bin/env bash
# crontab -l -u root | crontab -u root FICHERO, sobre $SB/crontab
if [ "$1" = -l ]; then cat "$SB/crontab"; else cp "$3" "$SB/crontab"; fi
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def _x(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _banco(tmp_path: Path) -> dict:
    sb = tmp_path
    repo = sb / "repo"
    for rel in COPIADOS:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, repo / rel)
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
    _x(bin_ / "chown", "#!/bin/sh\nexit 0\n")
    _x(bin_ / "crontab", CRONTAB)
    # T1: el TABLESPACE de K01b NUNCA contra el Postgres de 143 ni sobre /mnt/k01b (son del operador): psql es un doble
    # que anota y, si existe $SB/ts-creado, contesta que ya hay uno.
    _x(bin_ / "psql", '#!/bin/sh\necho "$*" >> "$SB/psql.log"\n'
                      'case "$*" in *"SELECT spcname"*) [ -f "$SB/ts-creado" ] && echo k01b ;; esac\nexit 0\n')
    (sb / "crontab").write_text("MAILTO=\"\"\n* * * * * /srv/coinanalyze/harness/bin/capta-healthz\n"
                                "0 3 * * * /usr/local/bin/otra-cosa\n", encoding="utf-8")
    units = sb / "units"
    units.mkdir()
    rutas = {"REPO": repo, "BASE": sb / "opt143", "UNIT_DIR": units, "CRON_FILE": sb / "cron.d-capta",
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
    for p in [copia, *copia.rglob("*")]:
        assert not p.lstat().st_mode & (stat.S_IWGRP | stat.S_IWOTH), p
    for u in ("coinalyze-bot-semanal.service", "coinalyze-bot-semanal.timer",
              "coinalyze-libretas.service", "coinalyze-libretas.timer", *DIARIO):
        texto = "\n".join(x for x in (b["units"] / u).read_text(encoding="utf-8").splitlines() if not x.startswith("#"))
        assert not any(x in texto for x in DEL_ARBOL), u
    assert "/opt/coinalyze-143/current/tools/bot/semanal.py" in (b["units"] / "coinalyze-bot-semanal.service").read_text()
    assert "/opt/coinalyze-143/current/harness/bin/respalda-libretas" in (b["units"] / "coinalyze-libretas.service").read_text()
    assert "enable --now coinalyze-bot-semanal.timer coinalyze-libretas.timer" in (b["sb"] / "systemctl.log").read_text()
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
    assert "OnCalendar=*:0/5" in tim.splitlines() and "Unit=coinalyze-vigia143.service" in tim.splitlines()
    assert "coinalyze-vigia143.timer" in (b["sb"] / "systemctl.log").read_text(encoding="utf-8")
    assert "falta" in r.stdout and "aviso.env" in r.stdout
    (b["AVISO_ENV"]).parent.mkdir()
    b["AVISO_ENV"].write_text("", encoding="utf-8")
    assert "falta" not in _corre(b).stdout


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


def test_un_sha_que_no_esta_en_main_no_se_instala(tmp_path):
    b = _banco(tmp_path)
    r = _corre(b, b["rama"])
    assert r.returncode == 1 and "no esta en origin/main" in r.stderr
    assert not b["BASE"].exists() and not any(b["units"].iterdir()) and not b["CRON_FILE"].exists()
    assert "capta-healthz" in (b["sb"] / "crontab").read_text(encoding="utf-8")


def test_lo_de_143_no_ejecuta_el_arbol_de_trabajo():
    for u in ("coinalyze-bot-semanal.service", "coinalyze-libretas.service"):
        execs = [x for x in (ROOT / "deploy/143" / u).read_text().splitlines() if x.startswith("ExecStart=")]
        assert execs and not any(a in x for x in execs for a in DEL_ARBOL), u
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
