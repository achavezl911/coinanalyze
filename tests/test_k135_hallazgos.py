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


def test_curado_pide_lo_de_un_cerrado_y_ademas_que_falta_por_ver(arbol):
    """CER-2: «curado en el codigo» no es «visto en produccion», y el resumen los cuenta aparte."""
    bien = {"estado": "curado", "motivo": "Falta su primera noche."}
    _registro(arbol, {"Z1-03": bien})
    _verde(arbol)
    assert "1 curados" in _k135(arbol)[1]
    for cambio, dice in (({"motivo": "-"}, "curado sin motivo"), ({"prueba": "-"}, "curado sin prueba"), ({"tarea": "-"}, "curado sin tarea"),
                         ({"entrega": "-"}, "curado sin PR ni tren"), ({"prueba": "test_a.py::test_nada"}, "el fichero no tiene esa prueba")):
        _registro(arbol, {"Z1-03": {**bien, **cambio}})
        _rojo(arbol, "ROJO: 1 fallos", dice)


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


# ------------------------------------------------------------------------------------------ HAL-1: limites y pruebas de node
CI = """jobs:
  pruebas:
    steps:
      - name: Pytest
        if: a != 'si'
        run: |
          . .venv/bin/activate
          pytest -q -rs
      - name: JavaScript tests
        if: a != 'si'
        run: node --test tests/js/
"""
JS = """const test = require('node:test');
// test('la comentada', () => {});
test('el borde: con una fila «mas» SI salta', () => {});
test(`la de ${1 + 1}`, () => {});
"""
NODE = "js/a.test.js::el_borde_con_una_fila_mas_SI_salta"
TABLA = """-- otra cosa del fichero
CREATE TABLE IF NOT EXISTS otra (
);
-- Lo que guarda.
--   No comparar las cantidades de dos
--   bolsas entre si.
CREATE TABLE IF NOT EXISTS libro_x (
"""


@pytest.fixture
def con_node(arbol):
    (arbol / "tests/js").mkdir()
    (arbol / ".github/workflows").mkdir(parents=True)
    (arbol / ".github/workflows/ci.yml").write_text(CI)
    (arbol / "tests/js/a.test.js").write_text(JS)
    _registro(arbol, {"Z1-01": {"prueba": NODE}})
    return arbol


def test_una_prueba_de_node_que_la_ci_corre_vale(con_node):
    _verde(con_node)
    _registro(con_node, {"Z1-01": {"prueba": f"{NODE} test_a.py::test_uno"}})
    _verde(con_node)


@pytest.mark.parametrize("prueba, dice", [
    ("js/b.test.js::x", "no existe tests/js/b.test.js"), ("js/a.test.js", "no es fichero.py::funcion"),
    ("js/a.test.js::la_comentada", "el fichero no tiene esa prueba"), ("js/a.test.js::la_de", "el fichero no tiene esa prueba"),
    ("js/a.test.js::el_borde", "el fichero no tiene esa prueba"), ("js/../a.test.js::x", "no es fichero.py::funcion")])
def test_la_prueba_de_node_tiene_que_existir(con_node, prueba, dice):
    _registro(con_node, {"Z1-01": {"prueba": prueba}})
    _rojo(con_node, "ROJO: 1 fallos", dice)


@pytest.mark.parametrize("antes, despues", [
    ("test('el borde", "test.skip('otra', () => {});\ntest('el borde"), ("salta', () =>", "salta', { skip: true }, () =>"),
    ("salta', () =>", "salta', { todo: 'luego' }, () =>"), ("salta', () => {}", "salta', (t) => { t.skip(); }"),
    ("test('el borde", "test.only('otra', () => {});\ntest('el borde")])
def test_un_fichero_de_node_con_saltos_no_guarda_nada(con_node, antes, despues):
    (con_node / "tests/js/a.test.js").write_text(JS.replace(antes, despues, 1))
    _rojo(con_node, "ROJO: 1 fallos", "puede saltarse (")


@pytest.mark.parametrize("antes, despues", [
    ("        run: node", "        # run: node"), ("--test tests/js/", "--test tests/otra/"),
    ("        run: node", "        continue-on-error: true\n        run: node"),
    ("        if: a != 'si'\n        run: node", "        if: false\n        run: node"), (CI, "")])
def test_si_la_ci_no_la_corre_no_vale(con_node, antes, despues):
    assert antes in CI
    (con_node / ".github/workflows/ci.yml").write_text(CI.replace(antes, despues, 1))
    _rojo(con_node, "ROJO: 1 fallos", "la CI no corre `node --test tests/js/`")


def _limite(arbol, motivo, severidad="-"):
    (arbol / "sql").mkdir(exist_ok=True)
    (arbol / "sql/schema.sql").write_text(TABLA)
    (arbol / "docs/USO.md").write_text("Una ráfaga deja al colector\nhasta 56 s por detrás.\n")
    _registro(arbol, anade=[f"L67-N2\t{severidad}\tlimite\tL67\t-\t-\tUn hecho.\t{motivo}"])


@pytest.mark.parametrize("motivo", [
    "Escrito en sql/schema.sql::libro_x «No comparar las cantidades de dos bolsas entre si.»",
    "Lo pone la bolsa. Escrito en docs/USO.md «Una ráfaga deja al colector hasta 56 s por detrás.» Y ya."])
def test_un_limite_escrito_en_su_sitio_vale_y_se_cuenta(arbol, motivo):
    _limite(arbol, motivo)
    _verde(arbol)
    assert "1 limites" in _k135(arbol)[1]


@pytest.mark.parametrize("motivo, dice", [
    ("-", "limite sin motivo"), ("Es lo que da la bolsa.", "limite sin su sitio"),
    ("Escrito en docs/USO.md «por detrás»", "limite sin su sitio"),  # una frase de menos de 20 letras no dice nada
    ("Escrito en docs/OTRO.md «Una ráfaga deja al colector»", "limite que no esta escrito en docs/OTRO.md"),
    ("Escrito en docs/USO.md «Una ráfaga deja al colector 57 s»", "limite que no esta escrito en docs/USO.md"),
    ("Escrito en sql/schema.sql::otra «No comparar las cantidades de dos bolsas»", "limite que no esta escrito en sql/schema.sql::otra"),
    ("Escrito en sql/schema.sql::no_hay «No comparar las cantidades de dos bolsas»", "limite que no esta escrito"),
    ("Escrito en docs/HALLAZGOS.tsv «No comparar las cantidades de dos bolsas»", "limite sin su sitio")])
def test_un_limite_sin_escribir_es_rojo(arbol, motivo, dice):
    _limite(arbol, motivo)
    _rojo(arbol, "ROJO: 1 fallos", "L67-N2: " + dice)


def test_un_limite_con_severidad_es_un_fallo_sin_reparar(arbol):
    _limite(arbol, "Escrito en docs/USO.md «Una ráfaga deja al colector»", "BAJA")
    _rojo(arbol, "ROJO: 1 fallos", "L67-N2: limite con severidad «BAJA»")
