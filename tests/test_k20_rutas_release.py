"""K20 barre las rutas que SIRVE el release de 140: tambien las que app/api.py monta con include_router.
Con el grep de «^@app.(get|post)» sobre app/api.py, las 29 rutas movidas a app/rutas/ (PR 25) quedaban fuera del
barrido de 5xx en silencio («sin desplegar», no fallo). Se corta de harness/checks/K20-cincoxx.sh el trozo que
calcula RUTAS_PROD (de «RUTAS_PROD=» a su guarda «[ -n "${RUTAS_PROD...») y se corre con un bin/prod de mentira
que ejecuta la orden en local sobre un release falso.
(a) release = esta rama (api.py + app/rutas/): los caminos son los GET/POST que la app monta (rutas_montadas: esta
    FastAPI no copia a app.routes las de un include_router), y K20-rutas.py da los mismos pares (metodo, camino);
    (b) release = origin/main: los de su app; (c) app/rutas/ ilegible o bin/prod sin canal: NO MEDIDO (rc 2).
(d) R2 y (e) R3: una forma de montar rutas que no se sigue (tambien router.get("/x")(f) sin decorar) es NO MEDIDO.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from contrato_rutas import rutas_montadas  # noqa: E402

CHECKS = ROOT / "harness/checks"
K20 = CHECKS / "K20-cincoxx.sh"
ENUMERA = CHECKS / "K20-rutas.py"
RELEASE = "/opt/coinalyze/current"

PROD_FALSO = """#!/bin/sh
cmd=$(printf '%s' "$*" | sed "s#/opt/coinalyze/current#$K20_FALSO#g")
sh -c "$cmd" 2>&1
"""
PROD_SIN_CANAL = """#!/bin/sh
echo "ssh: connect to host 10.0.0.1 port 22: Connection refused"
"""

PARES_DE_APP = """
import json
from contrato_rutas import rutas_montadas
from app.api import app
print(json.dumps(sorted([m, c] for c, r in rutas_montadas(app) for m in (getattr(r, "methods", None) or set()) & {"GET", "POST"})))
"""


def pares(app) -> set[tuple[str, str]]:
    """(metodo, camino) GET/POST que la app sirve de verdad: esta FastAPI no copia a app.routes las de un include_router."""
    return {(m, c) for c, r in rutas_montadas(app) for m in (getattr(r, "methods", None) or set()) & {"GET", "POST"}}


def bloque() -> str:
    lineas = K20.read_text(encoding="utf-8").splitlines()
    i = next(n for n, x in enumerate(lineas) if x.startswith("RUTAS_PROD="))
    j = next(n for n in range(i, len(lineas)) if lineas[n].startswith('[ -n "${RUTAS_PROD'))
    return "\n".join(lineas[i:j + 1]) + "\n"


def harness_falso(tmp: Path, prod: str) -> Path:
    b = tmp / "harness"
    (b / "bin").mkdir(parents=True)
    (b / "bin/prod").write_text(prod)
    os.chmod(b / "bin/prod", 0o755)
    return b


def release(tmp: Path, origen: Path) -> Path:
    r = tmp / "release"
    shutil.copytree(origen / "app", r / "app", ignore=shutil.ignore_patterns("__pycache__"))
    return r


def rutas_prod(b: Path, rel: Path) -> subprocess.CompletedProcess:
    guion = f'set -uo pipefail\nB="{b}"\nPY="{sys.executable}"\nK20_DIR="{CHECKS}"\n{bloque()}printf "%s\\n" "$RUTAS_PROD"\n'
    env = {**os.environ, "K20_FALSO": str(rel)}
    return subprocess.run(["bash", "-c", guion], capture_output=True, text=True, env=env, timeout=300)


def enumera(b: Path, rel: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENUMERA), str(b / "bin/prod"), RELEASE], capture_output=True,
                          text=True, env={**os.environ, "K20_FALSO": str(rel)}, timeout=300)


def test_a_release_con_app_rutas_da_las_rutas_de_la_app(tmp_path: Path) -> None:
    from app.api import app

    esperado = pares(app)
    assert (ROOT / "app/rutas").is_dir() and len(esperado) > 100
    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, ROOT)
    r = rutas_prod(b, rel)
    assert r.returncode == 0, r.stdout + r.stderr
    caminos = set(r.stdout.split())
    faltan = {c for _, c in esperado} - caminos
    assert not faltan, f"faltan {len(faltan)}: {sorted(faltan)}"
    assert caminos == {c for _, c in esperado}
    e = enumera(b, rel)
    assert e.returncode == 0, e.stdout
    assert {tuple(x.split(" ", 1)) for x in e.stdout.splitlines()} == esperado


def test_b_release_de_main_da_las_rutas_de_main(tmp_path: Path) -> None:
    git = ["git", "-C", str(ROOT)]
    if subprocess.run([*git, "rev-parse", "--verify", "--quiet", "origin/main^{commit}"],
                      capture_output=True).returncode != 0:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("sin origin/main (en CI lo trae el paso 'Fetch main for the reglamento history test')")
        pytest.skip("sin origin/main")
    main = tmp_path / "main"
    main.mkdir()
    tar = subprocess.run([*git, "archive", "--format=tar", "origin/main", "app", "static"], capture_output=True, check=True,
                         timeout=300).stdout
    subprocess.run(["tar", "-x", "-C", str(main)], input=tar, check=True, timeout=300)
    p = subprocess.run([sys.executable, "-c", PARES_DE_APP], cwd=main, capture_output=True, text=True, timeout=300,
                       env={**os.environ, "PYTHONPATH": f"{main}:{ROOT / 'tools'}"})
    assert p.returncode == 0, p.stderr[-2000:]
    esperado = {tuple(x) for x in json.loads(p.stdout.splitlines()[-1])}
    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, main)
    r = rutas_prod(b, rel)
    assert r.returncode == 0, r.stdout + r.stderr
    assert set(r.stdout.split()) == {c for _, c in esperado}
    e = enumera(b, rel)
    assert e.returncode == 0, e.stdout
    assert {tuple(x.split(" ", 1)) for x in e.stdout.splitlines()} == esperado


@pytest.mark.parametrize("rompe", ["rutas_ilegible", "sin_canal"])
def test_c_sin_poder_leer_es_no_medido(tmp_path: Path, rompe: str) -> None:
    b = harness_falso(tmp_path, PROD_SIN_CANAL if rompe == "sin_canal" else PROD_FALSO)
    rel = release(tmp_path, ROOT)
    if rompe == "rutas_ilegible":
        os.chmod(rel / "app/rutas", 0)
    try:
        r = rutas_prod(b, rel)
        e = enumera(b, rel)
    finally:
        os.chmod(rel / "app/rutas", 0o755)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stdout.startswith("NO MEDIDO"), r.stdout
    assert e.returncode == 2 and e.stdout.startswith("NO MEDIDO"), e.stdout
    if rompe == "rutas_ilegible":
        assert "app/rutas/" in r.stdout, r.stdout


X_PY = """from fastapi import APIRouter

router = APIRouter()
otro = APIRouter()


@router.get("/api/x")
def x() -> dict:
    return {}
"""
MONTA_X = "\nfrom app.rutas import x as rutas_x  # noqa: E402\napp.include_router(rutas_x.router)\n"


@pytest.mark.parametrize(("fichero", "forma"), [
    ("app/rutas/x.py", "router.include_router(otro)"),
    ("app/rutas/x.py", 'router.add_api_route("/api/x2", x, methods=["GET"])'),
    ("app/rutas/x.py", 'router.mount("/sub", otro)'),
    ("app/api.py", 'app.add_api_route("/api/y", lambda: {}, methods=["GET"])'),
    ("app/api.py", 'app.mount("/sub", FastAPI())'),
    ("app/api.py", "app.router.routes.append(rutas_x.router.routes[0])"),
    ("app/api.py", '@app.router.get("/api/z")\ndef z() -> dict:\n    return {}'),
])
def test_d_forma_de_montar_que_no_sigue_es_no_medido(tmp_path: Path, fichero: str, forma: str) -> None:
    """R2 (c): una forma de montar rutas que K20-rutas.py no sigue es NO MEDIDO con fichero:linea, nunca menos rutas."""
    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, ROOT)
    (rel / "app/rutas/x.py").write_text(X_PY, encoding="utf-8")
    with (rel / "app/api.py").open("a", encoding="utf-8") as f:
        f.write(MONTA_X)
    antes = enumera(b, rel)
    assert antes.returncode == 0 and "GET /api/x" in antes.stdout.splitlines(), antes.stdout  # x.py montado, legible
    destino = rel / fichero
    linea = len(destino.read_text(encoding="utf-8").splitlines()) + 1
    with destino.open("a", encoding="utf-8") as f:
        f.write(forma + "\n")
    e, r = enumera(b, rel), rutas_prod(b, rel)
    assert e.returncode == 2 and e.stdout.startswith(f"NO MEDIDO: {fichero}:{linea}: "), e.stdout
    assert r.returncode == 2 and f"{fichero}:{linea}: " in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize(("fichero", "forma", "camino"), [
    ("app/rutas/x.py", 'router.get("/api/x3")(x)', "/api/x3"),
    ("app/api.py", 'app.get("/api/y3")(lambda: {})', "/api/y3"),
    ("app/rutas/x.py", 'getattr(router, "get")("/api/x4")(x)', "/api/x4"),
])
def test_e_llamada_sin_decorar_es_no_medido(tmp_path: Path, fichero: str, forma: str, camino: str) -> None:
    """R3 (c): get/post/... llamado sobre app o un router sin decorar (tambien por getattr) monta una ruta que
    decoradas() no ve: NO MEDIDO con fichero:linea. Con el lector de R2, rc 0 y `camino` fuera: una ruta de menos."""
    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, ROOT)
    (rel / "app/rutas/x.py").write_text(X_PY, encoding="utf-8")
    with (rel / "app/api.py").open("a", encoding="utf-8") as f:
        f.write(MONTA_X)
    antes = enumera(b, rel)
    assert antes.returncode == 0 and "GET /api/x" in antes.stdout.splitlines(), antes.stdout
    destino = rel / fichero
    linea = len(destino.read_text(encoding="utf-8").splitlines()) + 1
    with destino.open("a", encoding="utf-8") as f:
        f.write(forma + "\n")
    e, r = enumera(b, rel), rutas_prod(b, rel)
    n, n_antes = len(e.stdout.splitlines()), len(antes.stdout.splitlines())
    assert e.returncode == 2 and e.stdout.startswith(f"NO MEDIDO: {fichero}:{linea}: "), (
        f"rc {e.returncode}, {n} rutas (antes {n_antes}), {camino} {'dentro' if camino in e.stdout else 'fuera'}")
    assert r.returncode == 2 and f"{fichero}:{linea}: " in r.stdout, r.stdout + r.stderr
