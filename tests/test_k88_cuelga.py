"""El brazo de verdad de campo no puede colgar K88, y dice lo que no mide (fase 2, K88 r6).
(a) un import plantado que ignora SIGTERM, y otro que deja un hijo dormido con la salida heredada: K88 acaba en
<= VERDAD_S + 15 s DESDE QUE ARRANCA EL BRAZO (su marca en stderr con K88_MARCA_BRAZO; lo de antes depende de la
carga de la maquina y no es lo que se mide) con NO MEDIDO «el brazo de verdad de campo no acabo en N s» y sin procesos
sueltos despues.
(b) la linea fija de lo que el brazo no mide sale en el VERDE de la rama, en la cabecera del check y en el --json.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_k88_routers import CHECK, ROOT, copia_del_arbol, generador

NO_MIDE = ("sin arrancar la aplicacion: lo anadido en el arranque (lifespan, eventos) no se ve; "
           "websocket y ficheros estaticos se cuentan y no se comparan; "
           "un hijo que se va a otra sesion (setsid) puede quedar vivo")
VERDAD_S = 60  # el limite del brazo en el check (VERDAD_S=60); el mensaje de NO MEDIDO lo asevera
ANTES_S = 900  # solo acota la espera de la marca: lo que K88 hace antes del brazo no es lo que se mide
MARCA = re.compile(r"^K88 brazo 2b arranca (\d+\.\d+)$", re.M)
# lo plantado al final de app/api.py; el arbol copiado (tmp_path) es el marcador de sus procesos
CUELGA = {
    "ignora_sigterm": "import signal, time  # noqa: E401,E402\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                      "time.sleep(10**6)\n",
    "hijo_con_la_salida": "import subprocess as _sp, sys as _s  # noqa: E401,E402\n"
                          '_sp.Popen([_s.executable, "-c", "import time; time.sleep(10**6)", __file__])\n',
}


def arranque_del_brazo(p: subprocess.Popen, err: Path, t0: float) -> float:
    fin = time.monotonic() + ANTES_S
    while time.monotonic() < fin:
        acabo = p.poll() is not None
        m = MARCA.search(err.read_text())
        if m:
            marca, reloj = float(m.group(1)), time.time()
            # la marca la escribe K88: tiene que caer entre el lanzamiento y esta lectura, segun el reloj de la prueba
            if not t0 - 1 <= marca <= reloj + 1:
                pytest.fail(f"marca del brazo {marca} fuera del reloj de la prueba [{t0} - 1, {reloj} + 1]")
            return marca
        assert not acabo, f"K88 acabo sin arrancar el brazo: {err.read_text()}"
        time.sleep(0.2)
    pytest.fail(f"el brazo no arranco en {ANTES_S} s: {err.read_text()}")


def vivos(marca: str) -> list[str]:
    r = subprocess.run(["pgrep", "-af", marca], capture_output=True, text=True)
    return [x for x in r.stdout.splitlines() if "pgrep" not in x]


@pytest.mark.parametrize("forma", sorted(CUELGA))
def test_a_un_import_que_cuelga_es_no_medido_en_n_mas_15_s(tmp_path: Path, forma: str) -> None:
    t = copia_del_arbol(tmp_path)
    with (t / "app/api.py").open("a") as fa:
        fa.write("\n" + CUELGA[forma])
    env = {**os.environ, "K88_REPO": str(t), "VENV_PY": sys.executable, "K88_MARCA_BRAZO": "1"}
    # a ficheros: un hijo con la salida heredada no retiene a la prueba
    salida, err = tmp_path / "salida.txt", tmp_path / "err.txt"
    t0 = time.time()
    with salida.open("w") as fo, err.open("w") as fe:
        p = subprocess.Popen(["bash", str(CHECK)], stdout=fo, stderr=fe, env=env)
    try:
        arranque = arranque_del_brazo(p, err, t0)
        rc = p.wait(timeout=max(0.0, arranque + VERDAD_S + 15 - time.time()))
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
    assert not MARCA.search(v.stderr), v.stderr  # la marca solo sale si se pide: el gate lee la primera linea con 2>&1
