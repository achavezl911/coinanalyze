"""CTR1-N7: el control de un comprobador juzga con el ayudante de SU arbol.

Los comprobadores de 143 usan por defecto el arbol de /srv/coinanalyze/repo. Un control lanzado desde otro arbol que no diga el suyo
planta sus fallos en una pagina y la juzga con el ayudante de otra version: el 12-25 K111 y K112 salieron rojos con el caso bueno por eso.
"""
import re
from pathlib import Path

import pytest

CHECKS = Path(__file__).resolve().parents[1] / "harness" / "checks"
DEFECTO = re.compile(r"^REPO=\$\{(K\w+_REPO):-/srv/coinanalyze/repo\}", re.M)


def parejas():
    for sh in sorted(CHECKS.glob("K*-*.sh")):
        m = DEFECTO.search(sh.read_text())
        control = CHECKS / f"{sh.name.split('-')[0]}-control.bash"
        if m and control.exists():
            yield m[1], control


def test_hay_parejas_que_mirar():
    assert {v for v, _ in parejas()} >= {"K107_REPO", "K110_REPO", "K111_REPO", "K112_REPO", "K113_REPO", "K114_REPO"}


@pytest.mark.parametrize("variable, control", list(parejas()), ids=lambda x: getattr(x, "name", x))
def test_el_control_dice_su_arbol(variable, control):
    assert re.search(rf"(^|[\s(]){variable}=", re.sub(r"(?m)^\s*#.*$", "", control.read_text())), (
        f"{control.name} no pasa {variable}: el comprobador juzgaria con el ayudante de /srv/coinanalyze/repo")
