"""L33-R · K79 tiene que poder salir ROJO: su control planta los dos fallos de L33 (veredicto con media orden y
veredicto sin mercado) contra un 140 de mentira, y los casos en que no se puede medir."""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_el_control_de_k79_pasa_entero(tmp_path) -> None:
    control = RAIZ / "harness" / "checks" / "K79-control.bash"
    entorno = {**os.environ, "REPO": str(RAIZ), "VENV_PY": sys.executable, "TMPDIR": str(tmp_path)}
    r = subprocess.run(["bash", str(control)], env=entorno, capture_output=True, text=True, timeout=300)
    lineas = r.stdout.splitlines()
    assert (r.returncode, lineas[-1]) == (0, "K79-control: 15/15"), r.stdout + r.stderr
    rojos = " ".join(linea for linea in lineas if linea.endswith("(rc=1)"))
    assert all(f in rojos for f in ("media orden", "mercado a null", "presta el libro")), r.stdout
