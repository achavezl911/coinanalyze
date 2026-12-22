"""LR4-R · ninguna prueba calcula «ahora» al importarse: lo hace en la prueba o en su accesorio.

La busqueda es de tests/reloj_al_importar.py, que lee el arbol de cada fichero. Que hacer si cae un fichero nuevo: un accesorio
que ponga el instante al empezar cada prueba (el `_instante_de_la_prueba` de test_libro.py) y, si la prueba crea su esquema y
va mas alla de hoy, otra lectura con el esquema ya creado (`_instantes` en test_orderflow.py).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from reloj_al_importar import lectores

RAIZ = Path(__file__).resolve().parents[1]
# fichero -> (lecturas del reloj al importarse, por que ahi no hace dano)
EXCEPCIONES = {
    "tests/test_compara_rutas.py": (1, "_planta crea las particiones de ese mismo INICIO, y otros ficheros de prueba lo importan"),
    "tests/test_k01b_archivo.py": (1, "no llega a la base: es la fecha en el nombre de una copia, que nadie compara con hoy"),
    "tests/test_l18_saltadas.py": (1, "no llega a la base: caducidades de ayer y de dentro de 30 dias, que siguen siendolo al "
                                      "dia siguiente"),
}
CABECERA = "import datetime as dt\nimport time\nfrom datetime import UTC, date, datetime, timedelta\nimport pytest\n"


def _planta(raiz: Path, **ficheros: str) -> dict[str, list[int]]:
    for nombre, texto in ficheros.items():
        fichero = raiz / (nombre.replace("__", "/") + ".py")
        fichero.parent.mkdir(parents=True, exist_ok=True)
        fichero.write_text(texto, encoding="utf-8")
    return lectores(raiz)


def test_ningun_fichero_de_pruebas_lee_el_reloj_al_importarse():
    hay = lectores(RAIZ)
    nuevos = {f: lineas for f, lineas in hay.items() if len(lineas) > EXCEPCIONES.get(f, (0, ""))[0]}
    assert not nuevos, f"leen el reloj al importarse (fichero: lineas); calculalo en la prueba o en su accesorio: {nuevos}"
    sobran = {f: n for f, (n, _) in EXCEPCIONES.items() if len(hay.get(f, [])) < n}
    assert not sobran, f"ya no lo leen: quitalos de EXCEPCIONES o baja su numero: {sobran}"


def test_las_excepciones_son_pocas_y_llevan_su_razon():
    assert len(EXCEPCIONES) <= 3, "solo puede encoger"
    assert all(n >= 1 and len(razon) > 40 for n, razon in EXCEPCIONES.values())


@pytest.mark.parametrize("linea", [
    "AHORA = datetime.now(UTC)", "AHORA = dt.datetime.now(dt.UTC)", "HOY = date.today()", "HOY = dt.date.today()",
    "AHORA = datetime.utcnow()", "M = int(time.time()) // 60", "M = time.time_ns()", "HOY = time.strftime('%Y')", "T = time.gmtime()",
    "T0 = datetime.now(UTC).replace(hour=0) - timedelta(days=1)", "FILAS = [(datetime.now(UTC), k) for k in range(3)]",
    "A, B = 1, datetime.now(UTC)", "CASOS = {'a': [datetime.now(UTC)]}", "if True:\n    AHORA = datetime.now(UTC)",
    "class C:\n    ahora = datetime.now(UTC)", "def f(t=datetime.now(UTC)):\n    return t", "def f(*, t=datetime.now(UTC)):\n    return t",
    "@pytest.mark.parametrize('t', [datetime.now(UTC)])\ndef test_x(t):\n    pass",
    "def _ahora():\n    return datetime.now(UTC)\nT = _ahora()", "_ahora = lambda: datetime.now(UTC)\nT = _ahora()",
    "ahora = datetime.now\nT = ahora(UTC)", "def _a():\n    return _b()\ndef _b():\n    return time.time()\nT = _a()",
    "def _a(k):\n    return datetime.now(UTC)\nT = list(map(_a, range(3)))", "T = (lambda: 1)() or sorted([1], key=lambda _: time.time())",
    "def _a():\n    def dentro():\n        return time.time()\n    return dentro()\nT = _a()",
    "from time import time as reloj\nT = reloj()", "try:\n    T = time.time()\nexcept OSError:\n    T = 0",
    "async def _a():\n    return datetime.now(UTC)\nimport asyncio\nT = asyncio.run(_a())", "AHORA: datetime = datetime.now(UTC)",
    "class C:\n    def __init__(self):\n        self.t = time.time()\nCASOS = [C()]",
])
def test_cada_forma_de_leerlo_al_importar_sale(tmp_path, linea):
    assert list(_planta(tmp_path, tests__test_x=CABECERA + linea + "\n")) == ["tests/test_x.py"]


@pytest.mark.parametrize("linea", [
    "T = datetime(2026, 1, 1, tzinfo=UTC)", "T = datetime.fromtimestamp(0, UTC)", "T = time.gmtime(0)", "T = time.strftime('%Y', time.gmtime(0))",
    "def test_x():\n    return datetime.now(UTC)", "@pytest.fixture(autouse=True)\ndef _t():\n    global T\n    T = datetime.now(UTC)",
    "_ahora = lambda: datetime.now(UTC)", "CORTES = {'a': lambda: datetime.now(UTC)}", "class C:\n    def f(self):\n        return time.time()",
    "class C:\n    def __init__(self):\n        self.t = time.time()", "class C:\n    def f(self):\n        return time.time()\nc = C()",
    "def _a():\n    def test_y():\n        return time.time()\n    return test_y\ntest_y = _a()", "T = '''datetime.now(UTC)'''  # datetime.now(UTC)",
    "if __name__ == '__main__':\n    print(time.time())", "if __name__ == '__main__' and True:\n    print(time.time())",
    "T = time.monotonic()", "def f(t: 'datetime.now(UTC)' = None):\n    return t",
])
def test_lo_que_corre_en_la_prueba_o_no_es_el_reloj_no_sale(tmp_path, linea):
    assert _planta(tmp_path, tests__test_x=CABECERA + linea + "\n") == {}


def test_a_traves_de_otro_modulo_y_con_su_linea(tmp_path):
    ayuda = "from datetime import UTC, datetime\ndef ahora():\n    return datetime.now(UTC)\n"
    assert _planta(tmp_path, tests__ayuda=ayuda, app__util=ayuda, app____init__="", tests__test_x="from ayuda import ahora\nX = 1\nT = ahora()\n",
                   tests__test_y="from app import util\nT = [util.ahora() for _ in 'ab']\n", tests__test_z="from ayuda import ahora\nT = ahora\n") == {
        "tests/test_x.py": [3], "tests/test_y.py": [2]}


def test_dos_que_se_llaman_entre_si_acaban(tmp_path):
    assert _planta(tmp_path, tests__test_x="def a():\n    return b()\ndef b():\n    return a()\nT = a()\n") == {}
