"""PR 22 R2: el control liquidations_realtime del generador reconoce el escritor por contenido, no por numero de linea.

PR 21 anadio un import en la cabecera de app/scalp_collector.py, LIQUIDATION_INSERT_SQL bajo una linea y el control,
que fijaba `app/scalp_collector.py:76`, daba False con el MISMO escritor.
(a) los controles dan True en la rama, en origin/main y en 7da53970 (sus arboles app/ y sql/ por git archive; en un
    clon sin esos commits, el arbol de la rama con LIQUIDATION_INSERT_SQL en la linea que tenia alli).
(b) 5 lineas en blanco arriba de app/scalp_collector.py: sigue True; sin el escritor: False.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SCALP = "app/scalp_collector.py"
CONSTANTE = 'LIQUIDATION_INSERT_SQL = """\n'
# Linea de `LIQUIDATION_INSERT_SQL = """` en cada arbol medido (solo para el clon sin historial).
LINEA = {"origin/main": 75, "7da53970": 76}


def _generador():
    loader = importlib.machinery.SourceFileLoader("arquitectura_r2", str(RAIZ / "harness/bin/arquitectura"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    a = importlib.util.module_from_spec(spec)
    loader.exec_module(a)
    a.consumidores_de = lambda repo, camino: {}  # recorre el repo entero y no entra en el impacto
    return a


A = _generador()


def _controles(arbol: Path) -> dict:
    return A.construye(arbol, ["app"])["controles"]


def _copia(tmp: Path) -> Path:
    for sub in ("app", "sql"):
        shutil.copytree(RAIZ / sub, tmp / sub)
    return tmp


def _arbol_de(ref: str, tmp: Path) -> Path:
    r = subprocess.run(["git", "-C", str(RAIZ), "archive", ref, "app", "sql"], capture_output=True)
    if r.returncode == 0:
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
            t.extractall(tmp, filter="data")
        return tmp
    # Clon sin ese commit: el arbol de la rama con la constante movida a la linea que tenia en `ref`.
    arbol = _copia(tmp)
    lineas = (arbol / SCALP).read_text().splitlines(keepends=True)
    i = lineas.index(CONSTANTE)
    while i + 1 > LINEA[ref]:
        assert lineas[i - 1] == "\n"
        del lineas[i - 1]
        i -= 1
    lineas[i:i] = ["\n"] * (LINEA[ref] - 1 - i)
    (arbol / SCALP).write_text("".join(lineas))
    return arbol


@pytest.mark.parametrize("ref", ["rama", "origin/main", "7da53970"])
def test_a_controles_cuadran(tmp_path, ref):
    arbol = RAIZ if ref == "rama" else _arbol_de(ref, tmp_path)
    c = _controles(arbol)
    if ref == "rama":  # spot_trades_agg exige el modulo escritor de PR 22: en main y 7da53970 no esta todavia
        assert c["todos_cuadran"] is True
    lr = c["liquidations_realtime"]
    assert lr["cuadra"] is True
    assert len(lr["escritores"]) == 1 and lr["rutas_lectoras"] == 15


@pytest.mark.parametrize("mutante, cuadra", [("blancos", True), ("sin_escritor", False)])
def test_b_liquidations_realtime_por_contenido(tmp_path, mutante, cuadra):
    arbol = _copia(tmp_path)
    f = arbol / SCALP
    texto = f.read_text()
    if mutante == "blancos":
        texto = "\n" * 5 + texto
    else:
        ancla = "                        LIQUIDATION_INSERT_SQL,\n"
        assert texto.count(ancla) == 1
        texto = texto.replace(ancla, '                        "SELECT 1",\n')
    f.write_text(texto)
    lr = _controles(arbol)["liquidations_realtime"]
    assert lr["cuadra"] is cuadra
    assert len(lr["escritores"]) == (1 if cuadra else 0)
