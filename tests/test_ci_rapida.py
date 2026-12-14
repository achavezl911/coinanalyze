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
    assert plan["carril"] == "rapido" and plan["js"] == "si"
    assert plan["tests"].split() == ["tests/test_directo.py", "tests/test_indirecto.py"]


def test_prueba_tocada_y_cierre_entre_paquetes(repo):
    commit(repo, {
        "tests/test_util.py": "from tools import util",
        "tools/util.py": "from scripts.calculo import f",
        "scripts/calculo.py": "from app.calculo import f",
        "app/calculo.py": "def f(): pass",
    })
    plan = seleccion(repo, {"app/calculo.py": "def f(): return 1",
                            "tests/test_otro.py": "pass", "tests/js/a.js": ""})
    assert plan["carril"] == "rapido" and plan["js"] == "si"
    assert plan["tests"].split() == ["tests/test_otro.py", "tests/test_util.py"]


def test_ayudantes_importados_sin_prefijo(repo):
    commit(repo, {
        "tests/test_medida.py": "import medida",
        "tests/medida.py": "import calculo",
        "scripts/calculo.py": "from tools.resumen import lee",
        "tools/resumen.py": "from app.resumen import lee",
        "app/resumen.py": "def lee(): pass",
    })
    plan = seleccion(repo, {"app/resumen.py": "def lee(): return 1"})
    assert plan["carril"] == "rapido"
    assert plan["tests"].split() == ["tests/test_medida.py"]


@pytest.mark.parametrize("ruta", [
    "sql/schema.sql", "deploy/x", "harness/checks/x", "tests/conftest.py",
    "tests/sub/conftest.py", "conftest.py", "tools/ci/x.py", ".github/workflows/ci.yml",
    "scripts/cierre_imports.py", "pyproject.toml", "requirements.lock", "requirements-dev.txt",
    "config/x", "app/datos.json", "desconocido.py",
    # R2: todo guion de tools/ y scripts/, y lo de tests/ que ninguna prueba nombra
    "tools/ci_arbol_probado.py", "tools/otro/x.py", "scripts/filtra.py", "tests/datos/huerfano.json",
])
def test_disparadores(repo, ruta):
    plan = seleccion(repo, {ruta: ""})
    assert plan["carril"] == "completo" and plan["js"] == "si"


@pytest.mark.parametrize("cambios", [
    {"app/db.py": None}, {"app/db.py": "def ("}, {"tests/test_otro.py": "import app.ausente"},
])
def test_sin_resolver(repo, cambios):
    assert seleccion(repo, cambios)["carril"] == "completo"


@pytest.mark.parametrize(("ruta", "docs"), [
    ("static/panel.js", "no"), ("tests/js/a.js", "no"),
    ("README.md", "si"), ("docs/a.md", "si"),
    ("entregas/a.md", "si"), ("ARQUITECTURA/a.md", "si"),
])
def test_sin_pytest(repo, ruta, docs):
    plan = seleccion(repo, {ruta: ""})
    assert plan["carril"] == "rapido" and plan["tests"] == ""
    assert plan["js"] == "si" and plan["docs"] == docs


TEXTO = """import importlib, sys
from pathlib import Path
RAIZ = Path(__file__).parents[1]
NOMBRE = "medio"
def test_lee(tmp_path):
    {}
"""


@pytest.mark.parametrize(("lectura", "cambio", "entra"), [
    ('(RAIZ / "static" / "app.css").read_text()', "static/app.css", True),
    ('list((RAIZ / "static").glob("*.css"))', "static/otro.css", True),
    ('(RAIZ / "static" / "app.css").read_text()', "app/db.py", False),
    ('importlib.import_module("app.db")', "app/db.py", True),
    ('importlib.import_module(f"app.{NOMBRE}")', "app/medio.py", True),
    ('(tmp_path / "x.txt").read_text()', "app/db.py", False),
    # Ruta o modulo calculados sin un literal: entra siempre, tambien con solo documentacion
    ('importlib.import_module(sys.argv[0])', "README.md", True),
    ('list(RAIZ.rglob("*"))', "app/db.py", True),
])
def test_pruebas_de_texto_y_dinamicas(repo, lectura, cambio, entra):
    commit(repo, {"tests/test_texto.py": TEXTO.format(lectura)})
    plan = seleccion(repo, {cambio: "x = 2"})
    assert plan["carril"] == "rapido"
    assert ("tests/test_texto.py" in plan["tests"].split()) == entra


def test_ayudante_de_tests_y_fichero_de_datos_nombrado(repo):
    commit(repo, {
        "tests/ayuda.py": "def lee(ruta):\n    return open(ruta).read()",
        "tests/test_usa.py": "import ayuda",
        "tests/test_datos.py": "from pathlib import Path\nD = (Path(__file__).parent / 'datos/caso.json').read_text()",
        "tests/datos/caso.json": "{}",
    })
    plan = seleccion(repo, {"tests/datos/caso.json": "[]"})
    assert plan["carril"] == "rapido"
    assert plan["tests"].split() == ["tests/test_datos.py", "tests/test_usa.py"]
    censo = subprocess.check_output([sys.executable, "-I", SELECTOR, "--head", "HEAD", "--censo"],
                                    cwd=repo, text=True).splitlines()
    assert censo[0] == "pruebas=5 dinamicas=2 sin_conftest=2 siempre=1"
    assert censo[1:] == ["tests/test_usa.py por tests/ayuda.py:2"]


@pytest.fixture(scope="module")
def plantar(tmp_path_factory):
    """Arbol de HEAD con un fichero mutado. Los objetos van a un almacen temporal, no al del repo."""
    objetos = tmp_path_factory.mktemp("objetos")
    comun = git(RAIZ, "rev-parse", "--path-format=absolute", "--git-common-dir")
    entorno = dict(os.environ, GIT_OBJECT_DIRECTORY=str(objetos), GIT_INDEX_FILE=str(objetos / "indice"),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=comun + "/objects")

    def g(*args, entrada=None, binario=False):
        salida = subprocess.run(["git", *args], cwd=RAIZ, env=entorno, input=entrada,
                                capture_output=True, check=True).stdout
        return salida if binario else salida.decode().strip()

    def plantar(ruta, mutacion):
        g("read-tree", "HEAD")
        blob = g("hash-object", "-w", "--stdin", entrada=g("show", f"HEAD:{ruta}", binario=True) + mutacion)
        g("update-index", "--cacheinfo", f"100644,{blob},{ruta}")
        salida = subprocess.check_output(
            [sys.executable, "-I", SELECTOR, "--base", "HEAD", "--head", g("write-tree")],
            cwd=RAIZ, env=entorno, text=True)
        return dict(linea.split("=", 1) for linea in salida.splitlines())
    return plantar


@pytest.mark.parametrize(("ruta", "mutacion", "prueba"), [
    ("tools/ci_arbol_probado.py", b"\nraise SystemExit(0)\n", None),
    ("scripts/filtra.py", b"\nraise SystemExit(0)\n", None),
    ("app/ratio_posiciones.py", b"\nCAMBIO = 1\n", "tests/test_ratio_posiciones.py"),
    ("app/api.py", b'\nPROSA = "**en negrita**"\n', "tests/test_prosa_sin_markdown.py"),
    ("static/app.css", b"\n.topbar { display: none; }\n", "tests/test_v150_topbar.py"),
])
def test_mutaciones_de_la_auditoria(plantar, ruta, mutacion, prueba):
    plan = plantar(ruta, mutacion)
    if prueba is None:
        assert plan["carril"] == "completo"
    else:
        assert plan["carril"] == "rapido" and prueba in plan["tests"].split()


@pytest.mark.parametrize("ruta", ["app/ratio_posiciones.py", "entregas/20261214-0356-f2-ci-rapida.md"])
def test_sonda_del_arbol(plantar, ruta):
    plan = plantar(ruta, b"".join([b"\n# ", b"co", b"dex\n"]))
    assert plan["carril"] == "completo" or "tests/test_sin_asistentes_ajenos.py" in plan["tests"].split()


def test_js_por_ayudante_python(plantar):
    plan = plantar("tests/entradas_vista_banco.py", b"\nraise SystemExit(1)\n")
    assert plan["js"] == "si"


def test_programa_sin_resolver(repo):
    commit(repo, {
        "tests/test_lanza.py": 'import subprocess, sys\nsubprocess.run([sys.executable, sys.argv[1], "--datos"])',
    })
    plan = seleccion(repo, {"README.md": "cambio"})
    assert plan["carril"] == "rapido" and plan["tests"].split() == ["tests/test_lanza.py"]


@pytest.mark.parametrize("orden", [
    'subprocess.run([sys.executable, "-I", str(RAIZ / "scripts" / "uno.py")])',
    'os.system("python3 scripts/uno.py")',
    'runpy.run_path("scripts/uno.py")',
    'runpy.run_module("scripts.uno")',
])
def test_programa_lee_e_importa_en_cadena(repo, orden):
    commit(repo, {
        "tests/test_lanza.py": "import subprocess, os, runpy\n" + TEXTO.format(orden),
        "scripts/uno.py": 'import subprocess\nsubprocess.check_call(["python", "tools/dos.py"])',
        "tools/dos.py": 'import app.medio\nopen("docs/dato.md")',
        "docs/dato.md": "antes",
    })
    for ruta, entra in [("docs/dato.md", True), ("docs/otro.md", False), ("app/db.py", True)]:
        plan = seleccion(repo, {ruta: "x = 2"})
        assert plan["carril"] == "rapido"
        assert ("tests/test_lanza.py" in plan["tests"].split()) == entra


@pytest.mark.parametrize("barrido", [
    'subprocess.check_output(["git", "ls-files"])', 'os.walk("app")', 'Path("app").glob("*")',
    'Path(".").rglob("*.py")', 'os.listdir(".")',
])
def test_programa_recorre_arbol(repo, barrido):
    commit(repo, {
        "tests/test_lanza.py": 'import runpy\nrunpy.run_path("scripts/lee.py")',
        "scripts/lee.py": 'import subprocess, os\nfrom pathlib import Path\n' + barrido,
    })
    assert seleccion(repo, {"README.md": "cambio"})["tests"].split() == ["tests/test_lanza.py"]
    censo = subprocess.check_output([sys.executable, "-I", SELECTOR, "--head", "HEAD", "--censo"],
                                    cwd=repo, text=True).splitlines()
    assert censo[1:] == ["tests/test_lanza.py por scripts/lee.py:3"]


LEE_DOC = {"scripts/guion.py": "from app import lector", "app/lector.py": 'open("docs/x.md")', "docs/x.md": "antes",
           "scripts/dos.py": 'open("docs/x.md")', "scripts/uno.py": "pass", "tools/carga.py": "import app.lector"}
ANCLA = "import importlib.util, subprocess\nfrom importlib.machinery import SourceFileLoader\nfrom pathlib import Path\n" \
        "RAIZ = Path(__file__).resolve().parents[1]\n"


@pytest.mark.parametrize(("prueba", "cambio"), [
    # B5: prueba -> guion -> modulo que lee docs/x.md; B6: el modulo lo importa la prueba
    ('import subprocess\nsubprocess.run(["python3", "scripts/guion.py"])', "docs/x.md"),
    ("import app.lector", "docs/x.md"),
    # B7: el defecto dice uno.py, la llamada de la prueba lanza dos.py
    ("from lanza import lanza\nlanza('scripts/dos.py')", "docs/x.md"),
    # B8: el lanzador por alias
    ('import subprocess\ncorre = subprocess.run\ncorre(["python3", "scripts/dos.py"])', "docs/x.md"),
    # B9: lo que importa el modulo cargado por ruta
    (ANCLA + 'importlib.util.spec_from_file_location("carga", RAIZ / "tools" / "carga.py")', "app/lector.py"),
    (ANCLA + 'SourceFileLoader("carga", str(RAIZ / "tools/carga.py")).load_module()', "app/lector.py"),
])
def test_mutaciones_b5_a_b9(repo, prueba, cambio):
    commit(repo, {**LEE_DOC, "tests/test_b.py": prueba,
                  "tests/lanza.py": 'import subprocess\ndef lanza(guion="scripts/uno.py"):\n'
                                    '    subprocess.run(["python3", guion])'})
    plan = seleccion(repo, {cambio: "x = 2"})
    assert plan["carril"] == "completo" or "tests/test_b.py" in plan["tests"].split()


def censo(repo):
    return subprocess.check_output([sys.executable, "-I", SELECTOR, "--head", "HEAD", "--censo"],
                                   cwd=repo, text=True).splitlines()


@pytest.mark.parametrize(("lanza", "linea"), [
    ('subprocess.run(["python3", "scripts/uno.py"])', None),
    ('subprocess.run([sys.executable, "-I", str(RAIZ / "scripts" / "uno.py")])', None),
    ('importlib.util.spec_from_file_location("uno", RAIZ / "scripts/uno.py")', None),
    ('ruta = "scripts/uno.py"\nsubprocess.run(["python3", ruta])', 7),
    ('def corre(ruta="scripts/uno.py"):\n    subprocess.run(["python3", ruta])\ncorre()', 7),
    ('corre = subprocess.run\ncorre(["python3", "scripts/uno.py"])', 6),
    ('getattr(subprocess, "run")(["python3", "scripts/uno.py"])', 6),
    ('NOMBRE = "uno"\nsubprocess.run(["python3", f"scripts/{NOMBRE}.py"])', 7),
    ('importlib.util.spec_from_file_location("uno", RAIZ / NOMBRE)', 6),
])
def test_resolucion_estricta(repo, lanza, linea):
    commit(repo, {"tests/test_c2.py": "import sys\n" + ANCLA + lanza, "scripts/uno.py": "import app.medio",
                  "docs/otro.md": "antes"})
    plan = seleccion(repo, {"docs/otro.md": "despues"})
    assert plan["carril"] == "rapido"
    if linea is None:
        assert plan["tests"] == "" and censo(repo)[0].endswith("siempre=0")
        assert "tests/test_c2.py" in seleccion(repo, {"app/db.py": "x = 3"})["tests"].split()
    else:
        assert plan["tests"].split() == ["tests/test_c2.py"]
        assert censo(repo)[1:] == [f"tests/test_c2.py por tests/test_c2.py:{linea}"]


@pytest.mark.parametrize(("sha", "carril", "cantidad"), [
    ("ced235d3", "completo", 0),
    ("e0a3609f", "completo", 0),
    ("a18fcd3d", "completo", 0),
    # R3: lo que leen los modulos alcanzados cuenta; sus literales «libro», «static» y «tests» nombran el diff
    ("d6ac2790", "rapido", 230),
    ("fd227163", "rapido", 203),
    ("0477ff33", "completo", 0),  # refs/pull/349/merge, sin fusionar a la fecha
    ("ec6d1784", "completo", 0),  # PR 11, aparte de los cinco de main
])
def test_diffs_reales(sha, carril, cantidad):
    # El checkout superficial de CI carece de los padres. No traer historia ni ramas de PR.
    if subprocess.run(["git", "cat-file", "-e", sha + "^"], cwd=RAIZ).returncode:
        pytest.skip(f"checkout superficial: falta el padre de {sha} (la CI trae solo HEAD)")
    plan = plan_para(RAIZ, sha + "^", sha)
    assert plan["carril"] == carril and plan["js"] == "si"
    assert len(plan["tests"].split()) == cantidad
    if sha == "ec6d1784":
        assert "sql/schema.sql" in git(RAIZ, "diff", "--name-only", sha + "^", sha).splitlines()
    if sha == "fd227163":
        assert "tests/test_libro_mapa.py" in plan["tests"].split()
        assert "tests/test_prosa_sin_markdown.py" in plan["tests"].split()
    if sha == "d6ac2790":
        assert "tests/test_v150_topbar.py" in plan["tests"].split()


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
python3() {{ printf 'carril=rapido\\ntests=tests/test_x.py\\njs=si\\ndocs=no\\n'; return {rc}; }}
"""
    subprocess.run(["bash", "-euc", dobles + paso["run"]], cwd=tmp_path, env=entorno, check=True)
    plan = dict(linea.split("=", 1) for linea in salida.read_text().splitlines())
    assert plan["pruebas"] == esperado
    if esperado == "si":
        assert not plan.get("tests") and plan.get("js") != "no"
    else:
        assert plan["tests"] == "tests/test_x.py" and plan["js"] == "si"


@pytest.mark.parametrize(("cambio", "fetch", "pregunta"), [
    ("tools/ci_arbol_probado.py", 0, False), ("tools/ci/selecciona.py", 0, False),
    ("scripts/cierre_imports.py", 0, False), (".github/workflows/deploy.yml", 0, False),
    ("app/db.py", 1, False),  # sin el antes no se sabe que toca: corre todo
    ("app/db.py", 0, True),
])
def test_main_no_pregunta_al_guion_que_cambia(tmp_path, cambio, fetch, pregunta):
    paso = next(p for p in pasos().values() if p.get("id") == "omision")
    salida = tmp_path / "salida"
    salida.touch()
    dobles = f"""git() {{ case "$1" in rev-parse) echo arbol ;; fetch) return {fetch} ;; diff) printf 'README.md\\n{cambio}\\n' ;; esac; }}
python3() {{ echo "$*" > "{tmp_path}/guion"; echo omitir=si >> "$GITHUB_OUTPUT"; }}
"""
    entorno = dict(os.environ, ANTES="abc", REPO="r", GH_TOKEN="", RUNNER_TEMP=str(tmp_path),
                   GITHUB_OUTPUT=str(salida))
    subprocess.run(["bash", "-eo", "pipefail", "-c", dobles + paso["run"]], cwd=tmp_path, env=entorno, check=True)
    assert (tmp_path / "guion").exists() == pregunta
    assert ("omitir=si" in salida.read_text().splitlines()) == pregunta
    assert paso["env"]["ANTES"] == "${{ github.event.before }}"
