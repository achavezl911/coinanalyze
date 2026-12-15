"""K20 · las rutas GET/POST que sirve el release de 140, del codigo del release.

    python K20-rutas.py <prod> <raiz del release>   ->  «METODO /camino» por linea, rc 0
                                                         «NO MEDIDO: ...», rc 2

A 140 solo se le pide `cat <fichero>` (sin comillas ni metacaracteres: bin/prod lo ejecuta en un sh); lo demas
se hace aqui, sobre la salida. Se leen app/api.py (@app.get/@app.post) y cada modulo que app/api.py monta con
app.include_router(<modulo>.<router>) (app/rutas/*.py, app/derivados_lectura.py), con el prefijo del include y
del APIRouter. Un release viejo sin include_router da solo app/api.py. Lo que no se pueda leer o entender
(un fichero que no compila -bin/prod devuelve el error de cat o de ssh como texto-, un modulo que no se sabe
resolver, un camino que no es literal) es NO MEDIDO: nunca menos rutas en silencio. Tambien (R2) cualquier forma de
montar rutas que no se sigue (no_seguidas): en app/api.py, todo lo que no sea @app.get/@app.post, app.include_router
de un modulo o app.mount de StaticFiles; en un modulo montado, todo lo que no sea @<router>.get/@<router>.post.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys

METODOS = {"get": "GET", "post": "POST"}
MONTA = {"include_router", "add_api_route", "add_route", "api_route", "route", "mount"}
# R3: llamar a uno de estos sobre app o un router SIN decorar (router.get("/x")(f), app.get(...)(f),
# getattr(router, "get")(...)) tambien monta una ruta que decoradas() no ve: NO MEDIDO.
LLAMA = {"get", "post", "put", "delete", "patch", "api_route", "route", "websocket", "add_api_route", "include_router",
         "mount"}


class NoMedido(Exception):
    pass


def leer(prod: str, raiz: str, relativo: str) -> ast.Module:
    camino = f"{raiz}/{relativo}"
    try:
        p = subprocess.run([prod, "cat", camino], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "TODO": "1"})
    except (OSError, subprocess.SubprocessError) as exc:
        raise NoMedido(f"no se pudo leer {camino}: {exc}") from exc
    texto = p.stdout
    if p.returncode != 0 or not texto.strip():
        raise NoMedido(f"no se pudo leer {camino} (rc={p.returncode}): {(texto + p.stderr).strip()[:200]}")
    try:
        return ast.parse(texto, filename=camino)
    except SyntaxError as exc:
        raise NoMedido(f"{camino} no es Python legible ({exc.msg}, linea {exc.lineno}): {texto.strip()[:200]}") from exc


def literal(nodo: ast.AST | None, donde: str) -> str:
    if nodo is None:
        return ""
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value
    raise NoMedido(f"{donde}: camino o prefijo no literal")


def kwarg(llamada: ast.Call, nombre: str) -> ast.AST | None:
    return next((k.value for k in llamada.keywords if k.arg == nombre), None)


def decoradas(arbol: ast.Module, objeto: str, prefijo: str, donde: str) -> set[tuple[str, str]]:
    rutas = set()
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in nodo.decorator_list:
            if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODOS
                    and isinstance(d.func.value, ast.Name) and d.func.value.id == objeto):
                arg = d.args[0] if d.args else kwarg(d, "path")
                rutas.add((METODOS[d.func.attr], prefijo + literal(arg, f"{donde}:{d.lineno}")))
    return rutas


def modulos_importados(arbol: ast.Module) -> dict[str, str]:
    """nombre local -> modulo (from app import x; from app.rutas import x as y; import app.x as y)."""
    nombres = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.level == 0:
            for a in nodo.names:
                nombres[a.asname or a.name] = f"{nodo.module}.{a.name}"
        elif isinstance(nodo, ast.Import):
            for a in nodo.names:
                if a.asname:
                    nombres[a.asname] = a.name
    return nombres


def no_seguidas(arbol: ast.Module, donde: str, objeto: str, seguida=lambda nodo: False) -> None:
    """R2: cualquier otra forma de montar rutas (MONTA, routes=[...], .routes.append) que este lector no sigue, o una
    @x.get/@x.post sobre algo que no es el objeto que se lee, es NO MEDIDO con fichero:linea: nunca menos rutas.
    R3: tambien una de LLAMA sobre app o un router (el objeto, x.router o un nombre = APIRouter()/FastAPI()) que no es
    un decorador, y cualquier getattr(x, "<una de LLAMA>")."""
    decoradores = {id(d) for n in ast.walk(arbol) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   for d in n.decorator_list}
    enrutadores = {objeto} | {
        t.id for n in ast.walk(arbol) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
        and (getattr(n.value.func, "attr", None) or getattr(n.value.func, "id", None)) in ("APIRouter", "FastAPI")
        for t in n.targets if isinstance(t, ast.Name)}

    def enrutador(x: ast.AST) -> bool:
        return (isinstance(x, ast.Name) and x.id in enrutadores) or (isinstance(x, ast.Attribute) and x.attr == "router")

    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in nodo.decorator_list:
                if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODOS
                        and not (isinstance(d.func.value, ast.Name) and d.func.value.id == objeto)):
                    raise NoMedido(f"{donde}:{d.lineno}: @{ast.unparse(d.func)} sobre algo que no es {objeto}")
        if not isinstance(nodo, ast.Call) or seguida(nodo):
            continue
        f = nodo.func
        if (isinstance(f, ast.Name) and f.id == "getattr" and len(nodo.args) > 1
                and isinstance(nodo.args[1], ast.Constant) and nodo.args[1].value in LLAMA):
            raise NoMedido(f"{donde}:{nodo.lineno}: {ast.unparse(nodo)} monta rutas que este lector no sigue")
        if (id(nodo) not in decoradores and isinstance(f, ast.Attribute) and f.attr in LLAMA
                and enrutador(f.value)):
            raise NoMedido(f"{donde}:{nodo.lineno}: {ast.unparse(f)}(...) sin decorar monta rutas que este lector no sigue")
        if isinstance(f, ast.Attribute) and (f.attr in MONTA or (
                f.attr in ("append", "extend", "insert") and isinstance(f.value, ast.Attribute) and f.value.attr == "routes")):
            raise NoMedido(f"{donde}:{nodo.lineno}: {ast.unparse(f)}(...) monta rutas que este lector no sigue")
        if kwarg(nodo, "routes") is not None:
            raise NoMedido(f"{donde}:{nodo.lineno}: {ast.unparse(f)}(routes=...) monta rutas que este lector no sigue")


def _estaticos(nodo: ast.Call) -> bool:
    """app.mount("/static", StaticFiles(...)): ficheros, no rutas de la API (K20 no los barre)."""
    sub = nodo.args[1] if len(nodo.args) > 1 else kwarg(nodo, "app")
    return isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "StaticFiles"


def enumera(prod: str, raiz: str) -> set[tuple[str, str]]:
    api = leer(prod, raiz, "app/api.py")
    rutas = decoradas(api, "app", "", "app/api.py")
    if not rutas:
        raise NoMedido(f"{raiz}/app/api.py: ninguna @app.get/@app.post")

    def de_app(nodo: ast.Call) -> bool:  # lo que se sigue: app.include_router(...) y el mount de static/
        f = nodo.func
        return (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "app"
                and (f.attr == "include_router" or (f.attr == "mount" and _estaticos(nodo))))

    no_seguidas(api, "app/api.py", "app", de_app)
    importados = modulos_importados(api)
    for nodo in ast.walk(api):
        if not (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute)
                and nodo.func.attr == "include_router"
                and isinstance(nodo.func.value, ast.Name) and nodo.func.value.id == "app"):
            continue
        donde = f"app/api.py:{nodo.lineno}"
        r = nodo.args[0] if nodo.args else kwarg(nodo, "router")
        if not (isinstance(r, ast.Attribute) and isinstance(r.value, ast.Name) and r.value.id in importados):
            raise NoMedido(f"{donde}: include_router de algo que no se sabe resolver a un modulo")
        modulo = importados[r.value.id]
        if not modulo.startswith("app."):
            raise NoMedido(f"{donde}: include_router de {modulo}, fuera de app/")
        relativo = modulo.replace(".", "/") + ".py"
        mod = leer(prod, raiz, relativo)
        prefijo_router = None
        for a in mod.body:
            if (isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == r.attr for t in a.targets)
                    and isinstance(a.value, ast.Call)):
                prefijo_router = literal(kwarg(a.value, "prefix"), f"{relativo}:{a.lineno}")
        if prefijo_router is None:
            raise NoMedido(f"{donde}: {relativo} no define {r.attr} = APIRouter(...)")
        no_seguidas(mod, relativo, r.attr)  # dentro de un modulo montado no se sigue ninguna forma de montar
        prefijo = literal(kwarg(nodo, "prefix"), donde) + prefijo_router
        de_modulo = decoradas(mod, r.attr, prefijo, relativo)
        if not de_modulo:
            raise NoMedido(f"{relativo}: {r.attr} montado sin ninguna ruta GET/POST que se sepa leer")
        rutas |= de_modulo
    return rutas


def main() -> int:
    if len(sys.argv) != 3:
        print("NO MEDIDO: uso K20-rutas.py <prod> <raiz del release>")
        return 2
    try:
        rutas = enumera(sys.argv[1], sys.argv[2].rstrip("/"))
    except NoMedido as exc:
        print(f"NO MEDIDO: {exc}")
        return 2
    for metodo, camino in sorted(rutas, key=lambda x: (x[1], x[0])):
        print(metodo, camino)
    return 0


if __name__ == "__main__":
    sys.exit(main())
