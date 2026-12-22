"""zonas_estudio.informe: sin zonas barajadas en el ajuste o en la prueba no hay veredicto (Z5-20). Acumulador a mano."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
np = pytest.importorskip("numpy")
z = pytest.importorskip("zonas_estudio")

META, FMETA = {"huella": "prueba", "simbolos": {}}, {"simbolos": {}}
BUENA, AZAR = [100, 90, 10, 1.6], [100, 25, 75, 0.0]


def informe(aj_azar, pr_azar, celda=0, acc=None):
    """Una celda con 90 de 100 en los dos tramos en los cuatro esquemas, y los controles que se den (n, k, sl, neto)."""
    acc = np.zeros((4, 4, 2, 2, 3, len(z.zc.CLASES), 4, 2, z.NC)) if acc is None else acc
    for tramo, azar in ((0, aj_azar), (1, pr_azar)):
        acc[:, 0, 0, tramo, 0, celda, 0, 0, 0] = BUENA
        acc[:, 0, 1, tramo, 0, celda, 0, 0, 0] = azar
    return acc, z.informe(acc, META, FMETA)


def fila(out, i=0):
    return dict(zip(out["campos"], out["filas"][i], strict=True))


def test_con_controles_en_los_dos_tramos_pasa():
    _, out = informe(AZAR, AZAR)
    f = fila(out)
    assert (f["veredicto"], f["azar"], f["azar_ajuste"], f["n_azar"]) == ("PASA", 0.25, 0.25, 100)
    assert out["cuenta"]["pasan"] == out["cuenta"]["pasarian_sin_corregir"] == 1 and out["cuenta"]["sin_azar"] == 0


@pytest.mark.parametrize("aj, pr, por_que, candidata", [
    (AZAR, [0] * 4, "sin azar en prueba", 1),
    ([0] * 4, AZAR, "sin azar en ajuste", 0),
    ([0] * 4, [0] * 4, "sin azar en ajuste ni en prueba", 0),
])
def test_sin_controles_no_pasa_y_dice_por_que(aj, pr, por_que, candidata):
    _, out = informe(aj, pr)
    f, c = fila(out), out["cuenta"]
    assert (f["veredicto"], f["candidata"]) == (por_que, candidata)
    assert (c["pasan"], c["pasarian_sin_corregir"], c["sin_azar"], c["candidatas"]) == (0, 0, 1, candidata)
    assert f["azar"] == (0.25 if pr[0] else None) and f["azar_ajuste"] == (0.25 if aj[0] else None)     # no 0 %


def test_un_solo_control_ya_es_una_tasa_y_un_cero_de_verdad_es_un_cero():
    _, out = informe([1, 0, 1, 0.0], [1, 0, 1, 0.0])
    f = fila(out)
    assert (f["veredicto"], f["azar"], f["azar_ajuste"], f["n_azar"]) == ("PASA", 0.0, 0.0, 1)
    _, out = informe(AZAR, [1, 1, 0, 0.0])                          # un control que acierta: tasa 1, no se supera
    assert fila(out)["veredicto"] == "no"


def test_una_celda_sin_azar_no_toca_a_las_demas():
    acc, solo = informe(AZAR, AZAR)
    _, dos = informe([0] * 4, AZAR, celda=1, acc=acc)
    assert dos["filas"][0] == solo["filas"][0]
    assert dos["cuenta"]["candidatas"] == solo["cuenta"]["candidatas"] and dos["cuenta"]["sin_azar"] == 1
