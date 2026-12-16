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

    python K20-rutas.py --compara <python> <arbol>   ->  una linea con la cuenta, rc 0; «NO MEDIDO: ...», rc 2

R4 · VERDAD DE CAMPO. Cerrar el lector forma a forma no acaba (R2 y R3 cerraron unas; la auditoria de R3 encontro
`r2 = router; r2.get(...)(f)` y getattr(router, M) con M no literal). --compara pasa este mismo lector por los
ficheros de <arbol> y lo compara con lo que sirve la aplicacion de <arbol> importada de verdad (app.api, sin
arrancarla, con <python>: el del arbol medido) en un proceso aparte: pares (metodo, camino) GET/POST de app.router.routes
entero (routers incluidos, Mount con hijas, Host, baja prioridad). Una diferencia, en cualquier sentido, es NO MEDIDO
con la ruta y su fichero:linea. Websocket y estaticos se cuentan y no se comparan. El proceso va en su propio grupo,
con la salida a temporales; si el grupo entero no acaba en VERDAD_S (el import real tarda 1,2-1,7 s con carga 89 en
16 nucleos, 2026-12-15) muere con SIGKILL y es NO MEDIDO, como el brazo 2b de K88.
"""

from __future__ import annotations

import ast
import os
import signal
import subprocess
import sys
import tempfile
import time

METODOS = {"get": "GET", "post": "POST"}
MONTA = {"include_router", "add_api_route", "add_route", "api_route", "route", "mount"}
# R3: llamar a uno de estos sobre app o un router SIN decorar (router.get("/x")(f), app.get(...)(f),
# getattr(router, "get")(...)) tambien monta una ruta que decoradas() no ve: NO MEDIDO.
LLAMA = {"get", "post", "put", "delete", "patch", "api_route", "route", "websocket", "add_api_route", "include_router",
         "mount"}


class NoMedido(Exception):
    pass


def leer(prod: str | None, raiz: str, relativo: str) -> ast.Module:
    camino = f"{raiz}/{relativo}"
    if prod is None:  # --compara: el arbol medido, en local
        try:
            with open(camino, encoding="utf-8") as f:
                return ast.parse(f.read(), filename=camino)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            raise NoMedido(f"no se pudo leer {camino}: {exc}") from exc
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


def decoradas(arbol: ast.Module, objeto: str, prefijo: str, donde: str) -> dict[tuple[str, str], str]:
    """(metodo, camino) -> fichero:linea del decorador."""
    rutas = {}
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in nodo.decorator_list:
            if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODOS
                    and isinstance(d.func.value, ast.Name) and d.func.value.id == objeto):
                arg = d.args[0] if d.args else kwarg(d, "path")
                rutas[(METODOS[d.func.attr], prefijo + literal(arg, f"{donde}:{d.lineno}"))] = f"{donde}:{d.lineno}"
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


def enumera(prod: str | None, raiz: str) -> dict[tuple[str, str], str]:
    api = leer(prod, raiz, "app/api.py")
    rutas = decoradas(api, "app", "", "app/api.py")  # lote 5: puede no quedar ninguna (todas en app/rutas/)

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
    if not rutas:
        raise NoMedido(f"{raiz}/app/api.py: ninguna @app.get/@app.post ni ningun include_router con rutas")
    return rutas


VERDAD_S = 60
# Lo que corre el interprete del arbol medido: importa app.api (sin arrancarla) y da «R\tMETODO\tcamino\tfichero:linea»
# por par servido y una ultima «F\t<websocket>\t<estaticos>\t<documentacion>». Recorrido = el del brazo 2b de K88.
HIJO = r'''
import importlib, os, sys
raiz = os.path.realpath(sys.argv[1])
sys.path.insert(0, raiz)


def nomed(msg):
    print("NOMED\t" + ((str(msg).strip().splitlines() or ["?"])[0])[:200])
    sys.exit(3)


try:
    mod = importlib.import_module("app.api")
    app = mod.app
    from fastapi.routing import APIRoute, iter_route_contexts
    from starlette.routing import Host, Mount, Route, WebSocketRoute
    from starlette.staticfiles import StaticFiles
except BaseException as e:  # tambien SystemExit: una importacion que sale no ha servido nada
    nomed(f"{type(e).__name__}: {e}")
if not os.path.realpath(mod.__file__).startswith(raiz + os.sep):
    nomed(f"app.api se importo de {mod.__file__}, fuera del arbol medido")

pares, fuera = {}, {"websocket": 0, "estaticos": 0, "documentacion": 0}
# las paginas de documentacion que FastAPI anade por su cuenta (docs_url, redoc_url, openapi_url): la app de 140 las
# apaga; si una app las sirve, se cuentan aparte (su manejador es de FastAPI, no del arbol)
DOC = {getattr(app, a, None) for a in ("docs_url", "redoc_url", "openapi_url", "swagger_ui_oauth2_redirect_url")}


def origen(r):
    f = getattr(r, "endpoint", None)
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    c = getattr(f, "__code__", None)
    if c is None:
        return "?"
    fichero = os.path.realpath(c.co_filename)
    return f"{os.path.relpath(fichero, raiz) if fichero.startswith(raiz + os.sep) else fichero}:{c.co_firstlineno}"


def una(r, camino, pre, quien):
    if isinstance(r, WebSocketRoute):
        fuera["websocket"] += 1
    elif isinstance(r, Route) and pre + camino in DOC and origen(quien).startswith(os.sep):
        fuera["documentacion"] += 1
    elif isinstance(r, Route):
        for m in (r.methods or {"CUALQUIERA"}) - {"HEAD"}:  # methods vacio: Starlette sirve todos
            pares[(m, pre + camino)] = origen(quien)
    elif isinstance(r, Mount):
        if isinstance(r.app, StaticFiles):
            fuera["estaticos"] += 1
        elif r.routes:
            anda(r.routes, pre + camino, getattr(r.app, "router", r.app))
        else:
            pares[("CUALQUIERA", pre + camino + "/{path}")] = "?"  # una aplicacion montada sin rutas que enumerar
    elif isinstance(r, Host):
        anda(r.routes, pre, getattr(r.app, "router", r.app))
    else:
        pares[(type(r).__name__, pre + str(camino))] = "?"


def anda(rutas, pre, router):
    for rc in iter_route_contexts(list(rutas)):
        r, ctx = rc.route, rc._route_context
        efectiva = (getattr(ctx, "starlette_route", None) if ctx is not None else None) or r
        una(r, rc.path if isinstance(r, APIRoute) else getattr(efectiva, "path", None), pre, rc)
    for c in getattr(router, "_iter_low_priority_routes", lambda: [])():
        r = getattr(c, "starlette_route", None) or getattr(c, "original_route", None) or c
        una(r, getattr(r, "path", None), pre, c)


try:
    anda(app.router.routes, "", app.router)
except Exception as e:
    nomed(f"recorriendo app.router.routes: {type(e).__name__}: {e}")
for (m, c), o in sorted(pares.items()):
    print(f"R\t{m}\t{c}\t{o}")
print(f"F\t{fuera['websocket']}\t{fuera['estaticos']}\t{fuera['documentacion']}")
'''


def servidas(py: str, raiz: str, limite: float = VERDAD_S) -> tuple[dict[tuple[str, str], str], list[int]]:
    """Los pares que la aplicacion importada sirve, en su propio grupo de procesos, con la salida a temporales y
    SIGKILL al grupo entero al vencer `limite`: un import que ignora SIGTERM o un hijo con la salida heredada no
    cuelgan K20."""
    if not os.access(py, os.X_OK):
        raise NoMedido(f"no hay interprete para importar la aplicacion del arbol medido: {py} (VENV_PY o .venv)")
    fin = time.monotonic() + limite
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen([py, "-I", "-B", "-c", HIJO, raiz], cwd=raiz, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=err, start_new_session=True)
        rc = None
        while time.monotonic() < fin:
            rc = p.poll() if rc is None else rc
            if rc is not None:
                try:
                    os.killpg(p.pid, 0)  # el grupo sigue vivo: un hijo que dejo el import
                except ProcessLookupError:
                    break
            time.sleep(0.05)
        else:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            raise NoMedido(f"el brazo de verdad de campo no acabo en {limite:g} s")
        out.seek(0)
        err.seek(0)
        lineas = out.read().decode("utf-8", "replace").splitlines()
        error = [x for x in err.read().decode("utf-8", "replace").splitlines() if x.strip()][-1:]
    nomed = [x.split("\t", 1)[1] for x in lineas if x.startswith("NOMED\t")]
    if nomed or rc != 0:
        motivo = nomed[0] if nomed else f"rc={rc}: {error[0][:160] if error else 'sin mensaje'}"
        raise NoMedido(f"no se puede importar la aplicacion del arbol medido (app.api): {motivo}")
    final = [x.split("\t") for x in lineas if x.startswith("F\t")]
    if not final:
        raise NoMedido("la enumeracion de la aplicacion importada no acabo (sin linea final)")
    pares = {(m, c): o for _, m, c, o in (x.split("\t") for x in lineas if x.startswith("R\t"))}
    return pares, [int(x) for x in final[0][1:]]


def compara(py: str, raiz: str, limite: float = VERDAD_S) -> str:
    """El lector de arriba sobre los ficheros de `raiz` contra la aplicacion de `raiz` importada. Se comparan los
    pares GET/POST (la poblacion de K20) y cualquiera sin metodo conocido; los de otros metodos no."""
    leidas = enumera(None, raiz)
    pares, (ws, est, doc) = servidas(py, raiz, limite)
    sirve = {k: o for k, o in pares.items() if k[0] not in ("PUT", "DELETE", "PATCH", "OPTIONS")}
    difs = [f"servida y no leida {m} {c} ({o})" for (m, c), o in sorted(sirve.items()) if (m, c) not in leidas]
    difs += [f"leida y no servida {m} {c} ({o})" for (m, c), o in sorted(leidas.items()) if (m, c) not in sirve]
    if difs:
        raise NoMedido(f"la lista de rutas del lector no es la de la aplicacion importada ({len(difs)}): "
                       + "; ".join(difs[:6]))
    return (f"{len(leidas)} pares (metodo, camino) iguales en la lista del lector y en la aplicacion importada; "
            f"{ws} websocket, {est} mount(s) de estaticos y {doc} pagina(s) de documentacion de FastAPI sin comparar")


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--compara":
        try:
            print(compara(sys.argv[2], sys.argv[3].rstrip("/")))
        except NoMedido as exc:
            print(f"NO MEDIDO: {exc}")
            return 2
        return 0
    if len(sys.argv) != 3:
        print("NO MEDIDO: uso K20-rutas.py <prod> <raiz del release> | --compara <python> <arbol>")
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
