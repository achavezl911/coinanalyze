"""MED-6 item 19 · K07 sigue la omision de main hasta el run del PR que probo su mismo arbol, y lee ALLI el resumen.

La falta que escaparia: dar por bueno «sin resumen» esconderia un CI que no ejecuta pruebas. Todo lo que falte es NO
MEDIDO con su motivo. Dobles de gh, con las mismas ordenes que K19-control.bash.

NOC-1 · Que saltos: ninguno de la base y todos en la lista del mismo commit (harness/checks/K07-saltadas.py)."""

from __future__ import annotations

import os
import re

import pytest
from banco_checks import ROOT, arnes, corre, ejecutable

K07 = "K07-persistencia.sh"
A, B, SHA = "a" * 40, "b" * 40, "c" * 40
GH = """#!/bin/bash
case "$*" in
  "run list --workflow=ci.yml --branch main --status completed"*headSha*) printf '%s\\n' "$F_ULTIMO" ;;
  "run list --workflow=ci.yml --branch main --status completed"*) printf '%s\\n' "${F_ULTIMO%% *}" ;;
  "api "*"/runs/555/artifacts"*) [ -z "$F_CAE" ] || exit 1; printf '%s\\n' $F_MARCAS ;;
  "api "*"/runs/777/artifacts"*) [ -z "$F_CAE_PR" ] || exit 1; printf '%s\\n' $F_MARCAS_PR ;;
  "api -H Accept: application/vnd.github.raw+json "*"/contents/tests/saltadas-permitidas.tsv?ref=$F_SHA")
    [ -z "$F_CAE_LISTA" ] || { echo '{"message":"Not Found"}'; exit 1; }; printf '%s\\n' "$F_LISTA" ;;
  "api "*"/git/commits/"*) printf '%s\\n' "$F_ARBOL" ;;
  "run view 777 --json"*) [ -n "$F_PR" ] || exit 1; printf '%s\\n' "$F_PR" ;;
  "run view 555 --log") printf 'test\\tPytest\\t%s\\n' "$F_LOG" ;;
  "run view 777 --log") printf 'test\\tPytest\\t%s\\n' "$F_LOG_PR" ;;
  *) echo "gh doble: orden inesperada $*" >&2; exit 9 ;;
esac
"""
TRES = ("tests/test_a.py::test_uno (sin eso)", "tests/test_a.py::test_dos[x (y)] (hace falta MUESTRA_MERCADO y TEST_DATABASE_URL)",
        "tests/test_b.py::test_tres (sin aquello)")
LISTA = "# cabecera\ntests/test_a.py::test_uno\tm\t2027-03-31\ntests/test_a.py::test_dos[x (y)]\tm\t2027-03-31\ntests/test_b.py\tm\t2027-03-31"


def _log(pasan=5800, saltos=TRES, fuera=(), dice=None, saltan=None) -> str:
    n = len(saltos) + len(fuera)
    return "\n".join(["....s [100%]", "===== pruebas saltadas (L18) =====", *(f"permitida: {x}" for x in saltos),
                      *(f"FALLO: saltada y fuera de la lista: {x}" for x in fuera),
                      f"{n if dice is None else dice} saltada(s): {len(saltos)} permitida(s), {len(fuera)} fallo(s)",
                      f"==== {pasan} passed, {n if saltan is None else saltan} skipped in 900.00s ===="])


OMITE = f"omitido-arbol-{A}-run-777"
BUENO = {"F_ULTIMO": f"555 {SHA}", "F_CAE": "", "F_CAE_PR": "", "F_MARCAS": OMITE, "F_MARCAS_PR": f"arbol-{A} otro",
         "F_ARBOL": A, "F_PR": "success pull_request", "F_LOG": "nada que leer",
         "F_LOG_PR": _log(), "F_SHA": SHA, "F_LISTA": LISTA, "F_CAE_LISTA": ""}


def _corre(tmp_path, **f):
    arnes(tmp_path)
    ejecutable(tmp_path / "bin/gh", GH)
    return corre(tmp_path, K07, PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}", **{**BUENO, **f})


def test_el_resumen_se_lee_en_el_run_del_pr(tmp_path):
    rc, sale = _corre(tmp_path)
    assert rc == 0 and f"el PR de su mismo arbol ({A[:12]}, run 777, pull_request en success) paso 5800 tests saltando 3" \
        in sale, sale


def test_un_main_que_si_ejecuto_las_pruebas_dice_lo_de_siempre(tmp_path):
    rc, sale = _corre(tmp_path, F_MARCAS="", F_LOG=_log(), F_LOG_PR="", F_PR="")
    assert rc == 0 and sale == ("ci.yml define TEST_DATABASE_URL y el ultimo CI de main paso 5800 tests saltando 3, "
                               "ninguno de la base y todos en la lista de su commit (3 lineas) · su commit no esta en este clon: "
                               "solo se le exige el suelo fijo de 1200\n"), sale


@pytest.mark.parametrize(("cambia", "motivo"), [
    ({"F_PR": "success push"}, "que es de 'push' y no de un pull_request"),
    ({"F_PR": "failure pull_request"}, "que acabo en 'failure' y no en success"),
    ({"F_PR": "null pull_request"}, "que acabo en 'null' y no en success"),
    ({"F_PR": ""}, "ese run no se pudo leer"),
    ({"F_ARBOL": B}, "no es el MISMO arbol"),
    ({"F_ARBOL": ""}, "no se pudo leer el arbol de su commit"),
    ({"F_MARCAS_PR": f"arbol-{B}"}, "no consta que probara el MISMO arbol"),
    ({"F_MARCAS_PR": f"arbol-{A}x"}, "no consta que probara el MISMO arbol"),
    ({"F_CAE_PR": "1"}, "no se pudieron leer los artefactos de ese run"),
    ({"F_CAE": "1"}, "no deja leer sus artefactos"),
    ({"F_LOG_PR": "sin resumen"}, "el log del run 777 no trae resumen"),
    ({"F_MARCAS": ""}, "el log del run 555 no trae resumen"),
    ({"F_MARCAS": f"omitido-arbol-{A}"}, "el log del run 555 no trae resumen"),
    ({"F_CAE_LISTA": "1"}, f"no se pudo leer tests/saltadas-permitidas.tsv del commit {SHA[:12]}"),
    ({"F_LISTA": "tests/test_a.py sin tabuladores"}, "la lista de su commit no se deja leer"),
    ({"F_LOG_PR": "== 5800 passed, 3 skipped in 9s =="}, "no trae el apartado «pruebas saltadas (L18)»"),
    ({"F_LOG_PR": _log(dice=4)}, "trae 3 saltos con nombre y dice que son 4"),
    ({"F_LOG_PR": _log(dice=2)}, "trae 3 saltos con nombre y dice que son 2"),
    ({"F_ULTIMO": "null null"}, "no devolvio ningun run"),
    ({"F_ULTIMO": ""}, "no devolvio ningun run"),
])
def test_si_falta_algo_es_no_medido_con_su_motivo_y_nunca_verde(tmp_path, cambia, motivo):
    rc, sale = _corre(tmp_path, **cambia)
    assert rc == 2 and sale.startswith("NO MEDIDO") and motivo in sale, (rc, sale)


@pytest.mark.parametrize(("pasan", "rc_debido"), [(1200, 0), (1199, 1)])
def test_el_suelo_no_se_mueve_y_juzga_tambien_el_run_del_pr(tmp_path, pasan, rc_debido):
    rc, sale = _corre(tmp_path, F_LOG_PR=_log(pasan))
    assert rc == rc_debido and ("por debajo del suelo 1200" in sale) == bool(rc_debido), sale


# ---- NOC-1: los saltos
def _de_verdad() -> tuple[str, str]:
    """(las lineas de una corrida de verdad de las pruebas de la lista de 9e6e010d, sin nginx: 205 saltos, y esa lista)."""
    log = (ROOT / "tests/fixtures/k07_saltadas_205.txt").read_text(encoding="utf-8")
    ids = [x for x in re.findall(r" permitida: (\S+) \(", log) if not x.startswith("tests/test_nginx_instala_real.py")]
    return log, "\n".join(f"{x}\tm\t2027-03-31" for x in [*ids, "tests/test_nginx_instala_real.py"])


def _con(tmp_path, log, lista, saltan):
    return _corre(tmp_path, F_LOG_PR=f"{log}===== 7421 passed, {saltan} skipped in 2280.11s (0:38:00) =====", F_LISTA=lista)


def test_mas_de_cien_saltos_que_estan_en_la_lista_no_son_un_rojo(tmp_path):
    log, lista = _de_verdad()
    rc, sale = _con(tmp_path, log, lista, 205)
    assert rc == 0 and "saltando 205, ninguno de la base y todos en la lista de su commit (42 lineas)" in sale, sale
    assert log.count("permitida: tests/test_nginx_instala_real.py") == 164


@pytest.mark.parametrize("en_lista", [False, True])
@pytest.mark.parametrize("salto", [
    "tests/test_db.py::test_x (TEST_DATABASE_URL is not configured)", "tests/test_db.py::test_x (falta TEST_DATABASE_URL)",
    "tests/test_db.py::test_x (test PostgreSQL unavailable: [Errno 2])", "tests/test_db.py::test_x (sin binarios de postgres)",
    "tests/test_partitioning_postgres.py::test_x (por lo que sea)", "tests/test_partitioning_postgres.py (un modulo entero)"])
def test_un_salto_de_la_base_es_rojo_este_o_no_en_la_lista(tmp_path, salto, en_lista):
    log, lista = _de_verdad()
    log = log.replace("205 saltada(s)", f"permitida: {salto}\n206 saltada(s)")
    rc, sale = _con(tmp_path, log, lista + (f"\n{salto.split(' (')[0]}\tm\t2027-03-31" if en_lista else ""), 206)
    assert rc == 1 and f"1 de la base: la persistencia sigue sin ejecutarse ({salto[:160]})" in sale, sale
    assert "fuera de la lista" not in sale and "sin ningun salto" not in sale


def test_la_que_tiene_que_ver_con_la_base_pero_le_falta_otra_cosa_solo_vale_en_la_lista(tmp_path):
    """tests/test_l42_vivos_postgres.py pide el arbol de L42_BASE y test_rol_lectura.py un rol que cree roles: en la lista, bien."""
    log, lista = _de_verdad()
    for prueba, n in (("tests/test_l42_vivos_postgres.py", 1), ("tests/test_rol_lectura.py", 6)):
        sin = "\n".join(x for x in lista.splitlines() if not x.startswith(prueba))
        rc, sale = _con(tmp_path, log, sin, 205)
        assert rc == 1 and f"{n} de la base" in sale and prueba in sale, sale


@pytest.mark.parametrize(("log", "lista", "motivo"), [
    (_log(fuera=("tests/test_c.py::test_z (sin red)",)), LISTA, "1 fuera de la lista de su commit (tests/test_c.py::test_z (sin red))"),
    (_log(saltos=TRES[:2]), LISTA, "1 de la lista de su commit sin ningun salto (tests/test_b.py)"),
    (_log(saltan=4), LISTA, "pytest cuenta 4 saltos y solo 3 tienen nombre"),
    (_log(), LISTA.replace("test_uno\t", "test_un\t"), "1 fuera de la lista de su commit (tests/test_a.py::test_uno (sin eso))")])
def test_los_saltos_son_los_de_la_lista_de_su_commit_ni_uno_mas_ni_uno_menos(tmp_path, log, lista, motivo):
    rc, sale = _corre(tmp_path, F_LOG_PR=log, F_LISTA=lista)
    assert rc == 1 and motivo in sale and "la persistencia" not in sale, sale


def test_xdist_junta_saltos_en_el_resumen_y_vale_y_manda_el_ultimo_apartado(tmp_path):
    rc, sale = _corre(tmp_path, F_LOG_PR=_log(saltos=("tests/test_db.py::t (TEST_DATABASE_URL)",)) + "\n" + _log(saltan=1))
    assert rc == 0 and "saltando 1," in sale, sale


def test_sin_saltos_y_con_la_lista_vacia_es_verde(tmp_path):
    log = _log(saltos=()).replace(", 0 skipped", "")
    rc, sale = _corre(tmp_path, F_LOG_PR=log, F_LISTA="# nada")
    assert rc == 0 and "saltando 0," in sale and "(0 lineas)" in sale, sale
