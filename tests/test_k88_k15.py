"""K88 del PR medido sobre el arbol de main (gate de K15, .github/workflows/ci.yml «Checks del arnes (K15)»).
El gate corre los checks DEL PR con REPO=<arbol de main>. K88 cargaba rutas_del_codigo del generador de $REPO, que en main
aun no la tenia: NO MEDIDO en main y el job caia (CI 49425822622). Ahora el lector de rutas es el del propio check.
(a) el bloque de ci.yml, tal cual salvo el worktree de main: numerico, ningun NOMED, VERDE del PR >= VERDE de main.
(b) K88 de la rama sobre el arbol de main: VERDE o ROJO con su razon, nunca rc 2.
(c) si el lector del propio check falta, no tiene rutas_del_codigo o no compila: NO MEDIDO, aunque el de $REPO este bien.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K88-la-arquitectura-que-miente.sh"
CI = ROOT / ".github/workflows/ci.yml"
REF = "origin/main"

# Lo unico que se cambia del bloque de ci.yml: traer main y crear su worktree (red y git del runner) por un arbol dado.
TRAE_MAIN = re.compile(r"^git fetch --no-tags --depth=1 origin main.*?^trap [^\n]*\n", re.S | re.M)


def bloque_k15() -> str:
    lineas = CI.read_text().splitlines()
    i = next(n for n, x in enumerate(lineas) if x.strip() == "- name: Checks del arnes (K15)")
    i = next(n for n in range(i, len(lineas)) if lineas[n].strip() == "run: |") + 1
    sangria = len(lineas[i]) - len(lineas[i].lstrip())
    cuerpo = []
    for x in lineas[i:]:
        if x.strip() and len(x) - len(x.lstrip()) < sangria:
            break
        cuerpo.append(x)
    texto = textwrap.dedent("\n".join(cuerpo)) + "\n"
    texto, n = TRAE_MAIN.subn('base="$K15_BASE"\n', texto)
    assert n == 1, "ci.yml ya no trae main como esta prueba espera: revisala"
    # r5: el interprete de la CI es el .venv del runner; aqui, el de las pruebas (solo aporta dependencias)
    texto, n = re.subn(r'^VENV="\$GITHUB_WORKSPACE/\.venv/bin/python"$', 'VENV="$K15_VENV"', texto, flags=re.M)
    assert n == 1, "ci.yml ya no fija VENV como esta prueba espera: revisala"
    assert "contar()" in texto and "suelo=$(contar" in texto
    return texto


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


def test_a_el_gate_de_k15_mide_main_y_la_rama_sin_nomed(main_arbol: Path) -> None:
    env = {**os.environ, "GITHUB_WORKSPACE": str(ROOT), "K15_BASE": str(main_arbol), "K15_VENV": sys.executable}
    env.pop("K88_REPO", None)
    r = subprocess.run(["bash", "-c", bloque_k15()], capture_output=True, text=True, env=env, cwd=ROOT, timeout=3600)
    out = r.stdout + r.stderr
    assert "NOMED" not in out, out
    m = re.search(r"^VERDE: main=(\d+)  PR=(\d+)$", r.stdout, re.M)
    assert m, out
    suelo, verde = int(m[1]), int(m[2])
    assert suelo != 99 and verde != 99, out
    assert verde >= suelo, out
    assert r.returncode == 0, out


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
    # con sus datos: sin ellos el check ya seria NO MEDIDO por si solo y esta prueba no veria el defecto que guarda
    shutil.copytree(CHECK.parent / "K88-datos", chk.parent / "K88-datos")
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
