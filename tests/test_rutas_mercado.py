"""LAS RUTAS DE MERCADO Y GRAFICAS A app/rutas/ (fase 2, PR 25 · T16b), SIN CAMBIAR NI UNA RESPUESTA.

Las 7 series (app/rutas/series.py), las 16 GET de /api/orderflow/* (app/rutas/orderflow.py) y las 6 GET de /api/libro/*
(app/rutas/libro.py) salen de app/api.py, que las monta con include_router; lo que comparten con el resto, en
app/rutas/comun.py. Aqui se fija:
  (a) cada ruta vive donde dice el PR (las demas, donde estaban);
  (b) el comparador de PR 24, LA BASE (RUTAS_BASE) contra este arbol, con la muestra de mercado (MUESTRA_MERCADO);
  (c) los tres parches que la guarda daba por buenos sobre app.api muerden en su modulo nuevo, y devueltos a app.api no;
  (d) K02 lee app/api.py y app/rutas/*.py: una serie sin data_gaps plantada en app/rutas/series.py es ROJO;
  (e) K31-cubos ve una ruta de app/rutas/ como una de app/api.py, y da lo mismo sobre LA BASE y sobre este arbol;
  (f) cada lista fija o glob de app/ que se amplio caza su marca plantada en app/rutas/;
  (g) ningun modulo de app/rutas/ pasa de 2000 lineas;
  y la ventana que el comparador pone a las URL de tests/compara_rutas_mercado.json (C0).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from fastapi.routing import APIWebSocketRoute

import app.api as api

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402
from contrato_rutas import _hojas  # noqa: E402

URLS_MERCADO = RAIZ / "tests" / "compara_rutas_mercado.json"
# lote 3 (main): la estructura cerrada; en el lote 5 va a app/rutas/estructura.py con el grupo de PR 26b1
ESTRUCTURA_LOTE_3 = ("/api/estructura/cerrada",)
SERIES = ("/api/ohlcv", "/api/cvd", "/api/cvd/spot", "/api/cvd/divergence", "/api/oi", "/api/liquidations",
          "/api/whale/delta")


def _grupos() -> dict[str, tuple[str, ...]]:
    from test_rutas_senales import GRUPOS  # la particion de PR 26-27

    return GRUPOS


OPERACION_27 = ("/api/symbols", "/api/quality/feeds", "/api/healthz", "/api/stream", "/metrics", "/api/ai/context",
                "/api/ai/context/bundle", "/api/ai/profiles", "/api/mesa/decide", "/api/mesa/entradas", "/api/entradas",
                "/api/posicion")
PAGINAS_27 = ("/mesa", "/panel", "/flujo", "/espacio", "/libro", "/")
OPERACION_TRAS_27 = ("/api/ai/context/liq-burst",)  # AV-LIQ, 2026-12-21


def _modulo_esperado(clave: str) -> str:
    metodo, camino = clave.split(" ", 1)
    if metodo == "GET" and camino in SERIES:
        return "app.rutas.series"
    if metodo == "GET" and camino.startswith("/api/orderflow/"):
        return "app.rutas.orderflow"
    if metodo == "GET" and camino.startswith("/api/libro/"):
        return "app.rutas.libro"
    if metodo == "GET" and camino.startswith("/api/scalp/"):  # PR 26a
        return "app.rutas.scalp"
    if metodo == "GET" and camino.startswith("/api/signals/"):  # PR 26a
        return "app.rutas.senales"
    if metodo == "GET" and (camino in _grupos()["26b1"] or camino in ESTRUCTURA_LOTE_3):  # PR 26b1 (y lote 5)
        return "app.rutas.estructura"
    if metodo == "GET" and camino in _grupos()["26b2"]:  # PR 26b2
        return "app.rutas.contexto"
    if metodo == "GET" and camino in OPERACION_27:  # PR 27
        return "app.rutas.operacion"
    if metodo == "GET" and camino in PAGINAS_27:  # PR 27
        return "app.rutas.paginas"
    if metodo == "GET" and camino in OPERACION_TRAS_27:
        return "app.rutas.operacion"
    if camino.startswith("/api/derivados/"):
        return "app.derivados_lectura"
    if clave == "GET /api/" + "volatilidad":  # T24-A
        return "app.rutas.volatilidad"
    if clave in {"GET /api/" + x for x in ("colas", "excursion")}:  # T53-B
        return "app.rutas.colas"
    return "app.api"


def esperado_por_modulo() -> Counter:
    """Cuantas rutas sirve cada modulo segun tests/contrato_rutas.json y la particion declarada: ninguna cifra a mano."""
    contrato = json.loads((RAIZ / "tests" / "contrato_rutas.json").read_text(encoding="utf-8"))
    return Counter(_modulo_esperado(k) for k in contrato if k != "OTRA /static")


def _montadas() -> dict[str, str]:
    """«METODO camino» -> modulo del endpoint, de las rutas que la app sirve de verdad (include_router incluido)."""
    vistas = {}
    for camino, ruta in _hojas(api.app.routes):
        if isinstance(ruta, APIWebSocketRoute):
            vistas[f"WS {camino}"] = ruta.endpoint.__module__
        elif getattr(ruta, "methods", None) and hasattr(ruta, "endpoint"):
            vistas.update({f"{m} {camino}": ruta.endpoint.__module__ for m in ruta.methods if m != "HEAD"})
    return vistas


# ----------------------------------------------------------------------------------------------------------- (a)
def test_cada_ruta_vive_donde_dice_el_pr():
    contrato = json.loads((RAIZ / "tests" / "contrato_rutas.json").read_text(encoding="utf-8"))
    vistas = _montadas()
    assert set(vistas) == set(contrato) - {"OTRA /static"}, sorted(set(vistas) ^ set(contrato))
    mal = {k: m for k, m in vistas.items() if m != _modulo_esperado(k)}
    assert not mal, mal
    # lote 5 (C1): el recuento por modulo NO se escribe a mano (dos ramas que ponian la misma cifra se juntaban sin
    # conflicto y la cifra quedaba mal): sale del contrato y de la particion declarada (_modulo_esperado)
    assert Counter(vistas.values()) == esperado_por_modulo(), Counter(vistas.values())
    assert vistas["WS /api/libro/vivo"] == "app.api"  # el websocket se queda: su puerta esta en api.py


# ----------------------------------------------------------------------------------------------------------- C0
def test_las_url_de_mercado_llevan_la_ventana_de_su_dato_al_borde_de_su_marco():
    entradas = json.loads(URLS_MERCADO.read_text(encoding="utf-8"))
    ventanas = {c: ("2026-12-14T13:00:00Z", "2026-12-14T14:00:00Z") for c in cr.VENTANA_TABLA}
    urls, declarados = cr.urls_de_mas(entradas, ventanas, "2026-12-14T14:28:00+00:00")
    assert len(urls) == len(entradas) == 126 and len(declarados) == 7
    assert {u.split("?")[0] for u in declarados} == set(SERIES)
    assert {e for e, _ in declarados.values()} == {422}
    q = {u: dict(re.findall(r"(\w+)=([^&]+)", u.replace("%3A", ":"))) for u in urls}
    fp = [u for u in urls if u.startswith("/api/orderflow/footprint?") and "marco=" in u]
    assert {q[u]["marco"]: (q[u]["desde"], q[u]["hasta"]) for u in fp} == {
        **dict.fromkeys(("1m", "3m", "5m", "15m", "1h"), ("2026-12-14T13:00:00Z", "2026-12-14T14:00:00Z")),
        "4h": ("2026-12-14T12:00:00Z", "2026-12-14T16:00:00Z"), "1d": ("2026-12-14T00:00:00Z", "2026-12-15T00:00:00Z")}
    asia = next(u for u in urls if u.startswith("/api/orderflow/sesiones?") and "sesion=asia" in u)
    assert (q[asia]["desde"], q[asia]["hasta"]) == ("2026-12-14T00:00:00Z", "2026-12-14T14:00:00Z")
    cinco = next(u for u in urls if u.startswith("/api/libro/mapa?") and "marco=5s" in u)
    assert (q[cinco]["desde"], q[cinco]["hasta"]) == ("2026-12-14T13:45:00Z", "2026-12-14T14:00:00Z")
    series = [u for u in urls if u.split("?")[0] in SERIES]
    assert len(series) == 7 * 9 + 4 and not any("desde=" in u for u in series)  # 8 intervalos + 1 invalido, y K31


# ----------------------------------------------------------------------------------------------------------- (b)
def test_el_comparador_la_base_contra_este_arbol_con_la_muestra(capsys, monkeypatch):
    """LA BASE (RUTAS_BASE: un arbol de la rama base) contra este arbol, con la muestra de mercado (MUESTRA_MERCADO) y el
    sintetico, con las URL del contrato y las de tests/compara_rutas_mercado.json: rc 0, 0 diferencias, 0 sin juicio."""
    base, muestra = os.environ.get("RUTAS_BASE"), os.environ.get("MUESTRA_MERCADO")
    if not base or not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("hacen falta RUTAS_BASE (arbol de la base) y MUESTRA_MERCADO")
    from test_compara_rutas import _base, _borra, _carga_muestra, _con_base

    pedidas: list[str] = []
    corre = cr.corre

    def corre_y_apunta(arbol, dsn, reloj, urls):
        if not pedidas:
            pedidas.extend(urls)
        return corre(arbol, dsn, reloj, urls)

    monkeypatch.setattr(cr, "corre", corre_y_apunta)
    origen, nombre = _base("rutas_mercado", lambda c: _carga_muestra(c, Path(muestra)))
    try:
        rc = cr.main([base, str(RAIZ), "--dsn", _con_base(origen, nombre), "--urls", str(URLS_MERCADO)])
        salida = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no estables, .* 0 con diferencias; .*"
                     r"; 7 con su error declarado$", resumen), resumen
    sin = set(re.findall(r"^(?:SIN DATO|ERROR DECLARADO) (\S+):", salida, re.M))
    inestables = set(re.findall(r"^ENMASCARADO (\S+):", salida, re.M))
    cuentas: dict[str, list[int]] = {}
    for u in pedidas:
        c = cuentas.setdefault(_modulo_esperado("GET " + u.split("?")[0]), [0, 0, 0])
        c[0] += 1
        c[1] += u in inestables
        c[2] += u not in sin
    sys.stderr.write("".join(f"(b) {m}: {n} pedidas y comparadas, {e} inestables, {d} con dato\n"
                             for m, (n, e, d) in sorted(cuentas.items())) + f"(b) {resumen}\n")
    assert all(cuentas[m][2] > 0 for m in ("app.rutas.series", "app.rutas.orderflow", "app.rutas.libro")), cuentas


# ----------------------------------------------------------------------------------------------------------- (c)
PARCHES = {  # fichero de pruebas: (el parche en el modulo nuevo, el mismo parche devuelto a app.api)
    "test_huecos_r1_apagon_postgres.py": ('monkeypatch.setattr(rutas_series, "validate_symbol"',
                                          'monkeypatch.setattr(api, "validate_symbol"'),
    "test_recupera_r1_postgres.py": ('monkeypatch.setattr(rutas_series, "validate_symbol"',
                                     'monkeypatch.setattr(api, "validate_symbol"'),
    "test_ohlcv_sin_precio.py": ('monkeypatch.setattr(rutas_series, "mask_gapped_series_rows"',
                                 'monkeypatch.setattr(api_module, "mask_gapped_series_rows"'),
}


def _pytest_de(dir_: Path, fichero: str, cambio: tuple[str, str] | None) -> subprocess.CompletedProcess:
    """La prueba `fichero` en un arbol de enlaces con tests/ propia, con `cambio` aplicado a su copia."""
    dir_.mkdir()
    for hijo in RAIZ.iterdir():
        if hijo.name not in ("tests", ".git", ".env", ".pytest_cache"):
            (dir_ / hijo.name).symlink_to(hijo)
    (dir_ / "tests").mkdir()
    for f in (RAIZ / "tests").iterdir():
        if f.name not in (fichero, "__pycache__"):
            (dir_ / "tests" / f.name).symlink_to(f)
    texto = (RAIZ / "tests" / fichero).read_text(encoding="utf-8")
    if cambio:
        assert texto.count(cambio[0]) == 1, cambio
        texto = texto.replace(*cambio)
    (dir_ / "tests" / fichero).write_text(texto, encoding="utf-8")
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "COV_"))}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist",
                           f"tests/{fichero}"], cwd=dir_, capture_output=True, text=True, timeout=900, env=entorno)


@pytest.mark.parametrize("fichero", sorted(PARCHES))
def test_cada_parche_muerde_en_su_modulo_nuevo_y_devuelto_a_api_no(fichero, tmp_path):
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("sin TEST_DATABASE_URL las pruebas de Postgres se saltan y no muerden nada")
    bien = _pytest_de(tmp_path / "bien", fichero, None)
    assert bien.returncode == 0 and " passed" in bien.stdout and "skipped" not in bien.stdout, bien.stdout[-1500:]
    mal = _pytest_de(tmp_path / "mal", fichero, PARCHES[fichero])
    # devuelto a app.api no muerde: la prueba falla o, si app.api ya no tiene el nombre (lote 5), ni se puede plantar
    assert mal.returncode == 1 and (" failed" in mal.stdout or " error" in mal.stdout), mal.stdout[-1500:]


# ----------------------------------------------------------------------------------------------------------- (d)
def _arbol(tmp_path: Path, base: Path = RAIZ) -> Path:
    """Un arbol con app/ copiada (para plantar) y lo demas enlazado: los checks leen el arbol, no lo importan."""
    for hijo in base.iterdir():
        if hijo.name not in ("app", ".git", ".env"):
            (tmp_path / hijo.name).symlink_to(hijo)
    shutil.copytree(base / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "app" / "rutas").mkdir(exist_ok=True)
    return tmp_path


def _k02(arbol: Path, serie: str | None = None) -> subprocess.CompletedProcess:
    entorno = {**os.environ, "REPO": str(arbol)}
    if serie:
        entorno["K02_SERIE"] = serie
    return subprocess.run(["bash", str(RAIZ / "harness" / "checks" / "K02-cobertura-hueco.sh")], capture_output=True,
                          text=True, env=entorno, timeout=300)


SIN_SOBRE = '''

@router.get("/api/zzz-k02-serie")
async def zzz_serie(request: Request, symbol: str) -> dict[str, Any]:
    return {"symbol": symbol, "rows": []}
'''


def test_k02_lee_la_api_entera_y_caza_una_serie_sin_data_gaps_en_app_rutas(tmp_path):
    r = _k02(RAIZ)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.startswith("los 7 endpoints de serie publican su bloque data_gaps con estado y ventana\n"), r.stdout
    arbol = _arbol(tmp_path)
    with (arbol / "app" / "rutas" / "series.py").open("a", encoding="utf-8") as f:
        f.write(SIN_SOBRE)
    r = _k02(arbol, "/api/ohlcv /api/zzz-k02-serie")
    assert r.returncode == 1, r.stdout + r.stderr
    assert r.stdout.startswith("1 de 2 endpoints de serie NO declaran su ventana ni su estado de hueco:"), r.stdout
    assert "/api/zzz-k02-serie" in r.stdout.splitlines()[0], r.stdout


# ----------------------------------------------------------------------------------------------------------- (e)
def _k31(arbol: Path, sonda: dict, huerfanas: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RAIZ / "harness" / "checks" / "K31-cubos.py"), " ".join(huerfanas)],
                          input=json.dumps(sonda), capture_output=True, text=True, timeout=120,
                          env={**os.environ, "REPO": str(arbol)})


PLANTADA_K31 = '''from fastapi import APIRouter

from app.zzz_k31 import zzz_productora

router = APIRouter()


@router.get("/api/zzz-k31-fuente")
async def zzz_fuente(symbol: str):
    return await zzz_productora(symbol)


@router.get("/api/zzz-k31-huerfana")
async def zzz_huerfana(symbol: str):
    return {"dato": await zzz_productora(symbol)}
'''


def test_k31_cubos_ve_una_ruta_de_app_rutas_como_una_de_api(tmp_path):
    """Una huerfana plantada en app/rutas/ que DEVUELVE la productora de una fuente plantada alli sale BUNDLE (sin
    leer app/rutas/, ni la ve: HUECO)."""
    arbol = _arbol(tmp_path)
    (arbol / "app" / "rutas" / "zzz_k31.py").write_text(PLANTADA_K31, encoding="utf-8")
    sonda = {"rutas_pedidas": ["/api/zzz-k31-fuente"], "llegan_a_la_pantalla": ["/api/zzz-k31-fuente"]}
    r = _k31(arbol, sonda, ["/api/zzz-k31-huerfana"])
    assert r.returncode == 0, r.stderr
    assert "BUNDLE: /api/zzz-k31-huerfana\n" in r.stdout, r.stdout


def test_k31_cubos_da_lo_mismo_sobre_la_base_y_sobre_este_arbol():
    base = os.environ.get("RUTAS_BASE")
    if not base:
        pytest.skip("hace falta RUTAS_BASE (arbol de la base)")
    gets = sorted({k.split(" ", 1)[1] for k in _montadas() if k.startswith("GET /api/")})
    # rutas que ya tienen consumidor: nombrar aqui una que no lo tiene la apuntaria como llamada en ARQUITECTURA/ (K88)
    fuentes = ["/api/desk/state", "/api/dashboard/state", "/api/ohlcv", "/api/orderflow/footprint", "/api/libro/mapa"]
    sonda = {"rutas_pedidas": fuentes, "llegan_a_la_pantalla": fuentes}
    a, b = _k31(Path(base), sonda, gets), _k31(RAIZ, sonda, gets)
    assert a.returncode == b.returncode == 0, a.stderr + b.stderr
    assert a.stdout == b.stdout, (a.stdout, b.stdout)
    cuenta = re.match(r"bundle=(\d+) diseno=(\d+) hueco=(\d+) umbral_generico=(\d+)", a.stdout)
    assert cuenta and sum(map(int, cuenta.groups()[:3])) == len(gets), a.stdout
    sys.stderr.write(f"(e) {len(gets)} GET /api/ como huerfanas: {a.stdout.splitlines()[0]}\n")


# ----------------------------------------------------------------------------------------------------------- (f)
def _carga(nombre: str):
    spec = importlib.util.spec_from_file_location(f"_plantado_{nombre}", RAIZ / "tests" / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


AMPLIADAS = {  # caso: (prueba, funcion, su constante de raiz, marca plantada en app/rutas/zzz_marca.py)
    "daily": ("test_daily_semantics", "test_no_module_still_claims_the_futures_leg_is_a_multi_venue_aggregate",
              "ROOT", 'X = "coinalyze_aggregate"\n'),
    "epoch": ("test_metrics_endpoint", "test_extract_epoch_llega_al_json_como_numero_y_no_como_decimal", "ROOT",
              'X = "SELECT EXTRACT(EPOCH FROM now() - ts) AS lag_seconds"\n'),
    "combined": ("test_pr19_source_truth", "test_combined_consumers_reject_legacy_rows", "ROOT",
                 "X = \"SELECT 1 FROM spot_trades_agg WHERE exchange='combined'\"\n"),
    "spoofing": ("test_p3_impact_and_alerts", "test_no_se_afirma_spoofing_en_ninguna_parte", "ROOT",
                 'X = "aqui hay spoofing"\n'),
    "markdown": ("test_prosa_sin_markdown", "test_ninguna_cadena_publicable_lleva_marca_de_markdown", "APP",
                 'X = {"texto": "esto es **importante**"}\n'),
    "version": ("test_v150_version_docs", "test_no_queda_ninguna_referencia_a_la_version_anterior_en_el_codigo",
                "RAIZ", 'X = "1.4.9"\n'),
    "endpoint": ("test_v150_version_docs", "test_el_recuperador_de_huecos_existe_sin_inventar_endpoints", "RAIZ",
                 'X = "/api/data-quality/gaps"\n'),
}


@pytest.mark.parametrize("caso", sorted(AMPLIADAS))
def test_cada_lista_ampliada_caza_su_marca_plantada_en_app_rutas(caso, tmp_path, monkeypatch):
    nombre, funcion, constante, marca = AMPLIADAS[caso]
    arbol = _arbol(tmp_path)
    modulo = _carga(nombre)
    monkeypatch.setattr(modulo, constante, arbol / "app" if constante == "APP" else arbol)
    getattr(modulo, funcion)()  # el arbol copiado, limpio: verde
    (arbol / "app" / "rutas" / "zzz_marca.py").write_text(marca, encoding="utf-8")
    with pytest.raises(AssertionError):
        getattr(modulo, funcion)()


# ----------------------------------------------------------------------------------------------------------- (g)
def test_ningun_modulo_de_app_rutas_pasa_de_2000_lineas():
    tamanos = {p.name: len(p.read_text(encoding="utf-8").splitlines()) for p in (RAIZ / "app" / "rutas").glob("*.py")}
    assert set(tamanos) == {"__init__.py", "comun.py", "series.py", "orderflow.py", "libro.py", "scalp.py",
                            "senales.py", "estructura.py", "contexto.py", "operacion.py",
                            "paginas.py", "volatilidad.py", "colas.py"}, tamanos  # scalp, senales: 26a; estructura: 26b1; contexto: 26b2;
    # operacion y paginas: 27; volatilidad: T24-A; colas: T53-B
    assert max(tamanos.values()) < 2000, tamanos
    # app/api.py baja de 4529 lineas (LA BASE) a ~3140; por debajo de 2000 hace falta mover las de PR 26-27
    assert len((RAIZ / "app" / "api.py").read_text(encoding="utf-8").splitlines()) < 3200
