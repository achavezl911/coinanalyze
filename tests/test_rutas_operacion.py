"""LAS 18 DE OPERACION, SALUD, IA, MESA Y PAGINAS A app/rutas/ (fase 2, PR 27 · T16c), SIN CAMBIAR NI UNA RESPUESTA.

/api/symbols, /api/quality/feeds, /api/healthz, /api/stream, /metrics, /api/ai/context, /api/ai/context/bundle,
/api/ai/profiles, /api/mesa/decide, /api/mesa/entradas, /api/entradas y /api/posicion pasan a app/rutas/operacion.py;
/mesa, /panel, /flujo, /espacio, /libro y /, a app/rutas/paginas.py. STATIC_DIR, que usan las paginas y el montaje de
/static (que se queda en app/api.py), pasa a app/rutas/comun.py. Aqui se fija:
  (a) las 18 se sirven desde app.rutas.operacion y app.rutas.paginas; las demas, donde estaban; el contrato, el de la
      base; STATIC_DIR, el mismo directorio;
  (b) el comparador de PR 24, LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico y
      tests/compara_rutas_27.json: rc 0, 0 diferencias, 0 sin juicio; y una diferencia plantada en una ruta movida
      sale (rc 1);
  (c) cada parche que se movio muerde en app.rutas.operacion, y devuelto a app.api su prueba FALLA;
  (d) cada lector que solo miraba app/api.py y ahora cubre app/rutas/ caza su marca plantada alli;
  (e) K20 enumera las 18 desde app/rutas/;
  (f) ni app/api.py ni ningun modulo de app/rutas/ pasa de 2000 lineas.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_rutas_senales import GRUPOS, _arbol, _carga, _planta

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402

PAGINAS = ("/mesa", "/panel", "/flujo", "/espacio", "/libro", "/")
OPERACION = tuple(c for c in GRUPOS["27"] if c not in PAGINAS)


# ----------------------------------------------------------------------------------------------------------- (a)
def test_las_18_viven_en_app_rutas_y_las_demas_donde_estaban():
    from test_rutas_mercado import _modulo_esperado, _montadas

    import app.api as api
    from app.rutas import comun, operacion

    vistas = _montadas()
    assert len(OPERACION) == 12 and len(PAGINAS) == 6
    assert {c: vistas[f"GET {c}"] for c in OPERACION} == dict.fromkeys(OPERACION, "app.rutas.operacion")
    assert {c: vistas[f"GET {c}"] for c in PAGINAS} == dict.fromkeys(PAGINAS, "app.rutas.paginas")
    mal = {k: m for k, m in vistas.items() if m != _modulo_esperado(k)}
    assert not mal, mal
    fuente = (RAIZ / "app" / "api.py").read_text(encoding="utf-8")
    assert not [c for c in GRUPOS["27"] if f'@app.get("{c}")' in fuente]
    # STATIC_DIR: el static/ de la raiz, como cuando se calculaba desde app/api.py; el montaje de /static lo usa
    assert comun.STATIC_DIR == RAIZ / "static" and api.STATIC_DIR is comun.STATIC_DIR
    # la linea de sse_iteration_failed sale con el nombre de logger de antes
    assert operacion.LOGGER is logging.getLogger("app.api") is api.LOGGER


def test_el_contrato_es_el_de_la_base():
    base = os.environ.get("RUTAS_BASE")
    if not base:
        pytest.skip("hace falta RUTAS_BASE (arbol de la base)")
    nombre = Path("tests", "contrato_rutas.json")
    assert (RAIZ / nombre).read_bytes() == (Path(base) / nombre).read_bytes()


URLS_27 = RAIZ / "tests" / "compara_rutas_27.json"


def test_las_url_de_las_18_con_sus_valores():
    """C0: cada valor que aceptan sus parametros y uno invalido. /api/stream (SSE sin fin) la excluye el comparador."""
    entradas = json.loads(URLS_27.read_text(encoding="utf-8"))
    urls, declarados = cr.urls_de_mas(entradas, {}, "2026-12-14T14:28:00+00:00")
    assert urls == [e if isinstance(e, str) else e["url"] for e in entradas]
    assert {u.split("?")[0] for u in urls} == set(GRUPOS["27"]) - {"/api/stream"}
    assert "GET /api/stream" in cr.EXCLUIDAS
    assert len(urls) == 84 and len(declarados) == 22
    assert {e for e, _ in declarados.values()} == {404, 422}


# ----------------------------------------------------------------------------------------------------------- (b)
DECIDE = '"source_key": "scalp_persistence.etiqueta",'


def test_el_comparador_la_base_contra_este_arbol_y_una_diferencia_plantada(capsys, monkeypatch, tmp_path):
    """LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico, las URL del contrato y
    las de tests/compara_rutas_27.json: rc 0, 0 diferencias, 0 sin juicio. Y el control: con /api/mesa/decide plantada
    en app/rutas/operacion.py (otra source_key del horizonte), rc 1 y el campo nombrado."""
    base, muestra = os.environ.get("RUTAS_BASE"), os.environ.get("MUESTRA_MERCADO")
    if not base or not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("hacen falta RUTAS_BASE (arbol de la base) y MUESTRA_MERCADO")
    from test_compara_rutas import _base, _borra, _carga_muestra, _con_base
    from test_rutas_mercado import _modulo_esperado

    pedidas: list[str] = []
    corre = cr.corre

    def corre_y_apunta(arbol, dsn, reloj, urls):
        if not pedidas:
            pedidas.extend(urls)
        return corre(arbol, dsn, reloj, urls)

    monkeypatch.setattr(cr, "corre", corre_y_apunta)
    plantado = _arbol(tmp_path)
    _planta(plantado / "app" / "rutas" / "operacion.py", DECIDE, DECIDE.replace("etiqueta", "rotulo"))
    origen, nombre = _base("rutas_operacion", lambda c: _carga_muestra(c, Path(muestra)))
    try:
        dsn = _con_base(origen, nombre)
        rc = cr.main([base, str(RAIZ), "--dsn", dsn, "--urls", str(URLS_27)])
        salida = capsys.readouterr().out
        rc_plantado = cr.main([base, str(plantado), "--dsn", dsn, "--urls", str(URLS_27), "--solo", "^/api/mesa/decide"])
        salida_plantado = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no estables, .* 0 con diferencias; .*"
                     r"; 22 con su error declarado$", resumen), resumen
    assert "500" not in re.search(r"estados de A \{[^}]*\}", resumen)[0]
    sin = set(re.findall(r"^(?:SIN DATO|ERROR DECLARADO) (\S+):", salida, re.M))
    cuentas: dict[str, list[int]] = {}
    for u in pedidas:
        c = cuentas.setdefault(_modulo_esperado("GET " + u.split("?")[0]), [0, 0])
        c[0] += 1
        c[1] += u not in sin
    sys.stderr.write("".join(f"(b) {m}: {n} pedidas y comparadas, {d} con dato\n"
                             for m, (n, d) in sorted(cuentas.items())) + f"(b) {resumen}\n")
    assert cuentas["app.rutas.operacion"][1] > 0 and cuentas["app.rutas.paginas"][0] == 6, cuentas
    sys.stderr.write("(b) plantado: " + salida_plantado.splitlines()[-1] + "\n")
    assert rc_plantado == 1, salida_plantado
    difs = re.search(r"^ARBOL \S+: (\d+) URL con diferencias$", salida_plantado, re.M)
    assert difs and int(difs[1]) > 0, salida_plantado
    assert "horizon.source_key" in salida_plantado


# ----------------------------------------------------------------------------------------------------------- (c)
OP = "rutas_operacion"
PARCHES = [  # (fichero, el parche en el modulo nuevo, el mismo devuelto a app.api, ocurrencia, prueba que lo usa)
    ("test_guardian.py", f'monkeypatch.setattr({OP}, "heartbeat", nada)', 'monkeypatch.setattr(api, "heartbeat", nada)',
     0, "test_t14b_c_las_cifras_no_cambian"),
    ("test_guardian.py", f"    espia({OP})\n", "    espia(api)\n", 0, "test_t14b_c_las_cifras_no_cambian"),
    *[("test_ingest_health.py", f'monkeypatch.setattr({OP}, "heartbeat", heartbeat_noop)',
       'monkeypatch.setattr(api, "heartbeat", heartbeat_noop)', k, None) for k in range(3)],
    ("test_orderflow.py", f'monkeypatch.setattr({OP}, "heartbeat", nada)', 'monkeypatch.setattr(api, "heartbeat", nada)',
     0, None),
    ("test_release_latido.py", f'monkeypatch.setattr({OP}, "heartbeat", latido)',
     'monkeypatch.setattr(api, "heartbeat", latido)', 0, None),
    ("test_release_latido.py", f'monkeypatch.setattr({OP}, "db_identity", lambda: None)',
     'monkeypatch.setattr(api, "db_identity", lambda: None)', 0, None),
    ("test_release_latido.py", f'monkeypatch.setattr({OP}, "SETTINGS", MagicMock(SYMBOLS=()))',
     'monkeypatch.setattr(api, "SETTINGS", MagicMock(SYMBOLS=()))', 0, None),
    ("test_vigia_ojos.py", f'monkeypatch.setattr({OP}, "heartbeat", nada)', 'monkeypatch.setattr(api, "heartbeat", nada)',
     0, None),
]


def _nodo(texto: str, posicion: int) -> str:
    """La prueba (def test_...) dentro de la que cae `posicion`."""
    return re.findall(r"(?m)^(?:async )?def (test_\w+)\(", texto[:posicion])[-1]


def _pytest_nodo(dir_: Path, fichero: str, cambio: tuple[str, str | None, int], nodo: str | None) -> tuple[str, str]:
    """(nodo, salida) de UNA prueba de `fichero` en un arbol de enlaces con tests/ propia, con la ocurrencia k-esima
    de `cambio` aplicada a su copia. Sin base de pruebas: los parches de (c) son de pruebas sin base."""
    dir_.mkdir()
    for hijo in RAIZ.iterdir():
        if hijo.name not in ("tests", ".git", ".env", ".pytest_cache"):
            (dir_ / hijo.name).symlink_to(hijo)
    (dir_ / "tests").mkdir()
    for f in (RAIZ / "tests").iterdir():
        if f.name not in (fichero, "__pycache__"):
            (dir_ / "tests" / f.name).symlink_to(f)
    texto = (RAIZ / "tests" / fichero).read_text(encoding="utf-8")
    buscado, puesto, n = cambio
    posiciones = [m.start() for m in re.finditer(re.escape(buscado), texto)]
    nodo = nodo or _nodo(texto, posiciones[n])
    if puesto is not None:
        texto = texto[:posiciones[n]] + puesto + texto[posiciones[n] + len(buscado):]
    (dir_ / "tests" / fichero).write_text(texto, encoding="utf-8")
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "TEST_DATABASE_URL"))}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:randomly",
                        f"tests/{fichero}::{nodo}"], cwd=dir_, env=entorno, capture_output=True, text=True,
                       timeout=600)
    return nodo, f"rc={r.returncode}\n" + r.stdout[-2500:]


@pytest.mark.parametrize("i", range(len(PARCHES)))
def test_cada_parche_muerde_en_su_modulo_nuevo_y_devuelto_a_api_no(i, tmp_path):
    fichero, nuevo, viejo, k, nodo = PARCHES[i]
    _, bien = _pytest_nodo(tmp_path / "bien", fichero, (nuevo, None, k), nodo)
    assert bien.startswith("rc=0") and " passed" in bien and " skipped" not in bien, bien
    nodo, mal = _pytest_nodo(tmp_path / "mal", fichero, (nuevo, viejo, k), nodo)
    assert mal.startswith("rc=1") and " failed" in mal, (nodo, mal)
    sys.stderr.write(f"(c) {fichero}::{nodo} [{k}]: verde en app.rutas.operacion, ROJO devuelto a app.api\n")


# ----------------------------------------------------------------------------------------------------------- (d)
def _raiz_a_index(arbol: Path) -> None:
    """La marca: `/` sirve el panel viejo y no la mesa (en app/rutas/paginas.py)."""
    f = arbol / "app" / "rutas" / "paginas.py"
    texto = f.read_text(encoding="utf-8")
    i = texto.index('@router.get("/")\n')
    f.write_text(texto[:i] + texto[i:].replace('STATIC_DIR / "mesa.html"', 'STATIC_DIR / "index.html"', 1),
                 encoding="utf-8")


def test_guardian_lee_health_en_app_rutas_operacion(tmp_path, monkeypatch):
    """test_guardian (a) busca literales de edad en health(): desde PR 27, en app/rutas/operacion.py. Con una edad
    plantada alli, la encuentra (ROJO)."""
    modulo = _carga("test_guardian")
    arbol = _arbol(tmp_path)
    assert modulo._literales_no_permitidos(arbol)[0] == []
    _planta(arbol / "app" / "rutas" / "operacion.py", "    required = healthz_required_max_ages()\n",
            "    limite = 180\n    required = healthz_required_max_ages()\n")
    assert modulo._literales_no_permitidos(arbol)[0] == [("health", 180, "limite = 180")]


def _arbol_en(dir_: Path) -> Path:
    dir_.mkdir()
    return _arbol(dir_)


def _bash(guion: str, **entorno: str) -> str:
    r = subprocess.run(["bash", "-c", guion], capture_output=True, text=True, env={**os.environ, **entorno}, timeout=60)
    return r.stdout.strip()


def _k102() -> tuple[str, str]:
    texto = (RAIZ / "harness" / "checks" / "K102-decide-lo-primero.sh").read_text(encoding="utf-8")
    tiene = re.search(r"(?ms)^ARBOL_TIENE=0\n.*?&& ARBOL_TIENE=1\n", texto)[0]
    raiz = re.search(r"(?ms)^ARBOL_RAIZ=\$\(awk .*?\| head -1\)\n", texto)[0]
    return tiene + 'echo "$ARBOL_TIENE"', raiz + 'echo "$ARBOL_RAIZ"'


def test_k102_lee_la_mesa_y_la_puerta_en_app_rutas(tmp_path):
    """K102 miraba en app/api.py si el arbol declara /api/mesa/decide y que fichero sirve `/`: desde PR 27 viven en
    app/rutas/. Sobre el arbol: 1 y mesa.html; sin la ruta en operacion.py, 0; con `/` plantada al panel en paginas.py,
    index.html (la PUERTA de K102 en ROJO)."""
    tiene, raiz = _k102()
    arbol = _arbol_en(tmp_path / "a")
    assert (_bash(tiene, REPO=str(arbol)), _bash(raiz, REPO=str(arbol))) == ("1", "mesa.html")
    _raiz_a_index(arbol)
    assert _bash(raiz, REPO=str(arbol)) == "index.html"
    sin = _arbol_en(tmp_path / "b")
    _planta(sin / "app" / "rutas" / "operacion.py", '@router.get("/api/mesa/decide")', '@router.get("/api/mesa/otra")')
    assert _bash(tiene, REPO=str(sin)) == "0"


def _k44() -> tuple[str, str]:
    texto = (RAIZ / "harness" / "checks" / "K44-el-sobre-que-nadie-pide.sh").read_text(encoding="utf-8")
    awk = re.search(r"(?m)^  f=\$\(awk .*$", texto)[0]
    fichero_de = re.search(r"(?ms)^_git = \{\}\n(def fichero_de.*?)\n\ndef pantalla_raiz", texto)[1]
    return awk + '\necho "$f"', fichero_de


def _git(arbol: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(arbol), *args], capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo: Path, arbol: Path) -> str:
    """Un commit en `repo` con app/api.py y app/rutas/*.py de `arbol` (lo que K44 lee de un release podado)."""
    for f in [arbol / "app" / "api.py", *sorted((arbol / "app" / "rutas").glob("*.py"))]:
        destino = repo / f.relative_to(arbol)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(f, destino)
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=prueba", "-c", "user.email=prueba@local", "commit", "-qm", "release")
    return _git(repo, "rev-parse", "HEAD")


def test_k44_lee_la_puerta_de_cada_release_en_app_rutas(tmp_path):
    """K44 sabe que pantalla servia `/` en cada release por su `@app.get("/")` de app/api.py: en 140 (awk sobre el
    release) y, si se podo, en git. Desde PR 27 `/` vive en app/rutas/paginas.py. Los dos, sobre el arbol: mesa.html;
    con `/` plantada al panel en paginas.py: index.html (otra pantalla, la atribucion cambia)."""
    awk, fuente = _k44()
    arbol = _arbol_en(tmp_path / "a")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    sha = _commit(repo, arbol)

    def fichero_de(sha_: str):
        g = {"re": re, "subprocess": subprocess, "REPO": str(repo), "rel": {}, "_git": {}}
        exec(fuente, g)  # noqa: S102 - la funcion del check, tal cual
        return g["fichero_de"](sha_)

    assert _bash(awk, d=str(arbol)) == "mesa.html"
    assert fichero_de(sha) == ("mesa.html", "git")
    _raiz_a_index(arbol)
    assert _bash(awk, d=str(arbol)) == "index.html"
    assert fichero_de(_commit(repo, arbol)) == ("index.html", "git")


# ----------------------------------------------------------------------------------------------------------- (e)
def test_k20_enumera_las_18_desde_app_rutas(tmp_path):
    from test_k20_rutas_release import PROD_FALSO, enumera, harness_falso, release

    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, RAIZ)
    e = enumera(b, rel)
    assert e.returncode == 0, e.stdout
    assert {f"GET {c}" for c in GRUPOS["27"]} <= set(e.stdout.splitlines())
    # y salen de app/rutas/: sin operacion.py ni paginas.py en el release, K20 no las resuelve (NO MEDIDO)
    (rel / "app" / "rutas" / "operacion.py").unlink()
    (rel / "app" / "rutas" / "paginas.py").unlink()
    sin = enumera(b, rel)
    assert sin.returncode == 2 and "NO MEDIDO" in sin.stdout, sin.stdout


# ----------------------------------------------------------------------------------------------------------- (f)
def test_ni_api_ni_app_rutas_pasan_de_2000_lineas():
    tamanos = {str(p.relative_to(RAIZ)): len(p.read_text(encoding="utf-8").splitlines())
               for p in [RAIZ / "app" / "api.py", *(RAIZ / "app" / "rutas").glob("*.py")]}
    assert {"app/rutas/operacion.py", "app/rutas/paginas.py"} <= set(tamanos), tamanos
    assert max(tamanos.values()) < 2000, tamanos
