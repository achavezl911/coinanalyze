"""CONTRATO DE RUTAS (fase 2, PR 24 · T16a): la app y tests/contrato_rutas.json dicen lo mismo.

Si difieren, la prueba nombra la ruta y el campo. Un cambio querido se acepta reescribiendo el fichero
(`python tools/contrato_rutas.py --escribe`) y se ve en el diff del PR; mover una ruta de modulo no lo cambia.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import app.api as api

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import contrato_rutas as cr  # noqa: E402

ANTES = "    dias: Annotated[int, Query(ge=2, le=90)] = 15,\n"  # de GET /api/carry/matriz (app/rutas/contexto.py, PR 26b2)
# Lo que haran PR 25-27: una GET sale de @app a un APIRouter con prefijo, incluido donde estaba (el orden de
# registro no cambia). Con la FastAPI fijada, include_router NO copia la ruta a app.routes: la cuelga de un nodo.
# PR 25 ya movio /api/ohlcv a app/rutas/series.py y PR 27 /api/ai/context a app/rutas/operacion.py: el plantado la
# cuelga alli de un APIRouter con prefijo, incluido donde estaba (en el router de operacion, que app/api.py monta).
MUEVE_UNA = (
    ("rutas/operacion.py", '@router.get("/api/ai/context")\n',
     'import fastapi as _fastapi  # noqa: E402\n_rutas_velas = _fastapi.APIRouter(prefix="/api")\n\n\n'
     '@_rutas_velas.get("/ai/context")\n'),
    ("rutas/operacion.py", '@router.get("/api/ai/context/bundle")\n',
     'router.include_router(_rutas_velas)\n\n\n@router.get("/api/ai/context/bundle")\n'),
)


def _arbol_plantado(destino: Path, *cambios: tuple[str, ...]) -> Path:
    """El arbol entero por enlaces (config/, static/... los leen rutas) y app/ copiada, con sus cambios: (de, a) en
    app/api.py o (fichero de app/, de, a); cada «de» tiene que estar una vez."""
    shutil.copytree(RAIZ / "app", destino / "app", ignore=shutil.ignore_patterns("__pycache__"))
    for hijo in RAIZ.iterdir():
        if hijo.name not in ("app", ".git", ".env"):
            (destino / hijo.name).symlink_to(hijo)
    for cambio in cambios:
        fichero, de, a = cambio if len(cambio) == 3 else ("api.py", *cambio)
        fuente = destino / "app" / fichero
        texto = fuente.read_text(encoding="utf-8")
        assert texto.count(de) == 1, (fichero, de)
        fuente.write_text(texto.replace(de, a), encoding="utf-8")
    return destino


def _contrato_de(arbol: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RAIZ / "tools" / "contrato_rutas.py"), "--arbol", str(arbol), *args],
                          capture_output=True, text=True, cwd=arbol, timeout=300)


def test_la_app_cumple_el_contrato():
    esperado = json.loads(cr.FICHERO.read_text(encoding="utf-8"))
    actual = cr.contrato(api)
    assert cr.diferencias(esperado, actual) == []
    rutas = [k for k in actual if k.startswith("GET ")]
    assert len(rutas) >= 100, len(rutas)
    assert actual["GET /api/healthz"]["cabeceras"]["cache-control"] == "no-store"
    assert actual["GET /panel"]["cabeceras"]["cache-control"] == "no-cache"
    assert all(v["atiende"] == k for k, v in actual.items() if "atiende" in v)


def test_cambiar_el_nombre_de_un_parametro_rompe_el_contrato(tmp_path):
    arbol = _arbol_plantado(tmp_path, ("rutas/contexto.py", ANTES, ANTES.replace("dias:", "dias_plantado:")))
    r = _contrato_de(arbol, "--json")
    assert r.returncode == 0, r.stderr[-2000:]
    lineas = cr.diferencias(json.loads(cr.FICHERO.read_text(encoding="utf-8")), json.loads(r.stdout))
    assert [linea.split(": {")[0].split(": null")[0] for linea in lineas] == [
        "GET /api/carry/matriz: parametros.dias",
        "GET /api/carry/matriz: parametros.dias_plantado",
    ], lineas


def test_mover_una_ruta_a_un_apirouter_no_cambia_el_contrato(tmp_path):
    """(a) R1: la ruta movida sigue en el contrato por (metodo, camino completo); el comparador la sigue pidiendo."""
    import compara_rutas

    arbol = _arbol_plantado(tmp_path, *MUEVE_UNA)
    assert "router.include_router(_rutas_velas)" in (arbol / "app" / "rutas" / "operacion.py").read_text(encoding="utf-8")
    r = _contrato_de(arbol)
    total = len(json.loads(cr.FICHERO.read_text(encoding="utf-8")))  # lote 5 (C1): el total, del contrato
    assert (r.returncode, r.stdout.strip()) == (0, f"contrato igual: {total} rutas"), r.stdout + r.stderr[-2000:]
    regenerado = _contrato_de(arbol, "--json")
    assert regenerado.returncode == 0, regenerado.stderr[-2000:]
    regenerado = json.loads(regenerado.stdout)
    assert regenerado == json.loads(cr.FICHERO.read_text(encoding="utf-8"))
    assert not [k for k in regenerado if " 0x" in k or "object at" in k]
    urls = compara_rutas.urls_del_contrato(regenerado)[0]
    # 98 de PR 24 mas /metrics, que ahora se compara (D3), y las 3 del lote 2 (derivados, flujo neto y posicion)
    assert urls == compara_rutas.urls_del_contrato(json.loads(cr.FICHERO.read_text(encoding="utf-8")))[0]
    # lote 5 (C1): cuantas, del contrato (una por ruta salvo las EXCLUIDAS; 103 con /api/estructura/cerrada del lote 3)
    assert len(urls) == len(regenerado) - len(compara_rutas.EXCLUIDAS), len(urls)
    assert "/api/ai/context?symbol=BTCUSDT_PERP.A" in urls and "/metrics" in urls


def test_el_arbol_de_rutas_se_recorre_con_sus_prefijos():
    """Un include dentro de otro, con prefijos, un websocket incluido y una sub-app montada: cada hoja por su camino
    completo, y «atiende» respeta el orden (la primera que casa gana)."""
    from fastapi import APIRouter, FastAPI, WebSocket

    sin_docs = {"openapi_url": None, "docs_url": None, "redoc_url": None}
    app, sub = FastAPI(**sin_docs), FastAPI(**sin_docs)
    hijo, nieto = APIRouter(prefix="/b"), APIRouter()

    @nieto.get("/c/{symbol}")
    def c(symbol: str, n: int = 3) -> int:
        return n

    @hijo.websocket("/vivo")
    async def vivo(ws: WebSocket) -> None:
        return None

    @app.get("/a/b/n/c/{x}")  # tapa a la del nieto: se registra antes
    def tapa(x: str) -> int:
        return 0

    @sub.get("/d")
    def d() -> int:
        return 1

    hijo.include_router(nieto, prefix="/n")
    app.include_router(hijo, prefix="/a")
    app.mount("/sub", sub)
    c_ = cr.contrato(SimpleNamespace(app=app, SETTINGS=None, response_headers=_sin_cabeceras))
    assert sorted(c_) == ["GET /a/b/n/c/{symbol}", "GET /a/b/n/c/{x}", "GET /sub/d", "WS /a/b/vivo"]
    assert c_["GET /a/b/n/c/{symbol}"]["funcion"] == "c"
    assert [p["nombre"] for p in c_["GET /a/b/n/c/{symbol}"]["parametros"]] == ["symbol", "n"]
    assert c_["GET /a/b/n/c/{symbol}"]["atiende"] == "GET /a/b/n/c/{x}"  # la tapa, registrada antes
    assert c_["WS /a/b/vivo"]["atiende"] == "WS /a/b/vivo"
    assert c_["GET /sub/d"]["atiende"] == "GET /sub/d"


async def _sin_cabeceras(_request, siguiente):
    return await siguiente(_request)


def test_el_contrato_nombra_ruta_y_campo():
    a = {"GET /x": {"codigo": 200, "parametros": [{"nombre": "p", "tipo": "int"}]}}
    b = {"GET /x": {"codigo": 200, "parametros": [{"nombre": "p", "tipo": "str"}]}, "GET /y": {}}
    assert cr.diferencias(a, b) == [
        'GET /x: parametros.p: {"nombre": "p", "tipo": "int"} -> {"nombre": "p", "tipo": "str"}',
        "GET /y: ruta nueva, no esta en el contrato",
    ]
    assert cr.diferencias(b, a)[-1] == "GET /y: la ruta ya no esta en la app"
