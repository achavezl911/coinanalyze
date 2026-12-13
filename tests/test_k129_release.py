"""K129 · Canales locales. El doble de prodsql ejecuta la consulta sobre filas de prueba."""

import os
import runpy
import subprocess
from pathlib import Path

import pytest
from test_deploy_reinicio import _entradas_del_guion

CHECKS = Path(__file__).resolve().parents[1] / "harness/checks"
CHECK = CHECKS / "K129-release-al-dia.sh"
C = "ab" * 20
ANTERIOR = "cd" * 20
PROD = """#!/bin/sh
case "$1" in
  "readlink -f /opt/coinalyze/current") echo "/opt/coinalyze/releases/$C" ;;
  *) printf '%s\\n' "$1" | sed "s|/opt/coinalyze|$PWD|g" | sh ;;
esac
"""
DECIDE = """import os, sys
from pathlib import Path
assert sys.flags.isolated
assert sys.argv[1:] == ["decide", str(Path.cwd() / "current"),
    f"coinalyze-ws=app.ws_collector={Path.cwd()}/releases/{os.environ['ANTERIOR']}"]
if os.environ["DECISION"] == "fallo":
    sys.exit(1)
print("coinalyze-ws", os.environ["DECISION"], "(motivo)")
"""


def _k129(tmp_path, filas, estado, rc, decision="keep", anterior=True, con_columna=True):
    assert CHECK.is_file()
    if anterior:
        (tmp_path / "releases" / ANTERIOR).mkdir(parents=True)
    scripts = tmp_path / "current/scripts"
    scripts.mkdir(parents=True)
    (scripts / "cierre_imports.py").write_text(DECIDE)
    prod, sql = tmp_path / "prod", tmp_path / "prodsql"
    prod.write_text(PROD)
    columnas = "service,updated_at" + (",release" if con_columna else "")
    consulta = f"WITH pipeline_heartbeat({columnas}) AS (VALUES {filas})"
    sql.write_text('#!/bin/sh\nexec psql "$TEST_DATABASE_URL" -XAtq -v ON_ERROR_STOP=1 -c "$CTE $1"\n')
    for canal in (prod, sql):
        canal.chmod(0o755)
    env = dict(os.environ, K129_PROD=str(prod), K129_PRODSQL=str(sql), C=C, ANTERIOR=ANTERIOR,
               DECISION=decision, CTE=consulta)
    r = subprocess.run([CHECK], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=15)
    assert r.returncode == rc and r.stdout.startswith(estado), (r.stdout, r.stderr)
    assert len(r.stdout.splitlines()) == 1 and f"C={C[:8]} " in r.stdout
    return r.stdout


def test_al_dia(tmp_path):
    linea = _k129(tmp_path, f"('api',now(),'{C}'),('daily',now()-interval '90 minutes','{C}')", "VERDE", 0)
    assert "al_dia=2 atras_a_proposito=0 rancios=0" in linea


def test_atras_a_proposito(tmp_path):
    linea = _k129(tmp_path, f"('ws-binance:0/1',now(),'{ANTERIOR}')", "VERDE", 0)
    assert "al_dia=0 atras_a_proposito=1 rancios=0" in linea


@pytest.mark.parametrize(("decision", "existe", "estado", "rc", "motivo"), [
    ("restart", True, "ROJO", 1, "restart"),
    ("keep", False, "ROJO", 1, "ausente"),
    ("error", True, "AMBAR", 2, "decide"),
    ("fallo", True, "AMBAR", 2, "decide"),
])
def test_atras(tmp_path, decision, existe, estado, rc, motivo):
    linea = _k129(tmp_path, f"('ws-bybit:0/1',now(),'{ANTERIOR}')", estado, rc, decision, existe)
    assert f"ws-bybit:0/1={ANTERIOR}" in linea and motivo in linea


@pytest.mark.parametrize(("servicio", "release"), [("daily", "desconocido"), ("otro", ANTERIOR)])
def test_ambar(tmp_path, servicio, release):
    linea = _k129(tmp_path, f"('{servicio}',now(),'{release}')", "AMBAR", 2)
    assert f"{servicio}={release}" in linea


def test_sin_release(tmp_path):
    _k129(tmp_path, "('api',now(),NULL),('daily',now(),NULL)", "NO MEDIDO", 2)


def test_null_entre_latidos_medidos(tmp_path):
    linea = _k129(tmp_path, f"('api',now(),'{C}'),('daily',now(),NULL)", "AMBAR", 2)
    assert "al_dia=1" in linea and "AMBAR daily=NULL" in linea


def test_antes_del_despliegue(tmp_path):
    _k129(tmp_path, "('api',now())", "NO MEDIDO", 2, con_columna=False)


def test_rancio_solo_se_cuenta(tmp_path):
    filas = f"('api',now(),'{C}'),('daily',now()-interval '2 hours','{ANTERIOR}')"
    linea = _k129(tmp_path, filas, "VERDE", 0, anterior=False)
    assert "al_dia=1 atras_a_proposito=0 rancios=1" in linea and "daily" not in linea


def test_rojo_prevalece_y_se_ven_ambos(tmp_path):
    filas = f"('daily',now(),'desconocido'),('ws',now(),'{ANTERIOR}')"
    linea = _k129(tmp_path, filas, "ROJO", 1, "restart")
    assert "AMBAR daily=desconocido" in linea and f"ROJO ws={ANTERIOR}" in linea


def test_entry_igual_que_el_desplegador():
    codigo = CHECKS / "K129-release.py"
    assert codigo.is_file()
    assert runpy.run_path(str(codigo))["ENTRY"] == _entradas_del_guion()
