"""K134 (L71): las formas que convierten en 0 un valor que falta, cada una escrita de varias maneras, los casos vecinos que
no cuentan, y la lista congelada sobre arboles plantados en tmp."""

from __future__ import annotations

import ast
import os
import re
import runpy
import shutil
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import saltadas_lista as K_LISTA

RAIZ = Path(__file__).resolve().parents[1]
CHECKS = RAIZ / "harness" / "checks"
SH, PY, TSV = "K134-lo-ausente-no-es-cero.sh", "K134-ausentes.py", "K134-ausentes.tsv"
K = runpy.run_path(str(CHECKS / PY), run_name="k134")


def _py(fuente: str) -> list[tuple[str, str, int]]:
    return K["Python"](ast.parse(fuente)).salida


def _expresiones(fuente: str) -> list[str]:
    return [e for _, e, _ in _py(fuente)]


# ------------------------------------------------------------------ cada forma, de varias maneras
@pytest.mark.parametrize("fuente", [
    "y = x or 0", "y = x or 0.0", "y = float(x or 0)", "y = (x or 0) + 1", "y = x or Decimal(0)", "y = x or Decimal('0.0')",
    "y = x or z or 0", "y = [i or 0 for i in x]", "y = f(k=x or -0.0)", "y = (\n    x\n    or\n    0\n)", "y = f'{x or 0:.1f}'",
    "y = f'{a:{x or 0}}'", "CERO = Decimal(0)\ny = x or CERO", "y = lambda x: x or 0", "y = 0 if (x or 0) > 1 else None",
])
def test_or_cero(fuente):
    assert len(_py(fuente)) == 1, _py(fuente)


@pytest.mark.parametrize("fuente", [
    "y = d.get(k, 0)", "y = d.get('k', 0.0)", "y = d.get(k, default=0)", "y = (d or {}).get(k, Decimal('0'))",
    "y = d.get(\n    k,\n    0,\n)", "y = int(a.b['c'].get((x, y), 0))", "y = d.get(k, -0)", "y = f'{d.get(k, 0)}'",
])
def test_get_con_cero(fuente):
    assert len(_py(fuente)) == 1, _py(fuente)


@pytest.mark.parametrize("sql", [
    "SELECT COALESCE(x, 0)", "SELECT coalesce( x ,0.0 ) FROM t", "SELECT COALESCE(x, 0::numeric(20, 2))", "SELECT COALESCE(x, '0')",
    "SELECT COALESCE(x, CAST(0 AS float8))", "SELECT COALESCE(a, b, 0)", "SELECT COALESCE(\n  sum(x) FILTER (WHERE y > 0),\n  -- nada\n  0\n)",
    "SELECT COALESCE(x, (0))", "SELECT COALESCE(x, -0)", "SELECT COALESCE(x /* , ) */, 0)", "SELECT COALESCE(x, numeric '0')",
    "SELECT COALESCE(x -> ')', 0)", "DO $$ BEGIN PERFORM COALESCE(x, 0); END $$", "EXECUTE 'SELECT COALESCE(x, ''0'')'",
])
def test_coalesce_a_cero(sql):
    assert len(K["halla_sql"](sql)) == 1, K["halla_sql"](sql)
    assert len(_py(f"Q = {sql!r}")) == 1


@pytest.mark.parametrize(("fuente", "esperado"), [
    ('q = f"SELECT COALESCE({col}, 0) FROM t"', ["coalesce({col}, 0)"]),
    ('q = f"""SELECT COALESCE(SUM({a.b}),\n 0)"""', ["coalesce(sum({a.b}), 0)"]),
    ('q = "SELECT COALESCE(" + col + ", 0)"', ["coalesce({col}, 0)"]),
    ('q = ("SELECT COALESCE(x,"\n     " 0)")', ["coalesce(x, 0)"]),
    # el hueco de la f-cadena es Python: cuenta por su lado
    ('q = f"SELECT COALESCE({x or 0}, 0)"', ["coalesce({x or 0}, 0)", "x or 0"]),
    ("q = f\"SELECT {'COALESCE(a, 0)' if s else 'b'}\"", ["coalesce(a, 0)"]),
])
def test_sql_en_cadenas_f_y_sumadas(fuente, esperado):
    assert _expresiones(fuente) == esperado


def test_anidadas_cuentan_cada_una_y_con_su_linea():
    assert _expresiones("y = (d.get(k, 0) or 0)") == ["d.get(k, 0) or 0", "d.get(k, 0)"]
    assert _expresiones("y = a or (b or 0)") == ["b or 0"]
    assert [e for _, e, _ in K["halla_sql"]("SELECT COALESCE(SUM(COALESCE(x, 0)), 0)")] == [
        "coalesce(sum(coalesce(x, 0)), 0)", "coalesce(x, 0)"]
    fuente = 'class A:\n    def m(self):\n        def n(x):\n            return x or 0\n        return """\n  COALESCE(y, 0)"""\n'
    assert _py(fuente) == [("A.m.n", "x or 0", 4), ("A.m", "coalesce(y, 0)", 6)]


# ------------------------------------------------------------------ casos vecinos: ninguno cuenta
@pytest.mark.parametrize("fuente", [
    "y = x or 0.5", "y = x or None", "y = x or False", "y = x or ''", "y = x or '0'", "y = x or 1", "y = max(0, x)", "y = 0 or x",
    "y = x and 0", "y = not a or 0 <= b < c", "y = d.get(k)", "y = d.get(k, None)", "y = d.get(k, 1)", "y = d.get(0)",
    "y = d.get(k, False)", "y = os.environ.get('K', '0')", "y = x or [0]", "# x or 0\ny = 1", 'def f():\n    """x or 0 y COALESCE(x, 0)"""',
    'q = "SELECT COALESCE(a, b)"', 'q = "SELECT COALESCE(a, 0.5)"', 'q = "SELECT COALESCE(a, \'\')"', 'q = "SELECT COALESCE(a, false)"',
    'q = "SELECT COALESCE(a, b.c0)"', 'q = "SELECT COALESCE(0, a)"', 'q = "SELECT GREATEST(a, 0)"', 'q = "SELECT NULLIF(a, 0)"',
    'q = "SELECT a -- COALESCE(a, 0)"', 'q = "SELECT a /* COALESCE(a, 0) */"', 'q = "SELECT COALESCE(a, f(b, 0))"',
    'q = "SELECT COALESCE(a, 10)"', 'q = "SELECT COALESCE(a, 0 + b)"', 'q = f"SELECT COALESCE(a, {b})"',
])
def test_casos_vecinos(fuente):
    assert _py(fuente) == []


def test_la_clave_no_depende_de_como_se_escribe():
    a, b = _expresiones('y = d["k"] or 0'), _expresiones("y = (d['k']\n     or 0)")
    assert a == b == ["d['k'] or 0"]
    assert K["halla_sql"]("COALESCE( SUM( x ),0 )")[0][1] == K["halla_sql"]("coalesce(sum(x) , 0)")[0][1]


def test_el_objeto_de_cada_sentencia_sql():
    sql = ("CREATE OR REPLACE FUNCTION public.f(x int) RETURNS int AS $f$ BEGIN; RETURN COALESCE(x, 0); END $f$ LANGUAGE plpgsql;\n"
           "CREATE TABLE IF NOT EXISTS t (a int DEFAULT COALESCE(NULL, 0));\nUPDATE t SET a = COALESCE(a, 0);")
    assert [o for o, _, _ in K["halla_sql"](sql)] == ["public.f", "t", "<update>"]


# ------------------------------------------------------------------ el check entero
@pytest.fixture
def banco(tmp_path):
    """Un arbol minimo con su propia copia del check y de la lista."""
    checks = tmp_path / "harness" / "checks"
    for d in (checks, tmp_path / "app", tmp_path / "sql", tmp_path / "tests"):
        d.mkdir(parents=True)
    for f in (SH, PY):
        shutil.copy(CHECKS / f, checks / f)
    shutil.copy(RAIZ / "tests" / "saltadas_lista.py", tmp_path / "tests")
    (tmp_path / "tests" / "saltadas-permitidas.tsv").write_text("# nada\n")
    (tmp_path / "sql" / "s.sql").write_text("SELECT 1;\n")

    def corre(app: dict[str, str], lista: str):
        for p in (tmp_path / "app").iterdir():
            p.unlink()
        for nombre, texto in app.items():
            (tmp_path / "app" / nombre).write_text(texto)
        (checks / TSV).write_text(lista)
        return _corre(checks / SH, tmp_path)

    corre.raiz = tmp_path
    return corre


def _corre(sh: Path, arbol: Path):
    env = {k: v for k, v in os.environ.items() if k not in ("K134_REPO", "REPO")} | {"K134_REPO": str(arbol)}
    r = subprocess.run([str(sh)], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


UNA = "def f(x):\n    return x or 0\n"
LINEA = "app/a.py\tf\tx or 0\t1\t0 es verdad\tcuenta\n"


def test_igual_que_la_lista_es_verde_y_moverse_no_la_cambia(banco):
    for texto in (UNA, "\n\n# antes\n" + UNA, "def g():\n    pass\n\n\n" + UNA):
        rc, salida = banco({"a.py": texto}, LINEA)
        assert rc == 0 and salida.startswith("VERDE: 1 sitios") and "1 «0 es verdad», 0 «no puede faltar», 0 «falso»" in salida, salida


def test_uno_nuevo_uno_repetido_y_uno_en_otra_funcion_son_rojo(banco):
    for texto, frase in ((UNA + "def g(x):\n    return x or 0\n", "app/a.py:4 en g: x or 0 (hay 1, la lista tiene 0)"),
                         (UNA + "    return x or 0\n", "app/a.py:2,3 en f: x or 0 (hay 2, la lista tiene 1)")):
        rc, salida = banco({"a.py": texto}, LINEA)
        assert rc == 1 and salida.startswith("ROJO: 1 fallo(s): nuevo, lo que falta pasa a 0: ") and frase in salida, salida
        assert "Que hacer: si el valor puede faltar, deja None" in salida, salida


@pytest.mark.parametrize(("texto", "veces", "frase"), [
    ("def f(x):\n    return x\n", 1, "ya no esta (0 de 1), quitalo de la lista: app/a.py en f: x or 0"),
    (UNA, 2, "ya no esta (1 de 2), quitalo de la lista"),
])
def test_uno_que_desaparece_tiene_que_salir_de_la_lista(banco, texto, veces, frase):
    rc, salida = banco({"a.py": texto}, LINEA.replace("\t1\t", f"\t{veces}\t"))
    assert rc == 1 and frase in salida, salida


def test_fichero_renombrado_es_aviso_y_renombrado_con_uno_mas_es_rojo(banco):
    rc, salida = banco({"b.py": UNA}, LINEA)
    assert rc == 0 and "AVISO: app/a.py ahora es app/b.py" in salida, salida
    rc, salida = banco({"b.py": UNA + "def g(x):\n    return x or 0\n"}, LINEA)
    assert rc == 1, salida
    # si el viejo sigue ahi, no es un renombrado: es uno nuevo y otro que ya no esta
    rc, salida = banco({"a.py": "x = 1\n", "b.py": UNA}, LINEA)
    assert rc == 1 and "2 fallo(s)" in salida, salida


@pytest.mark.parametrize("lista", [
    LINEA.replace("0 es verdad", "no puede faltar"), LINEA.replace("0 es verdad\tcuenta", "falso\ttest_x.py::test_y"),
    LINEA.replace("0 es verdad\tcuenta", "falso\tAUS1-N8"), LINEA + LINEA, LINEA.replace("0 es verdad", "vale"), LINEA.replace("\tcuenta", "\t"), LINEA.replace("\t1\t", "\t0\t"), "app/a.py\tf\n"])
def test_lista_mal_escrita_es_no_medido(banco, lista):
    rc, salida = banco({"a.py": UNA}, lista)
    assert rc == 2 and salida.startswith("NO MEDIDO: K134-ausentes.tsv:"), salida


def test_un_py_que_no_se_lee_es_no_medido(banco):
    rc, salida = banco({"a.py": "def f(:\n"}, LINEA)
    assert rc == 2 and "app/a.py no se puede leer" in salida, salida


@pytest.mark.parametrize(("dias", "rc_esperado"), [(-1, 1), (0, 0), (1, 0)])
def test_la_lista_de_saltos_caduca_tambien_en_verify(banco, capsys, dias, rc_esperado):
    hoy = datetime.now(UTC).date()
    dia = (hoy + timedelta(days=dias)).isoformat()
    (banco.raiz / "tests" / "saltadas-permitidas.tsv").write_text(f"tests/test_x.py\tm\t{dia}\n")
    banco({"a.py": UNA}, LINEA)
    # en este proceso y con ese `hoy`: el del guion es el del reloj, y a medianoche ya no seria el mismo dia
    copia = runpy.run_path(str(banco.raiz / "harness" / "checks" / PY), run_name="k134")
    rc, salida = copia["comprueba"](banco.raiz, hoy), capsys.readouterr().out
    assert rc == rc_esperado and (f"caducada el {dia}: tests/test_x.py (m)" in salida) == (rc == 1), salida
    assert (K_LISTA.QUE_HACER in salida) == (rc == 1), salida


@pytest.mark.parametrize(("dias", "rc_esperado"), [(-2, 1), (2, 0)])
def test_el_guion_juzga_la_lista_de_saltos_con_su_propio_hoy(banco, dias, rc_esperado):
    """El caso de arriba le da el `hoy`; aqui lo pone el guion, que es como corre en verify y en la CI. Dos dias a cada lado:
    ni pasar la medianoche entre estas lineas y el guion cambia lo que tiene que decir."""
    dia = (datetime.now(UTC).date() + timedelta(days=dias)).isoformat()
    (banco.raiz / "tests" / "saltadas-permitidas.tsv").write_text(f"tests/test_x.py\tm\t{dia}\n")
    rc, salida = banco({"a.py": UNA}, LINEA)
    assert rc == rc_esperado and (f"caducada el {dia}: tests/test_x.py (m)" in salida) == (rc == 1), salida


def test_lo_que_hay_que_hacer_con_una_caducada_es_renovarla_no_quitarla():
    texto = K_LISTA.QUE_HACER
    assert "tests/saltadas-permitidas.tsv" in texto and "renueva la fecha a proposito, con su razon" in texto
    assert not re.search(r"caduc\w+[^;]*se quita", texto)


def test_cada_lista_da_solo_su_que_hacer(banco):
    suyo, otro = "Que hacer: si el valor puede faltar", "Que hacer con tests/saltadas-permitidas.tsv"
    rc, salida = banco({"a.py": UNA}, LINEA.replace("a.py", "z.py").replace("\tf\t", "\tg\t"))
    assert rc == 1 and suyo in salida and otro not in salida, salida
    (banco.raiz / "tests" / "saltadas-permitidas.tsv").write_text("tests/test_x.py\tm\n")  # mal escrita
    rc, salida = banco({"a.py": UNA}, LINEA)
    assert rc == 1 and "saltadas-permitidas.tsv:1: se espera" in salida and suyo not in salida and otro in salida, salida
    rc, salida = banco({"a.py": UNA + UNA}, LINEA)
    assert rc == 1 and suyo in salida and otro in salida, salida


# ------------------------------------------------------------------ los juicios (AUS-1)
FALSO = "falso\tAUS1-N8: test_x.py::test_y"


def _con(n: int, juicio: str) -> tuple[dict[str, str], str]:
    return {"a.py": "def f(x):\n" + "    x or 0\n" * n}, f"app/a.py\tf\tx or 0\t{n}\t{juicio}\n" if n else ""


def test_por_revisar_no_es_un_juicio_ni_una_vez(banco):
    assert K["TOPE_POR_REVISAR"] == 0 and "por revisar" not in K["JUICIOS"]
    rc, salida = banco(*_con(1, "por revisar\tno se"))
    assert rc == 1 and "1 «por revisar» en K134-ausentes.tsv: no es un juicio" in salida, salida


@pytest.mark.parametrize(("de_mas", "rc_esperado", "frase"), [
    (1, 1, "«falso» en K134-ausentes.tsv y el tope es {tope}: solo puede bajar"),
    (0, 0, None), (-1, 0, "AVISO: quedan {n} «falso»: baja TOPE_FALSOS a {n} en K134-ausentes.py")])
def test_el_tope_de_los_falsos_uno_a_cada_lado(banco, de_mas, rc_esperado, frase):
    """Cuenta las veces, no las lineas: un sitio repetido en la misma funcion tambien suma."""
    tope = K["TOPE_FALSOS"]
    n = tope + de_mas
    rc, salida = banco(*_con(n, FALSO))
    assert rc == rc_esperado and f"{n} «falso»" in salida, salida
    assert (frase.format(tope=tope, n=n) in salida) if frase else ("AVISO" not in salida and "tope" not in salida), salida


@pytest.mark.parametrize("juicio", ["0 es verdad\tcuenta", "no puede faltar\tNOT NULL: test_x.py::test_y"])
def test_los_que_son_verdad_o_no_pueden_faltar_no_cuentan_para_el_tope(banco, juicio):
    rc, salida = banco(*_con(K["TOPE_FALSOS"] + 5, juicio))
    assert rc == 0 and "solo puede bajar" not in salida, salida


def test_sin_la_lista_de_saltos_es_rojo_y_no_no_medido(banco):
    """El gate de K15 mide con este check el arbol de main, que aun no la tiene: un NO MEDIDO tumbaria cualquier PR."""
    (banco.raiz / "tests" / "saltadas-permitidas.tsv").unlink()
    rc, salida = banco({"a.py": UNA}, LINEA)
    assert rc == 1 and "falta tests/saltadas-permitidas.tsv" in salida, salida


# ------------------------------------------------------------------ el arbol de la rama
def test_el_arbol_de_la_rama_esta_en_verde_y_en_menos_de_20_s():
    t0 = time.monotonic()
    rc, salida = _corre(CHECKS / SH, RAIZ)
    tardo = time.monotonic() - t0
    assert rc == 0 and salida.startswith("VERDE") and "AVISO" not in salida, salida
    assert tardo < 20, tardo


def _filas() -> list[list[str]]:
    return [ln.split("\t") for ln in (CHECKS / TSV).read_text(encoding="utf-8").splitlines() if not ln.startswith("#")]


def test_la_lista_no_lleva_lineas_y_dice_lo_que_hay():
    filas = _filas()
    assert Counter({tuple(f[:3]): int(f[3]) for f in filas}) == Counter(h[:3] for h in K["halla"](RAIZ))
    assert {f[4] for f in filas} <= set(K["JUICIOS"])


def test_las_pruebas_que_cita_la_lista_existen_y_los_falsos_siguen_abiertos():
    """El check mira la forma de la cita (su arbol no lleva las pruebas); que exista, aqui."""
    estado = {c[0]: c[2] for c in (ln.split("\t") for ln in (RAIZ / "docs/HALLAZGOS.tsv").read_text(encoding="utf-8").splitlines()) if len(c) > 2}
    citas = {}
    for f in _filas():
        for cita in re.findall(r"\btest_\w+\.py::\w+", f[5]):
            citas.setdefault(cita, f[:3])
        assert f[4] != "falso" or {estado.get(h) for h in K["HALLAZGO"].findall(f[5])} == {"abierto"}, f
    assert len(citas) > 30
    for cita, fila in citas.items():
        fichero, prueba = cita.split("::")
        texto = (RAIZ / "tests" / fichero).read_text(encoding="utf-8")
        assert re.search(rf"^(async )?def {prueba}\(", texto, re.M), (cita, fila)


def test_k134_esta_en_el_gate_de_la_ci():
    orden = next(ln for ln in (RAIZ / ".github/workflows/ci.yml").read_text(encoding="utf-8").splitlines()
                 if ln.strip().startswith('CHECKS="'))
    assert f"harness/checks/{SH}" in orden
