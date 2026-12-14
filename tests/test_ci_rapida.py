"""El selector se ejecuta aislado sobre dos commits reales del repositorio de prueba."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
SELECTOR = RAIZ / "tools/ci/selecciona.py"
CI = RAIZ / ".github/workflows/ci.yml"


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def commit(repo, cambios):
    for nombre, texto in cambios.items():
        ruta = repo / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if texto is None:
            ruta.unlink()
        else:
            ruta.write_text(texto)
    git(repo, "add", ".")
    git(repo, "-c", "user.name=implementador", "-c", "user.email=implementador@localhost",
        "commit", "-qm", "cambio")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    commit(tmp_path, {
        "app/__init__.py": "",
        "app/db.py": "raise RuntimeError('no ejecutar')",
        "app/medio.py": "def lee():\n    from . import db",
        "tests/test_directo.py": "import app.db",
        "tests/test_indirecto.py": "from app.medio import lee",
        "tests/test_otro.py": "import math",
    })
    return tmp_path


def seleccion(repo, cambios):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, cambios)
    # El resultado pertenece a head aunque el checkout muestre otra cosa.
    (repo / "tests/test_directo.py").write_text("")
    return plan_para(repo, base, head)


def plan_para(repo, base, head):
    assert SELECTOR.is_file()
    salida = subprocess.check_output(
        [sys.executable, "-I", SELECTOR, "--base", base, "--head", head], cwd=repo, text=True
    )
    plan = dict(linea.split("=", 1) for linea in salida.splitlines())
    assert plan["motivo"]
    return plan


@pytest.mark.parametrize("base", ["HEAD", "base_inexistente"])
def test_diff_vacio_o_inaccesible(repo, base):
    assert plan_para(repo, base, "HEAD")["carril"] == "completo"


def test_cierre_directo_transitivo_y_ajeno(repo):
    plan = seleccion(repo, {"app/db.py": "x = 1"})
    assert plan["carril"] == "rapido" and plan["js"] == "no"
    assert plan["tests"].split() == ["tests/test_directo.py", "tests/test_indirecto.py"]


def test_prueba_tocada_y_cierre_entre_paquetes(repo):
    commit(repo, {
        "tests/test_util.py": "from tools import util",
        "tools/util.py": "from scripts.calculo import f",
        "scripts/calculo.py": "def f(): pass",
    })
    plan = seleccion(repo, {"scripts/calculo.py": "def f(): return 1",
                            "tests/test_otro.py": "pass", "tests/js/a.js": ""})
    assert plan["carril"] == "rapido" and plan["js"] == "si"
    assert plan["tests"].split() == ["tests/test_otro.py", "tests/test_util.py"]


def test_ayudantes_importados_sin_prefijo(repo):
    commit(repo, {
        "tests/test_medida.py": "import medida",
        "tests/medida.py": "import calculo",
        "scripts/calculo.py": "from tools.resumen import lee",
        "tools/resumen.py": "def lee(): pass",
    })
    plan = seleccion(repo, {"tools/resumen.py": "def lee(): return 1"})
    assert plan["carril"] == "rapido"
    assert plan["tests"].split() == ["tests/test_medida.py"]


@pytest.mark.parametrize("ruta", [
    "sql/schema.sql", "deploy/x", "harness/checks/x", "tests/conftest.py",
    "tests/sub/conftest.py", "conftest.py", "tools/ci/x.py", ".github/workflows/ci.yml",
    "scripts/cierre_imports.py", "pyproject.toml", "requirements.lock", "requirements-dev.txt",
    "config/x", "app/datos.json", "desconocido.py",
])
def test_disparadores(repo, ruta):
    plan = seleccion(repo, {ruta: ""})
    assert plan["carril"] == "completo" and plan["js"] == "si"


@pytest.mark.parametrize("cambios", [
    {"app/db.py": None}, {"app/db.py": "def ("}, {"tests/test_otro.py": "import app.ausente"},
])
def test_sin_resolver(repo, cambios):
    assert seleccion(repo, cambios)["carril"] == "completo"


@pytest.mark.parametrize(("ruta", "js", "docs"), [
    ("static/panel.js", "si", "no"), ("tests/js/a.js", "si", "no"),
    ("README.md", "no", "si"), ("docs/a.md", "no", "si"),
    ("entregas/a.md", "no", "si"), ("ARQUITECTURA/a.md", "no", "si"),
])
def test_sin_pytest(repo, ruta, js, docs):
    plan = seleccion(repo, {ruta: ""})
    assert plan["carril"] == "rapido" and plan["tests"] == ""
    assert plan["js"] == js and plan["docs"] == docs


@pytest.mark.parametrize(("sha", "carril", "js", "cantidad"), [
    ("ced235d3", "completo", "si", 0),
    ("e0a3609f", "completo", "si", 0),
    ("a18fcd3d", "completo", "si", 0),
    ("d6ac2790", "rapido", "si", 0),
    ("fd227163", "rapido", "no", 40),
    ("ec6d1784", "completo", "si", 0),  # PR 11, aparte de los cinco de main
])
def test_diffs_reales(sha, carril, js, cantidad):
    # El checkout superficial de CI carece de los padres. No traer historia ni ramas de PR.
    if subprocess.run(["git", "cat-file", "-e", sha + "^"], cwd=RAIZ).returncode:
        pytest.skip(f"sin historial de {sha}")
    plan = plan_para(RAIZ, sha + "^", sha)
    assert plan["carril"] == carril and plan["js"] == js
    assert len(plan["tests"].split()) == cantidad
    if sha == "ec6d1784":
        assert "sql/schema.sql" in git(RAIZ, "diff", "--name-only", sha + "^", sha).splitlines()
    if sha == "fd227163":
        assert "tests/test_libro_mapa.py" in plan["tests"].split()


def flujo():
    return yaml.load(CI.read_text(), Loader=yaml.BaseLoader)


def pasos():
    return {p["name"]: p for p in flujo()["jobs"]["lint-and-test"]["steps"]}


def test_nocturno_independiente():
    ci = flujo()
    assert ci["on"]["schedule"] == [{"cron": "0 11 * * *"}]
    assert ci["on"]["push"]["branches"] == ["main"]
    assert ci["concurrency"]["group"] == "ci-${{ github.event_name }}-${{ github.ref }}"


def test_rapido_no_marca_y_completo_corre_todo():
    p = pasos()
    marca = p["Arbol probado (pull_request)"]
    subir = p["Marca del arbol probado (pull_request)"]
    assert list(p.values())[-2:] == [marca, subir]
    assert "steps.alcance.outputs.pruebas == 'si'" in marca["if"]
    assert subir["if"] == "steps.arbolpr.outputs.arbol != ''"
    assert subir["with"]["name"] == "arbol-${{ steps.arbolpr.outputs.arbol }}"
    assert "steps.alcance.outputs.tests" in p["Pytest"]["env"]["TESTS"]
    assert 'read -r -a tests <<< "$TESTS"' in p["Pytest"]["run"]
    assert '"${tests[@]}"' in p["Pytest"]["run"]
    assert 'pytest -q -n "$(nproc)" --dist worksteal' in p["Pytest"]["run"]
    for nombre in ("Pytest", "Create disposable test database", "Fetch main for the reglamento history test"):
        assert "steps.alcance.outputs.tests != ''" in p[nombre]["if"]
        assert "steps.alcance.outputs.pruebas == 'si'" in p[nombre]["if"]
    assert "steps.alcance.outputs.js != 'no'" in p["JavaScript tests"]["if"]
    k15 = p["Checks del arnes (K15)"]["if"]
    assert "(steps.alcance.outputs.pruebas == 'si' || steps.alcance.outputs.docs == 'si')" in k15


@pytest.mark.parametrize(("evento", "forzar", "rc", "esperado"), [
    ("pull_request", "false", 0, "no"), ("pull_request", "false", 1, "si"),
    ("pull_request", "true", 0, "si"), ("push", "false", 0, "si"), ("schedule", "false", 0, "si"),
])
def test_alcance(tmp_path, evento, forzar, rc, esperado):
    ci = flujo()
    assert ci["on"]["pull_request"] == {"types": ["opened", "synchronize", "reopened", "labeled"]}
    paso = next(p for p in pasos().values() if p.get("id") == "alcance")
    assert paso["env"]["FORZAR"] == "${{ contains(github.event.pull_request.labels.*.name, 'ci-completa') }}"
    # Ejecuta solo el shell local con un selector doble que incluso al fallar imprime un plan rapido.
    salida = tmp_path / "salida"
    entorno = dict(os.environ, EVENTO=evento, FORZAR=forzar, BASE_SHA="abc", GITHUB_OUTPUT=str(salida))
    dobles = f"""git() {{ return 0; }}
python3() {{ printf 'carril=rapido\\ntests=tests/test_x.py\\njs=no\\ndocs=no\\n'; return {rc}; }}
"""
    subprocess.run(["bash", "-euc", dobles + paso["run"]], cwd=tmp_path, env=entorno, check=True)
    plan = dict(linea.split("=", 1) for linea in salida.read_text().splitlines())
    assert plan["pruebas"] == esperado
    if esperado == "si":
        assert not plan.get("tests") and plan.get("js") != "no"
    else:
        assert plan["tests"] == "tests/test_x.py" and plan["js"] == "no"
