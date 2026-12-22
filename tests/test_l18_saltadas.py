"""L18 · tests/saltadas.py y saltadas_lista.py: en la CI una prueba saltada es un fallo si no esta en la lista, y la lista solo encoge.

Las pruebas de punta a punta montan un proyecto en tmp con el conftest.py de la rama y lo que importa y
corren pytest en un subproceso, con y sin GITHUB_ACTIONS y con y sin xdist.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import saltadas_lista as S
from saltadas import LISTA

RAIZ = Path(__file__).resolve().parents[1]
TESTS = RAIZ / "tests"
HOY = datetime.now(UTC).date()
LEJOS = (HOY + timedelta(days=30)).isoformat()

DECORADOR = "import pytest\n@pytest.mark.skip(reason='sin eso')\ndef test_a(): pass\ndef test_b(): pass\n"
IMPORTA = "import pytest\ndef test_a():\n    pytest.importorskip('no_existe_zz')\ndef test_b(): pass\n"
EN_MARCHA = "import pytest\ndef test_a():\n    pytest.skip('sin eso')\ndef test_b(): pass\n"
MODULO = "import pytest\npytest.importorskip('no_existe_zz')\ndef test_a(): pass\n"
CORRE = "def test_ok(): pass\n"
XDIST = {"serie": ["-p", "no:xdist"], "xdist": ["-n", "2", "--dist", "worksteal"]}


@pytest.fixture
def proyecto(tmp_path):
    (tmp_path / "tests").mkdir()
    for f in ("conftest.py", "saltadas.py", "saltadas_lista.py", "borra_base.py"):
        shutil.copy(TESTS / f, tmp_path / "tests" / f)
    (tmp_path / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\nasyncio_mode = "auto"\n')

    def corre(ficheros: dict[str, str], lista: str | None = "", *args: str, ci: bool = True, modo: str = "serie"):
        for nombre, texto in ficheros.items():
            (tmp_path / "tests" / nombre).write_text(texto)
        if lista is not None:
            (tmp_path / "tests" / "saltadas-permitidas.tsv").write_text(lista)
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_ACTIONS", "TEST_DATABASE_URL") and not k.startswith("PYTEST_")}
        if ci:
            env["GITHUB_ACTIONS"] = "true"
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", *XDIST[modo], *args],
                           cwd=tmp_path, env=env, capture_output=True, text=True, timeout=240)
        return r.returncode, r.stdout + r.stderr

    return corre


# ------------------------------------------------------------------ las cuatro formas de saltar, con y sin xdist
@pytest.mark.parametrize("modo", XDIST)
@pytest.mark.parametrize(("texto", "prueba"), [
    (DECORADOR, "tests/test_x.py::test_a"),
    (IMPORTA, "tests/test_x.py::test_a"),
    (EN_MARCHA, "tests/test_x.py::test_a"),
    (MODULO, "tests/test_x.py"),
], ids=["decorador", "importorskip", "en_marcha", "modulo"])
def test_un_salto_es_fallo_y_en_la_lista_pasa(proyecto, texto, prueba, modo):
    ficheros = {"test_x.py": texto, "test_ok.py": CORRE}
    rc, salida = proyecto(ficheros, "", modo=modo)
    assert rc == 1 and f"FALLO: saltada y fuera de la lista: {prueba} (" in salida, salida
    rc, salida = proyecto(ficheros, f"{prueba}\tno hace falta\t{LEJOS}\n", modo=modo)
    assert rc == 0 and f"permitida: {prueba} (" in salida and "1 saltada(s): 1 permitida(s), 0 fallo(s)" in salida, salida


@pytest.mark.parametrize("modo", XDIST)
def test_fuera_de_la_ci_no_cambia_nada(proyecto, modo):
    rc, salida = proyecto({"test_x.py": EN_MARCHA}, None, ci=False, modo=modo)
    assert rc == 0 and "L18" not in salida and "1 passed, 1 skipped" in salida, salida


@pytest.mark.parametrize("modo", XDIST)
def test_sin_saltos_y_lista_vacia_pasa(proyecto, modo):
    rc, salida = proyecto({"test_ok.py": CORRE}, "# vacia\n", modo=modo)
    assert rc == 0 and "0 saltada(s): 0 permitida(s), 0 fallo(s)" in salida, salida


@pytest.mark.parametrize("modo", XDIST)
def test_dos_modulos_que_saltan_en_el_mismo_sitio_se_cuentan_los_dos(proyecto, modo):
    """xdist junta los informes de coleccion iguales: el segundo modulo quedaria tapado por el primero."""
    ayuda = "import pytest\ndef pide():\n    pytest.skip('sin eso', allow_module_level=True)\n"
    usa = "from ayuda_zz import pide\npide()\ndef test_a(): pass\n"
    rc, salida = proyecto({"ayuda_zz.py": ayuda, "test_x.py": usa, "test_y.py": usa, "test_ok.py": CORRE},
                          f"tests/test_x.py\tno hace falta\t{LEJOS}\n", modo=modo)
    assert rc == 1 and "FALLO: saltada y fuera de la lista: tests/test_y.py (sin eso)" in salida, salida
    assert "2 saltada(s): 1 permitida(s), 1 fallo(s)" in salida, salida


# ------------------------------------------------------------------ la lista solo encoge
@pytest.mark.parametrize("modo", XDIST)
def test_linea_que_sobra_y_linea_caducada(proyecto, modo):
    ayer = (HOY - timedelta(days=1)).isoformat()
    rc, salida = proyecto(
        {"test_x.py": EN_MARCHA, "test_ok.py": CORRE},
        f"tests/test_x.py::test_a\tviejo\t{ayer}\ntests/test_ok.py::test_ok\tya corre\t{LEJOS}\n"
        f"tests/test_borrado.py\tya no existe\t{LEJOS}\n", modo=modo)
    assert rc == 1, salida
    assert f"FALLO: caducada el {ayer}: tests/test_x.py::test_a (viejo)" in salida, salida
    for sobra in ("tests/test_ok.py::test_ok", "tests/test_borrado.py"):
        assert f"FALLO: sobra en la lista, no corresponde a ningun salto: {sobra}" in salida, salida
    assert "renueva la fecha a proposito, con su razon" in salida and "o caduco se quita" not in salida, salida


@pytest.mark.parametrize(("lista", "frase"), [
    (None, "no se pudo leer saltadas-permitidas.tsv"),
    ("tests/test_ok.py\tsin fecha\n", "saltadas-permitidas.tsv:1: se espera prueba<TAB>motivo<TAB>caduca"),
])
def test_lista_que_falta_o_mal_escrita_es_fallo(proyecto, lista, frase):
    rc, salida = proyecto({"test_ok.py": CORRE}, lista)
    assert rc == 1 and frase in salida, salida


# ------------------------------------------------------------------ la cuenta es de cada corrida
def test_corrida_parcial_juzga_lo_suyo_y_nombra_lo_demas(proyecto):
    ficheros = {"test_x.py": EN_MARCHA, "test_y.py": EN_MARCHA, "test_ok.py": CORRE}
    lista = f"tests/test_x.py::test_a\tm\t{LEJOS}\ntests/test_ok.py\tm\t{LEJOS}\n"
    # el trozo de test_y no tapa ni hereda lo de test_x
    rc, salida = proyecto(ficheros, lista, "tests/test_y.py")
    assert rc == 1 and "fuera de la lista: tests/test_y.py::test_a" in salida, salida
    assert "sin juzgar en esta corrida parcial: tests/test_x.py::test_a" in salida, salida
    assert "sin juzgar en esta corrida parcial: tests/test_ok.py" in salida, salida
    # el trozo de test_ok si ve que su linea sobra
    rc, salida = proyecto(ficheros, lista, "tests/test_ok.py")
    assert rc == 1 and "FALLO: sobra en la lista, no corresponde a ningun salto: tests/test_ok.py" in salida, salida
    # con un filtro, lo filtrado no se juzga
    rc, salida = proyecto(ficheros, lista, "tests/test_x.py", "-k", "test_b")
    assert rc == 0 and "sin juzgar en esta corrida parcial: tests/test_x.py::test_a" in salida, salida


def test_una_prueba_que_falla_sigue_fallando_y_xfail_sin_correr_cuenta(proyecto):
    texto = ("import pytest\n@pytest.mark.xfail(run=False, reason='cuelga')\ndef test_a(): pass\n"
             "@pytest.mark.xfail(reason='conocido')\ndef test_b(): assert False\n")
    rc, salida = proyecto({"test_x.py": texto}, "")
    assert rc == 1 and "fuera de la lista: tests/test_x.py::test_a ([NOTRUN] cuelga)" in salida, salida
    assert "test_x.py::test_b" not in salida, salida
    rc, salida = proyecto({"test_x.py": "def test_a(): assert False\n"}, "")
    assert rc == 1 and "1 failed" in salida, salida


# ------------------------------------------------------------------ la regla, sin subproceso
def _juzga(saltos, texto, hoy=date(2027, 1, 10), toca=lambda ln: True):
    lineas, errores = S.lee(texto)
    assert not errores, errores
    return S.juzga(saltos, lineas, hoy, toca)


@pytest.mark.parametrize(("caduca", "fallos"), [("2027-01-09", 1), ("2027-01-10", 0), ("2027-01-11", 0)])
def test_el_dia_de_la_fecha_aun_vale(caduca, fallos):
    assert len(_juzga({"tests/a.py::t": "m"}, f"tests/a.py::t\tm\t{caduca}\n").fallos) == fallos


def test_linea_de_fichero_cubre_todos_sus_saltos_y_el_id_manda():
    saltos = {"tests/a.py::t[1]": "m", "tests/a.py::t[2]": "m"}
    assert _juzga(saltos, "tests/a.py\tm\t2027-02-01\n").fallos == []
    # un fichero con nombre que empieza igual no queda cubierto
    assert len(_juzga({"tests/a.py_x.py::t": "m"}, "tests/a.py\tm\t2027-02-01\n").fallos) == 2
    # las lineas en otro orden dan lo mismo; la de fichero sobra si los ids ya lo cubren todo
    ids = "tests/a.py::t[1]\tm\t2027-02-01\ntests/a.py::t[2]\tm\t2027-02-01\n"
    for texto in (ids + "tests/a.py\tm\t2027-02-01\n", "tests/a.py\tm\t2027-02-01\n" + ids):
        assert _juzga(saltos, texto).fallos == ["sobra en la lista, no corresponde a ningun salto: tests/a.py"]


@pytest.mark.parametrize("texto", [
    "tests/a.py\tm\n", "tests/a.py\t\t2027-01-01\n", "tests/a.py\tm\t2027-1-1\n", "tests/a.py\tm\t2027-02-30\n",
    "tests/a.py\tm\t20270101\n", "tests/a.py\tm\t2027-01-01\ntests/a.py\tm\t2027-01-02\n",
])
def test_lineas_mal_escritas(texto):
    assert len(S.lee(texto)[1]) == 1


# ------------------------------------------------------------------ el arbol de la rama
def test_la_lista_de_la_rama_se_lee_y_sus_ficheros_existen():
    lineas, errores = S.lee(LISTA.read_text(encoding="utf-8"))
    assert errores == []
    assert [ln.prueba for ln in lineas if not (RAIZ / ln.fichero).is_file()] == []


def test_ci_yml_lanza_pytest_con_rs_y_sin_filtros():
    ordenes = [ln.strip() for ln in (RAIZ / ".github/workflows/ci.yml").read_text(encoding="utf-8").splitlines()
               if ln.strip().startswith("pytest ")]
    assert ordenes == ['pytest -q -rs -n "$(nproc)" --dist worksteal']
