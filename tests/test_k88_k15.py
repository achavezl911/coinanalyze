"""K88 del PR medido sobre el arbol de main (gate de K15, .github/workflows/ci.yml «Checks del arnes (K15)»).
El gate corre los checks DEL PR con REPO=<arbol de main>. K88 cargaba rutas_del_codigo del generador de $REPO, que en main
aun no la tenia: NO MEDIDO en main y el job caia (CI 49425822622). Ahora el lector de rutas es el del propio check.
(a) el gate de ci.yml (scripts/ci_k15.sh mide, con su lista), sobre un main dado en vez de su worktree: numerico, ningun NOMED, VERDE del PR >= VERDE de main.
(b) K88 de la rama sobre el arbol de main: VERDE o ROJO con su razon, nunca rc 2.
(c) si el lector del propio check falta, no tiene rutas_del_codigo o no compila: NO MEDIDO, aunque el de $REPO este bien.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K88-la-arquitectura-que-miente.sh"
CI = ROOT / ".github/workflows/ci.yml"
REF = "origin/main"

GUION = ROOT / "scripts/ci_k15.sh"


def lista_k15() -> str:
    """La lista de checks del gate, leida de ci.yml (como harness/checks/K15-gate-control.bash)."""
    listas = re.findall(r'^ *CHECKS="(.*)"$', CI.read_text(), re.M)
    assert len(listas) == 1, "ci.yml ya no fija CHECKS como esta prueba espera: revisala"
    return listas[0]


@pytest.fixture(scope="module")
def main_arbol(tmp_path_factory) -> Path:
    git = ["git", "-C", str(ROOT)]
    if subprocess.run([*git, "rev-parse", "--verify", "--quiet", f"{REF}^{{commit}}"],
                      capture_output=True).returncode != 0:
        mensaje = f"sin {REF}: no hay arbol de main que medir"
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail(mensaje + " (en CI lo trae el paso 'Fetch main for the reglamento history test')")
        pytest.skip(mensaje)
    base = tmp_path_factory.mktemp("k15") / "main"
    base.mkdir()
    tar = subprocess.run([*git, "archive", "--format=tar", REF], capture_output=True, check=True, timeout=300).stdout
    subprocess.run(["tar", "-x", "-C", str(base)], input=tar, check=True, timeout=300)
    assert (base / "harness/checks/K88-la-arquitectura-que-miente.sh").exists()
    return base


def test_a_el_gate_de_k15_mide_main_y_la_rama_sin_nomed(main_arbol: Path, tmp_path: Path) -> None:
    # el interprete de la CI es el .venv del runner; aqui, el de las pruebas (solo aporta dependencias)
    env = {**os.environ, "CHECKS": lista_k15(), "K15_BASE": str(main_arbol), "K15_PR": str(ROOT), "K15_VENV": sys.executable,
           "RUNNER_TEMP": str(tmp_path), "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1"}
    suyo = tmp_path / "k15-1-1"  # lo que deja `lanza` antes de arrancar `mide`
    suyo.mkdir()
    (suyo / "inicio").write_text(Path("/proc/uptime").read_text().split(".")[0])
    (suyo / "sha").write_text("0" * 40)
    env.pop("K88_REPO", None)
    r = subprocess.run(["bash", str(GUION), "mide"], capture_output=True, text=True, env=env, cwd=ROOT, timeout=3600)
    out = r.stdout + r.stderr
    assert "NOMED" not in out, out
    m = re.search(r"^VERDE: main=(\d+)  PR=(\d+)$", r.stdout, re.M)
    assert m, out
    suelo, verde = int(m[1]), int(m[2])
    assert suelo != 99 and verde != 99, out
    assert verde >= suelo, out
    assert r.returncode == 0, out
    assert "\nrc=0\n" in (suyo / "resultado").read_text()


def test_b_k88_de_la_rama_sobre_main_es_veredicto(main_arbol: Path) -> None:
    env = {**os.environ, "REPO": str(main_arbol), "VENV_PY": sys.executable}
    env.pop("K88_REPO", None)
    r = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, env=env, timeout=3600)
    out = r.stdout + r.stderr
    assert r.returncode in (0, 1), out
    primera = out.splitlines()[0]
    assert not primera.startswith("NO MEDIDO"), out
    if r.returncode == 0:
        assert "describe las" in out, out
    else:
        assert len(primera) > 20, out  # el ROJO dice por que


@pytest.mark.parametrize("rompe", ["ausente", "sin_funcion", "sintaxis"])
def test_c_el_lector_del_check_roto_es_no_medido(tmp_path: Path, rompe: str) -> None:
    (tmp_path / "harness/checks").mkdir(parents=True)
    (tmp_path / "harness/bin").mkdir()
    chk = tmp_path / "harness/checks" / CHECK.name
    shutil.copy(CHECK, chk)
    lector = tmp_path / "harness/bin/arquitectura"
    fuente = (ROOT / "harness/bin/arquitectura").read_text()
    if rompe == "sin_funcion":
        assert "def rutas_del_codigo(" in fuente
        lector.write_text(fuente.replace("def rutas_del_codigo(", "def rutas_del_codigo_retirada("))
    elif rompe == "sintaxis":
        lector.write_text(fuente + "\ndef (:\n")
    # el arbol medido es el de la rama, con su generador sano: el lector roto del check no se suple con el de $REPO
    env = {**os.environ, "K88_REPO": str(ROOT)}
    r = subprocess.run(["bash", str(chk)], capture_output=True, text=True, env=env, timeout=600)
    out = r.stdout + r.stderr
    assert r.returncode == 2, out
    assert out.splitlines()[0].startswith("NO MEDIDO"), out
    assert "describe las" not in out, out
