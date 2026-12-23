"""NGX-T · Toda ruta que no acaba (websocket, stream) tiene su bloque en deploy/nginx/coinalyze.conf. Las rutas se leen del
programa y los bloques de la pagina: del websocket del libro vivo se olvido el suyo en noviembre y nadie lo dijo hasta diciembre.

Detras de «location /» nginx no pasa Upgrade, junta la respuesta y corta a los 30 s. Una respuesta normal cabe ahi: la base
corta cada consulta a los 20 s, y la mas lenta medida en 140 (/api/ai/context/bundle, K20-cincoxx.sh) son 20,0 s.
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
import textwrap
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.routing import APIWebSocketRoute

import app.api as api

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from contrato_rutas import rutas_montadas  # noqa: E402

CONF = (RAIZ / "deploy/nginx/coinalyze.conf").read_text(encoding="utf-8")
ANTES = (RAIZ / "tests/fixtures/nginx-19ca909a.conf").read_text(encoding="utf-8")  # la pagina sin el bloque del libro vivo
VIVO, STREAM = "= /api/libro/vivo", "= /api/stream"
LARGO_S = 3600
# Las formas de decir «esto no acaba» en el programa; FileResponse no lo es.
DE_STREAM = {"StreamingResponse", "EventSourceResponse"}
TIPO_SSE = "text/event-stream"


def bloques(conf: str) -> dict[str, list[str]]:
    """{location: sus directivas}, sin comentarios."""
    return {m[1]: [x for x in (y.strip() for y in m[2].splitlines()) if x and not x.startswith("#")]
            for m in re.finditer(r"^    location ([^{]+?) \{\n(.*?)^    \}$", conf, re.M | re.S)}


def atiende(conf: str, ruta: str) -> str:
    """La location que se lleva `ruta`: la exacta o el prefijo mas largo. Con una de expresion regular habria que saber mas."""
    hay = bloques(conf)
    assert not [x for x in hay if x.startswith(("~", "@"))], "esta prueba no sabe leer una location con expresion regular"
    if f"= {ruta}" in hay:
        return f"= {ruta}"
    return max((x for x in hay if not x.startswith("= ") and ruta.startswith(x.removeprefix("^~ "))), key=len)


def nombra_stream(nodo: ast.AST) -> bool:
    return any((isinstance(n, ast.Name) and n.id in DE_STREAM) or (isinstance(n, ast.Attribute) and n.attr in DE_STREAM)
               or (isinstance(n, ast.Constant) and n.value == TIPO_SSE) for n in ast.walk(nodo))


def largas(app) -> dict[str, str]:
    """{ruta: websocket | stream} de lo que la app sirve de verdad."""
    out = {}
    for camino, ruta in rutas_montadas(app):
        if isinstance(getattr(ruta, "original_route", ruta), APIWebSocketRoute):
            out[camino] = "websocket"
        elif hasattr(ruta, "endpoint") and nombra_stream(ast.parse(textwrap.dedent(inspect.getsource(ruta.endpoint)))):
            out[camino] = "stream"
    return out


def segundos(valor: str) -> int:
    m = re.fullmatch(r"(\d+)(s|m|h|)", valor)
    return int(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[m[2]] if m else 0


def males(conf: str, rutas: dict[str, str]) -> list[str]:
    """Por que la pagina no sirve cada ruta larga; vacio si las sirve todas."""
    out, hay = [], bloques(conf)
    comunes = [x for x in hay["/"] if x.startswith(("proxy_pass ", "proxy_http_version ", "proxy_set_header "))]
    zonas = set(re.findall(r"^limit_conn_zone \S+ zone=(\w+):", conf, re.M))
    de_clase = {"websocket": ["proxy_set_header Upgrade $http_upgrade;", 'proxy_set_header Connection "upgrade";'],
                "stream": ["proxy_buffering off;", "proxy_cache off;", "gzip off;"]}
    for ruta, clase in sorted(rutas.items()):
        cual, yo = atiende(conf, ruta), f"{ruta} ({clase})"
        if cual in ("/", "/static/"):
            out.append(f"{yo} no tiene bloque: cae en «location {cual}»")
            continue
        suyas = hay[cual]
        out += [f"{yo}: falta «{x}»" for x in comunes + de_clase[clase] if x not in suyas]
        plazo = ([x.split()[1].rstrip(";") for x in suyas if x.startswith("proxy_read_timeout ")] or ["60s"])[-1]
        if segundos(plazo) < LARGO_S:
            out.append(f"{yo}: nginx la corta a los {plazo} de silencio")
        cuentas = [x.split()[1] for x in suyas if x.startswith("limit_conn ")]
        if not cuentas:
            out.append(f"{yo}: sin limite de conexiones")
        out += [f"{yo}: la zona {x} no existe" for x in cuentas if x not in zonas]
        # un add_header dentro anula los siete del servidor; y la clave la pide el servidor
        out += [f"{yo}: sobra «{x}»" for x in suyas if x.startswith(("add_header ", "auth_basic", "satisfy "))]
    return out


# ------------------------------------------------------------------------------------------------ el programa y la pagina
def test_cada_websocket_y_cada_stream_tienen_su_bloque():
    rutas = largas(api.app)
    assert males(CONF, rutas) == []
    assert rutas == {"/api/libro/vivo": "websocket", "/api/stream": "stream"}  # el lector las ve; una nueva se apunta aqui
    # y al reves: un bloque exacto de /api/ es de una ruta que no acaba
    assert {x.removeprefix("= ") for x in bloques(CONF) if x.startswith("= /api/")} == set(rutas)


def test_sin_su_bloque_lo_dice():
    """La pagina de antes, la que habria dejado el libro vivo sin su websocket."""
    assert males(ANTES, largas(api.app)) == ["/api/libro/vivo (websocket) no tiene bloque: cae en «location /»"]


def test_no_hay_un_stream_fuera_de_una_ruta():
    """Uno escrito en una funcion auxiliar no lo veria `largas`: aqui se dice."""
    suyas = {(inspect.getsourcefile(r.endpoint), r.endpoint.__name__) for _, r in rutas_montadas(api.app) if hasattr(r, "endpoint")}
    sueltos, vistos = [], 0
    for f in sorted((RAIZ / "app").rglob("*.py")):
        texto = f.read_text(encoding="utf-8")
        if not any(x in texto for x in (*DE_STREAM, TIPO_SSE)):
            continue
        for nodo in ast.parse(texto).body:
            if isinstance(nodo, ast.Import | ast.ImportFrom) or not nombra_stream(nodo):
                continue
            vistos += 1
            if (str(f), getattr(nodo, "name", "")) not in suyas:
                sueltos.append(f"{f.relative_to(RAIZ)}:{nodo.lineno}")
    assert vistos and sueltos == []


@pytest.mark.parametrize("clase", ["websocket", "websocket en un router", "stream", "stream sin anotar", "stream con parametro"])
def test_una_ruta_nueva_sin_bloque_se_dice(clase):
    app = FastAPI()
    app.include_router(api.app.router)  # las de hoy, y una mas
    otro = APIRouter()

    async def ws(websocket: WebSocket) -> None:
        await websocket.accept()

    async def con_tipo() -> StreamingResponse:
        return StreamingResponse(iter(()))

    async def sin_tipo():
        return StreamingResponse(iter(()), media_type="text/event-stream")

    camino = "/api/cinta/{symbol}/viva" if clase == "stream con parametro" else "/api/cinta/viva"
    if clase == "websocket":
        app.websocket(camino)(ws)
    elif clase == "websocket en un router":
        otro.websocket("/viva")(ws)
        app.include_router(otro, prefix="/api/cinta")
    else:
        app.get(camino, response_model=None)(sin_tipo if clase == "stream sin anotar" else con_tipo)
    rutas = largas(app)
    assert len(rutas) == 3
    assert males(CONF, rutas) == [f"{camino} ({clase.split()[0]}) no tiene bloque: cae en «location /»"]


# ------------------------------------------------------------------------------------------------ el bloque
def en_vivo(a: str, b: str) -> str:
    """La pagina con un cambio solo dentro del bloque del libro vivo."""
    ini = CONF.index(f"    location {VIVO} {{")
    fin = CONF.index("\n    }\n", ini)
    dentro = CONF[ini:fin]
    assert dentro.count(a) == 1, a
    return CONF[:ini] + dentro.replace(a, b) + CONF[fin:]


SANGRIA = "\n        "
TOKEN = "proxy_set_header X-Internal-Token __API_INTERNAL_TOKEN__;"
UPGRADE = "proxy_set_header Upgrade $http_upgrade;"
CONNECTION = 'proxy_set_header Connection "upgrade";'
MUTANTES = {
    "sin Upgrade": (SANGRIA + UPGRADE, "", f"falta «{UPGRADE}»"),
    "sin Connection": (SANGRIA + CONNECTION, "", f"falta «{CONNECTION}»"),
    "con 30 s": ("3600s", "30s", "nginx la corta a los 30s de silencio"),
    "un segundo menos": ("3600s", "3599s", "nginx la corta a los 3599s de silencio"),
    "sin plazo": (SANGRIA + "proxy_read_timeout 3600s;", "", "nginx la corta a los 60s de silencio"),
    "sin el token": (SANGRIA + TOKEN, "", f"falta «{TOKEN}»"),
    "una zona que no existe": ("coinalyze_sse", "coinalyze_ws", "la zona coinalyze_ws no existe"),
    "sin limite": (SANGRIA + "limit_conn coinalyze_sse 4;", "", "sin limite de conexiones"),
    "una cabecera propia": ("limit_conn", "add_header X-Otra 1 always;" + SANGRIA + "limit_conn", "sobra «add_header X-Otra 1 always;»"),
}


@pytest.mark.parametrize("cual", MUTANTES)
def test_un_bloque_al_que_le_falta_algo_se_dice(cual):
    a, b, dice = MUTANTES[cual]
    assert males(en_vivo(a, b), largas(api.app)) == [f"/api/libro/vivo (websocket): {dice}"]


def test_sin_la_declaracion_de_la_zona_se_dice():
    conf = re.sub(r"^limit_conn_zone .*\n", "", CONF, flags=re.M)
    assert males(conf, largas(api.app)) == [
        "/api/libro/vivo (websocket): la zona coinalyze_sse no existe", "/api/stream (stream): la zona coinalyze_sse no existe"]


@pytest.mark.parametrize("plazo", ["3600s", "3600", "60m", "1h", "7200s"])
def test_el_plazo_escrito_de_otra_forma_vale(plazo):
    assert males(en_vivo("3600s", plazo), largas(api.app)) == []


def test_el_bloque_es_el_que_140_tiene_puesto_y_lo_demas_no_cambia():
    """Las once directivas que hay hoy en produccion, y ninguna mas; sin ese bloque, la pagina es la de antes byte a byte."""
    assert bloques(CONF)[VIVO] == [
        "limit_conn coinalyze_sse 4;", "proxy_pass http://127.0.0.1:8000;", "proxy_http_version 1.1;", UPGRADE, CONNECTION,
        "proxy_set_header Host 127.0.0.1;", "proxy_set_header X-Real-IP $remote_addr;",
        "proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;", "proxy_set_header X-Forwarded-Proto https;", TOKEN,
        "proxy_read_timeout 3600s;"]
    assert set(bloques(CONF)[STREAM]) - set(bloques(CONF)[VIVO]) == {"proxy_buffering off;", "proxy_cache off;", "gzip off;"}
    sin, n = re.subn(r"    # NGX-T: .*?\n    \}\n\n", "", CONF, count=1, flags=re.S)
    assert n == 1 and sin == ANTES
