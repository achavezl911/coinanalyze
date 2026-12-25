"""OPE1-N9 y N10 · lo que deploy-coinalyze borra o puede perder sin decirlo: el release al que volveria un rollback y el volcado previo.

El envoltorio de verdad en su banco (tests/test_deploy_wrapper.py)."""

from __future__ import annotations

import os
import time

import pytest
from test_deploy_poda import NUEVO, VIEJO, _banco, _planta
from test_deploy_wrapper import _current, _despliega, _x


def _intentos(b: dict, n: int) -> list[str]:
    """Las carpetas que dejan `n` despliegues que fallaron despues de VIEJO, el que corre."""
    rel = _carpeta(b)
    os.utime(rel / VIEJO, (time.time() - 30 * 86400,) * 2)
    shas = [f"{i:040x}" for i in range(1, n + 1)]
    for i, s in enumerate(shas):
        (rel / s / "app").mkdir(parents=True)
        (rel / s / "app/x.py").write_text("x = 1\n")
        os.utime(rel / s, (time.time() - (20 - i) * 86400,) * 2)
    return shas


def _carpeta(b: dict):
    return b["app"] / "releases"


@pytest.mark.parametrize("n", [3, 4, 6])
def test_el_release_al_que_se_vuelve_no_se_poda(tmp_path, n):
    """Con el nuevo quedan cinco. Con tres intentos cabe todo; con cuatro, el anterior seria el sexto: justo el que un rollback pide."""
    b = _banco(tmp_path, smoke_max=30)
    shas = _intentos(b, n)
    r = _despliega(b)
    assert r.returncode == 0 and _current(b) == NUEVO, r.stderr[-2000:]
    quedan = {p.name for p in _carpeta(b).iterdir() if p.is_dir()}
    borrados = shas[:max(0, n - 4)]
    assert quedan == {NUEVO, VIEJO, *shas} - set(borrados)
    assert [ln.split("deleting release ")[1] for ln in r.stderr.splitlines() if "prune: deleting release" in ln] == borrados[::-1]
    assert (f"prune: keeping {VIEJO} (rollback returns to it)" in r.stderr) == (n >= 4)
