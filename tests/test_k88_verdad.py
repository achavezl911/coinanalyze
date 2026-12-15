"""K88 compara con la aplicacion importada de verdad (fase 2, K88 r5): el brazo 2b de
harness/checks/K88-la-arquitectura-que-miente.sh importa la aplicacion del arbol medido con su interprete (VENV_PY) y
compara los pares (metodo, camino) que sirve con los que lee rutas_del_codigo y con el documento.
(a) cada forma que el lector no ve (D1-D4 de la auditoria de R4 y el residuo), plantada en el arbol real y regenerado
ARQUITECTURA/ como haria quien la planta: ROJO «servida y no la ve el lector: <METODO> <camino>»; control: la misma ruta
con un decorador normal, regenerada, VERDE.
(b) la rama: VERDE y el brazo cuadra (servidas = leidas = documentadas); sin interprete o sin poder importar: NO MEDIDO;
lo que el lector y el documento dan y no se sirve: ROJO «documentada y no servida».
Los caminos plantados son inventados (/api/zzz-*), como en tests/test_k88_routers.py.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_k88_routers import APIROUTE, CABECERA, CHECK, ROOT, copia_del_arbol, gen, generador

DECO = '@router.get("{c}")\ndef g():\n    return {{}}\n\n\n'
# forma -> (codigo del modulo, tras router = APIRouter(); camino; metodo que se sirve y el lector no ve)
R5 = {
    "d1_walrus": (DECO + '(x := router.routes[0]).methods.add("POST")\n', "/api/zzz-u/walrus", "POST"),
    "d2_clase": (DECO + 'class C:\n    x = router.routes[0]\n\n\nC.x.methods.add("PUT")\n', "/api/zzz-u/clase", "PUT"),
    "d3_global": (DECO + "x = None\n\n\ndef liga():\n    global x\n    x = router.routes[0]\n\n\n"
                  'liga()\nx.methods.add("PATCH")\n', "/api/zzz-u/global", "PATCH"),
    "d4_llamada": ('def pon(r):\n    r.get("{c}")(f)\n\n\npon(router)\n', "/api/zzz-u/llamada", "GET"),
    "d4_for": ('for r in [router]:\n    r.post("{c}")(f)\n', "/api/zzz-u/for", "POST"),
    "residuo_vars": ('vars(router)["routes"].append(APIRoute("{c}", f))\n', "/api/zzz-v/vars", "GET"),
    "residuo_dict": ('router.__dict__["routes"].append(APIRoute("{c}", f))\n', "/api/zzz-v/dict", "GET"),
    "residuo_getattr": ('N = "rou" + "tes"\ngetattr(router, N).append(APIRoute("{c}", f))\n', "/api/zzz-v/getattr",
                        "GET"),
    "residuo_ior": (DECO + 'router.routes[0].methods.__ior__({{"DELETE"}})\n', "/api/zzz-v/ior", "DELETE"),
}


def planta_r5(t: Path, forma: str, modulo: str = "x_k88", control: bool = False) -> None:
    codigo, camino, metodo = R5[forma]
    if control:  # la misma ruta y los mismos metodos con un decorador normal sobre el router
        ms = sorted({metodo} | ({"GET"} if codigo.startswith(DECO) else set()))
        codigo = f'@router.api_route("{{c}}", methods={ms})\ndef g():\n    return {{{{}}}}\n'
    (t / "app" / f"{modulo}.py").write_text(CABECERA + APIROUTE + "router = APIRouter()\n" + codigo.format(c=camino))
    with (t / "app/api.py").open("a") as fa:
        fa.write(f"\nfrom app import {modulo}  # noqa: E402\napp.include_router({modulo}.router)\n")


def regenera(t: Path) -> None:
    """como quien planta la ruta: ARQUITECTURA/ regenerada desde el arbol y la marca de agua al dia (K88-control)"""
    shutil.rmtree(t / "ARQUITECTURA")
    r = generador(t)
    assert r.returncode == 0, r.stdout + r.stderr
    rev = json.loads((t / "ARQUITECTURA/revision.json").read_text())["rutas"]
    (t / "ARQUITECTURA/declarada").mkdir(exist_ok=True)
    (t / "ARQUITECTURA/declarada/revisado.tsv").write_text(
        "".join(f"{c}\t{s}\tdeadbeef\t2026-01-01\n" for c, s in sorted(rev.items())))


def k88(repo: Path, venv: str | None = sys.executable) -> tuple[int, str]:
    env = {**os.environ, "K88_REPO": str(repo)}
    env.pop("VENV_PY", None)
    if venv:
        env["VENV_PY"] = venv
    r = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, env=env, timeout=3600)
    return r.returncode, r.stdout + r.stderr


def doc(t: Path) -> dict[str, list[str]]:
    return {r["camino"]: r["metodos"] for r in json.loads((t / "ARQUITECTURA/derivada.json").read_text())["rutas"]}


@pytest.fixture
def arbol(tmp_path: Path) -> Path:
    return copia_del_arbol(tmp_path)


# ----------------------------------------------------------------------------------------------------------- (a)
@pytest.mark.parametrize("forma", sorted(R5))
def test_a_lo_que_el_lector_no_ve_es_rojo_con_metodo_y_camino(arbol: Path, forma: str) -> None:
    _, camino, metodo = R5[forma]
    planta_r5(arbol, forma)
    regenera(arbol)
    assert metodo not in doc(arbol).get(camino, [])  # el documento regenerado no lo tiene: la prueba mide algo
    rc, out = k88(arbol)
    assert rc == 1, out
    assert out.splitlines()[0] == f"servida y no la ve el lector: {metodo} {camino}", out


def test_a_control_la_misma_ruta_con_decorador_normal_es_verde(arbol: Path) -> None:
    for i, forma in enumerate(sorted(R5)):
        planta_r5(arbol, forma, f"x_k88_{i}", control=True)
    regenera(arbol)
    d = doc(arbol)
    for _, camino, metodo in R5.values():
        assert metodo in d[camino], (camino, d.get(camino))
    rc, out = k88(arbol)
    assert rc == 0, out
    assert "VERDAD DE CAMPO" in out, out


# ----------------------------------------------------------------------------------------------------------- (b)
VERDAD = re.compile(r"VERDAD DE CAMPO: la aplicacion importada sirve (\d+) caminos \((\d+) pares metodo-camino\)")


def test_b_la_rama_es_verde_y_el_brazo_cuadra() -> None:
    rc, out = k88(ROOT)
    assert rc == 0, out
    m = VERDAD.search(out)
    assert m, out
    leidas = gen().rutas_del_codigo(ROOT)
    pares_leidos = {(x, r["camino"]) for r in leidas for x in r["metodos"]}
    d = doc(ROOT)
    assert int(m[1]) == len({r["camino"] for r in leidas}) == len(d)
    assert int(m[2]) == len(pares_leidos) == sum(len(v) for v in d.values())


@pytest.mark.parametrize("venv", ["/no/existe/python", None])
def test_b_sin_interprete_es_no_medido(arbol: Path, venv: str | None) -> None:
    """VENV_PY que no existe, o sin VENV_PY y sin .venv en el arbol: NO MEDIDO, nunca VERDE sin el brazo."""
    assert not (arbol / ".venv").exists()
    rc, out = k88(arbol, venv)
    assert rc == 2, out
    assert out.splitlines()[0].startswith("NO MEDIDO: no hay interprete para importar la aplicacion"), out


def test_b_si_no_se_importa_es_no_medido_con_el_error(arbol: Path) -> None:
    with (arbol / "app/api.py").open("a") as fa:
        fa.write('\nraise RuntimeError("zzz no arranca")\n')
    rc, out = k88(arbol)
    assert rc == 2, out
    assert out.splitlines()[0] == ("NO MEDIDO: no se puede importar la aplicacion del arbol medido (app.api): "
                                   "RuntimeError: zzz no arranca"), out


def test_b_documentada_y_no_servida_es_rojo(arbol: Path) -> None:
    """el lector y el documento la dan (un include_router que no corre) y la aplicacion no la sirve"""
    (arbol / "app/x_k88.py").write_text(CABECERA + 'router = APIRouter()\n\n\n@router.get("/api/zzz-w/nunca")\n'
                                        "def g():\n    return {}\n")
    with (arbol / "app/api.py").open("a") as fa:
        fa.write("\nfrom app import x_k88  # noqa: E402\n\nif False:\n    app.include_router(x_k88.router)\n")
    regenera(arbol)
    assert "/api/zzz-w/nunca" in doc(arbol)
    rc, out = k88(arbol)
    assert rc == 1, out
    assert out.splitlines()[0] == "documentada y no servida: GET /api/zzz-w/nunca", out
