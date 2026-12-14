import os
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K130-el-dueno-de-cada-tabla.sh"
LISTA = Path("harness/checks/K130-escritores.tsv")


def mide(repo, rc, *mensajes):
    p = subprocess.run(
        [CHECK], env={**os.environ, "REPO": str(repo)}, capture_output=True, text=True
    )
    assert p.returncode == rc, p.stdout + p.stderr
    for mensaje in mensajes:
        assert mensaje in p.stdout, p.stdout


@pytest.fixture
def arbol(tmp_path):
    for carpeta in ("app", "tools", "sql", "deploy", "harness/checks"):
        (tmp_path / carpeta).mkdir(parents=True)
    (tmp_path / "sql/schema.sql").write_text("CREATE TABLE data_gap (id int);")
    (tmp_path / "app/base.py").write_text('q = "DELETE FROM data_gap"')
    (tmp_path / LISTA).write_text("data_gap\tapp/base.py\t1\n")
    return tmp_path


def test_rama():
    mide(RAIZ, 0, "tablas=", "pares=", "sin_resolver=", "guiones=")


def test_intruso(arbol):
    (arbol / "tools/otro.py").write_text('\nq = "INSERT INTO data_gap VALUES (1)"')
    mide(arbol, 1, "data_gap", "tools/otro.py:2")


def test_dinamico(arbol):
    (arbol / "app/d.py").write_text('def alta(t):\n    return f"INSERT INTO {t} VALUES (1)"')
    mide(arbol, 1, "sin_resolver", "app/d.py:2", "alta")
    with (arbol / LISTA).open("a") as f:
        f.write("sin_resolver\tapp/d.py:2\talta\n")
    mide(arbol, 0, "sin_resolver=1")


def test_huerfana(arbol):
    with (arbol / "sql/schema.sql").open("a") as f:
        f.write("\nCREATE TABLE nueva (id int);")
    mide(arbol, 1, "nueva", "excusa")
    with (arbol / LISTA).open("a") as f:
        f.write("nueva\texcusa\tsolo lectura\n")
    mide(arbol, 0)


def test_sobrante(arbol):
    (arbol / "app/base.py").unlink()
    mide(arbol, 1, "borrar", "app/base.py")


def test_guion_y_particiones(arbol):
    (arbol / "deploy/carga.sql").write_text("""
-- DELETE FROM ficticia
COPY data_gap_p20261214 FROM STDIN;
ALTER TABLE public.data_gap DETACH PARTITION hija;
DROP TABLE IF EXISTS data_gap_p20261213;
TRUNCATE data_gap;
""")
    mide(arbol, 1, "guion", "deploy/carga.sql:3")
    with (arbol / LISTA).open("a") as f:
        f.write("data_gap\tguion deploy/carga.sql\t3,4,5,6\n")
    mide(arbol, 0, "guiones=1")


def test_parametros_y_lecturas(arbol):
    (arbol / "tools/carga.py").write_text(
        'def cambia(t):\n    return "UPDATE " + t + " SET id = 2"\n'
        'consulta = "SELECT id FROM data_gap FOR UPDATE"\n'
    )
    (arbol / "tools/carga.sh").write_text(
        '# DELETE FROM falsa\npsql --quiet -c "COPY $tabla FROM STDIN"\n'
        'psql -c "COPY (SELECT * FROM data_gap) TO STDOUT"\n'
    )
    mide(arbol, 1, "tools/carga.py:2 cambia", "tools/carga.sh:2 guion", "sin_resolver=2")
    with (arbol / LISTA).open("a") as f:
        f.write("sin_resolver\ttools/carga.py:2\tcambia\nsin_resolver\ttools/carga.sh:2\tguion\n")
    mide(arbol, 0, "pares=1")
