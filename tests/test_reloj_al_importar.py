"""LR4-R, LR4-S · ninguna prueba calcula «ahora» al importarse: lo hace en la prueba o en su accesorio.

Quien lo lee lo dice tests/reloj_al_importar.py, que recoge las pruebas en otro proceso con el reloj espiado. Que hacer si cae
un fichero nuevo: un accesorio que ponga el instante al empezar cada prueba (el `_instante_de_la_prueba` de test_libro.py) y, si
la prueba crea su esquema y va mas alla de hoy, otra lectura con el esquema ya creado (`_instantes` en test_orderflow.py).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from reloj_al_importar import SALIDA, Excepcion, juzga, lectores, lecturas

RAIZ = Path(__file__).resolve().parents[1]
EXCEPCIONES = {
    "tests/test_compara_rutas.py": Excepcion(
        "INICIO = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)",
        ("RELOJ_DEL_DATO", "FOOTPRINT", "CAZA"), ("tests/test_t19_convenio_simbolo.py",),
        "_planta crea las particiones de ese mismo INICIO, y quien toma INICIO lo usa con _planta"),
    "tests/test_k01b_archivo.py": Excepcion(
        "HOY = dt.datetime.now(dt.UTC).strftime('%Y%m%d')", ("ENC",), (),
        "no llega a la base: es la fecha en el nombre de una copia, que nadie compara con hoy"),
    "tests/test_l18_saltadas.py": Excepcion(
        "HOY = datetime.now(UTC).date()", ("LEJOS",), (),
        "no llega a la base: caducidades de ayer y de dentro de 30 dias, que siguen siendolo al dia siguiente"),
}
CABECERA = ("import asyncio\nimport datetime as dt\nimport functools\nimport importlib\nimport threading\nimport time\n"
            "from collections import defaultdict\nfrom dataclasses import dataclass, field\n"
            "from datetime import UTC, date, datetime, timedelta\nfrom pathlib import Path\nimport pytest\n")
# lo que las formas importan: ninguno lee el reloj al importarse, salvo app.arranque, que lo lee para si
AYUDAS = {
    "tests/ayuda.py": "from datetime import UTC, datetime\nReloj = datetime\ndef ahora():\n    return datetime.now(UTC)\n",
    "tests/reexporta.py": "from ayuda import ahora\nimport ayuda as otro\n",
    "tests/paquete/__init__.py": "from .dentro import ahora\n",
    "tests/paquete/dentro.py": "from time import time as ahora\n",
    "tests/clases.py": "import time\nclass C:\n    hora = property(lambda s: time.time())\n    def ya(self):\n        return time.time()\n"
                       "    @classmethod\n    def de(cls):\n        return time.time()\n",
    "app/__init__.py": "", "app/util.py": "from datetime import UTC, datetime\ndef ahora():\n    return datetime.now(UTC)\n",
    "app/arranque.py": "import time\nINICIADO = time.time()\n",
}
LEEN = [
    # directas
    "AHORA = datetime.now(UTC)", "AHORA = dt.datetime.now(dt.UTC)", "HOY = date.today()", "HOY = dt.date.today()",
    "AHORA = datetime.today()", "AHORA = datetime.utcnow()", "M = int(time.time()) // 60", "M = time.time_ns()", "HOY = time.strftime('%Y')", "T = time.gmtime()",
    "T0 = datetime.now(UTC).replace(hour=0) - timedelta(days=1)", "FILAS = [(datetime.now(UTC), k) for k in range(3)]",
    "A, B = 1, datetime.now(UTC)", "CASOS = {'a': [datetime.now(UTC)]}", "if True:\n    AHORA = datetime.now(UTC)",
    "class C:\n    ahora = datetime.now(UTC)", "class C:\n    class D:\n        ahora = datetime.now(UTC)",
    "try:\n    T = time.time()\nexcept OSError:\n    T = 0", "AHORA: datetime = datetime.now(UTC)", "T = time.localtime(None)",
    "with pytest.MonkeyPatch.context():\n    T = time.time()", "CASOS = {}\nCASOS.setdefault('a', time.time())",
    "T = time.asctime()", "T = time.ctime()", "T = time.localtime()", "T = time.clock_gettime(time.CLOCK_REALTIME)",
    "T = time.clock_gettime_ns(time.CLOCK_REALTIME)", "T = f'{datetime.now(UTC):%Y}'", "T = next(time.time() for _ in 'a')",
    "if __name__ != '__main__':\n    T = time.time()",
    # con otro nombre
    "ahora = datetime.now\nT = ahora(UTC)", "from time import time as reloj\nT = reloj()", "D = dt.datetime\nT = D.now()",
    "Reloj = datetime\nT = Reloj.now(UTC)", "Dia = date\nT = Dia.today()", "reloj = time\nT = reloj.time()", "reloj = dt\nT = reloj.date.today()",
    "D: type = datetime\nT = D.now(UTC)", "D, Z = datetime, UTC\nT = D.now(Z)", "A = B = datetime\nT = B.now(UTC)",
    "def _a():\n    D = datetime\n    return D.now(UTC)\nT = _a()", "from ayuda import Reloj\nT = Reloj.now()",
    "def _ahora():\n    return time.time()\nreloj = _ahora\nT = reloj()", "T = (D := datetime).now(UTC)", "for D in (datetime,):\n    T = D.now(UTC)",
    "RELOJES = {'utc': datetime.now}\nT = RELOJES['utc'](UTC)", "T = getattr(datetime, 'n' + 'ow')(UTC)",
    "T = functools.partial(datetime.now, UTC)()", "T = list(map(datetime.now, [UTC]))", "T = next(iter(time.time, None))",
    "T = defaultdict(time.time)['a']", "class Mia(datetime):\n    pass\nT = Mia.now(UTC)", "from ayuda import *\nT = Reloj.now()",
    # una funcion llamada al importar
    "def _ahora():\n    return datetime.now(UTC)\nT = _ahora()", "_ahora = lambda: datetime.now(UTC)\nT = _ahora()",
    "def _a():\n    return _b()\ndef _b():\n    return time.time()\nT = _a()", "def _a(k):\n    return datetime.now(UTC)\nT = list(map(_a, range(3)))",
    "T = sorted([1], key=lambda _: time.time())", "def _a():\n    def dentro():\n        return time.time()\n    return dentro()\nT = _a()",
    "async def _a():\n    return datetime.now(UTC)\nT = asyncio.run(_a())", "class C:\n    def __init__(self):\n        self.t = time.time()\nCASOS = [C()]",
    "from app.util import ahora\nT = ahora()", "from reexporta import ahora\nT = ahora()", "import reexporta\nT = reexporta.otro.ahora()",
    "from paquete import ahora\nT = ahora()", "from paquete.dentro import ahora\nT = ahora()", "from clases import C\nT = C().ya()",
    "from clases import C\nT = C.de()", "from clases import C\nT = C().hora", "T = importlib.import_module('ayuda').ahora()",
    "def _pon(f):\n    f.t = time.time()\n    return f\n@_pon\ndef test_x():\n    pass", "@lambda f: (time.time(), f)[1]\ndef test_x():\n    pass",
    "@dataclass\nclass F:\n    t: float = field(default_factory=time.time)\nCASOS = [F()]",
    "class B:\n    def __init_subclass__(cls):\n        cls.t = time.time()\nclass C(B):\n    pass",
    "exec('T = time.time()')", "from email.utils import formatdate\nT = formatdate()",
    # valores por omision y parametros
    "def f(t=datetime.now(UTC)):\n    return t", "def f(*, t=datetime.now(UTC)):\n    return t", "f = lambda t=time.time(): t",
    "ahora = datetime.now\ndef f(t=ahora(UTC)):\n    return t", "from ayuda import ahora\ndef f(t=ahora()):\n    return t",
    "@pytest.mark.parametrize('t', [datetime.now(UTC)])\ndef test_x(t):\n    pass",
    "D = datetime\n@pytest.mark.parametrize('t', [D.now(UTC)])\ndef test_x(t):\n    pass",
    "@pytest.fixture(params=[datetime.now(UTC)])\ndef t(request):\n    return request.param",
    # al recoger, ya importado; y en otro hilo
    "def pytest_generate_tests(metafunc):\n    metafunc.parametrize('t', [time.time()])\ndef test_x(t):\n    pass",
    "L = []\nh = threading.Thread(target=lambda: L.append(time.time()))\nh.start()\nh.join()",
]
NO_LEEN = [
    "T = datetime(2026, 1, 1, tzinfo=UTC)", "T = datetime.fromtimestamp(0, UTC)", "T = time.gmtime(0)", "T = time.strftime('%Y', time.gmtime(0))",
    "T = time.asctime(time.gmtime(0))", "T = time.clock_gettime(time.CLOCK_MONOTONIC)", "T = time.perf_counter()", "D = dt.datetime",
    "def test_x():\n    return datetime.now(UTC)", "@pytest.fixture(autouse=True)\ndef _t():\n    global T\n    T = datetime.now(UTC)",
    "_ahora = lambda: datetime.now(UTC)", "CORTES = {'a': lambda: datetime.now(UTC)}", "class C:\n    def f(self):\n        return time.time()",
    "class C:\n    def __init__(self):\n        self.t = time.time()", "class C:\n    def f(self):\n        return time.time()\nc = C()",
    "def _a():\n    def test_y():\n        return time.time()\n    return test_y\ntest_y = _a()", "T = '''datetime.now(UTC)'''  # datetime.now(UTC)",
    "if __name__ == '__main__':\n    print(time.time())", "if __name__ == '__main__' and True:\n    print(time.time())",
    "T = time.monotonic()", "def f(t: 'datetime.now(UTC)' = None):\n    return t", "from ayuda import ahora\nT = ahora",
    "T = (lambda: 1)() or sorted([1], key=lambda _: time.time())", "import app.arranque", "import gzip\nT = gzip.compress(b'a')", "import logging\nlogging.getLogger('lr4s').warning('a')",
    "def a(n):\n    return b(n - 1) if n else 0\ndef b(n):\n    return a(n)\nT = a(3)",
]
# lo que la cabecera de reloj_al_importar.py dice que no ve: si una deja de serlo, se quita de alli
LIMITES = [
    "from app.arranque import INICIADO\nT = INICIADO", "import subprocess\nT = subprocess.check_output(['date'])",
    "T = Path(__file__).stat().st_mtime", "import uuid\nT = uuid.uuid1()", "if False:\n    T = time.time()", "pytest.skip('no', allow_module_level=True)\nT = time.time()",
]


def _planta(raiz: Path, ficheros: dict[str, str]) -> Path:
    for nombre, texto in ficheros.items():
        (raiz / nombre).parent.mkdir(parents=True, exist_ok=True)
        (raiz / nombre).write_text(texto, encoding="utf-8")
    return raiz


def test_ningun_fichero_de_pruebas_lee_el_reloj_al_importarse():
    fallos = juzga(RAIZ, lecturas(RAIZ), EXCEPCIONES)
    assert not fallos, "leen el reloj al importarse; calculalo en la prueba o en su accesorio:\n" + "\n".join(fallos)


def test_las_excepciones_son_pocas_y_llevan_su_razon():
    assert len(EXCEPCIONES) <= 3, "solo puede encoger"
    assert all(len(e.razon) > 40 for e in EXCEPCIONES.values())


@pytest.fixture(scope="module")
def plantados(tmp_path_factory) -> dict[str, list[int]]:
    """Todas las formas en un solo arbol, cada una en su fichero: se recogen de una vez."""
    formas = {f"tests/test_{que}_{i}.py": CABECERA + texto + "\n" for que, lista in (("lee", LEEN), ("no", NO_LEEN), ("limite", LIMITES))
              for i, texto in enumerate(lista)}
    return lectores(_planta(tmp_path_factory.mktemp("formas"), AYUDAS | formas))


@pytest.mark.parametrize("i", range(len(LEEN)), ids=lambda i: LEEN[i].splitlines()[-1][:60])
def test_cada_forma_de_leerlo_al_importar_sale(plantados, i):
    assert f"tests/test_lee_{i}.py" in plantados, LEEN[i]


@pytest.mark.parametrize("i", range(len(NO_LEEN)), ids=lambda i: NO_LEEN[i].splitlines()[-1][:60])
def test_lo_que_corre_en_la_prueba_o_no_es_el_reloj_no_sale(plantados, i):
    assert f"tests/test_no_{i}.py" not in plantados, NO_LEEN[i]


@pytest.mark.parametrize("i", range(len(LIMITES)))
def test_los_limites_que_dice_la_cabecera_lo_son(plantados, i):
    assert f"tests/test_limite_{i}.py" not in plantados, LIMITES[i]


def test_ninguna_ayuda_carga_con_la_lectura_de_quien_la_llama(plantados):
    assert not {f for f in plantados if not f.startswith("tests/test_lee_")}


def test_a_traves_de_otro_modulo_y_con_su_linea(tmp_path):
    _planta(tmp_path, AYUDAS | {
        "tests/test_x.py": "from ayuda import ahora\nX = 1\nT = ahora()\n", "tests/test_y.py": "from app import util\nT = [util.ahora() for _ in 'ab']\n",
        "tests/test_z.py": "from ayuda import ahora\nT = ahora\n",
        # una constante que otro calcula: la lectura es de quien la calcula, este en tests/ o en tools/
        "tests/comun.py": "import time\n\nAYER = time.time() - 86400\n", "tests/test_c.py": "from comun import AYER\nT0 = AYER + 1\n",
        "tools/reloj_t.py": "import time\nY = 1\nHOY = time.time()\n", "tests/test_t.py": "from tools.reloj_t import HOY\nT0 = HOY + 1\n",
        "tests/sub/__init__.py": "", "tests/sub/ayuda2.py": "from datetime import datetime as D\nahora = D.now\n",
        "tests/sub/test_r.py": "from .ayuda2 import ahora\nT = ahora()\n"})
    assert lectores(tmp_path) == {"tests/comun.py": [3], "tests/sub/test_r.py": [2], "tests/test_x.py": [3], "tests/test_y.py": [2],
                                  "tools/reloj_t.py": [3]}


def test_si_algo_no_se_puede_importar_no_hay_veredicto(tmp_path):
    _planta(tmp_path, {"tests/test_a.py": "def test_a():\n    pass\n", "tests/test_b.py": "import no_existe_zz\n"})
    with pytest.raises(RuntimeError, match="no_existe_zz"):
        lectores(tmp_path)


def test_fuera_de_su_proceso_no_cambia_ningun_reloj():
    """Este mismo proceso lo importa: el reloj de la suite es el de siempre."""
    r = subprocess.run([sys.executable, "-c", "import time, datetime; antes = time.time, dict(datetime.datetime.__dict__)\nimport reloj_al_importar\n"
                        "assert antes == (time.time, dict(datetime.datetime.__dict__))"], env={k: v for k, v in os.environ.items() if k != SALIDA},
                       cwd=Path(__file__).parent, capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0, r.stderr


# --------------------------------------------------------------------------------------- las excepciones, por lo que leen
CONSENTIDO = {"tests/test_e.py": Excepcion("INICIO = datetime.now(UTC)", ("FIN",), ("tests/test_u.py",), "")}
E = ("from datetime import UTC, date, datetime, timedelta\nINICIO = datetime.now(UTC)\nFIN = INICIO + timedelta(1)\nOTRA = 3\n"
     "def _planta():\n    return INICIO\ndef _sin():\n    return OTRA\n")
U = "def test_u():\n    from test_e import INICIO, _planta\n"


CASOS = [  # el fichero de la excepcion, otros que se plantan con el y que tiene que decir; None: nada
    (E, {}, None),
    (E.replace("now(UTC)\nFIN", "now(  UTC )  # con su comentario\nFIN"), {}, None),
    (E, {"v": "from test_e import _planta, _sin\nT = _sin()\ndef test_v():\n    _planta()\n"}, None),
    (E, {"v": "INICIO = 1\nT = INICIO\n# test_e\n"}, None),
    # otra lectura en el sitio de la consentida, dos en una linea, una mas
    (E.replace("INICIO = datetime.now(UTC)", "INICIO = datetime.now()"), {}, "lee"),
    (E.replace("INICIO = datetime.now(UTC)", "INICIO = datetime.now(UTC).replace(hour=0)"), {}, "lee"),
    (E.replace("INICIO = datetime.now(UTC)", "INICIO = datetime.now(UTC); HOY = date.today()"), {}, "lee"),
    (E.replace("INICIO = datetime.now(UTC)", "INICIO, HOY = datetime.now(UTC), date.today()"), {}, "lee"),
    (E + "HOY = date.today()\n", {}, "lee"),
    (E.replace("INICIO = datetime", "class datetime(datetime):\n    now = classmethod(lambda c, z: date.today())\nINICIO = datetime"), {}, "a traves de"),
    # algo mas que sale de ahi
    (E + "MANANA = INICIO + timedelta(1)\n", {}, "sale de ahi"), (E + "LUEGO = FIN\n", {}, "sale de ahi"),
    (E + "T = _planta()\n", {}, "sale de ahi"), (E + "f = _planta\nT = f()\n", {}, "sale de ahi"),
    (E + "CASOS = []\nCASOS.append(INICIO)\n", {}, "sale de ahi"), (E + "def f(t=INICIO):\n    return t\n", {}, "sale de ahi"),
    (E + "class C:\n    t = INICIO\n", {}, "sale de ahi"), (E.replace("FIN = INICIO + timedelta(1)\n", ""), {}, "sale de ahi"),
    # y otro fichero que lo toma
    (E, {"v": "from test_e import INICIO\nT = INICIO + 0 * INICIO.resolution\n"}, "test_v.py"), (E, {"v": "from test_e import FIN as F\n"}, "test_v.py"),
    (E, {"v": "import test_e as m\nT = m.INICIO\n"}, "test_v.py"), (E, {"v": "import importlib\nT = importlib.import_module('test_e').INICIO\n"}, "test_v.py"),
    (E, {"v": "import test_e\nT = getattr(test_e, 'INICIO')\n"}, "test_v.py"), (E, {"v": "from test_e import *\nT = INICIO\n"}, "test_v.py"),
    (E, {"v": "from test_e import _planta\nT = _planta()\n"}, "test_v.py"), (E, {"v": "import test_e\nT = test_e._planta()\n"}, "test_v.py"),
    (E, {"v": "def test_v():\n    from test_e import INICIO\n"}, "test_v.py"),
    (E, {"u": "def test_u():\n    pass\n"}, "lo usan []"), (E, {"u": "from test_e import INICIO\nT = INICIO\n"}, "test_u.py al importarse"),
    ("INICIO = 1\n", {}, "ya no lo lee"),
]


@pytest.mark.parametrize("i", range(len(CASOS)))
def test_una_excepcion_consiente_su_lectura_y_nada_mas(tmp_path, i):
    e, otros, dice = CASOS[i]
    _planta(tmp_path, {"tests/test_e.py": e, "tests/test_u.py": U} | {f"tests/test_{k}.py": v for k, v in otros.items()})
    fallos = juzga(tmp_path, lecturas(tmp_path), CONSENTIDO)
    assert (not fallos) if dice is None else any(dice in f for f in fallos), fallos


def test_lo_que_no_es_excepcion_se_dice_con_su_sitio(tmp_path):
    _planta(tmp_path, AYUDAS | {"tests/test_x.py": "import time\nfrom ayuda import ahora\nT = ahora()\nM = time.time()\n"})
    assert juzga(tmp_path, lecturas(tmp_path), {}) == ["tests/test_x.py:3 lee datetime.now en tests/ayuda.py:4", "tests/test_x.py:4 lee time.time"]
