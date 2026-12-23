"""LOTE 5 (fase 2): app/api.py partido entero (PR 24 R3 + PR 25 R1-R4 + 26a + 26b1 + 26b2 + 27 sobre main con el lote 4).

  C1 los recuentos de rutas por modulo salen del contrato y de la particion declarada, no de una cifra escrita: una ruta
     movida de mas a un modulo hace fallar la prueba;
  C2 /api/estructura/cerrada (lote 3) vive en app/rutas/estructura.py y K20 sabe darle su symbol;
  C3 K130: lista declarada de generadores de bases de prueba (K130-generadores-prueba.tsv), que no cuentan como dueno
     salvo que un camino de produccion los importe o los llame (rc 1 nombrandolo);
  C4 app/api.py: solo montaje, middleware, arranque y el websocket;
  (a) el contrato es el de la base (RUTAS_BASE, origin/impl/f2-lote-4) y cada GET de /api/ sale de app.rutas.*;
  (b) el comparador de PR 24, la base contra este arbol con la muestra, el sintetico y todas las URL de
      tests/compara_rutas_*.json; y una diferencia plantada en cada modulo de app/rutas/ sale.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402


# ----------------------------------------------------------------------------------------------------------- C1
def test_c1_el_recuento_por_modulo_sale_del_contrato_y_una_ruta_de_mas_falla():
    from test_rutas_mercado import _montadas, esperado_por_modulo

    vistas = _montadas()
    esperado = esperado_por_modulo()
    assert Counter(vistas.values()) == esperado
    assert sum(esperado.values()) == len(json.loads((RAIZ / "tests" / "contrato_rutas.json").read_text())) - 1
    # control: una ruta de contexto movida de mas a estructura; el recuento del modulo ya no casa
    movida = dict(vistas, **{"GET /api/" + "snapshot": "app.rutas.estructura"})
    assert Counter(movida.values()) != esperado
    assert Counter(movida.values())["app.rutas.estructura"] == esperado["app.rutas.estructura"] + 1


def test_c1_ninguna_prueba_de_rutas_escribe_el_recuento_de_un_modulo_a_mano():
    for nombre in ("test_rutas_mercado.py", "test_rutas_senales.py"):
        fuente = (RAIZ / "tests" / nombre).read_text(encoding="utf-8")
        assert not re.search(r'"app\.rutas\.\w+": \d+', fuente), nombre
        assert not re.search(r'== "app\.api"\) == [\d -+]+$', fuente, re.M), nombre


# ----------------------------------------------------------------------------------------------------------- C2
def _k20_rellena():
    spec = importlib.util.spec_from_file_location("k20_rellena_lote5", RAIZ / "harness" / "checks" / "K20-rellena.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_c2_estructura_cerrada_vive_en_app_rutas_estructura_y_k20_le_da_su_symbol():
    from test_rutas_mercado import _montadas

    import app.api as api

    assert _montadas()["GET /api/" + "estructura/cerrada"] == "app.rutas.estructura"
    assert "/api/" + "estructura/cerrada" not in (RAIZ / "app" / "api.py").read_text(encoding="utf-8")
    k20 = _k20_rellena()
    assert k20.simbolo(api.app, "/api/" + "estructura/cerrada", "symbol", {"type": "string"}, "BTCUSDT_PERP.A") == \
        "BTCUSDT_PERP.A"
    # el alias solo se sigue con un dict de textos: con otro defecto el symbol se pierde y K20 dice PARAM
    s = k20._Sigue()
    arbol = ast.parse("def f(symbol):\n    return validate(ALIAS.get(symbol, 'x'))\n")
    padres = {h: n for n in ast.walk(arbol) for h in ast.iter_child_nodes(n)}
    nombre = next(n for n in ast.walk(arbol) if isinstance(n, ast.Name) and n.id == "symbol")
    assert s._alias(nombre, padres[nombre], {"ALIAS": {"BTC": "B"}}, {}) is None
    llamada = ast.parse("ALIAS.get(symbol, symbol)").body[0].value
    assert s._alias(llamada.args[0], llamada, {"ALIAS": {"BTC": 1}}, {}) is None
    assert s._alias(llamada.args[0], llamada, {"ALIAS": {"BTC": "B"}}, {}) == ("alias", (("BTC", "B"),))
    assert s._alias(llamada.args[1], llamada, {"ALIAS": {"BTC": "B"}}, {}) == ()


# ----------------------------------------------------------------------------------------------------------- C3
def _k130(raiz: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(raiz / "harness/checks/K130-duenos.py")], capture_output=True,
                          text=True, env={**os.environ, "REPO": str(raiz)}, timeout=300)


def _copia_k130(tmp_path: Path) -> Path:
    for d in ("app", "tools", "scripts", "deploy", "sql", "harness/checks"):
        shutil.copytree(RAIZ / d, tmp_path / d, ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def test_c3_k130_sano_y_sus_dos_controles(tmp_path):
    sano = _k130(RAIZ)
    assert sano.returncode == 0, sano.stdout
    copia = _copia_k130(tmp_path)
    # control 1: un import del generador plantado en app/ -> rc 1 nombrando el generador y el sitio
    (copia / "app" / "zz_planta.py").write_text("import tools.dato_sintetico  # noqa: F401\n", encoding="utf-8")
    plantado = _k130(copia)
    assert plantado.returncode == 1, plantado.stdout
    assert "generador de pruebas en un camino de produccion: tools/dato_sintetico.py en app/zz_planta.py:1" \
        in plantado.stdout
    (copia / "app" / "zz_planta.py").unlink()
    # control 2: sin el generador en la lista, vuelven las tablas con dos duenos
    (copia / "harness/checks/K130-generadores-prueba.tsv").write_text("# vacia\n", encoding="utf-8")
    sin_lista = _k130(copia)
    dos = re.findall(r"^ROJO dos duenos: (\S+) .*tools/dato_sintetico\.py", sin_lista.stdout, re.M)
    sys.stderr.write(f"C3: sin la lista, {len(dos)} tablas con dos duenos\n")
    assert sin_lista.returncode == 1 and 19 <= len(dos) <= 23, sin_lista.stdout


def test_c3_un_script_que_llama_el_despliegue_tambien_es_produccion(tmp_path):
    copia = _copia_k130(tmp_path)
    (copia / "scripts" / "zz_siembra.sh").write_text("python3 tools/dato_sintetico.py\n", encoding="utf-8")
    unidad = copia / "deploy" / "systemd" / "coinalyze-api.service"
    unidad.write_text(unidad.read_text() + "ExecStartPre=/bin/sh scripts/zz_siembra.sh\n", encoding="utf-8")
    r = _k130(copia)
    assert r.returncode == 1 and "tools/dato_sintetico.py en scripts/zz_siembra.sh:1" in r.stdout, r.stdout


# ----------------------------------------------------------------------------------------------------------- C4


def test_c4_api_solo_monta_y_sirve_el_websocket():
    fuente = (RAIZ / "app" / "api.py").read_text(encoding="utf-8")
    arbol = ast.parse(fuente)
    rutas = [ast.unparse(d) for n in ast.walk(arbol) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             for d in n.decorator_list if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
             and isinstance(d.func.value, ast.Name) and d.func.value.id == "app"]
    assert rutas == ["app.middleware('http')", "app.exception_handler(RequestValidationError)",
                     "app.exception_handler(conexiones.SinConexion)", "app.websocket('/api/libro/vivo')"], rutas
    from test_rutas_mercado import _montadas

    assert [k for k, m in _montadas().items() if m == "app.api"] == ["WS /api/libro/vivo"]
    assert not [k for k, m in _montadas().items() if k.startswith("GET /api/") and not m.startswith("app.rutas.")
                and m != "app.derivados_lectura"]


def test_f_ni_api_ni_ningun_modulo_de_rutas_pasa_de_2000_lineas():
    tamanos = {p.name: len(p.read_text(encoding="utf-8").splitlines())
               for p in [RAIZ / "app" / "api.py", *(RAIZ / "app" / "rutas").glob("*.py")]}
    sys.stderr.write(f"(f) {sorted(tamanos.items())}\n")
    assert max(tamanos.values()) < 2000, tamanos


# ----------------------------------------------------------------------------------------------------------- (a)
def test_a_el_contrato_es_el_de_la_base():
    base = os.environ.get("RUTAS_BASE")
    if not base:
        pytest.skip("hace falta RUTAS_BASE (arbol de origin/impl/f2-lote-4)")
    r = subprocess.run([sys.executable, str(RAIZ / "tools" / "contrato_rutas.py"), "--arbol", base, "--json"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    de_la_base = json.loads(r.stdout)
    aqui = json.loads((RAIZ / "tests" / "contrato_rutas.json").read_text(encoding="utf-8"))
    assert aqui == de_la_base and len(aqui) == len(de_la_base)
    from test_rutas_mercado import _montadas

    gets = {k: m for k, m in _montadas().items() if k.startswith("GET /api/")}
    assert gets and all(m.startswith("app.rutas.") or m == "app.derivados_lectura" for m in gets.values()), gets


# ----------------------------------------------------------------------------------------------------------- (b)
_ENVUELVE = '''

def _zz_plantado(f):  # control del lote 5: una clave de mas en la respuesta
    import functools

    @functools.wraps(f)
    async def g(*a, **k):
        r = await f(*a, **k)
        return {**r, "zz_plantado": 1} if isinstance(r, dict) else r

    return g
'''
# modulo de app/rutas/ -> (lo que se planta: (viejo, nuevo) o la ruta que se envuelve, --solo)
PLANTAS = {
    "series": ("/api/" + "ohlcv", r"^/api/" + r"ohlcv(\?|$)"),
    "orderflow": ("/api/" + "orderflow/footprint", r"^/api/" + r"orderflow/footprint(\?|$)"),
    "libro": ("/api/" + "libro/referencia", r"^/api/" + r"libro/referencia(\?|$)"),
    "scalp": ("/api/" + "scalp/summary", r"^/api/" + r"scalp/summary(\?|$)"),
    "senales": ("/api/" + "signals/ledger", r"^/api/" + r"signals/ledger(\?|$)"),
    "estructura": ("/api/" + "estructura/cerrada", r"^/api/" + r"estructura/cerrada(\?|$)"),
    "contexto": ("/api/" + "snapshot", r"^/api/" + r"snapshot(\?|$)"),
    "operacion": ("/api/" + "mesa/decide", r"^/api/" + r"mesa/decide(\?|$)"),
    "paginas": (('return FileResponse(STATIC_DIR / "index.html")', 'return FileResponse(STATIC_DIR / "mesa.html")'),
                r"^/pan" + r"el(\?|$)"),
    "comun": (("    return [dict(row) for row in rows]", '    return [{**dict(row), "zz_plantado": 1} for row in rows]'),
              r"^/api/" + r"ohlcv(\?|$)"),
}


def _planta(arbol: Path, modulo: str) -> None:
    fichero = arbol / "app" / "rutas" / f"{modulo}.py"
    texto = fichero.read_text(encoding="utf-8")
    que = PLANTAS[modulo][0]
    if isinstance(que, tuple):
        assert texto.count(que[0]) == 1, (modulo, que[0])
        texto = texto.replace(que[0], que[1])
    else:
        decorador = f'@router.get("{que}")\n'
        assert texto.count(decorador) == 1, (modulo, que)
        texto = texto.replace("router = APIRouter()\n", "router = APIRouter()\n" + _ENVUELVE, 1)
        texto = texto.replace(decorador, decorador + "@_zz_plantado\n")
    fichero.write_text(texto, encoding="utf-8")


def _todas_las_urls(destino: Path) -> Path:
    entradas = []
    for f in sorted((RAIZ / "tests").glob("compara_rutas_*.json")):
        entradas += json.loads(f.read_text(encoding="utf-8"))
    destino.write_text(json.dumps(entradas), encoding="utf-8")
    return destino


def test_b_el_comparador_la_base_contra_el_lote_con_todas_las_urls_y_una_planta_por_modulo(capsys, monkeypatch,
                                                                                           tmp_path):
    base, muestra = os.environ.get("RUTAS_BASE"), os.environ.get("MUESTRA_MERCADO")
    if not base or not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("hacen falta RUTAS_BASE (arbol de origin/impl/f2-lote-4) y MUESTRA_MERCADO")
    from test_compara_rutas import _base, _borra, _carga_muestra, _con_base
    from test_rutas_mercado import _modulo_esperado
    from test_rutas_senales import _arbol

    assert sorted(PLANTAS) == sorted(p.stem for p in (RAIZ / "app" / "rutas").glob("*.py") if p.stem != "__init__")
    urls = _todas_las_urls(tmp_path / "urls.json")
    pedidas: list[str] = []
    corre = cr.corre

    def corre_y_apunta(arbol, dsn, reloj, lista):
        if not pedidas:
            pedidas.extend(lista)
        return corre(arbol, dsn, reloj, lista)

    monkeypatch.setattr(cr, "corre", corre_y_apunta)
    plantados = {}
    for modulo in PLANTAS:
        (tmp_path / modulo).mkdir()
        plantados[modulo] = _arbol(tmp_path / modulo)
        _planta(plantados[modulo], modulo)
    origen, nombre = _base("lote5", lambda c: _carga_muestra(c, Path(muestra)))
    controles = {}
    try:
        dsn = _con_base(origen, nombre)
        t0 = time.monotonic()
        rc = cr.main([base, str(RAIZ), "--dsn", dsn, "--urls", str(urls)])
        segundos = time.monotonic() - t0
        salida = capsys.readouterr().out
        for modulo, arbol in plantados.items():
            rc_p = cr.main([base, str(arbol), "--dsn", dsn, "--urls", str(urls), "--solo", PLANTAS[modulo][1]])
            controles[modulo] = (rc_p, capsys.readouterr().out)
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida[-5000:]
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    assert re.search(r"\(0 sin juicio\), 0 no estables, .* 0 con diferencias", resumen), resumen
    sin = set(re.findall(r"^(?:SIN DATO|ERROR DECLARADO) (\S+):", salida, re.M))
    cuentas: dict[str, list[int]] = {}
    for u in pedidas:
        c = cuentas.setdefault(_modulo_esperado("GET " + u.split("?")[0]), [0, 0])
        c[0] += 1
        c[1] += u not in sin
    sys.stderr.write("".join(f"(b) {m}: {n} pedidas y comparadas, {d} con dato\n" for m, (n, d) in sorted(cuentas.items()))
                     + f"(b) {resumen}\n(b) {segundos:.0f} s\n")
    assert cuentas["app.rutas.estructura"][1] > 0 and "app.api" not in cuentas, cuentas
    cerrada = [u for u in pedidas if u.startswith("/api/" + "estructura/cerrada") and u not in sin]
    assert cerrada, "estructura/cerrada sin dato"
    for modulo, (rc_p, out) in sorted(controles.items()):
        ultima = out.splitlines()[-1] if out else ""
        sys.stderr.write(f"(b) plantado en {modulo}: rc {rc_p}, {ultima}\n")
    assert {m: rc_p for m, (rc_p, _) in controles.items()} == dict.fromkeys(PLANTAS, 1), \
        {m: o[-1500:] for m, (r, o) in controles.items() if r != 1}
    for modulo, (_, out) in controles.items():
        difs = re.search(r"^ARBOL \S+: (\d+) URL con diferencias$", out, re.M)
        assert difs and int(difs[1]) > 0, (modulo, out[-1500:])
