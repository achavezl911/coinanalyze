"""PR 22 R2: el control liquidations_realtime del generador reconoce el escritor por contenido, no por numero de linea.

PR 21 anadio un import en la cabecera de app/scalp_collector.py, LIQUIDATION_INSERT_SQL bajo una linea y el control,
que fijaba `app/scalp_collector.py:76`, daba False con el MISMO escritor.
Desde PR 23 (T15d) los escritores viven en app/datos/liquidations_realtime.py (el del colector y el de restaura_liq);
en los arboles de origin/main y 7da53970 estan fuera de ese modulo y el control ya no cuadra alli, a proposito.
(a) los controles dan True en la rama.
(b) 5 lineas en blanco arriba de app/datos/liquidations_realtime.py: sigue True; sin el escritor del colector: False.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import shutil
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
DUENO = "app/datos/liquidations_realtime.py"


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


def test_a_controles_cuadran():
    c = _controles(RAIZ)
    assert c["todos_cuadran"] is True
    lr = c["liquidations_realtime"]
    assert lr["cuadra"] is True
    # cuales son sus lectoras, una a una, lo fija la foto de hechos (tests/duenos_hechos.py)
    assert len(lr["escritores"]) == 2 and lr["rutas_lectoras"] > 0


@pytest.mark.parametrize("mutante, cuadra", [("blancos", True), ("sin_escritor", False)])
def test_b_liquidations_realtime_por_contenido(tmp_path, mutante, cuadra):
    arbol = _copia(tmp_path)
    f = arbol / DUENO
    texto = f.read_text()
    if mutante == "blancos":
        texto = "\n" * 5 + texto
    else:
        ancla = "    return await conn.executemany(INSERTA_SQL, filas)\n"
        assert texto.count(ancla) == 1
        texto = texto.replace(ancla, '    return await conn.executemany("SELECT 1", filas)\n')
    f.write_text(texto)
    lr = _controles(arbol)["liquidations_realtime"]
    assert lr["cuadra"] is cuadra
    assert len(lr["escritores"]) == (2 if cuadra else 1)
