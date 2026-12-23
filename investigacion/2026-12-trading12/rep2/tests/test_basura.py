"""R1: con todo lo posterior a T cambiado por basura, lo que se sabia en T no se mueve. 20 T por familia; cada una en su proceso."""
import subprocess
import sys
from pathlib import Path

import pytest

GUION = Path(__file__).resolve().parents[1] / "scripts" / "basura.py"


@pytest.mark.parametrize("familia", ["d1", "t49", "t48", "t52", "tctx"])
def test_basura_despues_de_t(familia, arbol, rejillas):
    r = subprocess.run([sys.executable, str(GUION), familia, "20"], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    assert "20 T; lo sabido no se mueve: True; la basura si cambia lo de despues: True" in r.stdout
