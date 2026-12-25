"""OJO2-6..10 · K98 (un disco lleno es verde si no se pudo leer su suelo), K80 (servir el doble cuadra «dentro del 5 %»), K19 (la cola que
no se pudo preguntar esta vacia), el gate de la CI (cuenta verdes y no cuales) y K134 (un ternario que da 0 no lo ve)."""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta

from banco_ojo2 import RAIZ, arnes, canal, corre, ejecutable

G = 1 << 30


# ---- K98
def _k98(tmp, libres_140, respaldos):
    ls = (0, respaldos) if respaldos else (0, "")
    arnes(tmp, prod=canal(tmp, "prod", [("predeploy-", *ls)]))
    return corre(tmp, "K98-el-disco-que-nadie-mira.sh", K98_DF_143=f"{100 * G} {40 * G} {60 * G} 40% /dev/x", K98_SUELO_143=str(5 * G),
                 K98_DF_140=f"{100 * G} {100 * G - libres_140} {libres_140} 100% /dev/mapper/pve-x")


def test_control_k98_140_sin_sitio_para_su_respaldo_es_rojo(tmp_path):
    rc, sale = _k98(tmp_path, 4096, f"{2 * G}\n")
    assert rc == 1 and "140 / tiene" in sale, sale


def test_k98_140_lleno_no_es_verde_porque_no_haya_respaldo_que_medir(tmp_path):
    rc, sale = _k98(tmp_path, 4096, "")
    assert rc != 0, f"140 con 4096 B libres de 100 G y K98 dice rc={rc}: {sale[:230]}"


# ---- K80
def _k80(tmp, factor):
    simbolos = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
    sql = canal(tmp, "prodsql", [
        ("count(DISTINCT exchange)", 0, "2|500000\n"), ("WITH fin AS", 0, "99.8|7.0|CUBRE|1000000|1002000\n"),
        ("SUM(notional_usd)", 0, "200000.00\n")])
    m = [{"window": w, "long_liq": 150000.0 * factor, "short_liq": 50000.0 * factor, "venues": ["binance", "bybit"]} for w in ("30m", "1h", "4h")]
    arnes(tmp, prodsql=sql, api=canal(tmp, "api", [(s, 0, json.dumps({"matrix": m})) for s in simbolos]))
    return corre(tmp, "K80-la-matriz-cambia-de-universo.sh")


def test_control_k80_la_matriz_que_sirve_la_mitad_es_roja(tmp_path):
    rc, sale = _k80(tmp_path, 0.5)
    assert rc == 1 and "falta 50.0 %" in sale, sale[:300]


def test_k80_la_matriz_que_sirve_el_doble_no_cuadra_dentro_del_5(tmp_path):
    rc, sale = _k80(tmp_path, 2.0)
    assert rc == 1, f"la matriz sirve 400.000 USD donde hubo 200.000 y K80 dice rc={rc}: {sale[:130]}"


# ---- K19
def _k19(tmp, cola):
    arnes(tmp)
    ya = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"
    d = tmp / "path"
    ejecutable(d / "ps", "#!/bin/sh\necho '1 ? 00:00 Runner.Listener'\n")
    ejecutable(d / "systemctl", '#!/bin/sh\n[ "$1" = is-active ] && echo active || echo 0\n')
    ejecutable(d / "gh", canal(tmp, "gh", [("--workflow=ci.yml", 0, f"success {ya} 123\n"), ("artifacts", 0, ""), ("--limit 20", *cola)]))
    return corre(tmp, "K19-ci-vivo.sh", PATH=f"{d}:{os.environ['PATH']}", K19_REG=str(tmp / "k19.tsv"))


def test_control_k19_un_run_tres_horas_en_cola_es_rojo(tmp_path):
    rc, sale = _k19(tmp_path, (0, f"9 {datetime.now(UTC) - timedelta(hours=3):%Y-%m-%dT%H:%M:%SZ} CI\n"))
    assert rc == 1 and "en cola sin arrancar" in sale, sale


def test_k19_si_no_se_pudo_preguntar_por_la_cola_no_puede_decir_que_no_hay_nadie(tmp_path):
    rc, sale = _k19(tmp_path, (1, "HTTP 502: Bad Gateway\n"))
    assert rc == 2, f"gh no contesto por la cola y K19 dice rc={rc}: {sale[-120:]}"


# ---- el gate «Checks del arnes (K15)» de ci.yml, tal cual
def _gate(tmp, main, pr):
    texto = (RAIZ / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    paso = texto.split("- name: Checks del arnes (K15)")[1].split("run: |\n")[1].split("\n      - name:")[0]
    guion = "\n".join(x[10:] for x in paso.splitlines() if x[:10].isspace())  # sin el comentario del paso siguiente
    checks = re.search(r'CHECKS="([^"]+)"', guion)[1].split()

    def git(d, *a):
        subprocess.run(["git", "-C", str(d), "-c", "user.name=x", "-c", "user.email=x@x", *a], check=True, capture_output=True)
    ws, origen = tmp / "ws", tmp / "origen.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origen)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(ws)], check=True)
    for c in checks:
        n = c.split("/")[-1][:4].rstrip("-")
        ejecutable(ws / c, f'#!/bin/bash\nexit "$(cat "$REPO/rc-{n}")"\n')
        (ws / f"rc-{n}").write_text(str(main.get(n, 0)))
    git(ws, "add", "-A")
    git(ws, "commit", "-qm", "main")
    git(ws, "remote", "add", "origin", str(origen))
    git(ws, "push", "-q", "origin", "main")
    for n, v in pr.items():
        (ws / f"rc-{n}").write_text(str(v))
    r = subprocess.run(["bash", "-c", guion], cwd=ws, env={**os.environ, "GITHUB_WORKSPACE": str(ws), "TMPDIR": str(tmp)}, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def test_control_el_gate_para_un_pr_que_rompe_un_check(tmp_path):
    rc, sale = _gate(tmp_path, {}, {"K134": 1})
    assert rc == 1 and "los VERDE bajan de 4 (main) a 3 (PR)" in sale, sale


def test_el_gate_para_un_pr_que_arregla_uno_y_rompe_otro(tmp_path):
    rc, sale = _gate(tmp_path, {"K132": 1}, {"K132": 0, "K134": 1})
    assert rc == 1, f"el PR pone K134 en ROJO y el gate sale rc={rc}: {[x for x in sale.splitlines() if x.startswith('VERDE:')]}"


# ---- K134
def _k134(tmp, linea):
    arbol = tmp / "arbol"
    for c in ("app", "sql"):
        shutil.copytree(RAIZ / c, arbol / c, ignore=shutil.ignore_patterns("__pycache__"))
    (arbol / "tests").mkdir()
    for f in ("saltadas_lista.py", "saltadas-permitidas.tsv"):
        shutil.copy(RAIZ / "tests" / f, arbol / "tests")
    (arbol / "app/nuevo.py").write_text(f"def f(x):\n    return {linea}\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", str(RAIZ / "harness/checks/K134-ausentes.py")], env={**os.environ, "K134_REPO": str(arbol)},
                       capture_output=True, text=True)
    return r.returncode, r.stdout


def test_control_k134_un_or_cero_nuevo_es_rojo(tmp_path):
    rc, sale = _k134(tmp_path, "x or 0.0")
    assert rc == 1 and "app/nuevo.py" in sale, sale[:300]


def test_k134_el_mismo_cero_escrito_con_un_ternario_tambien(tmp_path):
    rc, sale = _k134(tmp_path, "0.0 if x is None else x")
    assert rc == 1, f"un sitio nuevo que convierte None en 0.0 y K134 dice rc={rc}: {sale[:120]}"
