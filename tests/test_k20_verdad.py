"""K20 R4 · la lista de rutas del lector estatico contra la aplicacion importada de verdad (K20-rutas.py --compara).

(a) Tres formas que el lector de R3 no ve, plantadas en un arbol servido por un uvicorn de verdad: un alias del router
    (`r2 = router; r2.get(...)(f)`), getattr(router, M) con M no literal y un include_router dentro de una funcion de
    app/rutas/x.py. K20 sale NO MEDIDO (rc 2) con la ruta y su fichero:linea, sin pedir nada. Con el K20 de R3 (P16):
    rc 0 con una ruta de menos. Sin plantar, VERDE con la cuenta del brazo y la linea de lo que no mide.
(b) Un import que cuelga ignorando SIGTERM y otro que deja un hijo con la salida heredada: NO MEDIDO «el brazo de verdad
    de campo no acabo en 60 s» en <= 60 + 15 s desde el arranque del brazo, y 0 procesos sueltos. Sin interprete o con
    un import que falla: NO MEDIDO con el motivo.
(c) La rama tal cual: 0 diferencias entre la lista del lector y la aplicacion (los GET/POST de rutas_montadas, 103 hoy,
    mas el websocket y static/).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_k20_barrido import accesos, barrido, servido
from test_k20_rutas_release import ENUMERA, ROOT, pares

VERDAD_S = 60  # VERDAD_S de K20-rutas.py; el mensaje de NO MEDIDO lo asevera
NO_MIDE = ("  NO MIDE: rutas anadidas al arrancar (lifespan, eventos), websocket, estaticos y documentacion de FastAPI "
           "(contados, sin comparar) ni metodos que no son GET/POST; el lector se contrasta con el arbol medido, no con el release de 140; un "
           "symbol usado en un subindice con tupla (PARES[symbol, x]) no se ve y se pide a ciegas: falla cerrado (rc 1)")

API = """from fastapi import FastAPI, HTTPException

from app.rutas import x as rutas_x

app = FastAPI()
app.include_router(rutas_x.router)


@app.get("/api/ohlcv")
def ohlcv(symbol: str):
    if symbol not in ("BTCUSDT_PERP.A",):
        raise HTTPException(status_code=404, detail="Unknown symbol")
    return {"rows": [{"close": 100.0}]}
"""
X = """from fastapi import APIRouter

router = APIRouter()


@router.get("/api/x")
def x():
    return {}
"""
# forma -> (lo que se anade a app/rutas/x.py, camino de la ruta que el lector no ve, linea de su funcion en x.py)
FORMAS = {
    "alias": ("\n\ndef alias():\n    return {}\n\n\nr2 = router\nr2.get(\"/api/alias\")(alias)\n", "/api/alias", 11),
    "getattr": ("\n\nM = \"get\"\n\n\ndef ga():\n    return {}\n\n\ngetattr(router, M)(\"/api/getattr\")(ga)\n",
                "/api/getattr", 14),
    # app/api.py llama a rutas_x.monta(app) en vez de montar x.router: el lector no abre x.py y /api/x se le escapa
    "include_en_funcion": ("\n\ndef monta(app):\n    app.include_router(router)\n", "/api/x", 6),
}


def arbol(tmp: Path, extra_x: str = "", extra_api: str = "", en_funcion: bool = False) -> Path:
    a = tmp / "arbol"
    (a / "app/rutas").mkdir(parents=True)
    (a / "app/__init__.py").write_text("", encoding="utf-8")
    (a / "app/rutas/__init__.py").write_text("", encoding="utf-8")
    api = API.replace("app.include_router(rutas_x.router)", "rutas_x.monta(app)") if en_funcion else API
    (a / "app/api.py").write_text(api + extra_api, encoding="utf-8")
    (a / "app/rutas/x.py").write_text(X + extra_x, encoding="utf-8")
    return a


def test_a_sin_plantar_verde_con_la_cuenta_y_lo_que_no_mide(tmp_path: Path) -> None:
    a = arbol(tmp_path)
    with servido(a, "app.api:app", {**os.environ, "PYTHONPATH": str(a)}, tmp_path) as (url, _):
        r = barrido(tmp_path, url, repo=a)
    assert r.returncode == 0, r.stdout + r.stderr
    lineas = r.stdout.splitlines()
    assert lineas[0].startswith("2 rutas de las 2 "), r.stdout
    assert lineas[1:] == ["  verdad de campo: 2 pares (metodo, camino) iguales en la lista del lector y en la "
                          "aplicacion importada; 0 websocket, 0 mount(s) de estaticos y 4 pagina(s) de documentacion de FastAPI "
                          "sin comparar", NO_MIDE], r.stdout


@pytest.mark.parametrize("forma", sorted(FORMAS))
def test_a_forma_que_el_lector_no_ve_es_no_medido_con_la_ruta(tmp_path: Path, forma: str) -> None:
    extra, camino, linea = FORMAS[forma]
    a = arbol(tmp_path, extra, en_funcion=forma == "include_en_funcion")
    assert X.splitlines()[5] == '@router.get("/api/x")'  # la linea 6 de x.py
    with servido(a, "app.api:app", {**os.environ, "PYTHONPATH": str(a)}, tmp_path) as (url, registro):
        r = barrido(tmp_path, url, repo=a)
        pedidas = [p for p in accesos(registro) if p[0] != "/api/healthz"]  # la de servido(), que espera al uvicorn
    assert r.returncode == 2 and r.stdout.startswith("NO MEDIDO: la lista de rutas del lector no es la de la "
                                                     "aplicacion importada (1): "), (
        f"rc {r.returncode}, {len(pedidas)} peticiones, {camino} pedida: {any(c == camino for c, _, _ in pedidas)}: "
        + r.stdout + r.stderr)
    assert f"servida y no leida GET {camino} (app/rutas/x.py:{linea})" in r.stdout, r.stdout
    assert pedidas == [], pedidas  # NO MEDIDO antes de barrer


def brazo(tmp: Path, py: str, raiz: Path) -> tuple[int, str, float]:
    """K20-rutas.py --compara con la salida a fichero (un hijo con la salida heredada no retiene a la prueba) y el
    tiempo desde su arranque."""
    salida = tmp / "brazo.txt"
    t = time.monotonic()
    with salida.open("w") as fo:
        p = subprocess.Popen([sys.executable, str(ENUMERA), "--compara", py, str(raiz)], stdout=fo,
                             stderr=subprocess.STDOUT)
    try:
        rc = p.wait(timeout=VERDAD_S + 15)
    finally:
        p.kill()
    return rc, salida.read_text(), time.monotonic() - t


CUELGA = {
    "ignora_sigterm": "import signal, time  # noqa: E401,E402\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                      "time.sleep(10**6)\n",
    "hijo_con_la_salida": "import subprocess as _sp, sys as _s  # noqa: E401,E402\n"
                          '_sp.Popen([_s.executable, "-c", "import time; time.sleep(10**6)", __file__])\n',
}


def vivos(marca: str) -> list[str]:
    r = subprocess.run(["pgrep", "-af", marca], capture_output=True, text=True)
    return [x for x in r.stdout.splitlines() if "pgrep" not in x]


@pytest.mark.parametrize("forma", sorted(CUELGA))
def test_b_un_import_que_cuelga_es_no_medido_en_n_mas_15_s(tmp_path: Path, forma: str) -> None:
    a = arbol(tmp_path, extra_api="\n" + CUELGA[forma])
    try:
        rc, out, s = brazo(tmp_path, sys.executable, a)
        assert (rc, out) == (2, f"NO MEDIDO: el brazo de verdad de campo no acabo en {VERDAD_S} s\n"), out
        assert s <= VERDAD_S + 15, s
        assert vivos(str(a)) == []
    finally:
        subprocess.run(["pkill", "-9", "-f", str(a)])


def test_b_sin_interprete_o_sin_poder_importar_es_no_medido_con_el_motivo(tmp_path: Path) -> None:
    a = arbol(tmp_path, extra_api='\nraise RuntimeError("roto al importar")\n')
    rc, out, _ = brazo(tmp_path, str(tmp_path / "no-hay/python"), a)
    assert rc == 2 and out.startswith("NO MEDIDO: no hay interprete para importar la aplicacion del arbol medido: "), out
    rc, out, _ = brazo(tmp_path, sys.executable, a)
    assert (rc, out) == (2, "NO MEDIDO: no se puede importar la aplicacion del arbol medido (app.api): "
                            "RuntimeError: roto al importar\n"), out


def test_c_la_rama_sin_diferencias(tmp_path: Path) -> None:
    from app.api import app

    n = len(pares(app))
    assert n > 100
    rc, out, _ = brazo(tmp_path, sys.executable, ROOT)
    assert (rc, out) == (0, f"{n} pares (metodo, camino) iguales en la lista del lector y en la aplicacion importada; "
                            "1 websocket, 1 mount(s) de estaticos y 0 pagina(s) de documentacion de FastAPI sin "
                            "comparar\n"), out
