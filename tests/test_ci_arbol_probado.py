"""tools/ci_arbol_probado.py: la puerta que decide NO correr pruebas en main. Tiene que fallar CERRADO.

Cada caso le da al guion una red de mentira (`pedir`) y mira si omite. SOLO el primero omite; todos
los demas tienen que correr todo. Los de abajo leen ci.yml para fijar lo que el guion no puede ver:
que la marca solo se pone tras pasar las pruebas y nunca en el camino de solo docs.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import re
import threading
import time
import urllib.error
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CI = RAIZ / ".github" / "workflows" / "ci.yml"
_spec = importlib.util.spec_from_file_location(
    "ci_arbol_probado", RAIZ / "tools" / "ci_arbol_probado.py"
)
cap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cap)

REPO = "dueno/coinanalyze"
ARBOL = "a" * 40
OTRO = "b" * 40
RID = 4242


def corrida(**cambios):
    run = {
        "id": RID,
        "status": "completed",
        "conclusion": "success",
        "event": "pull_request",
        "path": ".github/workflows/ci.yml",
        "repository": {"full_name": REPO},
        "head_repository": {"full_name": REPO},
    }
    run.update(cambios)
    return run


def red(artefactos, run=None, falla=None):
    """Doble de la API: artefactos con su nombre tal cual, y la corrida RID."""

    def pedir(ruta):
        if falla is not None:
            raise falla
        if "/actions/artifacts?" in ruta:
            return {"artifacts": [{"name": n, "workflow_run": {"id": RID}} for n in artefactos]}
        if ruta.endswith(f"/actions/runs/{RID}"):
            return run if run is not None else corrida()
        raise AssertionError(f"ruta inesperada {ruta}")

    return pedir


CASOS = [
    ("marca_presente_y_success", ARBOL, red([f"arbol-{ARBOL}"]), True),
    ("sin_marca", ARBOL, red([]), False),
    ("arbol_distinto", ARBOL, red([f"arbol-{OTRO}"]), False),
    ("corrida_failure", ARBOL, red([f"arbol-{ARBOL}"], corrida(conclusion="failure")), False),
    ("corrida_cancelled", ARBOL, red([f"arbol-{ARBOL}"], corrida(conclusion="cancelled")), False),
    (
        "corrida_en_curso",
        ARBOL,
        red([f"arbol-{ARBOL}"], corrida(status="in_progress", conclusion=None)),
        False,
    ),
    ("corrida_de_push", ARBOL, red([f"arbol-{ARBOL}"], corrida(event="push")), False),
    (
        "otro_flujo",
        ARBOL,
        red([f"arbol-{ARBOL}"], corrida(path=".github/workflows/otro.yml")),
        False,
    ),
    (
        "pr_de_fork",
        ARBOL,
        red([f"arbol-{ARBOL}"], corrida(head_repository={"full_name": "x/fork"})),
        False,
    ),
    (
        "api_http_500",
        ARBOL,
        red([], falla=urllib.error.HTTPError("u", 500, "boom", None, None)),
        False,
    ),
    (
        "api_403_sin_permiso",
        ARBOL,
        red([], falla=urllib.error.HTTPError("u", 403, "forbidden", None, None)),
        False,
    ),
    ("api_tarda_timeout", ARBOL, red([], falla=TimeoutError("timed out")), False),
    ("api_sin_red", ARBOL, red([], falla=urllib.error.URLError("no route")), False),
    ("api_json_raro", ARBOL, lambda ruta: ["no", "es", "un", "objeto"], False),
    (
        "run_id_no_entero",
        ARBOL,
        lambda ruta: {"artifacts": [{"name": f"arbol-{ARBOL}", "workflow_run": {"id": "1"}}]},
        False,
    ),
    ("arbol_vacio", "", red([f"arbol-{ARBOL}"]), False),
    ("arbol_con_forma_rara", "HEAD", red([f"arbol-{ARBOL}"]), False),
    # Solo docs: ci.yml NO sube la marca (test_la_marca_solo_tras_las_pruebas); su corrida acaba
    # en success pero, sin artefacto, la API no devuelve nada que casar.
    ("arbol_de_solo_docs_sin_marca", ARBOL, red([]), False),
]


@pytest.mark.parametrize("arbol,pedir,omite", [c[1:] for c in CASOS], ids=[c[0] for c in CASOS])
def test_decidir(arbol, pedir, omite):
    omitir, motivo, rid = cap.decidir(REPO, arbol, pedir)
    assert omitir is omite, motivo
    assert (rid == RID) if omite else (rid is None)


@pytest.mark.parametrize("cuelga", [1, 2])
def test_la_api_que_tarda_de_verdad(monkeypatch, cuelga):
    """Sin doble: un servidor local que no contesta a tiempo. El guion corta y corre todo. El servidor no contesta
    hasta que el guion ha decidido (o la red de 30 s): si el guion esperara la respuesta, decidiria despues de ella.
    Una peticion por llamada a pedir, con una llamada a urlopen cada una: un reintento o un segundo camino de red
    caen. Con cuelga=2 la lista de artefactos contesta y la que no contesta es la segunda (la de la corrida).
    Cuenta y cuelga CONEXIONES, antes de leer la linea: tras el corte, un HEAD, un POST o una linea rota esperan
    igual que un GET y suman al recuento."""
    suelta, contesto, llega, peticiones = threading.Event(), threading.Event(), threading.Event(), []

    class Lento(http.server.BaseHTTPRequestHandler):
        def handle(self):
            peticiones.append(self.client_address)
            self.cuelga = len(peticiones) >= cuelga
            if self.cuelga:
                llega.set()
                suelta.wait(30)
                contesto.set()
            super().handle()

        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.end_headers()
            if not self.cuelga:
                cuerpo = json.dumps({"artifacts": [{"name": f"arbol-{ARBOL}", "workflow_run": {"id": RID}}]})
                self.wfile.write(cuerpo.encode())

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lento)  # un hilo por conexion: se cuentan todas
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(cap, "TIEMPO", 0.3)
        urlopen, plazos = cap.urllib.request.urlopen, []

        def espia(req, timeout):  # el plazo que urlopen recibe de verdad
            plazos.append(timeout)
            return urlopen(req, timeout=timeout)

        monkeypatch.setattr(cap.urllib.request, "urlopen", espia)
        pedir = cap.pedir_github(f"http://127.0.0.1:{srv.server_address[1]}", "x")
        t0 = time.monotonic()
        omitir, motivo, _ = cap.decidir(REPO, ARBOL, pedir)
        assert omitir is False and "consulta fallida" in motivo
        assert time.monotonic() - t0 < 1.4, "el guion tarda mas que en main: una espera tras el corte"
        assert not contesto.is_set(), "el guion espero la respuesta en vez de cortar a los TIEMPO s"
        assert plazos == [0.3] * cuelga, f"urlopen no corta a los TIEMPO s UNA vez por llamada: {plazos}"
        assert llega.wait(30) and len(peticiones) == cuelga, f"el guion no pide UNA vez por llamada: {peticiones}"
    finally:
        suelta.set()
        srv.shutdown()


def test_main_escribe_salida_y_resumen_sin_token(tmp_path, monkeypatch):
    salida, resumen = tmp_path / "out", tmp_path / "sum"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumen))
    monkeypatch.setenv("GH_TOKEN", "ghs_SECRETO")
    assert cap.main(["--repo", REPO, "--arbol", ARBOL], pedir=red([f"arbol-{ARBOL}"])) == 0
    assert salida.read_text().splitlines() == ["omitir=si", f"run={RID}", f"arbol={ARBOL}"]
    assert resumen.read_text() == f"pruebas omitidas: arbol {ARBOL} ya probado en el run {RID}\n"
    assert "SECRETO" not in salida.read_text() + resumen.read_text()


def test_main_sin_marca_corre_todo(tmp_path, monkeypatch):
    salida = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(salida))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    cap.main(["--repo", REPO, "--arbol", ARBOL], pedir=red([]))
    assert salida.read_text().splitlines() == ["omitir=no", "run=", "arbol="]


# ---- ci.yml: lo que el guion no ve ----------------------------------------------------------


def pasos():
    """(nombre, if) de cada paso, linea a linea como tests/test_ci_cubierto.py: sin yaml."""
    out, actual = [], None
    for linea in CI.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*-\s+name:\s*(.+?)\s*$", linea)
        if m:
            actual = [m.group(1), ""]
            out.append(actual)
            continue
        m = re.match(r"\s{8}if:\s*(.+?)\s*$", linea)
        if m and actual is not None:
            actual[1] = m.group(1)
    return out


def test_la_marca_solo_tras_las_pruebas():
    """La marca es lo ultimo, sin always(), solo en pull_request y solo con pruebas=si."""
    p = pasos()
    nombres = [n for n, _ in p]
    cond = dict(p)
    arbolpr = nombres.index("Arbol probado (pull_request)")
    assert nombres[arbolpr:] == [
        "Arbol probado (pull_request)",
        "Marca del arbol probado (pull_request)",
    ]
    for previo in ("Pytest", "JavaScript tests", "Checks del arnes (K15)"):
        assert nombres.index(previo) < arbolpr
    assert cond["Arbol probado (pull_request)"] == (
        "github.event_name == 'pull_request' && steps.alcance.outputs.pruebas == 'si'"
    )
    for n in nombres[arbolpr:]:
        assert not re.search(r"always\(\)|failure\(\)|cancelled\(\)", cond[n]), n


def test_la_omision_salta_todo_lo_que_prueba():
    """Tras el paso de omision, todo paso lleva `omitir != 'si'`, salvo el borrado de la base
    (solo corre si se creo) y las marcas. Un paso nuevo sin la guarda correria a medias."""
    p = pasos()
    nombres = [n for n, _ in p]
    assert nombres[:2] == ["Checkout", "Arbol ya probado en su PR (push a main)"]
    exentos = {
        "Marca de la omision (para K19)",
        "Drop disposable test database",
        "Arbol probado (pull_request)",
        "Marca del arbol probado (pull_request)",
    }
    for n, c in p[2:]:
        if n not in exentos:
            assert c.startswith("steps.omision.outputs.omitir != 'si'"), n
    assert dict(p)["Drop disposable test database"] == "always() && steps.testdb.outputs.db != ''"


def test_permisos_solo_lectura():
    texto = CI.read_text(encoding="utf-8")
    bloque = texto.split("\npermissions:\n", 1)[1].split("\n\n", 1)[0]
    assert re.findall(r"^\s+(\w+):\s*(\w+)", bloque, re.M) == [
        ("contents", "read"),
        ("actions", "read"),
    ]
