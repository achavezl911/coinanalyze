"""LAS RUTAS DE SCALP Y SENALES A app/rutas/ (fase 2, PR 26a · T16c), Y LOS AYUDANTES COMUNES A app/rutas/comun.py.

La particion entera de lo que quedaba en app/api.py (73 GET, decidida por el operador) va en GRUPOS: 26a (este PR,
scalp y senales), 26b1 (estructura y niveles), 26b2 (contexto, derivados y flujo) y 27 (operacion, salud, ia, mesa y
paginas). 26b1, 26b2 y 27 salen A LA VEZ de esta rama: por eso, antes de mover ninguna ruta, cada ayudante de app/api.py
que usan rutas de dos o mas grupos (directa o transitivamente) pasa a app/rutas/comun.py (C0b), y ninguno de esos PR
tiene que tocar el de otro. Aqui se fija:
  (a0) el censo AST sobre app/api.py: ningun ayudante de 2+ grupos queda en api.py;
"""

from __future__ import annotations

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

GRUPOS: dict[str, tuple[str, ...]] = {
    "26a": tuple(f"/api/scalp/{r}" for r in (
        "summary", "delta-matrix", "execution-cost", "orderbook", "absorption", "liquidations", "alerts", "signals",
        "basis", "liquidation-levels")) + tuple(f"/api/signals/{r}" for r in (
        "ledger", "outcomes", "execution", "replay", "visibility")),
    "26b1": tuple(f"/api/{r}" for r in (
        "profile", "volume-profile", "delta-profile", "price-barriers", "zone/analysis", "range/validate",
        "level/breakout", "wyckoff", "rango/estructura", "reference-levels", "structure-detail", "structure",
        "market-memory", "setup", "swing-score", "trend-matrix", "verdicts", "divergences", "hypothesis", "daily")),
    "26b2": tuple(f"/api/{r}" for r in (
        "snapshot", "carry/matriz", "market-impact", "positioning", "desk/state", "baselines", "flow/spot-vs-perp",
        "funding-context", "liquidation-map", "context-metadata", "cross-asset", "oi-context", "volatility",
        "passive-flow", "cvd-matrix", "macro-context", "external-macro", "data-confidence", "dashboard/state",
        "flujo/neto")),
    "27": tuple(f"/api/{r}" for r in (
        "symbols", "quality/feeds", "healthz", "stream", "ai/context", "ai/context/bundle", "ai/profiles",
        "mesa/decide", "mesa/entradas", "entradas", "posicion")) + ("/metrics", "/mesa", "/panel", "/flujo",
                                                                     "/espacio", "/libro", "/"),
}
GRUPO_DE = {camino: g for g, caminos in GRUPOS.items() for camino in caminos}
METODOS = {"get", "post", "put", "delete", "patch", "api_route"}


def _ruta(nodo: ast.AST) -> str | None:
    """El camino de `@app.<metodo>("...")`, o None."""
    for d in getattr(nodo, "decorator_list", ()):
        if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODOS
                and isinstance(d.func.value, ast.Name) and d.func.value.id == "app" and d.args
                and isinstance(d.args[0], ast.Constant)):
            return d.args[0].value
    return None


def _nombres(nodo: ast.AST) -> set[str]:
    """Los nombres libres de `nodo`: en una funcion, sin sus parametros ni lo que asigna (una variable local que se
    llama como una ruta, p. ej. `snapshot`, no es una llamada a esa ruta)."""
    usados, locales, globales = set(), set(), set()
    for n in ast.walk(nodo):
        if isinstance(n, ast.Name):
            (usados if isinstance(n.ctx, ast.Load) else locales).add(n.id)
        elif isinstance(n, ast.Global):
            globales.update(n.names)
        elif isinstance(n, ast.arg):
            locales.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not nodo:
            locales.add(n.name)
    if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return usados | locales
    return (usados - locales) | globales


def censo(fuente: str) -> tuple[dict[str, set[str]], set[tuple[str, str]], set[str]]:
    """({ayudante de nivel superior de app/api.py: grupos cuyas rutas lo usan, directa o transitivamente},
    {(ruta, ruta de OTRO grupo a la que llama)}, {ayudantes que usa tambien lo que se queda en api.py}).

    Ayudante: una funcion, clase o constante de nivel superior que no es una ruta ni `app` ni un import. El recorrido
    pasa por los ayudantes y se para en las rutas: lo que usa otra ruta es de su grupo, que se la lleva con ella."""
    arbol = ast.parse(fuente)
    definidos: dict[str, list[ast.AST]] = {}
    rutas: dict[str, str] = {}  # nombre del manejador -> camino
    raices_resto: list[ast.AST] = []  # el middleware, el websocket, el arranque y lo que se ejecuta al importar
    for nodo in arbol.body:
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            camino = _ruta(nodo)
            if camino is not None:
                rutas[nodo.name] = camino
            elif nodo.decorator_list:
                raices_resto.append(nodo)
            definidos.setdefault(nodo.name, []).append(nodo)
        elif isinstance(nodo, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            objetivos = nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
            nombres = [t.id for t in objetivos if isinstance(t, ast.Name)]
            for nombre in nombres:
                definidos.setdefault(nombre, []).append(nodo)
            if "app" in nombres or not nombres:
                raices_resto.append(nodo)
        else:
            raices_resto.append(nodo)
    ayudantes = set(definidos) - set(rutas) - {"app"}

    def alcanza(nodos: list[ast.AST]) -> tuple[set[str], set[str]]:
        vistos, otras, pila = set(), set(), [n for nodo in nodos for n in _nombres(nodo)]
        while pila:
            nombre = pila.pop()
            if nombre in rutas:
                otras.add(nombre)
            if nombre in vistos or nombre not in ayudantes:
                continue
            vistos.add(nombre)
            pila.extend(n for nodo in definidos[nombre] for n in _nombres(nodo))
        return vistos, otras

    tabla: dict[str, set[str]] = {}
    cruces = set()
    for manejador, camino in rutas.items():
        grupo = GRUPO_DE.get(camino)
        assert grupo, f"{camino}: ruta de app/api.py fuera de la particion"
        usados, otras = alcanza(definidos[manejador])
        for nombre in usados:
            tabla.setdefault(nombre, set()).add(grupo)
        cruces |= {(camino, rutas[o]) for o in otras if o != manejador and GRUPO_DE[rutas[o]] != grupo}
    resto, _ = alcanza(raices_resto)
    return tabla, cruces, resto


# ----------------------------------------------------------------------------------------------------------- (a0)
def test_ningun_ayudante_de_dos_o_mas_grupos_queda_en_app_api():
    tabla, _, _ = censo((RAIZ / "app" / "api.py").read_text(encoding="utf-8"))
    comunes = {n: sorted(g) for n, g in tabla.items() if len(g) >= 2}
    assert not comunes, comunes
