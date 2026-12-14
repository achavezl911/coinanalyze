"""K88 ve las rutas declaradas con APIRouter (fase 2, lote 1). El brazo HUECO/MIENTE contaba solo las `@app.<verbo>` de
app/api.py y daba MIENTE sobre la ruta de derivados en vivo de PR 9, que vive en un router montado. (a) corre K88 sobre
ESTE arbol; (b)-(d) sobre un arbol plantado en tmp (app/ copiada, el router de prueba y derivada.json con las rutas del
documento) que sale de K88 antes del brazo 1, asi que no necesita regenerar ARQUITECTURA/.
Ningun camino real se escribe entero aqui: el generador acreditaria este fichero como consumidor suyo.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K88-la-arquitectura-que-miente.sh"


def k88(repo: Path, timeout: int = 900) -> tuple[int, str]:
    env = {**os.environ, "K88_REPO": str(repo)}
    r = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, env=env, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


@pytest.fixture
def arbol(tmp_path: Path) -> Path:
    t = tmp_path / "repo"
    shutil.copytree(ROOT / "app", t / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (t / "harness/bin").mkdir(parents=True)
    shutil.copy(ROOT / "harness/bin/arquitectura", t / "harness/bin/")
    (t / "ARQUITECTURA").mkdir()
    shutil.copy(ROOT / "ARQUITECTURA/derivada.json", t / "ARQUITECTURA/")
    return t


def doc_mas(t: Path, *caminos: str) -> None:
    p = t / "ARQUITECTURA/derivada.json"
    d = json.loads(p.read_text())
    d["rutas"] += [{"camino": c} for c in caminos]
    p.write_text(json.dumps(d))


def planta(t: Path, modulo: str, cuerpo: str, monta: str | None = None) -> None:
    (t / "app" / f"{modulo}.py").write_text("from fastapi import APIRouter\n\n" + cuerpo)
    if monta is not None:
        with (t / "app/api.py").open("a") as f:
            f.write(f"\nfrom app import {modulo}  # noqa: E402\n{monta}\n")


def test_a_el_arbol_del_lote_1_es_verde() -> None:
    n_doc = len(json.loads((ROOT / "ARQUITECTURA/derivada.json").read_text())["rutas"])
    assert n_doc == 101
    rc, out = k88(ROOT)
    assert rc == 0, out
    assert "describe las 101 rutas del codigo" in out


def test_b_ruta_de_router_montado_sin_describir_es_hueco(arbol: Path) -> None:
    planta(arbol, "x_lectura", 'router = APIRouter()\n\n\n@router.get("/api/x/nueva")\ndef f():\n    return {}\n',
           "app.include_router(x_lectura.router)")
    rc, out = k88(arbol)
    assert rc == 1, out
    assert "1 rutas existen en el codigo y ARQUITECTURA/ no las describe (de 102): /api/x/nueva" in out


def test_b_ruta_del_documento_que_el_router_ya_no_tiene_es_miente(arbol: Path) -> None:
    planta(arbol, "x_lectura", 'router = APIRouter()\n\n\n@router.get("/api/x/nueva")\ndef f():\n    return {}\n',
           "app.include_router(x_lectura.router)")
    doc_mas(arbol, "/api/x/nueva", "/api/x/vieja")
    rc, out = k88(arbol)
    assert rc == 1, out
    assert "1 rutas descritas en ARQUITECTURA/ YA NO existen en el codigo: /api/x/vieja" in out


def test_b_importado_por_nombre_tambien_cuenta(arbol: Path) -> None:
    (arbol / "app/x_lectura.py").write_text(
        'from fastapi import APIRouter\n\nr = APIRouter()\n\n\n@r.post(path="/api/x/nueva")\ndef f():\n    return {}\n')
    with (arbol / "app/api.py").open("a") as f:
        f.write("\nfrom app.x_lectura import r as rx  # noqa: E402\napp.include_router(rx)\n")
    rc, out = k88(arbol)
    assert rc == 1, out
    assert "ARQUITECTURA/ no las describe (de 102): /api/x/nueva" in out


def test_c_prefix_del_router_y_del_include_se_suman(arbol: Path) -> None:
    planta(arbol, "x_lectura",
           'router = APIRouter(prefix="/x")\n\n\n@router.get("/vivo")\ndef f():\n    return {}\n',
           'app.include_router(x_lectura.router, prefix="/api")')
    doc_mas(arbol, "/vivo", "/x/vivo")
    rc, out = k88(arbol)
    assert rc == 1, out
    assert "ARQUITECTURA/ no las describe (de 102): /api/x/vivo" in out


@pytest.mark.parametrize("cuerpo,monta,motivo", [
    ('P = "/x"\nrouter = APIRouter(prefix=P)\n\n\n@router.get("/vivo")\ndef f():\n    return {}\n',
     "app.include_router(x_lectura.router)", "prefix que no es un literal"),
    ('router = APIRouter()\n\n\n@router.get("/vivo")\ndef f():\n    return {}\n',
     'app.include_router(x_lectura.router, prefix="/api" + "/x")', "prefix que no es un literal"),
    ('router = APIRouter()\n', "app.include_router(x_lectura.otro)", "no define otro = APIRouter(...)"),
    ('router = APIRouter()\n', "app.include_router(desconocido.router)", "no se resuelve de que modulo"),
    ('router = APIRouter()\nC = "/vivo"\n\n\n@router.get(C)\ndef f():\n    return {}\n',
     "app.include_router(x_lectura.router)", "camino no es un literal"),
])
def test_c_lo_irresoluble_es_no_medido(arbol: Path, cuerpo: str, monta: str, motivo: str) -> None:
    planta(arbol, "x_lectura", cuerpo, monta)
    rc, out = k88(arbol)
    assert rc == 2, out
    assert out.startswith("NO MEDIDO: no se pueden contar las rutas de los routers montados")
    assert motivo in out


def test_d_router_sin_montar_no_cuenta(arbol: Path) -> None:
    planta(arbol, "x_suelto", 'router = APIRouter()\n\n\n@router.get("/api/x/suelto")\ndef f():\n    return {}\n')
    doc_mas(arbol, "/api/x/suelto")
    rc, out = k88(arbol)
    assert rc == 1, out
    assert "1 rutas descritas en ARQUITECTURA/ YA NO existen en el codigo: /api/x/suelto" in out
