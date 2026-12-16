import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K130-el-dueno-de-cada-tabla.sh"
LISTA = Path("harness/checks/K130-escritores.tsv")


def mide(repo, rc, *mensajes, args=()):
    p = subprocess.run(
        [CHECK, *args], env={**os.environ, "REPO": str(repo)}, capture_output=True, text=True
    )
    assert p.returncode == rc, p.stdout + p.stderr
    for mensaje in mensajes:
        assert mensaje in p.stdout, p.stdout
    return [linea for linea in p.stdout.splitlines() if linea.startswith("ROJO")]


def anade(ruta, texto):
    with ruta.open("a") as f:
        f.write(texto)


@pytest.fixture
def arbol(tmp_path):
    for carpeta in ("app", "tools", "scripts", "sql", "deploy", "harness/checks"):
        (tmp_path / carpeta).mkdir(parents=True)
    (tmp_path / "sql/schema.sql").write_text("CREATE TABLE data_gap (id int);")
    (tmp_path / "app/base.py").write_text('q = "DELETE FROM data_gap"')
    (tmp_path / LISTA).write_text("data_gap\tapp/base.py\t1\n")
    return tmp_path


@pytest.fixture
def real(tmp_path):
    for carpeta in ("app", "tools", "scripts", "deploy"):
        shutil.copytree(RAIZ / carpeta, tmp_path / carpeta, ignore=shutil.ignore_patterns("__pycache__"))
    for fichero in ("sql/schema.sql", LISTA, "harness/checks/K130-generadores-prueba.tsv"):  # lote 5: y los generadores de prueba
        (tmp_path / fichero).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAIZ / fichero, tmp_path / fichero)
    return tmp_path


def test_rama():
    mide(RAIZ, 0, "tablas=", "pares=", "sin_resolver=", "guiones=")


def test_intruso(arbol):
    (arbol / "tools/otro.py").write_text('\nq = "INSERT INTO data_gap VALUES (1)"')
    mide(arbol, 1, "data_gap", "tools/otro.py:2")


def test_dinamico(arbol):
    (arbol / "app/d.py").write_text('def alta(t):\n    return f"INSERT INTO {t} VALUES (1)"')
    mide(arbol, 1, "sin_resolver", "app/d.py:2", "alta")
    anade(arbol / LISTA, "sin_resolver\tapp/d.py\talta\t1\n")
    mide(arbol, 0, "sin_resolver=1")


def test_huerfana(arbol):
    anade(arbol / "sql/schema.sql", "\nCREATE TABLE nueva (id int);")
    mide(arbol, 1, "nueva", "excusa")
    anade(arbol / LISTA, "nueva\texcusa\tsolo lectura\n")
    mide(arbol, 0)


def test_sobrante(arbol):
    (arbol / "app/base.py").unlink()
    mide(arbol, 1, "actualiza la lista", "app/base.py")


def test_guion_y_particiones(arbol):
    (arbol / "deploy/carga.sql").write_text("""
-- DELETE FROM ficticia
COPY data_gap_p20261214 FROM STDIN;
ALTER TABLE public.data_gap DETACH PARTITION hija;
DROP TABLE IF EXISTS data_gap_p20261213;
TRUNCATE data_gap;
""")
    mide(arbol, 1, "guion", "deploy/carga.sql:3")
    anade(arbol / LISTA, "data_gap\tguion deploy/carga.sql\t4\n")
    rojos = mide(arbol, 1, "guiones=1")  # en la lista, pero data_gap ya tiene dueno: app/base.py
    assert rojos == ["ROJO dos duenos: data_gap app/base.py, guion deploy/carga.sql"], rojos


def test_parametros_y_lecturas(arbol):
    (arbol / "tools/carga.py").write_text(
        'def cambia(t):\n    return "UPDATE " + t + " SET id = 2"\n'
        'consulta = "SELECT id FROM data_gap FOR UPDATE"\n'
        'estado = {"action": "update"}\n'
    )
    (arbol / "tools/carga.sh").write_text(
        '# DELETE FROM falsa\npsql --quiet -c "COPY $tabla FROM STDIN"\n'
        'psql -c "COPY (SELECT * FROM data_gap) TO STDOUT"\n'
    )
    mide(arbol, 1, "tools/carga.py:2 cambia", "tools/carga.sh:2 guion", "sin_resolver=2")
    anade(arbol / LISTA, "sin_resolver\ttools/carga.py\tcambia\t1\nsin_resolver\ttools/carga.sh\tguion\t1\n")
    mide(arbol, 0, "pares=1")


def test_lineas_movidas_y_cuentas(real):
    """D1: la clave no lleva lineas; mover lineas es VERDE, un sitio de mas o de menos es ROJO."""
    for modulo in ("app/orderflow.py", "app/ingest.py"):
        ruta = real / modulo
        ruta.write_text("\n" * 20 + ruta.read_text())
    mide(real, 0)
    orderflow = (real / "app/orderflow.py").read_text()
    anade(real / "app/orderflow.py", '\nCINTA_BIS = "INSERT INTO orderflow_cinta(ts) VALUES ($1)"\n')
    rojos = mide(real, 1, "sitios de mas: orderflow_cinta app/orderflow.py:", "(1 -> 2)")
    assert len(rojos) == 1, rojos
    (real / "app/orderflow.py").write_text(orderflow)
    liq = real / "app/datos/liquidations_realtime.py"
    liq.write_text(liq.read_text().replace("WITH ins AS (INSERT INTO liquidations_realtime(", "WITH ins AS (("))
    rojos = mide(real, 1, "actualiza la lista", "liquidations_realtime app/datos/liquidations_realtime.py (2 -> 1)")
    assert len(rojos) == 1, rojos


def test_constante_importada(real):
    """D2: CINTA_SQL importada y ejecutada en otro modulo crea su par en ese modulo."""
    (real / "app/planta.py").write_text(
        "from app.orderflow import CINTA_SQL\nfrom app import orderflow as of\n\n\n"
        "async def copia(conn, filas):\n    await conn.executemany(CINTA_SQL, filas)\n"
        "    await conn.executemany(of.CINTA_SQL, filas)\n"
    )
    rojos = mide(real, 1, "fuera de lista: orderflow_cinta app/planta.py:6,7 (2 sitios)")
    assert rojos[1:] == ["ROJO dos duenos: orderflow_cinta app/orderflow.py, app/planta.py"], rojos


def test_constante_sin_tabla_y_estrella(arbol):
    (arbol / "app/sql.py").write_text('BORRA = "DELETE FROM %s"\n')
    (arbol / "app/usa.py").write_text(
        "from .sql import BORRA\n\n\ndef limpia(c, t):\n    return c.execute(BORRA % t)\n"
    )
    (arbol / "tools/todo.py").write_text("from app.sql import *\n")
    rojos = mide(arbol, 1, "sin_resolver app/usa.py:5 limpia", "sin_resolver tools/todo.py:1 <modulo>")
    assert len(rojos) == 3, rojos


def test_verbo_sin_tabla(arbol):
    """D3: el verbo al final del literal o ante un hueco, sin tabla, es sin_resolver."""
    (arbol / "app/v.py").write_text(
        'def borra(c, t):\n    return c.execute("DELETE FROM " + t)\n\n\n'
        'def suma(c, t):\n    q = "DELETE FROM "\n    q += t\n    return c.execute(q)\n\n\n'
        'def une(c, t):\n    return c.execute("INSERT INTO ".join(["", t]))\n'
    )
    mide(arbol, 1, "app/v.py:2 borra", "app/v.py:6 suma", "app/v.py:12 une", "sin_resolver=3")


def test_copy_por_llamada(arbol):
    """D4: COPY de asyncpg sin SQL: tabla literal -> par; variable -> sin_resolver."""
    (arbol / "app/copia.py").write_text(
        'async def carga(conn, filas, t):\n'
        '    await conn.copy_records_to_table("data_gap", records=filas)\n'
        '    await conn.copy_to_table(table_name=t, source="f.csv")\n'
        '    await conn.copy_from_table("data_gap", output="f.csv")\n'
    )
    rojos = mide(
        arbol, 1, "fuera de lista: data_gap app/copia.py:2", "sin_resolver app/copia.py:3 carga", "sin_resolver=1"
    )
    assert rojos[2:] == ["ROJO dos duenos: data_gap app/base.py, app/copia.py"], rojos


def test_scripts_y_merge(arbol):
    """D5: scripts/ entra en el recorrido; MERGE INTO es escritura."""
    (arbol / "scripts/repone.py").write_text('q = "INSERT INTO data_gap VALUES (1)"\nm = "MERGE INTO data_gap d"\n')
    mide(arbol, 1, "fuera de lista: data_gap scripts/repone.py:1,2 (2 sitios)")


def test_escribe(arbol):
    """C6: el check normal no reescribe la lista; --escribe si, y conserva las excusas."""
    anade(arbol / "sql/schema.sql", "\nCREATE TABLE nueva (id int);")
    anade(arbol / LISTA, "nueva\texcusa\tsolo lectura\n")
    (arbol / "scripts/repone.py").write_text('q = "INSERT INTO data_gap VALUES (1)"\n')
    antes = (arbol / LISTA).read_bytes()
    mide(arbol, 1, "scripts/repone.py")
    assert (arbol / LISTA).read_bytes() == antes
    dos = "ROJO dos duenos: data_gap app/base.py, scripts/repone.py"  # la lista lo recoge y sigue en ROJO
    assert mide(arbol, 1, args=["--escribe"]) == [dos]
    assert "data_gap\tscripts/repone.py\t1\n" in (arbol / LISTA).read_text()
    assert "nueva\texcusa\tsolo lectura\n" in (arbol / LISTA).read_text()
    assert mide(arbol, 1) == [dos]
