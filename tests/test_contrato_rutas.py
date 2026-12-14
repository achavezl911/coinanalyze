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

import app.api as api

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import contrato_rutas as cr  # noqa: E402

ANTES = "    dias: Annotated[int, Query(ge=2, le=90)] = 15,\n"  # de GET /api/carry/matriz


def _arbol_plantado(destino: Path, de: str, a: str) -> Path:
    """El arbol entero por enlaces (config/, static/... los leen rutas) y app/ copiada, con UN cambio."""
    shutil.copytree(RAIZ / "app", destino / "app", ignore=shutil.ignore_patterns("__pycache__"))
    for hijo in RAIZ.iterdir():
        if hijo.name not in ("app", ".git", ".env"):
            (destino / hijo.name).symlink_to(hijo)
    fuente = destino / "app" / "api.py"
    texto = fuente.read_text(encoding="utf-8")
    assert texto.count(de) == 1, de
    fuente.write_text(texto.replace(de, a), encoding="utf-8")
    return destino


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
    arbol = _arbol_plantado(tmp_path, ANTES, ANTES.replace("dias:", "dias_plantado:"))
    r = subprocess.run([sys.executable, str(RAIZ / "tools" / "contrato_rutas.py"), "--arbol", str(arbol), "--json"],
                       capture_output=True, text=True, cwd=arbol, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    lineas = cr.diferencias(json.loads(cr.FICHERO.read_text(encoding="utf-8")), json.loads(r.stdout))
    assert [linea.split(": {")[0].split(": null")[0] for linea in lineas] == [
        "GET /api/carry/matriz: parametros.dias",
        "GET /api/carry/matriz: parametros.dias_plantado",
    ], lineas


def test_el_contrato_nombra_ruta_y_campo():
    a = {"GET /x": {"codigo": 200, "parametros": [{"nombre": "p", "tipo": "int"}]}}
    b = {"GET /x": {"codigo": 200, "parametros": [{"nombre": "p", "tipo": "str"}]}, "GET /y": {}}
    assert cr.diferencias(a, b) == [
        'GET /x: parametros.p: {"nombre": "p", "tipo": "int"} -> {"nombre": "p", "tipo": "str"}',
        "GET /y: ruta nueva, no esta en el contrato",
    ]
    assert cr.diferencias(b, a)[-1] == "GET /y: la ruta ya no esta en la app"
