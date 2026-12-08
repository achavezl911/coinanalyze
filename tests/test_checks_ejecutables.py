"""Todo harness/checks/*.sh del indice es 100755: verify da NOMED «sin bit de ejecucion» a un check que no lo es, y el modo
lo pone el indice, no el disco de quien lo escribio (K124 entro como 100644 en F1 X2, hallado al desplegar el 2026-12-07)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


def test_los_checks_sh_del_indice_son_ejecutables():
    if not shutil.which("git") or not (RAIZ / ".git").exists():
        pytest.skip("sin git o sin el repositorio")
    # safe.directory: otro usuario que el dueno del arbol (github-runner sobre el de root en 143) daria rc 128
    # tools/*.sh tambien: tools/banco_guardian.sh entro como 100644 en F1 PR 9 (un `git add` tras editarlo sin bit en disco)
    r = subprocess.run(["git", "-c", f"safe.directory={RAIZ}", "-C", str(RAIZ), "ls-files", "-s", "--", "harness/checks/*.sh",
                        "tools/*.sh"], capture_output=True, text=True, check=True)
    filas = [ln.split(None, 3) for ln in r.stdout.splitlines()]
    assert filas, "git ls-files no ve ningun harness/checks/*.sh"
    sin_bit = [f"{f[0]} {f[3]}" for f in filas if f[0] != "100755"]
    assert not sin_bit, "sin bit de ejecucion en el indice (git update-index --chmod=+x):\n" + "\n".join(sin_bit)
