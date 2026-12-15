"""El brazo de verdad de campo no puede colgar K88, y dice lo que no mide (fase 2, K88 r6).
(a) un import plantado que ignora SIGTERM, y otro que deja un hijo dormido con la salida heredada: K88 acaba en
<= VERDAD_S + 15 s con NO MEDIDO «el brazo de verdad de campo no acabo en N s» y sin procesos sueltos despues.
(b) la linea fija de lo que el brazo no mide sale en el VERDE de la rama, en la cabecera del check y en el --json.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_k88_routers import CHECK, ROOT, copia_del_arbol, generador

NO_MIDE = ("sin arrancar la aplicacion: lo anadido en el arranque (lifespan, eventos) no se ve; "
           "websocket y ficheros estaticos se cuentan y no se comparan")
VERDAD_S = 60  # el limite del brazo en el check (VERDAD_S=60); el mensaje de NO MEDIDO lo asevera
# lo plantado al final de app/api.py; el arbol copiado (tmp_path) es el marcador de sus procesos
CUELGA = {
    "ignora_sigterm": "import signal, time  # noqa: E401,E402\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                      "time.sleep(10**6)\n",
    "hijo_con_la_salida": "import subprocess as _sp, sys as _s  # noqa: E401,E402\n"
                          '_sp.Popen([_s.executable, "-c", "import time; time.sleep(10**6)", __file__])\n',
}


def vivos(marca: str) -> list[str]:
    r = subprocess.run(["pgrep", "-af", marca], capture_output=True, text=True)
    return [x for x in r.stdout.splitlines() if "pgrep" not in x]


@pytest.mark.parametrize("forma", sorted(CUELGA))
def test_a_un_import_que_cuelga_es_no_medido_en_n_mas_15_s(tmp_path: Path, forma: str) -> None:
    t = copia_del_arbol(tmp_path)
    with (t / "app/api.py").open("a") as fa:
        fa.write("\n" + CUELGA[forma])
    env = {**os.environ, "K88_REPO": str(t), "VENV_PY": sys.executable}
    salida = tmp_path / "salida.txt"  # a fichero: un hijo con la salida heredada no retiene a la prueba
    with salida.open("w") as fo:
        p = subprocess.Popen(["bash", str(CHECK)], stdout=fo, stderr=subprocess.STDOUT, env=env)
    try:
        rc = p.wait(timeout=VERDAD_S + 15)
        out = salida.read_text()
        assert rc == 2, out
        assert out.splitlines()[0] == f"NO MEDIDO: el brazo de verdad de campo no acabo en {VERDAD_S} s", out
        assert vivos(str(t)) == []
    finally:
        p.kill()
        subprocess.run(["pkill", "-9", "-f", str(t)])


def test_b_la_linea_de_lo_que_no_mide_en_el_verde_la_cabecera_y_el_json(tmp_path: Path) -> None:
    assert f"\n# {NO_MIDE}\nset -uo pipefail\n" in CHECK.read_text()  # en la cabecera, antes del codigo
    r = generador(copia_del_arbol(tmp_path), "--json")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["verdad_de_campo_no_mide"] == NO_MIDE
    env = {**os.environ, "K88_REPO": str(ROOT), "VENV_PY": sys.executable}
    v = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, env=env, timeout=3600)
    assert v.returncode == 0, v.stdout + v.stderr
    assert f"  NO MIDE: {NO_MIDE}" in v.stdout.splitlines(), v.stdout
