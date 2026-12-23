"""K20 · el barrido ENTERO contra una app servida en local (fase 2, PR 25 R2).

harness/checks/K20-cincoxx.sh, de «RUTAS_PROD=» al final (lo de antes solo carga el entorno de 143), contra un uvicorn
de verdad, con un bin/prod falso que lee el release de un arbol falso y el registro de accesos del servidor como
testigo de lo que se pidio.
(a) La app de esta rama (base de pruebas con el dato plantado de test_compara_rutas y, si MUESTRA_MERCADO apunta a la
    muestra de 140, con ella), con un envoltorio que pone la cabecera interna que en 140 pone su proxy: ningun 4xx por
    symbol, y /api/derivados/vivo con uno de ACTIVOS y 200. Con el K20 de R1 (BTCUSDT_PERP.A para todas) daban 422
    derivados/vivo y las 21 de orderflow, libro y flujo. R3: las 13 de EXIGEN_DESDE (desde opcional que
    orderflow_lectura.instante exige) reciben desde y hasta (los ultimos 15 minutos; grandes-zona, que pide bordes de
    60 min, la rechaza y recibe la hora en punto anterior) y dan 2xx, y K20 sale rc 0. Con el K20 de R2 daban 422
    «falta desde» y K20 rc 1.
(b) Un arbol plantado: una ruta montada con un validador propio (`in` contra un conjunto que no es ninguno de app/)
    recibe un symbol de ese conjunto y rc 0; una ruta cuyo validador K20 no sabe leer (.startswith) da PARAM, rc 1, y
    no se pide nunca.
(c) R3: una ruta que tarda mas de 20 s se espera si tiene limite propio en K20 (/api/ai/context/bundle, 45 s) y da
    sin_respuesta si no lo tiene.
(d) R3: un symbol que pasa por una llamada antes de validarse (ALIAS.get(symbol, symbol)) es PARAM, sin peticion;
    con el K20 de R2 se llamaba a ciegas y daba LLAMADA.
(e) T53-C: una ruta que da 422 por error si le falta un opcional sigue siendo PARAM, sin peticion, aunque VALORES o
    EXIGIDOS conozcan ese nombre para otra ruta.
"""

from __future__ import annotations

import asyncio
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import compara_rutas as cr  # noqa: E402
from conftest import _borra, _con_base  # noqa: E402
from test_compara_rutas import _base, _carga_muestra, _planta  # noqa: E402
from test_k20_rutas_release import PROD_FALSO, harness_falso, release  # noqa: E402

CHECKS = ROOT / "harness/checks"
K20 = CHECKS / "K20-cincoxx.sh"
ENVOLTORIO = f"""
from app.api import app as _app

async def app(scope, receive, send):
    if scope["type"] in ("http", "websocket"):
        scope = {{**scope, "headers": [*scope["headers"], (b"x-internal-token", {cr.TOKEN.encode()!r})]}}
    await _app(scope, receive, send)
"""
ACCESO = re.compile(r'"GET (\S+) HTTP/[\d.]+" (\d{3})')
EXIGEN_DESDE = {f"/api/orderflow/{r}" for r in ("cobertura", "footprint", "grandes", "grandes-capa", "grandes-zona",
                                                 "indicadores", "perfil", "sesiones", "tpo", "vwap")} | {
    "/api/libro/cobertura", "/api/libro/fotos", "/api/libro/mapa"}


def _puerto() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def servido(arbol: Path, modulo: str, env: dict[str, str], tmp: Path):
    """`modulo` (de `arbol`) en un uvicorn de verdad; da (url base, fichero del registro de accesos)."""
    puerto, registro = _puerto(), tmp / "uvicorn.log"
    with registro.open("w") as log:
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", modulo, "--host", "127.0.0.1", "--port", str(puerto)],
                             cwd=arbol, env=env, stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{puerto}"
    try:
        for _ in range(240):
            try:
                urllib.request.urlopen(url + "/api/healthz", timeout=5).read()
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                if p.poll() is not None:
                    pytest.fail(f"uvicorn salio rc {p.returncode}: {registro.read_text()[-2000:]}")
                time.sleep(0.5)
        else:
            pytest.fail(f"uvicorn no contesto: {registro.read_text()[-2000:]}")
        yield url, registro
    finally:
        p.terminate()
        try:
            p.wait(30)
        except subprocess.TimeoutExpired:
            p.kill()


def barrido(tmp: Path, url: str, repo: Path = ROOT, k20: str | None = None) -> subprocess.CompletedProcess:
    """K20 de «RUTAS_PROD=» al final, con el release de 140 = `repo` y API_PROD = `url`."""
    lineas = (k20 or K20.read_text(encoding="utf-8")).splitlines()
    i = next(n for n, x in enumerate(lineas) if x.startswith("RUTAS_PROD="))
    b, rel = harness_falso(tmp, PROD_FALSO), release(tmp, repo)
    netrc = tmp / "netrc"
    netrc.write_text("", encoding="utf-8")
    guion = (f'set -uo pipefail\nB="{b}"\nPY="{sys.executable}"\nREPO="{repo}"\nK20_DIR="{CHECKS}"\n'
             f'API_PROD="{url}"\nNETRC="{netrc}"\n' + "\n".join(lineas[i:]) + "\n")
    return subprocess.run(["bash", "-c", guion], capture_output=True, text=True, timeout=1800,
                          env={**os.environ, "K20_FALSO": str(rel)})


def accesos(registro: Path) -> list[tuple[str, dict[str, list[str]], int]]:
    salida = []
    for m in ACCESO.finditer(registro.read_text(encoding="utf-8", errors="replace")):
        partes = urllib.parse.urlsplit(m.group(1))
        salida.append((partes.path, urllib.parse.parse_qs(partes.query), int(m.group(2))))
    return salida


def _cuerpo(url: str, q: dict[str, list[str]]) -> str:
    """El porque de un 4xx."""
    try:
        urllib.request.urlopen(url + "?" + urllib.parse.urlencode(q, doseq=True), timeout=30)
        return ""
    except urllib.error.HTTPError as exc:
        return exc.read().decode("utf-8", "replace")[:200]
    except OSError as exc:
        return str(exc)


@pytest.mark.parametrize("dato", ["plantado", "muestra"])
def test_a_barrido_entero_de_la_rama(tmp_path: Path, dato: str) -> None:
    from app.derivados import ACTIVOS

    if dato == "muestra":
        muestra = os.environ.get("MUESTRA_MERCADO")
        if not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
            pytest.skip("MUESTRA_MERCADO no apunta a la muestra de mercado")

        async def llena(c):
            await _carga_muestra(c, Path(muestra))
    else:
        async def llena(c):  # el dato de test_compara_rutas y una foto de metrics_snapshot (sin ella /api/setup es 404)
            await _planta(c)
            await c.execute("INSERT INTO metrics_snapshot (ts, symbol, whale_label, regime_label, price_dir_1h)"
                            " VALUES (now() - interval '1 minute', 'BTCUSDT_PERP.A', 'Sin datos', 'Sin datos', 0)")
    origen, nombre = _base("k20_barrido", llena)
    (tmp_path / "k20_servidor.py").write_text(ENVOLTORIO, encoding="utf-8")
    env = {**cr._entorno(_con_base(origen, nombre)), "PYTHONPATH": f"{tmp_path}:{ROOT}"}
    try:
        with servido(ROOT, "k20_servidor:app", env, tmp_path) as (url, registro):
            r = barrido(tmp_path, url)
            pedidas = accesos(registro)
            con_4xx = {(c, urllib.parse.urlencode(q, doseq=True), s, _cuerpo(url + c, q))
                       for c, q, s in pedidas if 400 <= s < 500}
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(f"K20 rc {r.returncode}: {r.stdout}{r.stderr}\n{len(pedidas)} peticiones, "
                     f"{len(con_4xx)} con 4xx\n")
    detalle = "\n".join(map(str, sorted(con_4xx)))
    assert not [x for x in con_4xx if "symbol" in x[3]], detalle
    vivo = [(q, s) for c, q, s in pedidas if c == "/api/derivados/vivo"]
    assert vivo and all(q.get("symbol", [""])[0] in ACTIVOS and s == 200 for q, s in vivo), vivo
    # las 13 que exigen desde reciben desde y hasta: los ultimos 15 minutos y 2xx; grandes-zona (bordes de 60 min) la
    # rechaza con su 422, el unico 4xx del barrido, y con la hora en punto anterior da 2xx
    assert [(c, s) for c, _, s, _ in con_4xx] == [("/api/orderflow/grandes-zona", 422)], detalle
    # desde, o hasta si desde cae en la hora en punto (ventana de :00 a :15)
    assert re.fullmatch(r'\{"detail":"(desde|hasta) tiene que caer en un borde de vela \(60 min, UTC\)"\}',
                        next(iter(con_4xx))[3]), detalle
    exigen: dict[str, list] = {}
    for c, q, s in pedidas:
        if c in EXIGEN_DESDE:
            a, b = (datetime.fromisoformat(q[k][0]) for k in ("desde", "hasta"))
            assert a.tzinfo and a.second == 0 and b.second == 0, (c, q)
            exigen.setdefault(c, []).append((b - a, s))
    quince, hora = timedelta(minutes=15), timedelta(hours=1)
    assert exigen == {c: [(quince, 200)] for c in EXIGEN_DESDE - {"/api/orderflow/grandes-zona"}} | {
        "/api/orderflow/grandes-zona": [(quince, 422), (hora, 200)]}, exigen
    assert r.returncode == 0 and " rutas de las " in r.stdout, r.stdout + r.stderr
    # R4: la lista del lector y la aplicacion importada de la rama, sin diferencias; y lo que K20 no mide
    from test_k20_rutas_release import pares

    from app.api import app

    lineas = r.stdout.splitlines()
    assert lineas[1] == (f"  verdad de campo: {len(pares(app))} pares (metodo, camino) iguales en la lista del lector y "
                         "en la aplicacion importada; 1 websocket, 1 mount(s) de estaticos y 0 pagina(s) de "
                         "documentacion de FastAPI sin comparar"), r.stdout
    assert lineas[2].startswith("  NO MIDE: rutas anadidas al arrancar (lifespan, eventos), "), r.stdout


PLANTADA_API = """from fastapi import FastAPI, HTTPException

from app import propio

app = FastAPI()
app.include_router(propio.router)


@app.get("/api/ohlcv")
def ohlcv(symbol: str):
    if symbol not in ("BTCUSDT_PERP.A",):
        raise HTTPException(status_code=404, detail="Unknown symbol")
    return {"rows": [{"close": 100.0}]}
"""
PLANTADA_PROPIO = """from fastapi import APIRouter, HTTPException

router = APIRouter()
MIOS = frozenset({"ZZ-1", "ZZ-2"})


def mio(simbolo: str) -> str:
    if simbolo not in MIOS:
        raise HTTPException(status_code=422, detail="symbol: uno de MIOS")
    return simbolo


@router.get("/api/propio")
async def propio(symbol: str):
    return {"symbol": mio(symbol)}
"""
PLANTADA_ILEGIBLE = """

@router.get("/api/ilegible")
async def ilegible(symbol: str):
    if not symbol.startswith("Q"):
        raise HTTPException(status_code=422, detail="symbol: empieza por Q")
    return {"symbol": symbol}
"""


@pytest.mark.parametrize("ilegible", [False, True])
def test_b_validador_propio_y_validador_ilegible(tmp_path: Path, ilegible: bool) -> None:
    arbol = tmp_path / "arbol"
    (arbol / "app").mkdir(parents=True)
    (arbol / "app/__init__.py").write_text("", encoding="utf-8")
    (arbol / "app/api.py").write_text(PLANTADA_API, encoding="utf-8")
    (arbol / "app/propio.py").write_text(PLANTADA_PROPIO + (PLANTADA_ILEGIBLE if ilegible else ""), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(arbol)}
    with servido(arbol, "app.api:app", env, tmp_path) as (url, registro):
        r = barrido(tmp_path, url, repo=arbol)
        pedidas = accesos(registro)
    propias = [(q, s) for c, q, s in pedidas if c == "/api/propio"]
    assert not [c for c, _, _ in pedidas if c == "/api/ilegible"], pedidas  # nunca una llamada a ciegas
    assert propias == [({"symbol": ["ZZ-1"]}, 200)], propias
    if ilegible:
        assert (r.returncode, r.stdout.strip()) == (
            1, "el barrido no sabe rellenar un parametro obligatorio nuevo: /api/ilegible(symbol)"), r.stdout + r.stderr
    else:
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.startswith("2 rutas de las 2 "), r.stdout


PLANTADA_LENTA = """import asyncio

from fastapi import FastAPI

app = FastAPI()


@app.get("/api/ohlcv")
def ohlcv(symbol: str):
    return {"rows": [{"close": 100.0}]}


@app.get("/api/ai/context/bundle")
async def bundle():
    await asyncio.sleep(22)
    return {}


@app.get("/api/lenta")
async def lenta():
    await asyncio.sleep(22)
    return {}
"""


def test_c_ruta_lenta_con_y_sin_limite_propio(tmp_path: Path) -> None:
    """22 s: mas que el limite general (20 s), menos que el de /api/ai/context/bundle (45 s)."""
    arbol = tmp_path / "arbol"
    (arbol / "app").mkdir(parents=True)
    (arbol / "app/__init__.py").write_text("", encoding="utf-8")
    (arbol / "app/api.py").write_text(PLANTADA_LENTA, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(arbol)}
    with servido(arbol, "app.api:app", env, tmp_path) as (url, registro):
        r = barrido(tmp_path, url, repo=arbol)
        time.sleep(3)  # que /api/lenta acabe y el registro tenga lo suyo
        pedidas = accesos(registro)
    assert ("/api/ai/context/bundle", {}, 200) in pedidas, (pedidas, r.stdout)
    assert (r.returncode, r.stdout.strip()) == (1, "el barrido no supo llamar a: /api/lenta=sin_respuesta"), (
        r.stdout + r.stderr)


PLANTADA_ALIAS = """

ALIAS = {"XBT": "BTC"}
ACTIVOS_ALIAS = ("BTC", "ETH")


@router.get("/api/alias")
async def alias(symbol: str):
    # lote 5: ALIAS.get(symbol, symbol) con un dict de textos ya se sigue (C2, /api/estructura/cerrada); con otro
    # defecto la llamada no se sigue y el symbol sigue perdiendose antes de validarse
    s = ALIAS.get(symbol, "BTC")
    if s not in ACTIVOS_ALIAS:
        raise HTTPException(status_code=422, detail="symbol: uno de ACTIVOS_ALIAS")
    return {"symbol": s}
"""


def test_d_symbol_por_una_llamada_antes_de_validarse_es_param(tmp_path: Path) -> None:
    arbol = tmp_path / "arbol"
    (arbol / "app").mkdir(parents=True)
    (arbol / "app/__init__.py").write_text("", encoding="utf-8")
    (arbol / "app/api.py").write_text(PLANTADA_API, encoding="utf-8")
    (arbol / "app/propio.py").write_text(PLANTADA_PROPIO + PLANTADA_ALIAS, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(arbol)}
    with servido(arbol, "app.api:app", env, tmp_path) as (url, registro):
        r = barrido(tmp_path, url, repo=arbol)
        pedidas = accesos(registro)
    assert (r.returncode, r.stdout.strip()) == (
        1, "el barrido no sabe rellenar un parametro obligatorio nuevo: /api/alias(symbol)"), r.stdout + r.stderr
    assert not [c for c, _, _ in pedidas if c == "/api/alias"], pedidas  # nunca una llamada a ciegas


@pytest.mark.parametrize("nombre", ["level", "lado", "pregunta"])
def test_e_un_422_por_un_opcional_que_falta_no_se_tapa_con_el_valor_de_otra_ruta(tmp_path: Path, nombre: str) -> None:
    arbol = tmp_path / "arbol"
    (arbol / "app").mkdir(parents=True)
    (arbol / "app/__init__.py").write_text("", encoding="utf-8")
    (arbol / "app/api.py").write_text(PLANTADA_API, encoding="utf-8")
    (arbol / "app/propio.py").write_text(PLANTADA_PROPIO + f"""

@router.get("/api/porerror")
async def porerror({nombre}: str | None = None):
    if {nombre} is None:
        raise HTTPException(status_code=422, detail="{nombre}: falta")
    return {{}}
""", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(arbol)}
    with servido(arbol, "app.api:app", env, tmp_path) as (url, registro):
        r = barrido(tmp_path, url, repo=arbol)
        pedidas = accesos(registro)
    assert (r.returncode, r.stdout.strip()) == (
        1, f"el barrido no sabe rellenar un parametro obligatorio nuevo: /api/porerror({nombre})"), r.stdout + r.stderr
    assert not [c for c, _, _ in pedidas if c == "/api/porerror"], pedidas
