"""K132 sobre el árbol de la rama y sobre árboles plantados en tmp con el app/ de la rama."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K132-el-fichero-que-crece.sh"
SCALP = "app/scalp_logic.py"
NUEVO = "app/rutas/zz_grande.py"


def _k132(arbol=None):
    assert CHECK.is_file(), CHECK.name
    env = {k: v for k, v in os.environ.items() if k not in ("K132_REPO", "REPO")}
    if arbol is not None:
        env["K132_REPO"] = str(arbol)
    r = subprocess.run([CHECK], env=env, capture_output=True, text=True, timeout=30)
    assert r.stdout, r.stderr
    return r.returncode, r.stdout


def _wc(ruta):
    r = subprocess.run(["wc", "-l", str(ruta)], capture_output=True, text=True, check=True)
    return int(r.stdout.split()[0])


@pytest.fixture
def arbol(tmp_path):
    shutil.copytree(RAIZ / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def _escribe(arbol, rel, n, final="\n"):
    (arbol / rel).parent.mkdir(parents=True, exist_ok=True)
    (arbol / rel).write_text("\n".join(f"x{i} = {i}" for i in range(n)) + final, encoding="utf-8")


def _rojo(arbol, *frases):
    rc, salida = _k132(arbol)
    assert rc == 1 and salida.startswith("ROJO"), salida
    for frase in frases:
        assert frase in salida, (frase, salida)
    return salida


# (a) la base real
def test_a_verde_en_el_arbol_de_la_rama():
    rc, salida = _k132()
    assert rc == 0 and salida.startswith("VERDE"), salida
    assert "AVISO" not in salida, salida
    assert f"{SCALP} {_wc(RAIZ / SCALP)}/6505" in salida, salida
    assert "app/signal_walk_forward.py 3427/3427" in salida, salida


# (b) un fichero nuevo de 2001 lineas en app/rutas/
def test_b_fichero_nuevo_de_2001_es_rojo(arbol):
    _escribe(arbol, NUEVO, 2001)
    _rojo(arbol, f"{NUEVO}: 2001 lineas > 2000 y no esta congelado")


# (c) un congelado +1 linea
def test_c_congelado_mas_uno_es_rojo(arbol):
    with (arbol / SCALP).open("a", encoding="utf-8") as f:
        f.write("# +1\n")
    _rojo(arbol, f"{SCALP}: 6506 lineas, sube de su cifra congelada 6505")


# (d) un congelado -1 linea: VERDE con aviso
def test_d_congelado_menos_uno_es_verde_con_aviso(arbol):
    ruta = arbol / SCALP
    texto = ruta.read_text(encoding="utf-8")
    ruta.write_text(texto[: texto.rindex("\n", 0, len(texto) - 1) + 1], encoding="utf-8")
    assert _wc(ruta) == 6504
    rc, salida = _k132(arbol)
    assert rc == 0 and salida.startswith("VERDE") and "1 aviso(s)" in salida.splitlines()[0], salida
    assert f"AVISO: {SCALP}: 6504 lineas, baja de su cifra congelada 6505" in salida, salida


# (e) un congelado borrado, o bajado de 2000: la lista no guarda muertos
def test_e_congelado_borrado_es_rojo(arbol):
    (arbol / SCALP).unlink()
    _rojo(arbol, f"{SCALP}: congelado en 6505 y ya no existe: quitalo de K132-congelados.tsv")


def test_e_congelado_bajo_2000_es_rojo(arbol):
    _escribe(arbol, SCALP, 2000)
    _rojo(arbol, f"{SCALP}: congelado en 6505 y tiene 2000 <= 2000: quitalo")


# (f) un .py de 2001 lineas fuera de app/
@pytest.mark.parametrize("rel", ["tests/zz_grande.py", "tools/zz_grande.py"])
def test_f_fuera_de_app_no_cuenta(arbol, rel):
    _escribe(arbol, rel, 2001)
    rc, salida = _k132(arbol)
    assert rc == 0 and salida.startswith("VERDE"), salida


# (g) lineas como wc -l: sin salto final, la ultima no cuenta
@pytest.mark.parametrize(("final", "rc_esperado"), [("", 0), ("\n", 1)])
def test_g_cuenta_como_wc(arbol, final, rc_esperado):
    _escribe(arbol, NUEVO, 2001, final)
    assert _wc(arbol / NUEVO) == 2000 + len(final)
    rc, salida = _k132(arbol)
    assert rc == rc_esperado, salida
