"""GUARDA DE PARCHES (fase 2, PR 24 · T16a): ningun parche de las pruebas muerde en el vacio.

Las pruebas parchean nombres de modulos de app/ (`setattr(api, "x", ...)`, `monkeypatch.setattr(mod, "x", ...)`,
`monkeypatch.setattr("app.mod.x", ...)`, `patch("app.mod.x")`, `patch.object(mod, "x")`). Cuando PR 25-27
muevan rutas de app/api.py a app/rutas/, un nombre que se va deja el parche de `setattr` CREANDO un atributo
que nadie lee, y la prueba sigue en verde sin probar nada. Esta prueba lee por AST (sin importar nada) cada
parche cuyo objetivo es un modulo de app/ y exige que el nombre siga ahi: definido en el modulo, o importado
Y LEIDO en el (un import que el modulo no usa es un nombre de paso: parchearlo no llega a nadie).
Los parches sobre objetos (una clase, SETTINGS) quedan fuera, contados.
"""

from __future__ import annotations

import ast
import shutil
from collections import Counter
from functools import cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PARCHEADORES = {"setattr", "delattr", "patch", "object"}  # setattr(...), mp.setattr, mock.patch, patch.object


@cache
def _fichero_de(raiz: Path, modulo: str) -> Path | None:
    base = raiz.joinpath(*modulo.split("."))
    for f in (base.with_suffix(".py"), base / "__init__.py"):
        if f.is_file():
            return f
    return None


def _ligaduras(raiz: Path, cuerpo: list[ast.stmt], hondo: bool) -> dict[str, str]:
    """nombre local -> modulo de app/ al que apunta, por los import (y import_module) de esas sentencias; `hondo`
    entra tambien en las funciones (el modulo cuenta los import de sus ayudantes)."""
    salida: dict[str, str] = {}
    pendientes = list(cuerpo)
    while pendientes:
        n = pendientes.pop()
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name == "app" or a.name.startswith("app."):
                    salida[a.asname or "app"] = a.name if a.asname else "app"
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module and (n.module + ".").startswith("app."):
            for a in n.names:
                if _fichero_de(raiz, f"{n.module}.{a.name}"):
                    salida[a.asname or a.name] = f"{n.module}.{a.name}"
        elif (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
              and isinstance(n.value, ast.Call) and getattr(n.value.func, "attr", None) == "import_module"
              and n.value.args and isinstance(n.value.args[0], ast.Constant)
              and str(n.value.args[0].value).startswith("app.")):
            salida[n.targets[0].id] = n.value.args[0].value
        if hondo or not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for campo in ("body", "orelse", "finalbody", "handlers"):
                pendientes.extend(getattr(n, campo, []))
    return salida


def _dotted(expr: ast.AST) -> str | None:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        base = _dotted(expr.value)
        return f"{base}.{expr.attr}" if base else None
    return None


def parches(raiz: Path) -> tuple[list[tuple[str, str, str]], Counter]:
    """(sitio, modulo, nombre) de cada parche sobre un modulo de app/, y el recuento de lo que queda fuera."""
    salida: list[tuple[str, str, str]] = []
    fuera: Counter = Counter()
    for f in sorted((raiz / "tests").rglob("*.py")):
        texto = f.read_text(encoding="utf-8")
        if "setattr" not in texto and "patch" not in texto:
            continue
        arbol = ast.parse(texto)
        # una pasada; cada funcion suma sus import a los de quien la envuelve (el ambito mas cercano manda)
        pendientes = [(arbol, _ligaduras(raiz, arbol.body, hondo=True))]
        while pendientes:
            n, ligaduras = pendientes.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                ligaduras = {**ligaduras, **_ligaduras(raiz, n.body, hondo=False)}
            pendientes.extend((h, ligaduras) for h in ast.iter_child_nodes(n))
            if not isinstance(n, ast.Call) or not n.args:
                continue
            nombre_f = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", None)
            if nombre_f not in PARCHEADORES or (nombre_f == "object" and _dotted(n.func) not in ("patch.object", "mock.patch.object")):
                continue
            sitio = f"{f.relative_to(raiz)}:{n.lineno}"
            primero = n.args[0]
            if isinstance(primero, ast.Constant) and isinstance(primero.value, str):  # "app.mod.nombre"
                if primero.value.startswith("app.") and nombre_f in ("setattr", "delattr", "patch"):
                    mod, _, nom = primero.value.rpartition(".")
                    if _fichero_de(raiz, mod):
                        salida.append((sitio, mod, nom))
                    else:
                        fuera["texto sobre un objeto de app/"] += 1
                continue
            if nombre_f == "patch" or len(n.args) < 2:
                continue
            camino = _dotted(primero)
            if camino is None:
                continue
            cabeza, _, cola = camino.partition(".")
            if cabeza not in ligaduras:
                fuera["objetivo que no es un import de app/"] += 1
                continue
            objetivo = ligaduras[cabeza] + (f".{cola}" if cola else "")
            nom = n.args[1]
            if not _fichero_de(raiz, objetivo):
                fuera["objeto de app/ (clase, SETTINGS...)"] += 1
            elif not (isinstance(nom, ast.Constant) and isinstance(nom.value, str)):
                fuera["nombre que no es un literal (sin resolver)"] += 1
            else:
                salida.append((sitio, objetivo, nom.value))
    salida.sort(key=lambda t: (t[0].rpartition(":")[0], int(t[0].rpartition(":")[2])))
    return salida, fuera


@cache
def _nombres_del_modulo(raiz: Path, modulo: str) -> tuple[frozenset, frozenset, frozenset, bool]:
    """(definidos, importados, leidos, hay import *) del nivel del modulo, con sus if/try/with,
    sin entrar en funciones ni clases (los leidos, en todo el fichero)."""
    arbol = ast.parse(_fichero_de(raiz, modulo).read_text(encoding="utf-8"))
    definidos, importados, estrella = set(), set(), False
    pendientes = list(arbol.body)
    while pendientes:
        s = pendientes.pop()
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definidos.add(s.name)
            continue
        if isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in s.targets if isinstance(s, ast.Assign) else [s.target]:
                definidos |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            for a in s.names:
                estrella |= a.name == "*"
                importados.add(a.asname or a.name.split(".")[0])
        for campo in ("body", "orelse", "finalbody", "handlers"):
            pendientes.extend(getattr(s, campo, []))
    leidos = {x.id for x in ast.walk(arbol) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}
    return frozenset(definidos), frozenset(importados), frozenset(leidos), estrella


def estado(raiz: Path, modulo: str, nombre: str) -> str:
    """«definido», «importado y leido», o el motivo por el que el parche no llega a nadie."""
    definidos, importados, leidos, estrella = _nombres_del_modulo(raiz, modulo)
    if nombre in definidos:
        return "definido"
    if nombre in importados:
        return "importado y leido" if nombre in leidos else "importado y NO leido: el parche no llega a nadie"
    return "sin resolver (import *)" if estrella else "AUSENTE del modulo"


def rotos(raiz: Path) -> list[str]:
    lista, _ = parches(raiz)
    salida = []
    for sitio, mod, nom in lista:
        e = estado(raiz, mod, nom)
        if e not in ("definido", "importado y leido"):
            salida.append(f"{sitio}: parchea {mod}.{nom}: {e}")
    return salida


def test_cada_parche_sobre_app_muerde_un_nombre_que_existe():
    lista, fuera = parches(RAIZ)
    nombres = {(m, n) for _, m, n in lista}
    assert len(lista) >= 300 and len(nombres) >= 150, (len(lista), len(nombres))  # el censo no se vacia en silencio
    assert any(m == "app.api" for m, _ in nombres)
    assert rotos(RAIZ) == []
    print(f"{len(lista)} parches sobre modulos de app/, {len(nombres)} nombres distintos,"
          f" {len({m for m, _ in nombres})} modulos; fuera: {dict(fuera)}")


def test_renombrar_un_nombre_parcheado_rompe_la_guarda(tmp_path):
    lista, _ = parches(RAIZ)
    # uno de la api (app/api.py o app/rutas/, adonde PR 25 movio las series) definido con def: el que
    # moveria el PR siguiente
    def fuente(m: str) -> str:
        return _fichero_de(RAIZ, m).read_text(encoding="utf-8")

    sitio, mod, nom, d = next((s, m, n, d) for s, m, n in lista for d in ("\ndef ", "\nasync def ")
                              if (m == "app.api" or m.startswith("app.rutas.")) and f"{d}{n}(" in fuente(m))
    (tmp_path / "tests").symlink_to(RAIZ / "tests")
    shutil.copytree(RAIZ / "app", tmp_path / "app")
    plantado = tmp_path / _fichero_de(RAIZ, mod).relative_to(RAIZ)
    plantado.write_text(fuente(mod).replace(f"{d}{nom}(", f"{d}{nom}_movido(", 1), encoding="utf-8")
    lineas = rotos(tmp_path)
    assert f"{sitio}: parchea {mod}.{nom}: AUSENTE del modulo" in lineas, lineas
    assert all(f"{mod}.{nom}:" in linea for linea in lineas), lineas


def test_un_import_que_el_modulo_no_lee_no_vale(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "app" / "__init__.py").write_text("")
    (tmp_path / "app" / "m.py").write_text("from json import dumps, loads\n\ndef f():\n    return loads('1')\n")
    (tmp_path / "tests" / "test_x.py").write_text(
        "import app.m as m\nfrom app import m as m2\n\ndef test(monkeypatch):\n"
        "    monkeypatch.setattr(m, 'loads', 1)\n    monkeypatch.setattr('app.m.dumps', 1)\n"
        "    setattr(m2, 'f', 1)\n    setattr(m2, 'g', 1)\n")
    assert rotos(tmp_path) == [
        "tests/test_x.py:6: parchea app.m.dumps: importado y NO leido: el parche no llega a nadie",
        "tests/test_x.py:8: parchea app.m.g: AUSENTE del modulo",
    ]
