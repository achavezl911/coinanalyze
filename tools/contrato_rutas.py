"""CONTRATO DE RUTAS (fase 2, PR 24 · T16a): lo que la app promete por cada ruta, sacado de la app viva.

Por ruta y metodo: la funcion, los parametros (donde van, nombre, alias, tipo, defecto, obligatorio,
restricciones), el modelo y la clase de respuesta, el codigo, las cabeceras que el middleware le pone
(Cache-Control no-store / no-cache, marcos) y que ruta atiende de verdad su URL de muestra (el orden
de registro decide cuando dos patrones se solapan). NO dice en que modulo vive la funcion: mover una
ruta a app/rutas/ (PR 25-27) no cambia el contrato; cambiar lo que promete, si.

    python tools/contrato_rutas.py              # compara la app con tests/contrato_rutas.json; rc 1 si difieren
    python tools/contrato_rutas.py --escribe    # lo reescribe
    python tools/contrato_rutas.py --arbol DIR --json   # el contrato de otro arbol, por stdout

La prueba: tests/test_contrato_rutas.py.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
FICHERO = RAIZ / "tests" / "contrato_rutas.json"

# Valor de muestra de un parametro de camino, por nombre; el resto lleva «x». Lo usan las cabeceras
# (que dependen del camino) y el comparador (tools/compara_rutas.py).
MUESTRA_CAMINO = {"symbol": "BTCUSDT_PERP.A"}
# Cabeceras que dependen del cuerpo, no de la ruta.
CABECERAS_DEL_CUERPO = {"content-length", "content-type"}


def camino_de_muestra(ruta) -> str:
    camino = ruta.path
    for nombre in getattr(ruta, "param_convertors", {}):
        camino = camino.replace("{" + nombre + "}", MUESTRA_CAMINO.get(nombre, "x"))
        camino = camino.replace("{" + nombre + ":path}", MUESTRA_CAMINO.get(nombre, "x"))
    return camino


def _tipo(anotacion: Any) -> str:
    if isinstance(anotacion, type):
        return anotacion.__name__
    return str(anotacion).replace("typing.", "")


def _defecto(campo) -> Any:
    if campo.field_info.is_required():
        return None
    valor = campo.field_info.default
    return valor if isinstance(valor, (str, int, float, bool, type(None))) else repr(valor)


def _parametros(ruta) -> list[dict[str, Any]]:
    from fastapi.dependencies.utils import get_flat_dependant

    plano = get_flat_dependant(ruta.dependant)
    salida = []
    for donde, campos in (("path", plano.path_params), ("query", plano.query_params), ("header", plano.header_params),
                          ("cookie", plano.cookie_params), ("body", plano.body_params)):
        for campo in campos:
            salida.append({
                "en": donde, "nombre": campo.name, "alias": campo.alias, "tipo": _tipo(campo.field_info.annotation),
                "defecto": _defecto(campo), "obligatorio": campo.field_info.is_required(),
                "restricciones": sorted(repr(m) for m in campo.field_info.metadata),
            })
    return salida


def _cabeceras(api, camino: str) -> dict[str, str]:
    """Las del middleware de app/api.py para ese camino, con una peticion hecha a mano y la puerta del token
    abierta con un token de prueba (sin base ni arranque); se restaura SETTINGS al salir."""
    from starlette.requests import Request
    from starlette.responses import Response

    scope = {"type": "http", "method": "GET", "path": camino, "raw_path": camino.encode(), "query_string": b"",
             "headers": [(b"host", b"contrato"), (b"x-internal-token", b"contrato")], "client": ("127.0.0.1", 1),
             "server": ("contrato", 80), "scheme": "http", "root_path": ""}

    async def detras(_request):
        return Response("x")

    antes = api.SETTINGS
    api.SETTINGS = SimpleNamespace(API_INTERNAL_TOKEN="contrato", API_INTERNAL_ALLOWED_CIDRS=())
    try:
        respuesta = asyncio.run(api.response_headers(Request(scope), detras))
    finally:
        api.SETTINGS = antes
    return {k: v for k, v in sorted(respuesta.headers.items()) if k not in CABECERAS_DEL_CUERPO}


def _clave(metodo: str, ruta) -> str:
    return f"{metodo} {ruta.path}"


def _quien_atiende(app, ruta, metodo: str) -> str:
    from starlette.routing import Match

    camino = camino_de_muestra(ruta)
    tipo = "websocket" if metodo == "WS" else "http"
    scope = {"type": tipo, "path": camino, "method": metodo, "root_path": ""}
    for otra in app.routes:
        coincide, _ = otra.matches(scope)
        if coincide == Match.FULL:
            return _clave(metodo, otra)
    return "ninguna"


def contrato(api) -> dict[str, dict[str, Any]]:
    from fastapi.routing import APIRoute, APIWebSocketRoute

    app = api.app
    salida: dict[str, dict[str, Any]] = {}
    for ruta in app.routes:
        if isinstance(ruta, APIRoute):
            clase = ruta.response_class
            clase = getattr(clase, "value", clase)
            for metodo in sorted(ruta.methods):
                salida[_clave(metodo, ruta)] = {
                    "funcion": ruta.endpoint.__name__,
                    "parametros": _parametros(ruta),
                    "modelo": None if ruta.response_model is None else _tipo(ruta.response_model),
                    "retorno": _tipo(inspect.signature(ruta.endpoint).return_annotation),
                    "clase_respuesta": clase.__name__,
                    "codigo": ruta.status_code,
                    "cabeceras": _cabeceras(api, camino_de_muestra(ruta)),
                    "atiende": _quien_atiende(app, ruta, metodo),
                }
        elif isinstance(ruta, APIWebSocketRoute):
            salida[_clave("WS", ruta)] = {"funcion": ruta.endpoint.__name__, "parametros": _parametros(ruta),
                                          "atiende": _quien_atiende(app, ruta, "WS")}
        else:  # un Mount o una ruta de Starlette a secas: que exista y de que clase es
            salida[f"OTRA {getattr(ruta, 'path', repr(ruta))}"] = {"clase": type(ruta).__name__}
    return salida


def diferencias(esperado: dict, actual: dict) -> list[str]:
    """Una linea por ruta y campo que difiere: «<METODO ruta>: <campo>: <antes> -> <ahora>»."""
    lineas = []
    for clave in sorted(set(esperado) | set(actual)):
        if clave not in actual:
            lineas.append(f"{clave}: la ruta ya no esta en la app")
            continue
        if clave not in esperado:
            lineas.append(f"{clave}: ruta nueva, no esta en el contrato")
            continue
        a, b = esperado[clave], actual[clave]
        for campo in sorted(set(a) | set(b)):
            if campo == "parametros":
                pa = {p["nombre"]: p for p in a.get(campo, [])}
                pb = {p["nombre"]: p for p in b.get(campo, [])}
                for nombre in sorted(set(pa) | set(pb)):
                    if pa.get(nombre) != pb.get(nombre):
                        lineas.append(f"{clave}: parametros.{nombre}: {json.dumps(pa.get(nombre), sort_keys=True)}"
                                      f" -> {json.dumps(pb.get(nombre), sort_keys=True)}")
            elif a.get(campo) != b.get(campo):
                lineas.append(f"{clave}: {campo}: {json.dumps(a.get(campo), sort_keys=True)}"
                              f" -> {json.dumps(b.get(campo), sort_keys=True)}")
    return lineas


def texto(c: dict) -> str:
    return json.dumps(c, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _importa_api(arbol: Path):
    sys.path.insert(0, str(arbol))
    import app.api as api

    origen = Path(api.__file__).resolve()
    if not origen.is_relative_to(arbol.resolve()):  # el .venv editable apunta a otro arbol
        raise SystemExit(f"app.api se importo de {origen}, no de {arbol}")
    return api


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--arbol", type=Path, default=RAIZ)
    p.add_argument("--escribe", action="store_true")
    p.add_argument("--json", action="store_true", help="el contrato por stdout")
    a = p.parse_args(argv)
    os.chdir(a.arbol)  # el .env que lee Settings es el del cwd: el del arbol, que no lo tiene
    actual = contrato(_importa_api(a.arbol))
    if a.json:
        sys.stdout.write(texto(actual))
        return 0
    if a.escribe:
        FICHERO.write_text(texto(actual), encoding="utf-8")
        print(f"{FICHERO.relative_to(RAIZ)}: {len(actual)} rutas")
        return 0
    lineas = diferencias(json.loads(FICHERO.read_text(encoding="utf-8")), actual)
    print("\n".join(lineas) or f"contrato igual: {len(actual)} rutas")
    return 1 if lineas else 0


if __name__ == "__main__":
    raise SystemExit(main())
