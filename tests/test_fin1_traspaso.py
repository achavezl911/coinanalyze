"""FIN1-N3 · cada apartado de harness/bin/traspaso dice algo: «nada», «no se sabe» y «hay mas» son tres cosas."""
import os

import pytest
from test_ojo11_03 import corre, monta

COLA = "\n".join([f"K{i} hecho" for i in range(1, 62)] + [f"K{i} espera PUERTA {1 + i % 2}" for i in range(70, 77)]) + "\n"


def apartados(salida):
    trozos = salida.split("\n--- ")[1:]
    return {t.split(" ---\n", 1)[0]: t.split(" ---\n", 1)[1].split("\n=== FIN")[0].strip() for t in trozos}


def pon_gh(casa, guion):
    """Un `gh` propio delante: el de verdad saldria a la red."""
    (casa / "bin/gh").write_text(f"#!/bin/sh\n{guion}\n")
    os.chmod(casa / "bin/gh", 0o755)


@pytest.mark.parametrize("cola,espera,en_cola", [
    (None, "(NO SE SABE: no puedo leer ", "(NO SE SABE: no puedo leer "),
    ("", "(nada pendiente)", "(ningun check en la cola)"),
    ("K1 algo\n", "(nada pendiente)", "K1 algo"),
    ("K9 espera PUERTA 1", "1:K9 espera PUERTA 1", "K9 espera PUERTA 1"),  # la ultima linea, sin salto
])
def test_la_cola_y_lo_que_espera(tmp_path, cola, espera, en_cola):
    casa = monta(tmp_path, "traspaso")
    if cola is not None:
        (casa / "COLA.md").write_text(cola)
    a = apartados(corre(casa, "traspaso").stdout)
    assert a["ESPERANDO A ALEJANDRO"].startswith(espera) and a["COLA"].startswith(en_cola), a


@pytest.mark.parametrize("cuantas,mas", [(5, None), (6, 1), (7, 2)])
def test_lo_que_no_cabe_se_cuenta(tmp_path, cuantas, mas):
    casa = monta(tmp_path, "traspaso")
    (casa / "COLA.md").write_text("".join(f"K{i} espera PUERTA 1 {'x' * 100}\n" for i in range(cuantas)))
    renglones = apartados(corre(casa, "traspaso").stdout)["ESPERANDO A ALEJANDRO"].splitlines()
    assert len(renglones) == 5 + bool(mas) and all(len(x) <= 95 for x in renglones[:5])
    assert mas is None or renglones[-1].startswith(f"(y {mas} mas en ")


@pytest.mark.parametrize("gh,dice_pr,dice_ci", [("exit 1", "(gh no respondio)", "(gh no respondio)"), ("exit 0", "(ninguno)", "(ninguna corrida)"),
                                                ("echo 7 algo", "7 algo", "7 algo")])
def test_ningun_apartado_sale_vacio(tmp_path, monkeypatch, gh, dice_pr, dice_ci):
    casa = monta(tmp_path, "traspaso")
    pon_gh(casa, gh)
    guion = casa / "bin/traspaso"
    guion.write_text(guion.read_text().replace("set -u\n", f"set -u\nPATH={casa}/bin:$PATH\n", 1))
    a = apartados(corre(casa, "traspaso").stdout)
    assert len(a) == 8 and all(a.values()), a
    assert (a["PRs ABIERTOS"], a["CI"]) == (dice_pr, dice_ci)
    assert a["ARREGLADO (ultimas 8 lineas de CAMBIOS.md)"].startswith("(NO SE SABE")
    (tmp_path / "CAMBIOS.md").write_text("")
    assert apartados(corre(casa, "traspaso").stdout)["ARREGLADO (ultimas 8 lineas de CAMBIOS.md)"] == "(vacio)"


def test_con_todo_en_su_sitio_la_salida_no_cambia(tmp_path):
    """Los 60 primeros checks y los que esperan, como antes: solo se anade la linea de los que no caben."""
    casa = monta(tmp_path, "traspaso")
    (casa / "COLA.md").write_text(COLA)
    a = apartados(corre(casa, "traspaso").stdout)
    assert a["COLA"].splitlines()[:60] == COLA.splitlines()[:60] and a["COLA"].splitlines()[60].startswith("(y 8 mas")
    assert a["ESPERANDO A ALEJANDRO"].splitlines()[0] == "62:K70 espera PUERTA 1"
