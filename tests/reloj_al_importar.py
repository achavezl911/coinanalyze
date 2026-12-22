"""Que modulos de tests/ leen el reloj AL IMPORTARSE (LR4-R), leyendo el arbol de cada fichero, no su texto.

Un instante calculado al importar es de cuando pytest recogio las pruebas, no de cuando corre la suya: si entre las dos
cosas pasan las 00:00Z, la particion de «ayer» o la de «hoy» ya no son las que se creyeron, y la prueba cae sin defecto.

Al importar se ejecuta el cuerpo del modulo y el de sus clases, los decoradores (los argumentos de parametrize) y los
valores por omision; el cuerpo de una funcion o de una lambda, no, salvo que algo de lo anterior la llame.
Por eso se sigue a las funciones llamadas, tambien a las de otro modulo de tests/, app/ o tools/ y a las que se
pasan como argumento (`map(_hace, ...)`), y crear un objeto es llamar a su `__init__`.

Lo que no ve: un reloj leido por un metodo (`Clase().metodo()`), a traves de `getattr` o en otro proceso, y el de un modulo
cargado con runpy o importlib. Tampoco avisa de lo que un modulo de app/ o scripts/ lee para si al importarse
(PROCESO_INICIADO de los colectores): eso no lo calcula la prueba.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

RELOJES = {f"datetime.{x}" for x in ("datetime.now", "datetime.utcnow", "datetime.today", "date.today")} | {
    "time.time", "time.time_ns", "time.gmtime", "time.localtime", "time.ctime", "time.strftime"}
# con el instante dicho no leen el reloj: cuantos argumentos hacen falta para eso
CON_INSTANTE = {"time.gmtime": 1, "time.localtime": 1, "time.ctime": 1, "time.strftime": 2}
FUNCION = (ast.FunctionDef, ast.AsyncFunctionDef)
AL_CREAR = {"__init__", "__new__", "__post_init__"}  # lo que corre al llamar a una clase
RAICES = ("tests", "tools", "tests/fixtures", "")  # como quedan en sys.path: un modulo de tests/ se importa por su nombre


def _punteado(n: ast.AST) -> str | None:
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute) and (antes := _punteado(n.value)):
        return f"{antes}.{n.attr}"
    return None


def _es_guion(n: ast.AST) -> bool:
    """`if __name__ == "__main__":` no corre al importar."""
    if not isinstance(n, ast.If):
        return False
    partes = n.test.values if isinstance(n.test, ast.BoolOp) and isinstance(n.test.op, ast.And) else [n.test]
    return any(isinstance(p, ast.Compare) and isinstance(p.ops[0], ast.Eq) and _punteado(p.left) == "__name__" for p in partes)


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


class Modulo:
    def __init__(self, fichero: Path, arbol: Arbol) -> None:
        self.arbol, self.cuerpo = arbol, ast.parse(fichero.read_text(encoding="utf-8"))
        self.nombres: dict[str, str] = {}  # lo importado: su nombre aqui -> su camino entero
        self.funciones: dict[str, list[ast.AST]] = {}  # tambien las de dentro de otra; con dos del mismo nombre, las dos
        metodos = {id(f) for n in ast.walk(self.cuerpo) if isinstance(n, ast.ClassDef) for f in n.body}
        for n in ast.walk(self.cuerpo):
            if isinstance(n, ast.Import):
                self.nombres |= {(a.asname or a.name.split(".")[0]): (a.name if a.asname else a.name.split(".")[0]) for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                self.nombres |= {a.asname or a.name: f"{n.module}.{a.name}" for a in n.names}
            elif isinstance(n, FUNCION) and id(n) not in metodos:
                self.funciones.setdefault(n.name, []).append(n)
            elif isinstance(n, ast.ClassDef):
                self.funciones.setdefault(n.name, []).extend(f for f in n.body if isinstance(f, FUNCION) and f.name in AL_CREAR)
            elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Lambda):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        self.funciones.setdefault(t.id, []).append(n.value)
        for n in self.cuerpo.body:  # `ahora = datetime.now`: el mismo reloj con otro nombre
            if isinstance(n, ast.Assign) and (camino := self._camino(n.value)) in RELOJES:
                self.nombres |= {t.id: camino for t in n.targets if isinstance(t, ast.Name)}

    def _camino(self, n: ast.AST) -> str | None:
        """El camino entero de un nombre: `dt.datetime.now` con `import datetime as dt` es datetime.datetime.now."""
        if not (punteado := _punteado(n)):
            return None
        cabeza, _, resto = punteado.partition(".")
        return ".".join(filter(None, (self.nombres.get(cabeza, cabeza), resto)))

    def lecturas(self, nodos: Iterator[ast.AST], vistas: set[tuple[int, str]]) -> Iterator[int]:
        """Las lineas de `nodos` que leen el reloj, ellas o lo que llaman."""
        for n in nodos:
            if not isinstance(n, ast.Call):
                continue
            camino = self._camino(n.func)
            if camino in RELOJES and len(n.args) < CON_INSTANTE.get(camino, 99):
                yield n.lineno
                continue
            for f in (n.func, *n.args, *(k.value for k in n.keywords)):
                pasada = self._camino(f)
                if f is not n.func and pasada in RELOJES:
                    yield n.lineno
                elif isinstance(f, ast.Lambda):  # `min(x, key=lambda ...)`: se da por llamada
                    if any(self.lecturas(al_importar(f.body), vistas)):
                        yield n.lineno
                elif pasada and self._llamada_lee(pasada, vistas):
                    yield n.lineno

    def _llamada_lee(self, camino: str, vistas: set[tuple[int, str]]) -> bool:
        modulo, nombre = self, camino
        if "." in camino:
            de, _, nombre = camino.rpartition(".")
            modulo = self.arbol.modulo(de)
        if modulo is None or nombre not in modulo.funciones or (id(modulo), nombre) in vistas:
            return False
        vistas = vistas | {(id(modulo), nombre)}
        partes = [p for f in modulo.funciones[nombre] for p in ([f.body] if isinstance(f, ast.Lambda) else f.body)]
        return any(modulo.lecturas((n for p in partes for n in al_importar(p)), vistas))


class Arbol:
    def __init__(self, raiz: Path) -> None:
        self.raiz, self._modulos = raiz, {}

    def modulo(self, nombre: str) -> Modulo | None:
        if nombre not in self._modulos:
            caminos = (self.raiz / r / (nombre.replace(".", "/") + ".py") for r in RAICES)
            fichero = next((c for c in caminos if c.is_file()), None)
            self._modulos[nombre] = Modulo(fichero, self) if fichero else None
        return self._modulos[nombre]


def lectores(raiz: Path) -> dict[str, list[int]]:
    """fichero de tests/ -> las lineas en que, al importarlo, se lee el reloj."""
    arbol, salen = Arbol(raiz), {}
    for fichero in sorted((raiz / "tests").rglob("*.py")):
        m = Modulo(fichero, arbol)
        if lineas := sorted(set(m.lecturas(al_importar(m.cuerpo), set()))):
            salen[str(fichero.relative_to(raiz))] = lineas
    return salen
