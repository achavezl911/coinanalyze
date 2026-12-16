"""K88 y el generador sacan las rutas con la misma funcion (rutas_del_codigo, harness/bin/arquitectura) y ven toda forma de
montar una ruta (fase 2, lote 1, r1).
(a) VERDAD DE CAMPO: la lista de la funcion es la de la aplicacion importada de verdad; en este arbol y forma a forma.
(b) cada forma montada y sin describir es HUECO con su camino; regenerado, VERDE. (c) lo que no se sabe leer es NO MEDIDO
con fichero:linea en la primera linea. (d) un router sin montar no cuenta. Ninguna cifra fija: lo esperado sale del arbol.
Los caminos plantados son inventados (/api/zzz-*): uno real escrito aqui haria de este fichero un consumidor suyo.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K88-la-arquitectura-que-miente.sh"
GEN = ROOT / "harness/bin/arquitectura"
CABECERA = "from fastapi import APIRouter\n\n\ndef f():\n    return {}\n\n\n"

# Lo que la aplicacion sirve y el generador no describe hoy, por nombre: el websocket del libro vivo y los ficheros
# estaticos (los dos fuera del generador y de K88 a la vez), y la documentacion automatica si un dia se enciende.
NO_DESCRITAS = {"libro_vivo", "static", "openapi", "swagger_ui_html", "swagger_ui_redirect", "redoc_html"}

# Una ruta real por cada forma de montarla. (modulo plantado, linea que lo monta en app/api.py, caminos que sirve)
FORMAS = {
    "api_route": ('router = APIRouter()\n\n\n@router.api_route("/api/zzz-a/api-route", methods=["GET"])\n'
                  "def g():\n    return {}\n", "app.include_router({m}.router)", ["/api/zzz-a/api-route"]),
    "route": ('router = APIRouter()\n\n\n@router.route("/api/zzz-a/route", methods=["GET"])\ndef g(request):\n'
              "    return None\n", "app.include_router({m}.router)", ["/api/zzz-a/route"]),
    "head": ('router = APIRouter()\n\n\n@router.head("/api/zzz-a/head")\ndef g():\n    return {}\n',
             "app.include_router({m}.router)", ["/api/zzz-a/head"]),
    "options": ('router = APIRouter()\n\n\n@router.options("/api/zzz-a/options")\ndef g():\n    return {}\n',
                "app.include_router({m}.router)", ["/api/zzz-a/options"]),
    "add_api_route": ('router = APIRouter()\nrouter.add_api_route("/api/zzz-a/add-api-route", f)\n',
                      "app.include_router({m}.router)", ["/api/zzz-a/add-api-route"]),
    "add_route": ('router = APIRouter()\nrouter.add_route("/api/zzz-a/add-route", f, methods=["POST"])\n',
                  "app.include_router({m}.router)", ["/api/zzz-a/add-route"]),
    "prefix_router": ('router = APIRouter(prefix="/api/zzz-b")\n\n\n@router.get("/vivo")\ndef g():\n    return {}\n',
                      "app.include_router({m}.router)", ["/api/zzz-b/vivo"]),
    "prefix_include": ('router = APIRouter()\n\n\n@router.get("/vivo")\ndef g():\n    return {}\n',
                       'app.include_router({m}.router, prefix="/api/zzz-c")', ["/api/zzz-c/vivo"]),
    "prefix_los_dos": ('router = APIRouter(prefix="/r")\n\n\n@router.get("/vivo")\ndef g():\n    return {}\n',
                       'app.include_router({m}.router, prefix="/api/zzz-d")', ["/api/zzz-d/r/vivo"]),
    "montado_dos_veces": ('router = APIRouter()\n\n\n@router.get("/api/zzz-e/vivo")\ndef g():\n    return {}\n',
                          'app.include_router({m}.router)\napp.include_router({m}.router, prefix="/api/zzz-f")',
                          ["/api/zzz-e/vivo", "/api/zzz-f/api/zzz-e/vivo"]),
    "app_api_route": (None, '\n\n@app.api_route("/api/zzz-g/app-api-route", methods=["GET", "POST"])\n'
                            "def zzz_g():\n    return {}\n", ["/api/zzz-g/app-api-route"]),
    # r2: methods POSICIONAL (Starlette lo admite en route y add_route) y routes=[] literal vacio, que no monta nada
    "route_posicional": ('router = APIRouter()\n\n\n@router.route("/api/zzz-j/route", ["POST"])\ndef g(request):\n'
                         "    return None\n", "app.include_router({m}.router)", ["/api/zzz-j/route"]),
    "add_route_posicional": ('router = APIRouter()\nrouter.add_route("/api/zzz-j/add-route", f, ["POST"])\n',
                             "app.include_router({m}.router)", ["/api/zzz-j/add-route"]),
    "routes_vacio": ('router = APIRouter(routes=[])\n\n\n@router.get("/api/zzz-k/vivo")\ndef g():\n    return {}\n',
                     "app.include_router({m}.router)", ["/api/zzz-k/vivo"]),
}

# r3: la lista de rutas escrita a mano (se sirve y la funcion no la lee). (cuerpo del modulo o None si va en app/api.py,
# lo que se anade a app/api.py, camino, trozo de la linea que la escribe)
APIROUTE = "from fastapi.routing import APIRoute  # noqa: E402\n"
A_MANO = {
    "append": ('router = APIRouter()\nrouter.routes.append(APIRoute("/api/zzz-m/append", f))\n', "/api/zzz-m/append",
               "router.routes.append("),
    "extend": ('router = APIRouter()\nrouter.routes.extend([APIRoute("/api/zzz-m/extend", f)])\n', "/api/zzz-m/extend",
               "router.routes.extend("),
    "mas_igual": ('router = APIRouter()\nrouter.routes += [APIRoute("/api/zzz-m/mas-igual", f)]\n', "/api/zzz-m/mas-igual",
                  "router.routes +="),
    "insert": ('router = APIRouter()\nrouter.routes.insert(0, APIRoute("/api/zzz-m/insert", f))\n', "/api/zzz-m/insert",
               "router.routes.insert("),
    "asignacion": ('router = APIRouter()\nrouter.routes = [APIRoute("/api/zzz-m/asignacion", f)]\n',
                   "/api/zzz-m/asignacion", "router.routes = "),
    "alias": ('router = APIRouter()\nrs = router.routes\nrs.append(APIRoute("/api/zzz-m/alias", f))\n',
              "/api/zzz-m/alias", "rs = router.routes"),
    "app_router_routes": (None, "/api/zzz-m/app", "app.router.routes.append("),
}
# el control: el mismo camino con un decorador normal, que se describe y da VERDE tras regenerar
for _forma, (_cuerpo, _camino, _) in A_MANO.items():
    FORMAS[f"control_{_forma}"] = (
        (f'router = APIRouter()\n\n\n@router.get("{_camino}")\ndef g():\n    return {{}}\n',
         "app.include_router({m}.router)", [_camino]) if _cuerpo else
        (None, f'\n\n@app.get("{_camino}")\ndef zzz_m():\n    return {{}}\n', [_camino]))

# r3: methods vacio, que Starlette sirve con TODOS los metodos (if self.methods and ...)
VACIOS = {
    "route": ('router = APIRouter()\n\n\n@router.route("/api/zzz-n/route", methods=[])\ndef g(request):\n'
              "    return None\n", "/api/zzz-n/route", "@router.route("),
    "route_posicional": ('router = APIRouter()\n\n\n@router.route("/api/zzz-n/route-pos", [])\ndef g(request):\n'
                         "    return None\n", "/api/zzz-n/route-pos", "@router.route("),
    "add_route": ('router = APIRouter()\nrouter.add_route("/api/zzz-n/add-route", f, methods=[])\n',
                  "/api/zzz-n/add-route", "router.add_route("),
    "add_route_posicional": ('router = APIRouter()\nrouter.add_route("/api/zzz-n/add-route-pos", f, [])\n',
                             "/api/zzz-n/add-route-pos", "router.add_route("),
    "add_api_route": ('router = APIRouter()\nrouter.add_api_route("/api/zzz-n/add-api-route", f, methods=[], '
                      'operation_id="zzz_n")\n', "/api/zzz-n/add-api-route", "router.add_api_route("),
}
POSICIONALES = ("add_route_posicional", "route_posicional")

# ---------------------------------------- r4: una ruta sacada de X.routes y cambiada, un alias del router, getattr/setattr
# (donde: "mod" en un modulo montado con router = APIRouter() / "api" al final de app/api.py, codigo, camino, metodo que se
# sirve ademas de GET, trozo de la linea que se senala, motivo)
R4_DECO = '@router.get("{c}")\ndef g():\n    return {{}}\n\n\n'
R4 = {
    "h1_indice": ("mod", R4_DECO + 'router.routes[0].methods.add("POST")\n', "/api/zzz-p/indice", "POST",
                  "router.routes[0].methods.add(", "toca una ruta sacada de router.routes"),
    "h1_for": ("mod", R4_DECO + 'for r in router.routes:\n    r.methods.add("PUT")\n', "/api/zzz-p/for", "PUT",
               "r.methods.add(", "toca una ruta sacada de router.routes"),
    "h1_comprension": ("mod", R4_DECO + '[r.methods.add("PATCH") for r in router.routes]\n', "/api/zzz-p/comprension",
                       "PATCH", "[r.methods.add(", "toca una ruta sacada de router.routes"),
    "h1_enumerate": ("mod", R4_DECO + 'for _i, r in enumerate(router.routes):\n    r.methods.add("DELETE")\n',
                     "/api/zzz-p/enumerate", "DELETE", "r.methods.add(", "toca una ruta sacada de router.routes"),
    "h1_alias_de_la_ruta": ("mod", R4_DECO + 'primera = router.routes[0]\nprimera.methods.add("PUT")\n',
                            "/api/zzz-p/alias", "PUT", "primera.methods.add(", "toca una ruta sacada de router.routes"),
    "h1_atributo": ("mod", R4_DECO + 'router.routes[0].methods = {{"GET", "PATCH"}}\n', "/api/zzz-p/atributo", "PATCH",
                    "router.routes[0].methods = ", "toca una ruta sacada de router.routes"),
    "h1_app_menos_1": ("api", '@app.get("{c}")\ndef zzz_p():\n    return {{}}\n\n\napp.routes[-1].methods.add("DELETE")\n',
                       "/api/zzz-p/app", "DELETE", "app.routes[-1].methods.add(", "toca una ruta sacada de app.routes"),
    "h2_alias_routes_append": ("mod", 'r = router\nr.routes.append(APIRoute("{c}", f))\n', "/api/zzz-q/append", "GET",
                               "r.routes.append(", "r.routes se escribe a mano"),
    "h2_sin_resolver_routes": ("mod", 'r = [router][0]\nr.routes.append(APIRoute("{c}", f))\n', "/api/zzz-q/routes", "GET",
                               "r.routes.append(", "no se resuelve de que router o app es"),
    "h2_sin_resolver_decorador": ("mod", 'r = [router][0]\n\n\n@r.get("{c}")\ndef g():\n    return {{}}\n',
                                  "/api/zzz-q/decorador", "GET", "@r.get(", "no se resuelve de que router o app es"),
    "h2_parametro_add_api_route": ("mod", 'def monta(r):\n    r.add_api_route("{c}", f)\n\n\nmonta(router)\n',
                                   "/api/zzz-q/parametro", "GET", "r.add_api_route(", "no se resuelve de que router o app es"),
    "h2_app_sin_resolver": ("api", 'zzz_a = app if app else None\n\n\n@zzz_a.get("{c}")\ndef zzz_q():\n    return {{}}\n',
                            "/api/zzz-q/app", "GET", "@zzz_a.get(", "no se resuelve de que router o app es"),
    "h3_getattr": ("mod", 'getattr(router, "routes").append(APIRoute("{c}", f))\n', "/api/zzz-r/getattr", "GET",
                   'getattr(router, "routes")', "getattr(..., 'routes') no se sabe leer"),
    "h3_setattr": ("mod", 'setattr(router, "routes", [APIRoute("{c}", f)])\n', "/api/zzz-r/setattr", "GET",
                   'setattr(router, "routes"', "setattr(..., 'routes') no se sabe leer"),
}
# el control de cada una: el mismo camino y los mismos metodos con un decorador normal sobre el objeto original
for _i, (_forma, (_donde, _, _camino, _metodo, _, _)) in enumerate(R4.items()):
    _ms = sorted({"GET", _metodo})
    FORMAS[f"control_{_forma}"] = (
        (f'router = APIRouter()\n\n\n@router.api_route("{_camino}", methods={_ms})\ndef g():\n    return {{}}\n',
         "app.include_router({m}.router)", [_camino]) if _donde == "mod" else
        (None, f'\n\n@app.api_route("{_camino}", methods={_ms})\ndef zzz_c{_i}():\n    return {{}}\n', [_camino]))
# r4 C2: el alias que se resuelve (r = router, zzz_b = app) se sigue como el original: se describe y da VERDE
FORMAS.update({
    "alias_decorador": ('router = APIRouter()\nr = router\n\n\n@r.get("/api/zzz-s/decorador")\ndef g():\n    return {}\n',
                        "app.include_router({m}.router)", ["/api/zzz-s/decorador"]),
    "alias_add_api_route": ('router = APIRouter()\nr = router\nr.add_api_route("/api/zzz-s/add-api-route", f)\n',
                            "app.include_router({m}.router)", ["/api/zzz-s/add-api-route"]),
    "alias_app": (None, '\n\nzzz_b = app\n\n\n@zzz_b.get("/api/zzz-s/app")\ndef zzz_s():\n    return {}\n',
                  ["/api/zzz-s/app"]),
})


def k88(repo: Path, timeout: int = 1800) -> tuple[int, str]:
    # r5: el brazo 2b importa la aplicacion con el interprete del arbol medido; aqui, el de las pruebas
    env = {**os.environ, "K88_REPO": str(repo), "VENV_PY": sys.executable}
    r = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, env=env, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def generador(repo: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(repo / "harness/bin/arquitectura"), "--repo", str(repo), *extra],
                          capture_output=True, text=True, timeout=1800)


def gen():
    ld = importlib.machinery.SourceFileLoader("arquitectura_k88", str(GEN))
    m = importlib.util.module_from_spec(importlib.util.spec_from_file_location("arquitectura_k88", GEN, loader=ld))
    ld.exec_module(m)
    return m


def pares(rutas: list[dict]) -> list[tuple[str, str]]:
    return sorted((m, r["camino"]) for r in rutas for m in r["metodos"])


VERDAD = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.routing import Route
from app.api import app
out = []
for rc in iter_route_contexts(app.routes):
    r = rc.route
    if r.name in set(json.loads(sys.argv[2])):
        continue
    assert isinstance(r, (APIRoute, Route)), (type(r).__name__, r.name)
    # una Route de Starlette dentro de un router incluido lleva su camino efectivo en el contexto
    camino = rc.path if isinstance(r, APIRoute) else (rc._route_context.starlette_route.path
                                                      if rc._route_context else r.path)
    out += [(m, camino) for m in r.methods]
print(json.dumps(sorted(out)))
"""


def verdad(repo: Path) -> list[tuple[str, str]]:
    r = subprocess.run([sys.executable, "-B", "-c", VERDAD, str(repo), json.dumps(sorted(NO_DESCRITAS))],
                       capture_output=True, text=True, timeout=600, cwd=repo)
    assert r.returncode == 0, r.stderr[-2000:]
    return [tuple(x) for x in json.loads(r.stdout)]


def planta(t: Path, forma: str, modulo: str = "x_k88") -> list[str]:
    cuerpo, monta, caminos = FORMAS[forma]
    with (t / "app/api.py").open("a") as f:
        if cuerpo is None:
            f.write(monta)
        else:
            (t / "app" / f"{modulo}.py").write_text(CABECERA + cuerpo)
            f.write(f"\nfrom app import {modulo}  # noqa: E402\n" + monta.format(m=modulo) + "\n")
    return caminos


@pytest.fixture
def arbol(tmp_path: Path) -> Path:
    return copia_del_arbol(tmp_path)


def copia_del_arbol(tmp_path: Path) -> Path:
    t = tmp_path / "repo"
    shutil.copytree(ROOT / "app", t / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "ARQUITECTURA", t / "ARQUITECTURA")
    (t / "harness/bin").mkdir(parents=True)
    (t / "sql").mkdir()
    (t / "static").mkdir()  # r5: app/api.py monta /static y no se importa sin el directorio (K88 la importa)
    for f in ("harness/bin/arquitectura", "harness/bin/panel-fuentes", "sql/schema.sql"):
        shutil.copy(ROOT / f, t / f)
    return t


# ---------------------------------------------------------------------------------------------------- (a) verdad
def test_a_la_funcion_da_las_rutas_que_sirve_la_aplicacion() -> None:
    ciertas = verdad(ROOT)
    assert ciertas, "la aplicacion importada no sirve ninguna ruta: la prueba no mediria nada"
    assert pares(gen().rutas_del_codigo(ROOT)) == ciertas


HTTP = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from fastapi.testclient import TestClient
from app.api import app
cli = TestClient(app, raise_server_exceptions=False)
print(json.dumps({c: sorted(m for m in json.loads(sys.argv[3]) if cli.request(m, c).status_code != 405)
                  for c in json.loads(sys.argv[2])}))
"""
METODOS_HTTP = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]


def minima(t: Path) -> Path:
    (t / "app").mkdir()
    (t / "app/__init__.py").write_text("")
    (t / "app/api.py").write_text("from fastapi import FastAPI\n\napp = FastAPI(docs_url=None, redoc_url=None,"
                                  " openapi_url=None)\n")
    return t


@pytest.mark.parametrize("forma", sorted(FORMAS))
def test_a_cada_forma_coincide_con_fastapi(tmp_path: Path, forma: str) -> None:
    minima(tmp_path)
    planta(tmp_path, forma)
    ciertas = verdad(tmp_path)
    assert {c for _, c in ciertas} == set(FORMAS[forma][2])
    assert pares(gen().rutas_del_codigo(tmp_path)) == ciertas


def test_a_la_funcion_da_los_metodos_de_cada_camino_de_la_aplicacion() -> None:
    """r2 (c): por camino, el conjunto de metodos, no solo el camino (es lo que K88 compara ahora)."""
    por: dict[str, set[str]] = {}
    for m, c in verdad(ROOT):
        por.setdefault(c, set()).add(m)
    de_la_funcion: dict[str, set[str]] = {}
    for r in gen().rutas_del_codigo(ROOT):
        de_la_funcion.setdefault(r["camino"], set()).update(r["metodos"])
    assert de_la_funcion == por


@pytest.mark.parametrize("forma", POSICIONALES)
def test_a_methods_posicional_es_lo_que_se_sirve_por_http(tmp_path: Path, forma: str) -> None:
    """r2 (c): verdad de campo por HTTP: un metodo se sirve si no da 405; la funcion dice exactamente esos (POST)."""
    caminos = planta(minima(tmp_path), forma)
    r = subprocess.run([sys.executable, "-B", "-c", HTTP, str(tmp_path), json.dumps(caminos), json.dumps(METODOS_HTTP)],
                       capture_output=True, text=True, timeout=600, cwd=tmp_path)
    assert r.returncode == 0, r.stderr[-2000:]
    servidos = json.loads(r.stdout)
    assert servidos == {c: ["POST"] for c in caminos}
    assert {x["camino"]: x["metodos"] for x in gen().rutas_del_codigo(tmp_path)} == servidos


def test_a_routes_en_el_constructor_se_sirve_y_es_no_medido(tmp_path: Path) -> None:
    """r2 (a) H1: APIRouter(routes=[APIRoute(...)]) montado sirve su ruta; la funcion no la lee y lo dice, no da 0."""
    minima(tmp_path)
    (tmp_path / "app/x_k88.py").write_text(CABECERA + "from fastapi.routing import APIRoute  # noqa: E402\n"
                                           'router = APIRouter(routes=[APIRoute("/api/zzz-l/vivo", f)])\n')
    with (tmp_path / "app/api.py").open("a") as fa:
        fa.write("\nfrom app import x_k88  # noqa: E402\napp.include_router(x_k88.router)\n")
    assert ("GET", "/api/zzz-l/vivo") in verdad(tmp_path)
    m = gen()
    with pytest.raises(m.RutaNoMedida, match=r"^app/x_k88\.py:9: APIRouter\(routes=\.\.\.\) monta rutas que no se leen"):
        m.rutas_del_codigo(tmp_path)


def test_a_el_arbol_de_la_rama_es_verde() -> None:
    caminos = {r["camino"] for r in gen().rutas_del_codigo(ROOT)}
    doc = {r["camino"] for r in json.loads((ROOT / "ARQUITECTURA/derivada.json").read_text())["rutas"]}
    assert caminos == doc
    rc, out = k88(ROOT)
    assert rc == 0, out
    assert f"describe las {len(doc)} rutas del codigo" in out


# --------------------------------------------------------------------------------------------- (b) cada forma
@pytest.mark.parametrize("forma", sorted(FORMAS))
def test_b_forma_montada_sin_describir_es_hueco(arbol: Path, forma: str) -> None:
    caminos = planta(arbol, forma)
    rc, out = k88(arbol)
    assert rc == 1, out
    primera = out.splitlines()[0]
    assert f"{len(caminos)} rutas existen en el codigo y ARQUITECTURA/ no las describe" in primera, out
    for c in caminos:
        assert c in primera, out


def test_b_todas_las_formas_regeneradas_son_verdes(arbol: Path) -> None:
    caminos = [c for i, forma in enumerate(sorted(FORMAS)) for c in planta(arbol, forma, f"x_k88_{i}")]
    (arbol / "app/x_k88_suelto.py").write_text(CABECERA + 'router = APIRouter()\n\n\n@router.get("/api/zzz-h/suelto")\n'
                                               "def g():\n    return {}\n")
    # como K88-control: ARQUITECTURA/ regenerada entera desde este arbol (la capa declarada de la rama habla de los
    # consumidores del repo entero, que aqui no esta) y la marca de agua sembrada al dia.
    shutil.rmtree(arbol / "ARQUITECTURA")
    r = generador(arbol)
    assert r.returncode == 0, r.stdout + r.stderr
    rev = json.loads((arbol / "ARQUITECTURA/revision.json").read_text())["rutas"]
    (arbol / "ARQUITECTURA/declarada").mkdir(exist_ok=True)
    (arbol / "ARQUITECTURA/declarada/revisado.tsv").write_text(
        "".join(f"{c}\t{s}\tdeadbeef\t2026-01-01\n" for c, s in sorted(rev.items())))
    doc = {x["camino"]: x["metodos"] for x in json.loads((arbol / "ARQUITECTURA/derivada.json").read_text())["rutas"]}
    assert set(caminos) <= set(doc)
    assert "/api/zzz-h/suelto" not in doc  # (d) el generador no describe un router sin montar
    for forma in POSICIONALES:  # r2 (b): el methods posicional llega al documento
        assert [doc[c] for c in FORMAS[forma][2]] == [["POST"]], forma
    rc, out = k88(arbol)
    assert rc == 0, out
    r = generador(arbol, "--comprueba")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("forma,dice", [("route_posicional", ["GET", "HEAD"]), ("add_route_posicional", ["GET", "HEAD"]),
                                        ("route_posicional", ["POST", "PUT"])])
def test_b_metodos_distintos_del_documento_es_rojo(arbol: Path, forma: str, dice: list[str]) -> None:
    """r2 (b) H2 sin regenerar: el camino esta descrito pero con otros metodos (de menos o de mas): ROJO con los dos."""
    (camino,) = planta(arbol, forma)
    p = arbol / "ARQUITECTURA/derivada.json"
    d = json.loads(p.read_text())
    d["rutas"].append({"camino": camino, "metodos": dice})
    p.write_text(json.dumps(d))
    rc, out = k88(arbol)
    assert rc == 1, out
    assert out.splitlines()[0] == (f"1 rutas se sirven con otros metodos de los que dice ARQUITECTURA/: {camino} "
                                   f"codigo=POST doc={','.join(dice)}"), out


# ----------------------------------------------------------------------------------------------- (c) NO MEDIDO
@pytest.mark.parametrize("cuerpo,monta,linea,motivo", [
    ('P = "/x"\nrouter = APIRouter(prefix=P)\n', "app.include_router(x_k88.router)", 9, "un prefix que no es un literal"),
    ('router = APIRouter()\n\n\n@router.get("/api/zzz-i/vivo")\ndef g():\n    return {}\n',
     'app.include_router(x_k88.router, prefix="/api" + "/x")', None, "un prefix que no es un literal"),
    ('M = ["GET"]\nrouter = APIRouter()\n\n\n@router.api_route("/api/zzz-i/vivo", methods=M)\ndef g():\n    return {}\n',
     "app.include_router(x_k88.router)", 12, "methods= que no es un literal"),
    ('router = APIRouter()\n\n\n@router.desconocido("/api/zzz-i/vivo")\ndef g():\n    return {}\n',
     "app.include_router(x_k88.router)", 11, "decorador @router.desconocido que no se sabe leer"),
    ('router = APIRouter()\nC = "/api/zzz-i/vivo"\nrouter.add_api_route(C, f)\n', "app.include_router(x_k88.router)", 10,
     "un camino que no es un literal"),
    ('router = APIRouter()\n', "app.include_router(x_k88.otro)", None, "no se resuelve que router monta"),
    # r2: routes= en el constructor (H1) y posicionales de mas que no son un methods literal (H2)
    ('from fastapi.routing import APIRoute  # noqa: E402\nrouter = APIRouter(routes=[APIRoute("/api/zzz-l/vivo", f)])\n',
     "app.include_router(x_k88.router)", 9, "APIRouter(routes=...) monta rutas que no se leen"),
    ('M = ["POST"]\nrouter = APIRouter()\n\n\n@router.route("/api/zzz-i/vivo", M)\ndef g(request):\n    return None\n',
     "app.include_router(x_k88.router)", 12, "methods posicional que no es una lista literal"),
    ('router = APIRouter()\nrouter.add_route("/api/zzz-i/vivo", f, "POST")\n', "app.include_router(x_k88.router)", 9,
     "methods posicional que no es una lista literal"),
    ('router = APIRouter()\n\n\n@router.route("/api/zzz-i/vivo", ["POST"], "n")\ndef g(request):\n    return None\n',
     "app.include_router(x_k88.router)", 11, "router.route(...) lleva un argumento posicional que no se sabe leer"),
    ('router = APIRouter()\n\n\n@router.api_route("/api/zzz-i/vivo", ["POST"])\ndef g():\n    return {}\n',
     "app.include_router(x_k88.router)", 11, "router.api_route(...) lleva un argumento posicional que no se sabe leer"),
])
def test_c_lo_que_no_se_sabe_leer_es_no_medido(arbol: Path, cuerpo: str, monta: str, linea: int | None,
                                               motivo: str) -> None:
    (arbol / "app/x_k88.py").write_text(CABECERA + cuerpo)
    with (arbol / "app/api.py").open("a") as f:
        f.write(f"\nfrom app import x_k88  # noqa: E402\n{monta}\n")
    n_api = len((arbol / "app/api.py").read_text().splitlines())
    sitio = f"app/x_k88.py:{linea}" if linea else f"app/api.py:{n_api}"
    rc, out = k88(arbol)
    assert rc == 2, out
    assert out.splitlines()[0].startswith(f"NO MEDIDO: {sitio}: {motivo}"), out
    r = generador(arbol, "--json")  # el generador tampoco describe un mapa sin esa ruta
    assert r.returncode == 2 and f"NO MEDIDO: {sitio}" in r.stderr, r.stdout[-500:] + r.stderr


def test_c_routes_en_fastapi_es_no_medido(arbol: Path) -> None:
    """r2 (a): FastAPI(routes=...) en app/api.py tambien sirve rutas que no se leen."""
    api = arbol / "app/api.py"
    texto = api.read_text()
    assert texto.count("\napp = FastAPI(\n") == 1
    api.write_text(texto.replace("\napp = FastAPI(\n", "\napp = FastAPI(\n    routes=RUTAS_ZZZ,\n"))
    linea = texto[: texto.index("\napp = FastAPI(\n")].count("\n") + 2
    rc, out = k88(arbol)
    assert rc == 2, out
    assert out.splitlines()[0].startswith(f"NO MEDIDO: app/api.py:{linea}: FastAPI(routes=...) monta rutas que no se leen"), out


# ------------------------------------------------------------------- r3: la lista de rutas a mano y methods vacio
CODIGOS = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from fastapi.testclient import TestClient
from app.api import app
cli = TestClient(app, raise_server_exceptions=False)
print(json.dumps({c: {m: cli.request(m, c).status_code for m in json.loads(sys.argv[3])} for c in json.loads(sys.argv[2])}))
"""
NO_EXISTE = "/api/zzz-no-existe"


def codigos(repo: Path, caminos: list[str]) -> dict[str, dict[str, int]]:
    r = subprocess.run([sys.executable, "-B", "-c", CODIGOS, str(repo), json.dumps([*caminos, NO_EXISTE]),
                        json.dumps(METODOS_HTTP)], capture_output=True, text=True, timeout=600, cwd=repo)
    assert r.returncode == 0, r.stderr[-2000:]
    out = json.loads(r.stdout)
    assert set(out.pop(NO_EXISTE).values()) == {404}  # lo que no se monta da 404: los otros codigos miden algo
    return out


def planta_suelta(t: Path, cuerpo: str | None, camino: str, marca: str) -> str:
    """planta el cuerpo (o la escritura en app.router.routes) y da el fichero:linea de la primera linea con marca"""
    if cuerpo is None:
        f = t / "app/api.py"
        with f.open("a") as fa:
            fa.write(f"\n{APIROUTE}\n\ndef zzz_m():\n    return {{}}\n\n\n"
                     f'app.router.routes.append(APIRoute("{camino}", zzz_m))\n')
    else:
        f = t / "app/x_k88.py"
        f.write_text(CABECERA + APIROUTE + cuerpo)
        with (t / "app/api.py").open("a") as fa:
            fa.write("\nfrom app import x_k88  # noqa: E402\napp.include_router(x_k88.router)\n")
    n = next(i for i, x in enumerate(f.read_text().splitlines(), 1) if marca in x)
    return f"app/{f.name}:{n}"


def no_medido_en(arbol: Path, sitio: str, motivo: str) -> None:
    rc, out = k88(arbol)
    assert rc == 2, out
    primera = out.splitlines()[0]
    assert primera.startswith(f"NO MEDIDO: {sitio}: ") and motivo in primera, out
    r = generador(arbol, "--json")
    assert r.returncode == 2 and f"NO MEDIDO: {sitio}: " in r.stderr, r.stdout[-500:] + r.stderr


@pytest.mark.parametrize("forma", sorted(A_MANO))
def test_r3_a_routes_escrita_a_mano_se_sirve_y_es_no_medido(tmp_path: Path, arbol: Path, forma: str) -> None:
    """r3 (a): X.routes.append/extend/insert, +=, =, un alias y app.router.routes: se sirve (no 404) y es NO MEDIDO."""
    cuerpo, camino, marca = A_MANO[forma]
    sitio = planta_suelta(minima(tmp_path), cuerpo, camino, marca)
    assert codigos(tmp_path, [camino])[camino]["GET"] not in (404, 405)
    m = gen()
    with pytest.raises(m.RutaNoMedida, match=rf"^{sitio}: \S+\.routes se escribe a mano y monta rutas que no se leen"):
        m.rutas_del_codigo(tmp_path)
    no_medido_en(arbol, planta_suelta(arbol, cuerpo, camino, marca), "routes se escribe a mano")


def test_r3_a_leer_la_lista_de_rutas_no_es_tocarla(tmp_path: Path) -> None:
    """r3 (a): recorrerla, contarla o indexarla no monta nada: la funcion sigue midiendo (y da lo que se sirve)."""
    minima(tmp_path)
    with (tmp_path / "app/api.py").open("a") as fa:
        fa.write('\n\n@app.get("/api/zzz-o/vivo")\ndef zzz_o():\n    return {}\n\n\n'
                 "N = len(app.routes)\nCAMINOS = [r.path for r in app.router.routes]\nPRIMERA = app.routes[0]\n")
    ciertas = verdad(tmp_path)
    assert ("GET", "/api/zzz-o/vivo") in ciertas
    assert pares(gen().rutas_del_codigo(tmp_path)) == ciertas


@pytest.mark.parametrize("forma", sorted(VACIOS))
def test_r3_b_methods_vacio_se_sirve_con_todos_y_es_no_medido(tmp_path: Path, arbol: Path, forma: str) -> None:
    """r3 (b): methods=[] (por nombre o posicional) no es "ninguno": Starlette la sirve con cualquier metodo."""
    cuerpo, camino, marca = VACIOS[forma]
    sitio = planta_suelta(minima(tmp_path), cuerpo, camino, marca)
    assert all(c not in (404, 405) for c in codigos(tmp_path, [camino])[camino].values())
    m = gen()
    with pytest.raises(m.RutaNoMedida, match=rf"^{sitio}: methods vacio, que se sirve con cualquier metodo"):
        m.rutas_del_codigo(tmp_path)
    no_medido_en(arbol, planta_suelta(arbol, cuerpo, camino, marca), "methods vacio")


# ---------------------------------------------------------------------------------------------- (d) sin montar
def test_d_router_sin_montar_no_cuenta(arbol: Path) -> None:
    (arbol / "app/x_k88.py").write_text(CABECERA + 'router = APIRouter()\n\n\n@router.get("/api/zzz-h/suelto")\n'
                                        "def g():\n    return {}\n")
    p = arbol / "ARQUITECTURA/derivada.json"
    d = json.loads(p.read_text())
    d["rutas"].append({"camino": "/api/zzz-h/suelto"})
    p.write_text(json.dumps(d))
    assert "/api/zzz-h/suelto" not in {r["camino"] for r in gen().rutas_del_codigo(arbol)}
    rc, out = k88(arbol)
    assert rc == 1, out
    assert "1 rutas descritas en ARQUITECTURA/ YA NO existen en el codigo: /api/zzz-h/suelto" in out


def planta_r4(t: Path, forma: str) -> str:
    donde, codigo, camino, _, marca, _ = R4[forma]
    codigo = codigo.format(c=camino)
    if donde == "api":
        f = t / "app/api.py"
        with f.open("a") as fa:
            fa.write(f"\n{APIROUTE}\n\n{codigo}")
    else:
        f = t / "app/x_k88.py"
        f.write_text(CABECERA + APIROUTE + "router = APIRouter()\n" + codigo)
        with (t / "app/api.py").open("a") as fa:
            fa.write("\nfrom app import x_k88  # noqa: E402\napp.include_router(x_k88.router)\n")
    n = next(i for i, x in enumerate(f.read_text().splitlines(), 1) if marca in x)
    return f"app/{f.name}:{n}"


@pytest.mark.parametrize("forma", sorted(R4))
def test_r4_a_se_sirve_y_es_no_medido(tmp_path: Path, arbol: Path, forma: str) -> None:
    """r4 (a): cada forma se sirve de verdad (el metodo no da 404/405) y la funcion y K88 dicen NO MEDIDO con fichero:linea."""
    _, _, camino, metodo, _, motivo = R4[forma]
    sitio = planta_r4(minima(tmp_path), forma)
    assert codigos(tmp_path, [camino])[camino][metodo] not in (404, 405)
    m = gen()
    with pytest.raises(m.RutaNoMedida) as e:
        m.rutas_del_codigo(tmp_path)
    assert str(e.value).startswith(f"{sitio}: ") and motivo in str(e.value), str(e.value)
    sitio = planta_r4(arbol, forma)
    no_medido_en(arbol, sitio, motivo)


def test_r4_a_leer_las_rutas_sacadas_no_es_tocarlas(tmp_path: Path) -> None:
    """r4 (a): leer lo que sale de X.routes (camino, metodos, len, in) no cambia nada: la funcion sigue midiendo."""
    minima(tmp_path)
    with (tmp_path / "app/api.py").open("a") as fa:
        fa.write('\n\nzzz_b = app\n\n\n@zzz_b.get("/api/zzz-t/vivo")\ndef zzz_t():\n    return {}\n\n\n'
                 "PRIMERA = app.routes[0]\nP = PRIMERA.path\nTODOS = [(r.path, sorted(r.methods)) for r in app.routes]\n"
                 "for _i, r in enumerate(zzz_b.router.routes):\n    if 'GET' in r.methods:\n        NOMBRE = f'{r.name} {r.path}'\n"
                 "HAY = PRIMERA in app.routes and len(list(app.routes)) > 0\n")
    ciertas = verdad(tmp_path)
    assert ("GET", "/api/zzz-t/vivo") in ciertas
    assert pares(gen().rutas_del_codigo(tmp_path)) == ciertas
