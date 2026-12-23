"""VIVO1 · una pagina con el directo muerto lo dice y vuelve sola. Los casos son de node (tests/js/vivo1_*.test.js); aqui se
corren para que docs/HALLAZGOS.tsv, que solo admite pruebas de pytest, tenga quien los guarde."""

import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _node(fichero, casos):
    entorno = {k: v for k, v in os.environ.items() if k != "NODE_TEST_CONTEXT"} | {"VENV_PY": sys.executable}
    r = subprocess.run(["node", "--test", "--test-reporter=tap", f"tests/js/{fichero}"], cwd=RAIZ, env=entorno, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-6000:] + r.stderr[-2000:]
    assert int(re.search(r"(?m)^# pass (\d+)$", r.stdout)[1]) >= casos, r.stdout[-2000:]


def test_el_panel_dice_que_el_directo_no_llega_y_vuelve_solo():
    _node("vivo1_conexion.test.js", 17)


def test_el_libro_dice_las_tres_causas_y_no_una():
    _node("vivo1_libro.test.js", 4)
