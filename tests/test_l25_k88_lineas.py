"""L25 punto 4 (K88-I4): K88 compara una respuesta conocida CON sus lineas, sobre un arbol fijo (K88-datos).

Aqui se corre solo ese brazo, sacado del texto del check: K88 entero con la misma averia es el caso I4 de
harness/checks/K88-control.bash (e I4b, I4c los negativos), que tarda minutos.
"""
from __future__ import annotations

import random
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K88-la-arquitectura-que-miente.sh"
DATOS = ROOT / "harness/checks/K88-datos"
GEN = ROOT / "harness/bin/arquitectura"
SANA = "    for i, l in enumerate(texto.splitlines()):\n"


@pytest.fixture
def brazo(tmp_path):
    t = CHECK.read_text(encoding="utf-8")
    i = t.index('FIJO="$(dirname')
    j = t.index("\nesac\n", i) + len("\nesac\n")
    guion = tmp_path / "brazo.sh"
    guion.write_text("set -uo pipefail\nGEN=$1\n" + t[i:j] + 'echo "SIGUE $lineas"\n', encoding="utf-8")
    datos = tmp_path / "K88-datos"
    shutil.copytree(DATOS, datos)
    gen = tmp_path / "arquitectura"
    gen.write_bytes(GEN.read_bytes())

    def corre() -> tuple[int, str]:
        r = subprocess.run(["bash", str(guion), str(gen)], capture_output=True, text=True, timeout=120)
        assert r.stderr == "", r.stderr
        return r.returncode, r.stdout

    corre.datos, corre.gen, corre.esperado = datos, gen, datos / "esperado.tsv"
    return corre


def averia(brazo, viejo: str, nuevo: str) -> None:
    t = brazo.gen.read_text(encoding="utf-8")
    assert t.count(viejo) == 1, (viejo, t.count(viejo))
    brazo.gen.write_text(t.replace(viejo, nuevo), encoding="utf-8")


def filas() -> list[list[str]]:
    return [x.split("\t") for x in (DATOS / "esperado.tsv").read_text(encoding="utf-8").splitlines() if x[:1] != "#"]


def test_la_respuesta_esta_contada_en_los_ficheros_no_en_el_generador():
    """Cada fila cita la linea que de verdad lleva la sentencia (el fichero se lee aqui, sin el generador)."""
    assert len(filas()) == 9
    for que, nombre, verbo, sitio in filas():
        rel, n = sitio.split(":")
        linea = (DATOS / rel).read_text(encoding="utf-8").splitlines()[int(n) - 1]
        assert {"escribe": verbo, "lee": "SELECT" if rel == "app/api.py" else "DELETE", "ruta": nombre}[que] in linea
        if que == "escribe":
            assert nombre in linea


def test_generador_sano_cuadra(brazo):
    assert brazo() == (0, "SIGUE 9\n")


def test_i4_la_regresion_de_f1_es_roja_por_las_lineas(brazo):
    averia(brazo, SANA, "    for i, l in []:\n")
    rc, out = brazo()
    assert rc == 1 and "SIGUE" not in out
    assert out.startswith("el grafo de impacto no cuadra con su respuesta conocida: lineas del arbol fijo: 5 de 9 citas;")
    assert "esperaba escribe vela_fija DELETE app/colector.py:22" in out
    assert "dio escribe vela_fija DELETE app/colector.py:21" in out


@pytest.mark.parametrize("viejo,nuevo", [
    ("            return linea_apertura + i\n", "            return linea_apertura + i + 1\n"),
    ("            return linea_apertura + i\n", "            return linea_apertura + i - 1\n"),
    ('                "linea": c.lineno, "handler": handler})', '                "linea": c.lineno + 1, "handler": handler})'),
], ids=["una_de_mas", "una_de_menos", "ruta_una_de_mas"])
def test_una_linea_a_cada_lado(brazo, viejo, nuevo):
    if viejo not in brazo.gen.read_text(encoding="utf-8"):
        viejo, nuevo = viejo.strip(), nuevo.strip()
    averia(brazo, viejo, nuevo)
    rc, out = brazo()
    assert rc == 1 and "lineas del arbol fijo" in out, out


def test_escritor_perdido_es_rojo(brazo):
    """F1 de verdad: el SQL guardado en una constante deja de verse."""
    averia(brazo, "                        if r and parece_sql(r[0]):\n", "                        if False:\n")
    rc, out = brazo()
    assert rc == 1 and "2 de 9 citas" in out and "dio nada" in out, out


def test_orden_y_repeticion_de_la_respuesta_no_cuentan(brazo):
    lineas = brazo.esperado.read_text(encoding="utf-8").splitlines()
    lineas += lineas[3:6]
    random.Random(25).shuffle(lineas)
    brazo.esperado.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    assert brazo() == (0, "SIGUE 9\n")


@pytest.mark.parametrize("rompe", ["sin_datos", "vacio", "traza", "sin_generador"])
def test_sin_poder_comparar_es_no_medido(brazo, rompe):
    if rompe == "sin_datos":
        shutil.rmtree(brazo.datos)
    elif rompe == "vacio":
        brazo.esperado.write_text("# nada\n", encoding="utf-8")
    elif rompe == "traza":
        averia(brazo, "def linea_del_verbo(", "raise RuntimeError('averia')\ndef linea_del_verbo(")
    else:
        brazo.gen.unlink()
    rc, out = brazo()
    assert rc == 2 and out.startswith("NO MEDIDO") and "SIGUE" not in out, out


def test_el_arbol_fijo_no_entra_en_el_mapa_del_repo():
    for f in ("derivada.json", "TABLAS.md"):
        t = (ROOT / "ARQUITECTURA" / f).read_text(encoding="utf-8")
        assert "vela_fija" not in t and "/fijo/" not in t
