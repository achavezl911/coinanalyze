"""Los guiones se importan por nombre; las pruebas que leen la cinta se saltan donde no esta la rejilla (rejilla.py)."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import DATOS, TRAMOS  # noqa: E402

con_datos = pytest.mark.skipif(not (DATOS / "min" / "BTC_binance_perpetuo_cierre.npy").exists(), reason="sin rejilla de minutos")
VEINTE = sorted(int(x) for x in np.random.default_rng(32052).integers(400 * 1440, TRAMOS["seleccion"][1], 20))
