"""Que modulos de tests/ y tools/ leen el reloj AL IMPORTARSE (LR4-R, LR4-S): se recogen las pruebas y se mira quien lo lee.

Un instante calculado al importar es de cuando pytest recogio las pruebas, no de cuando corre la suya: si entre las dos
cosas pasan las 00:00Z, la particion de «ayer» o la de «hoy» ya no son las que se creyeron, y la prueba cae sin defecto.

`lectores` corre `pytest --collect-only` en otro proceso, con este fichero de plugin: antes de importar nada cambia, dentro
de sus tipos, los relojes de datetime y los de `time` por otros que apuntan quien los llama. Se mira lo que se lee y no lo
que esta escrito: da igual el nombre que lleve el reloj, por que modulo llegue o quien lo llame. Hasta LR4-S se leia el
arbol de cada fichero, y cada alias que nadie habia previsto callaba (22 de las 48 formas de la auditoria). Cuestan lo mismo, unos 11 s, y no se
suman a la recogida de la suite. Una lectura es del modulo que se estaba importando; si nadie importaba, de quien la hizo
al recoger (pytest_generate_tests).

Lo que no ve:
  · lo que no corre aqui: una rama que no toca, lo que va detras de un salto del modulo entero, un modulo de tests/ o tools/
    que solo se importa con la prueba ya en marcha;
  · otro reloj: otro proceso (`date`), el now() de Postgres, la fecha de un fichero, uuid1 (lo lee su biblioteca en C);
  · lo que un modulo de app/, scripts/ o harness/ lee para si al importarse (PROCESO_INICIADO de los colectores) y la
    constante de una prueba que salga de ahi: el reloj lo leyo el modulo, no la prueba;
  · la hora que gzip o el registro de Python ponen en lo que escriben (SELLAN).

`lo_que_sale_de` y `quien_los_usa` si leen el texto, y solo el de las excepciones: a que mas llega la lectura consentida.
"""

from __future__ import annotations

import ast
import copy
import ctypes
import datetime
import gc
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from types import FrameType
from typing import NamedTuple

SALIDA = "RELOJ_AL_IMPORTAR_SALIDA"  # solo la pone `lecturas`, para su proceso: sin ella este modulo no cambia ningun reloj
DE_PRUEBA = ("tests/", "tools/")
SELLAN = {"gzip", "logging", "tarfile", "zipfile"}
# de `time`, lo que no dice que hora es. Se nombra lo que NO se vigila: una funcion nueva entra sola
NO_SON_LA_HORA = {"clock_getres", "clock_settime", "clock_settime_ns", "get_clock_info", "mktime", "monotonic", "monotonic_ns",
                  "perf_counter", "perf_counter_ns", "process_time", "process_time_ns", "pthread_getcpuclockid", "sleep",
                  "strptime", "thread_time", "thread_time_ns", "tzset"}
CON_INSTANTE = {"gmtime": 1, "localtime": 1, "ctime": 1, "asctime": 1, "strftime": 2}  # con esos argumentos ya dicen cual
RELOJES_DE_PARED = {getattr(time, n) for n in ("CLOCK_REALTIME", "CLOCK_TAI") if hasattr(time, n)} | {5}  # 5: REALTIME_COARSE
FUNCION = (ast.FunctionDef, ast.AsyncFunctionDef)


class Lectura(NamedTuple):
    fichero: str
    linea: int
    reloj: str
    donde: str  # fichero:linea que lo llama; si no es la misma linea, la lectura es indirecta


# ---------------------------------------------------------------------------------------------- en el proceso que recoge
class _Espia:
    def __init__(self, raiz: str, salida: str) -> None:
        self.raiz, self.salida, self.recogiendo = os.path.realpath(raiz) + os.sep, salida, False
        self.vistas: set[Lectura] = set()

    def _camino(self, marco: FrameType) -> str | None:
        """La ruta desde la raiz; entera si es de fuera; None si no es un fichero (lo que compila dataclass)."""
        nombre = marco.f_code.co_filename
        return None if nombre.startswith("<") else os.path.realpath(nombre).removeprefix(self.raiz)

    def apunta(self, reloj: str, marco: FrameType | None) -> None:
        if marco is None or marco.f_globals.get("__name__") in SELLAN:
            return
        donde = suelta = None
        while marco is not None:
            if (camino := self._camino(marco)) is not None:
                sitio = f"{camino}:{marco.f_lineno}"
                if donde is None and not camino.startswith("/"):
                    donde = sitio
                nuestro = camino.startswith(DE_PRUEBA)
                if marco.f_code.co_name == "<module>":  # el modulo que se estaba importando: suya es
                    if nuestro:
                        self.vistas.add(Lectura(camino, marco.f_lineno, reloj, donde or sitio))
                    if nuestro or suelta is None:
                        return
                if nuestro:
                    suelta = (camino, marco.f_lineno)
            marco = marco.f_back
        if suelta and self.recogiendo:
            self.vistas.add(Lectura(*suelta, reloj, donde or ""))

    def pon(self) -> None:
        for nombre in ("now", "utcnow"):  # today(), de date o de datetime, pregunta a time.time
            # Los tipos en C no dejan cambiar un atributo, pero su diccionario es uno normal: se cambia ahi. Una subclase con
            # el metodo cambiado no serviria: choca con las metaclases y con el isinstance de quien ya tiene la de verdad.
            tipo = gc.get_referents(datetime.datetime.__dict__)[0]
            tipo[nombre] = classmethod(self._de_clase(tipo[nombre], f"datetime.{nombre}"))
        ctypes.pythonapi.PyType_Modified(ctypes.py_object(datetime.datetime))  # que nadie siga con el que ya habia buscado
        for nombre in dir(time):
            if callable(real := getattr(time, nombre)) and not isinstance(real, type) and nombre not in NO_SON_LA_HORA:
                setattr(time, nombre, self._de_time(real, nombre))

    def _de_clase(self, real, reloj: str):
        def llama(cls, *a, **k):
            self.apunta(reloj, sys._getframe(1))
            return real.__get__(None, cls)(*a, **k)
        return llama

    def _de_time(self, real, nombre: str):
        def llama(*a):
            if nombre.startswith("clock_gettime"):
                lee = not a or a[0] in RELOJES_DE_PARED
            else:
                lee = len([x for x in a if x is not None]) < CON_INSTANTE.get(nombre, 99)
            if lee:
                self.apunta(f"time.{nombre}", sys._getframe(1))
            return real(*a)
        return llama


_ESPIA: _Espia | None = None
if SALIDA in os.environ:
    _ESPIA = _Espia(os.getcwd(), os.environ.pop(SALIDA))
    _ESPIA.pon()


def pytest_collection() -> None:
    if _ESPIA:
        _ESPIA.recogiendo = True


def pytest_collection_finish() -> None:
    if _ESPIA:
        Path(_ESPIA.salida).write_text(json.dumps(sorted(_ESPIA.vistas)), encoding="utf-8")


# --------------------------------------------------------------------------------------------------- en el de la prueba
def lecturas(raiz: Path) -> list[Lectura]:
    """Las lecturas del reloj al importar tests/ entero. Si algo no se puede importar no se ha medido, y es un error."""
    aqui = str(Path(__file__).resolve().parent)
    # sin lo de xdist (conftest copiaria la base otra vez) ni la cuenta de saltos de la CI
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_") and k != "GITHUB_ACTIONS"}
    entorno["PYTHONPATH"] = os.pathsep.join(filter(None, (aqui, os.environ.get("PYTHONPATH"))))
    with tempfile.TemporaryDirectory() as d:
        salida = Path(d) / "lecturas.json"
        r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-p", "no:xdist",
                            "-p", "reloj_al_importar", "tests"], cwd=raiz, env=entorno | {SALIDA: str(salida)},
                           capture_output=True, text=True, timeout=600, check=False)
        if r.returncode not in (0, 5) or not salida.is_file():  # 5: no hay ninguna prueba que recoger
            raise RuntimeError(f"no se pudo recoger tests/ (rc {r.returncode}), asi que no se sabe quien lee el reloj:\n"
                               f"{r.stdout[-3000:]}{r.stderr[-2000:]}")
        return [Lectura(*x) for x in json.loads(salida.read_text(encoding="utf-8"))]


def lectores(raiz: Path) -> dict[str, list[int]]:
    """fichero -> las lineas en que, al importarlo, se lee el reloj."""
    salen: dict[str, set[int]] = {}
    for x in lecturas(raiz):
        salen.setdefault(x.fichero, set()).add(x.linea)
    return {f: sorted(lineas) for f, lineas in sorted(salen.items())}


# --------------------------------------------------------------------- las excepciones: que leen y a que llega lo que leen
def _es_guion(n: ast.AST) -> bool:
    """`if __name__ == "__main__":` no corre al importar."""
    if not isinstance(n, ast.If):
        return False
    partes = n.test.values if isinstance(n.test, ast.BoolOp) and isinstance(n.test.op, ast.And) else [n.test]
    return any(ast.unparse(p) == "__name__ == '__main__'" for p in partes)


def al_importar(n: ast.AST) -> Iterator[ast.AST]:
    """Los nodos que se evaluan al ejecutar `n`, sin entrar en lo que solo corre cuando alguien llame."""
    if _es_guion(n):
        fuera = n.orelse
    elif isinstance(n, (*FUNCION, ast.Lambda)):
        fuera = [*n.args.defaults, *(d for d in n.args.kw_defaults if d)]
        if isinstance(n, FUNCION):
            fuera += n.decorator_list
    else:
        yield n
        fuera = ast.iter_child_nodes(n)
    for hijo in fuera:
        yield from al_importar(hijo)


def _texto(s: ast.stmt) -> str:
    """La sentencia; de una funcion, solo lo que corre al definirla."""
    if not isinstance(s, FUNCION):
        return ast.unparse(s)
    sin_cuerpo = copy.copy(s)
    sin_cuerpo.body = [ast.Expr(ast.Constant(...))]
    return ast.unparse(sin_cuerpo)


def _nombres(nodos: Iterable[ast.AST], modo: type = ast.Load) -> set[str]:
    return {n.id for n in nodos if isinstance(n, ast.Name) and isinstance(n.ctx, modo)}


class Excepcion(NamedTuple):
    lee: str  # la unica sentencia que puede leerlo, entera
    derivan: tuple[str, ...]  # lo que el mismo fichero calcula con ese instante al importarse, en su orden
    usan: tuple[str, ...]  # los otros ficheros que toman ese instante
    razon: str


class Rastro(NamedTuple):
    leen: list[str]  # las sentencias del modulo que leen el reloj
    derivan: list[str]  # lo que ponen las demas que, al importar, usan lo que aquellas calculan; sin nombre, su texto
    nombres: set[str]  # donde queda guardado ese instante
    funciones: set[str]  # las que lo usan cuando alguien las llame


def lo_que_sale_de(texto: str, lineas: Iterable[int]) -> Rastro:
    """Que sentencias hay en esas lineas y a que otras del mismo fichero llega el instante."""
    cuerpo, leen, derivan, nombres, funciones = ast.parse(texto).body, [], [], set(), set()
    for s in cuerpo:
        desde = min((d.lineno for d in getattr(s, "decorator_list", ())), default=s.lineno)
        if any(desde <= x <= s.end_lineno for x in lineas):
            leen.append(s)
            nombres |= _nombres(al_importar(s), ast.Store) | ({s.name} if isinstance(s, ast.ClassDef) else set())
    antes = None
    while antes != (antes := (len(nombres), len(funciones), len(derivan))):
        for s in (s for s in cuerpo if s not in leen):
            suyos = {s.name} if isinstance(s, (*FUNCION, ast.ClassDef)) else _nombres(al_importar(s), ast.Store)
            if _nombres(al_importar(s)) & (nombres | funciones):
                nombres |= set() if isinstance(s, FUNCION) else suyos
                if s not in derivan:
                    derivan.append(s)
            elif _nombres(ast.walk(s)) & (nombres | funciones):
                funciones |= suyos
    ponen = [s.name if isinstance(s, ast.ClassDef) else ", ".join(sorted(_nombres(al_importar(s), ast.Store))) or _texto(s)
             for s in cuerpo if s in derivan]
    return Rastro([_texto(s) for s in leen], ponen, nombres, funciones - nombres)


def quien_los_usa(raiz: Path, fichero: str, rastro: Rastro) -> list[str]:
    """Los demas ficheros de tests/ que toman de `fichero` ese instante; con «al importarse» si lo hacen, o llaman a algo que
    lo usa, sin esperar a la prueba."""
    modulo, salen = Path(fichero).stem, []

    def toma(nodos: list[ast.AST], entero: bool, buscados: set[str]) -> bool:
        """Si alguno de `nodos` importa uno de los nombres `buscados` o, con el modulo `entero` a mano, lo nombra."""
        for n in nodos:
            if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[-1] == modulo:
                if {a.name for a in n.names} & (buscados | {"*"}):
                    return True
            elif entero and (n.attr if isinstance(n, ast.Attribute) else n.value if isinstance(n, ast.Constant) else None) in buscados:
                return True
        return False

    for otro in sorted((raiz / "tests").rglob("*.py")):
        suyo, texto = str(otro.relative_to(raiz)), otro.read_text(encoding="utf-8")
        if suyo == fichero or modulo not in texto:
            continue
        nodos = list(ast.walk(arbol := ast.parse(texto)))
        corre = list(al_importar(arbol))
        entero = any(isinstance(n, (ast.Import, ast.ImportFrom)) and any(a.name.split(".")[-1] == modulo for a in n.names)
                     or isinstance(n, ast.Constant) and n.value in (modulo, f"tests.{modulo}") for n in nodos)
        traidas = {a.asname or a.name for n in nodos if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[-1] == modulo
                   for a in n.names if a.name in rastro.funciones}
        llama = traidas & _nombres(corre) or entero and any(isinstance(n, ast.Attribute) and n.attr in rastro.funciones for n in corre)
        if llama or toma(corre, entero, rastro.nombres):
            salen.append(f"{suyo} al importarse")
        elif toma(nodos, entero, rastro.nombres):
            salen.append(suyo)
    return salen


def juzga(raiz: Path, vistas: Iterable[Lectura], excepciones: dict[str, Excepcion]) -> list[str]:
    """Lo que hay que arreglar: una lectura sin excepcion, o una excepcion que ya no lee eso, o de la que sale algo mas."""
    por_fichero: dict[str, list[Lectura]] = {}
    for x in vistas:
        por_fichero.setdefault(x.fichero, []).append(x)
    fallos = [f"{f}: ya no lo lee; quitalo de EXCEPCIONES" for f in excepciones if f not in por_fichero]
    for f, suyas in por_fichero.items():
        if f not in excepciones:
            fallos += [f"{f}:{x.linea} lee {x.reloj}" + (f" en {x.donde}" if x.donde != f"{f}:{x.linea}" else "") for x in suyas]
            continue
        e, rastro = excepciones[f], lo_que_sale_de((raiz / f).read_text(encoding="utf-8"), {x.linea for x in suyas})
        fallos += [f"{f}:{x.linea} lee {x.reloj} a traves de {x.donde}: la lectura consentida es directa"
                   for x in suyas if x.donde != f"{f}:{x.linea}"]
        for que, hay, consentido in (("lee", rastro.leen, [ast.unparse(ast.parse(e.lee))]), ("sale de ahi", rastro.derivan, [*e.derivan]),
                                     ("lo usan", quien_los_usa(raiz, f, rastro), [*e.usan])):
            if hay != consentido:
                fallos.append(f"{f}: {que} {hay} y la excepcion consiente {consentido}")
    return fallos
