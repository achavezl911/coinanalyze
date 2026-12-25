"""OJO2-4 · puerta72, condicion 9: una noche a la que le falta un control, y un control que no midio ninguna de las tres noches,
son «si» sin que ni la linea ni el detalle los nombren. El banco es el de tests/puerta72_banco.py."""

import json

import pytest
from banco_ojo2 import RAIZ

from tests.puerta72_banco import AHORA, Banco, p72

NOCHES = ("2026-12-26", "2026-12-27", "2026-12-28")
TODOS = sorted(f.stem for f in (RAIZ / "harness/checks").glob("K*.sh"))
CALLADO = "K113-las-paginas-que-refrescan"


@pytest.fixture
def pregunta(tmp_path, monkeypatch, capsys):
    b = Banco(tmp_path)
    for k, v in b.entorno().items():
        monkeypatch.setenv(k, v)
    for n in NOCHES:
        b.noches[n] = [(c, "VERDE") for c in TODOS]

    def _p():
        b.escribe()
        rc = p72.main(b.args("--json"), AHORA)
        d = json.loads(capsys.readouterr().out)
        p72.main(b.args("--detalle"), AHORA)
        return rc, d["condiciones"][8], json.dumps(d, ensure_ascii=False) + capsys.readouterr().out
    return b, _p


def test_control_las_tres_noches_enteras_son_si_y_un_rojo_no(pregunta):
    b, p = pregunta
    assert p()[0] == 0
    b.noches[NOCHES[1]] = [(c, "ROJO" if c == TODOS[20] else "VERDE") for c in TODOS]
    assert p()[1]["veredicto"] == "no"


@pytest.mark.parametrize("faltan", [1, 40])
def test_una_noche_a_la_que_le_faltan_controles_no_puede_ser_si_callando(pregunta, faltan):
    b, p = pregunta
    fuera = TODOS[20:20 + faltan]
    b.noches[NOCHES[1]] = [(c, "VERDE") for c in TODOS if c not in fuera]
    rc, c9, todo = p()
    assert c9["veredicto"] != "si" or fuera[0] in todo, (
        f"el 27-12 solo corrieron {len(TODOS) - faltan} de {len(TODOS)} controles y la 9 dice «{c9['veredicto']}», rc={rc}")


def test_un_control_que_no_midio_ninguna_de_las_tres_noches_no_puede_ser_si_callando(pregunta):
    b, p = pregunta
    callado = TODOS[20]
    for n in NOCHES:
        b.noches[n] = [(c, "NOMED" if c == callado else "VERDE") for c in TODOS]
    rc, c9, todo = p()
    assert c9["veredicto"] != "si" or callado in todo, f"{callado} no midio en 72 h y la 9 dice «{c9['veredicto']}», rc={rc}"
