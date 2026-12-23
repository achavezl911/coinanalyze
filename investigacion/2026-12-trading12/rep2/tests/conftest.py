"""Las pruebas necesitan los arboles (prepara.py arboles) y, las de basura, las rejillas nuevas: sin ellos se saltan diciendolo."""
import os
import sys
from pathlib import Path

import pytest

AQUI = Path(__file__).resolve().parents[1]
ARBOL = Path(os.environ.get("REP2_ARBOL", "/home/impl/scripts-rep2/arbol"))
DATOS = Path(os.environ.get("REP2_DATOS", "/datos/investigacion/trading12/rep2"))
T12 = "investigacion/2026-12-trading12"
sys.path.insert(0, str(AQUI / "scripts"))


@pytest.fixture(scope="session")
def arbol():
    if not (ARBOL / "nuevo").exists():
        pytest.skip("faltan los arboles: prepara.py arboles")
    return ARBOL


@pytest.fixture(scope="session")
def rejillas():
    if not all((DATOS / "nuevo" / x).exists() for x in ("tbalc/min", "tdisc/base", "tctx")):
        pytest.skip("faltan las rejillas nuevas: corre.sh nuevo ...")
    return DATOS
