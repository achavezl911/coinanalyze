"""K135 sobre el registro de la rama y sobre árboles plantados: cada forma de perder la prueba de un hallazgo es ROJO."""

import os
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K135-el-hallazgo-con-su-prueba.sh"
COLUMNAS = ["id", "severidad", "estado", "tarea", "entrega", "prueba", "hallazgo", "motivo"]
ZONAS = {"Z1": 21, "Z2": 24, "Z3": 27, "Z4": 25, "Z5": 30}
TODOS = [f"{z}-{n:02d}" for z, k in ZONAS.items() for n in range(1, k + 1)]

BUENA = '''import os

import pytest

np = pytest.importorskip("numpy")


@pytest.fixture
def base():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    return 1


def test_uno():
    assert 1


async def test_con_base(base):
    assert base


class TestCaja:
    def test_dentro(self):
        assert 1
'''


def _k135(arbol=None):
    env = {k: v for k, v in os.environ.items() if k not in ("K135_REPO", "REPO")}
    if arbol is not None:
        env["K135_REPO"] = str(arbol)
    r = subprocess.run(["sh", str(CHECK)], env=env, capture_output=True, text=True, timeout=60)
    assert r.stdout, r.stderr
    return r.returncode, r.stdout


@pytest.fixture
def arbol(tmp_path):
    """Un árbol pequeño con las 127 filas, todas cerradas con la misma prueba buena."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text('dependencies = [\n  "numpy==2.5.4",\n]\n')
    (tmp_path / "tests/test_a.py").write_text(BUENA)
    _registro(tmp_path)
    return tmp_path


def _registro(arbol, cambia=None, quita=(), anade=()):
    """Escribe el registro. `cambia` = {id: {columna: valor}}; `anade` = líneas enteras."""
    filas = []
    for i in TODOS:
        f = dict(zip(COLUMNAS, [i, "MEDIA", "cerrado", "L1", "#1", "test_a.py::test_uno", "Un hallazgo.", "-"], strict=True))
        f.update((cambia or {}).get(i, {}))
        if i not in quita:
            filas.append("\t".join(f[c] for c in COLUMNAS))
    (arbol / "docs/HALLAZGOS.tsv").write_text("# nota\n" + "\n".join(["\t".join(COLUMNAS), *filas, *anade]) + "\n")


def _rojo(arbol, *trozos):
    rc, salida = _k135(arbol)
    assert rc == 1 and salida.startswith("ROJO"), salida
    for t in trozos:
        assert t in salida, salida


def _verde(arbol):
    rc, salida = _k135(arbol)
    assert rc == 0 and salida.startswith("VERDE"), salida


def test_el_registro_de_la_rama_es_verde():
    rc, salida = _k135()
    assert rc == 0, salida


def test_el_arbol_plantado_es_verde(arbol):
    _verde(arbol)


@pytest.mark.parametrize("prueba", ["test_a.py::test_con_base", "test_a.py::TestCaja::test_dentro",
                                    "test_a.py::test_uno test_a.py::test_con_base"])
def test_formas_admitidas(arbol, prueba):
    _registro(arbol, {"Z1-01": {"prueba": prueba}})
    _verde(arbol)


@pytest.mark.parametrize("prueba, dice", [
    ("test_a.py::test_dos", "el fichero no tiene esa prueba"),
    ("test_b.py::test_uno", "no existe tests/test_b.py"),
    ("test_a.py", "no es fichero.py::funcion"),
    ("test_a.py::base", "no es fichero.py::funcion"),
    ("test_a.py::test_dentro", "el fichero no tiene esa prueba"),
    ("test_a.py::test_uno test_a.py::test_dos", "test_dos: el fichero no tiene esa prueba"),
    ("-", "cerrado sin prueba"),
    ("", "cerrado sin prueba"),
])
def test_la_prueba_nombrada_tiene_que_existir(arbol, prueba, dice):
    _registro(arbol, {"Z3-27": {"prueba": prueba}})
    _rojo(arbol, "ROJO: 1 fallos", f"Z3-27: {dice}" if prueba in ("-", "") else dice)


def test_renombrar_o_borrar_la_prueba_lo_enciende(arbol):
    (arbol / "tests/test_a.py").write_text(BUENA.replace("def test_uno", "def test_otra"))
    _rojo(arbol, "ROJO: 127 fallos", "Z5-30: test_a.py::test_uno: el fichero no tiene esa prueba")


@pytest.mark.parametrize("antes, despues, dice", [
    ("def test_uno", "@pytest.mark.skip(reason='luego')\ndef test_uno", "lleva la marca skip"),
    ("def test_uno", "@pytest.mark.skipif(True, reason='x')\ndef test_uno", "lleva la marca skipif"),
    ("def test_uno", "@pytest.mark.xfail\ndef test_uno", "lleva la marca xfail"),
    ("def test_uno()", "@pytest.mark.parametrize('x', [pytest.param(1, marks=pytest.mark.skip)])\ndef test_uno(x)",
     "lleva la marca skip"),
    ("import pytest\n", "import pytest\n\npytestmark = [pytest.mark.skip]\n", "lleva la marca skip"),
    ("def test_uno():\n", "def test_uno():\n    pytest.skip('hoy no')\n", "puede saltarse (skip en la linea"),
    ("def test_uno():\n", "def test_uno():\n    pytest.xfail('hoy no')\n", "puede saltarse (xfail"),
    ("def test_uno():\n", "def _pide():\n    pytest.skip('falta algo')\n\n\ndef test_uno():\n    _pide()\n",
     "puede saltarse (skip"),
    ("def test_uno()", "@pytest.fixture\ndef dato():\n    pytest.skip('falta algo')\n\n\ndef test_uno(dato)",
     "puede saltarse (skip"),
    ('importorskip("numpy")', 'importorskip("no_declarado")', "puede saltarse (importorskip"),
    ("np = ", "if os.name:\n    pytest.skip('todo el fichero', allow_module_level=True)\nnp = ", "puede saltarse (skip"),
])
def test_una_prueba_que_se_salta_no_guarda_nada(arbol, antes, despues, dice):
    assert antes in BUENA
    (arbol / "tests/test_a.py").write_text(BUENA.replace(antes, despues, 1))
    _rojo(arbol, "Z1-01: test_a.py::test_uno", dice)


@pytest.mark.parametrize("condicion, admitida", [
    ("not os.getenv('TEST_DATABASE_URL')", True), ("not os.environ.get('TEST_DATABASE_URL')", True),
    ("os.getenv('TEST_DATABASE_URL')", False), ("not os.getenv('TEST_DATABASE_URL') or os.name", False),
    ("not os.getenv('OTRA')", False), ("True", False)])
def test_el_skipif_de_la_base_de_pruebas_y_ninguno_mas(arbol, condicion, admitida):
    marca = f"import pytest\n\npytestmark = pytest.mark.skipif({condicion}, reason='TEST_DATABASE_URL')\n"
    (arbol / "tests/test_a.py").write_text(BUENA.replace("import pytest\n", marca, 1))
    if admitida:
        _verde(arbol)
    else:
        _rojo(arbol, "ROJO: 127 fallos", "lleva la marca skipif")


def test_lo_que_salta_otra_prueba_del_fichero_no_cuenta(arbol):
    (arbol / "tests/test_a.py").write_text(BUENA + "\n\ndef test_otra():\n    pytest.skip('hoy no')\n")
    _verde(arbol)


def test_el_salto_de_una_fixture_de_conftest_tambien_se_ve(arbol):
    (arbol / "tests/conftest.py").write_text(
        "import pytest\n\n\n@pytest.fixture\ndef venue():\n    pytest.skip('sin red')\n")
    _verde(arbol)
    (arbol / "tests/test_a.py").write_text(BUENA.replace("def test_uno()", "def test_uno(venue)"))
    _rojo(arbol, "puede saltarse (skip")


@pytest.mark.parametrize("linea", ["tests/test_a.py::test_uno\tmotivo\t2027-03-31", "tests/test_a.py::test_uno[1]\tm\tf",
                                   "tests/test_a.py\tmotivo\t2027-03-31"])
def test_una_prueba_en_la_lista_de_saltadas_no_vale(arbol, linea):
    (arbol / "tests/saltadas-permitidas.tsv").write_text(linea + "\n")
    _rojo(arbol, "Z1-01: test_a.py::test_uno: esta en tests/saltadas-permitidas.tsv")
    (arbol / "tests/saltadas-permitidas.tsv").write_text("tests/test_a.py::test_una_mas\tmotivo\t2027-03-31\n")
    _verde(arbol)


@pytest.mark.parametrize("cambio, dice", [
    ({"tarea": "-"}, "cerrado sin tarea"),
    ({"entrega": "-"}, "cerrado sin PR ni tren"),
    ({"entrega": "pronto"}, "cerrado sin PR ni tren"),
    ({"severidad": "-"}, "severidad"),
    ({"severidad": "alta"}, "severidad"),
    ({"hallazgo": "-"}, "no dice cual es el hallazgo"),
    ({"estado": "hecho"}, "estado «hecho»"),
    ({"estado": "abierto", "prueba": "-"}, "abierto sin motivo"),
    ({"estado": "descartado", "prueba": "-"}, "descartado sin motivo"),
])
def test_cada_estado_pide_lo_suyo(arbol, cambio, dice):
    _registro(arbol, {"Z2-10": cambio})
    _rojo(arbol, "ROJO: 1 fallos", "Z2-10: " + dice)


def test_abierto_y_descartado_con_motivo(arbol):
    suelto = {"prueba": "-", "entrega": "-", "motivo": "Decisión del operador."}
    _registro(arbol, {"Z1-03": {"estado": "abierto", **suelto}, "Z1-05": {"estado": "descartado", **suelto}})
    _verde(arbol)


@pytest.mark.parametrize("quien", ["Z1-01", "Z1-21", "Z2-24", "Z3-27", "Z4-25", "Z5-30"])
def test_no_puede_faltar_ninguno(arbol, quien):
    _registro(arbol, quita=[quien])
    _rojo(arbol, f"sin linea en el registro: {quien}")


def test_repetido_columnas_e_id(arbol):
    buena = "dueno-1\t-\tcerrado\tL7\t#365\ttest_a.py::test_uno\tUno.\t-"
    _registro(arbol, anade=[buena])
    _verde(arbol)
    _registro(arbol, anade=[buena, buena])
    _rojo(arbol, "dueno-1: repetido (2 lineas)")
    _registro(arbol, anade=[buena + "\tde mas"])
    _rojo(arbol, "9 columnas, se esperan 8")
    _registro(arbol, anade=[buena.replace("dueno-1", "dueno 1")])
    _rojo(arbol, "«dueno 1» no es un id")


def test_sin_registro_o_con_otra_cabecera_es_rojo(arbol):
    f = arbol / "docs/HALLAZGOS.tsv"
    f.write_text(f.read_text().replace("severidad", "gravedad"))
    _rojo(arbol, "la cabecera no es")
    f.write_text("")
    _rojo(arbol, "la cabecera no es")
    f.unlink()
    _rojo(arbol, "no existe docs/HALLAZGOS.tsv")
