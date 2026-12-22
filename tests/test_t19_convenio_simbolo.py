"""T19 · UN CONVENIO DE SIMBOLO EN TODAS LAS RUTAS (app/config.py simbolo_canonico).

(a) cada GET de /api/ del contrato con symbol=BTC y nada mas: 2xx, salvo las DECLARADAS, que dan 422 nombrando el
    parametro (el que falta en «faltan», o el que no admiten en «detail»).
(b) RUTAS_BASE (un arbol de la base) contra este arbol con el comparador de PR 24: las URL del contrato (el canonico; el
    activo y la ventana en orderflow/libro) y las que mandan hoy el bot y el panel: rc 0.
(c) symbol=btc, BTC y BTCUSDT_PERP.A: el mismo estado y el mismo cuerpo; un simbolo que no existe, el error de hoy.
(d) /api/libro/fotos sin parametros: 200 con sus valores por defecto (BTC, la ultima hora cerrada, el cada que cabe).
(e) K128 doc4-ventana pasa aunque la suite llegue a ella 2 h despues de importarla.

Base propia con el dato plantado de test_compara_rutas y el sintetico del comparador; con MUESTRA_MERCADO, la muestra.
Los caminos salen del contrato (tests/contrato_rutas.json): aqui solo se nombran sin el prefijo.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402

A = "/api/"
# Las que con symbol=BTC y nada mas NO pueden dar 2xx: (parametro que nombra el 422, razon).
FALTA = {
    "level/breakout": (["level"], "el nivel de precio que se prueba: lo pone quien pregunta, no hay uno por defecto"),
    "range/validate": (["low", "high"], "los bordes del rango de precio: los pone quien pregunta"),
    "zone/analysis": (["low", "high"], "los bordes de la zona de precio: los pone quien pregunta"),
    "rango/estructura": (["desde"], "el inicio del rango: una fecha concreta que elige quien pregunta"),
}
SOBRA = {
    "carry/matriz": "sin parametro de simbolo (la matriz es de todos): rechaza lo que no reconoce",
    "posicion": "sin parametro de simbolo (la posicion del bot): rechaza lo que no reconoce",
    "registro/analitica": "sin parametro de simbolo (todas las operaciones; la moneda es un corte): rechaza lo que no reconoce",
    "libro/referencia": "sin parametro de simbolo (referencia fija del codigo): rechaza lo que no reconoce",
    "orderflow/referencia": "sin parametro de simbolo (referencia fija del codigo): rechaza lo que no reconoce",
}
ERRORES_DE_HOY = (  # lo que da hoy un simbolo que no existe, por familia de ruta
    (404, {"detail": "Unknown symbol"}),
    (422, {"detail": "symbol tiene que ser uno de BTC, ETH, SOL"}),
    (422, {"detail": "symbol: uno de BTC, ETH, SOL"}),
)
FORMAS = ("BTC", "btc", "BTCUSDT_PERP.A")


def _contrato() -> dict:
    return json.loads(cr.CONTRATO.read_text(encoding="utf-8"))


def _caminos() -> list[str]:
    return sorted(k.split(" ", 1)[1] for k in _contrato()
                  if k.startswith("GET " + A) and k not in cr.EXCLUIDAS)


def _con_simbolo() -> set[str]:
    return {k.split(" ", 1)[1] for k, v in _contrato().items()
            if k.startswith("GET " + A) and any(p["nombre"] == "symbol" for p in v["parametros"])}


# El relevo del libro (app/libro_lectura.py RELEVO) es estado del PROCESO: arranca en la primera peticion de
# /api/libro/ultimo y pasa de «sin escuchar» a «escuchando» cuando su conexion LISTEN termina de abrir, a mitad de la
# captura segun la carga de la maquina (CI 2026-12-21, PR 371 y 374). El proceso que sirve (el --sirve de
# compara_rutas) se lanza aqui con un envoltorio que, al entrar en el TestClient y ANTES de la primera peticion,
# arranca el relevo en el bucle de la app y espera (sondeando, con tope) a que escuche: toda la captura lo ve
# «escuchando». Si no llega en ESPERA_RELEVO_S, el proceso sale con rc 1 y la fixture falla diciendolo.
ESPERA_RELEVO_S = 20.0
_SIRVE_CON_RELEVO = r"""
import asyncio, sys, time
sys.path.insert(0, sys.argv.pop(1))
import compara_rutas as cr
from fastapi.testclient import TestClient

ESPERA = float(sys.argv.pop(1))
_entra = TestClient.__enter__


def _entra_con_relevo(self):
    cliente = _entra(self)
    rutas = sys.modules["app.rutas.libro"]  # el SETTINGS con el que /api/libro/ultimo arranca el relevo
    relevo = sys.modules["app.libro_lectura"].RELEVO

    async def espera():
        relevo.arranca(rutas.SETTINGS.pg_dsn)
        tope = time.monotonic() + ESPERA
        while relevo.estado != "escuchando" and time.monotonic() < tope:
            await asyncio.sleep(0.02)
        return relevo.estado

    estado = cliente.portal.call(espera)
    if estado != "escuchando":
        raise SystemExit(f"T19: el relevo del libro no llego a 'escuchando' en {ESPERA:.0f} s (estado: {estado!r}):"
                         " no se captura con el relevo a medio arrancar")
    return cliente


TestClient.__enter__ = _entra_con_relevo
sys.exit(cr.main(sys.argv[1:]))
"""


def _corre_con_relevo_escuchando(dsn: str, reloj: str, urls: list[str]) -> dict:
    """cr.corre con el relevo ya escuchando antes de la primera peticion (mismo proceso --sirve, mismo entorno)."""
    with tempfile.TemporaryDirectory(prefix="t19-relevo-") as d:
        salida = Path(d) / "respuestas.json"
        r = subprocess.run(
            [sys.executable, "-c", _SIRVE_CON_RELEVO, str(RAIZ / "tools"), str(ESPERA_RELEVO_S), "--sirve", str(RAIZ),
             "--reloj", reloj, "--salida", str(salida)],
            input=json.dumps(urls), capture_output=True, text=True, env=cr._entorno(dsn), cwd=RAIZ, timeout=1800,
        )
        if r.returncode != 0:
            pytest.fail(f"T19: el arbol no sirvio (rc {r.returncode}): {r.stderr[-2000:]}", pytrace=False)
        return json.loads(salida.read_text(encoding="utf-8"))


def _llena(muestra: str | None):
    from test_compara_rutas import INICIO, _carga_muestra, _planta

    async def planta(c):
        await _planta(c)  # y la ultima foto de metricas, que /api/snapshot y /api/setup exigen (sin ella, 404)
        await c.execute("INSERT INTO metrics_snapshot (ts, symbol, price, whale_label, regime_label, price_dir_1h)"
                        " VALUES ($1, 'BTCUSDT_PERP.A', 47000, 'Sin datos', 'Sin datos', 0)", INICIO + timedelta(hours=2))

    return (lambda c: _carga_muestra(c, Path(muestra))) if muestra else planta


@pytest.fixture(scope="module")
def respuestas():
    from test_compara_rutas import _base, _borra, _con_base

    muestra = os.environ.get("MUESTRA_MERCADO")
    if muestra and not Path(muestra, "MANIFIESTO.tsv").is_file():
        muestra = None
    origen, nombre = _base("t19_simbolo", _llena(muestra))
    dsn = _con_base(origen, nombre)
    urls = [c for c in _caminos()]
    urls += [f"{c}?symbol={s}" for c in _caminos() for s in (*FORMAS, "NOEXISTE")]
    try:
        reloj = cr.ventanas_del_dato(dsn, None)[0]
        with cr.reloj_plantado(dsn, reloj):
            cr.sintetico(dsn, reloj, set())
            r = _corre_con_relevo_escuchando(dsn, reloj, urls)
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(f"T19: {'muestra' if muestra else 'dato plantado'}, reloj {reloj}\n")
    return reloj, r


def test_a_todas_con_symbol_btc_y_nada_mas(respuestas):
    _, r = respuestas
    caminos = _caminos()
    declaradas = {A + k for k in (*FALTA, *SOBRA)}
    assert declaradas <= set(caminos), sorted(declaradas - set(caminos))
    malas = {}
    for c in caminos:
        e = r[f"{c}?symbol=BTC"]
        clave = c.removeprefix(A)
        if clave in FALTA:
            ok = e["estado"] == 422 and e["cuerpo"].get("faltan") == FALTA[clave][0]
        elif clave in SOBRA:
            ok = e["estado"] == 422 and "no reconocidos: symbol" in e["cuerpo"].get("detail", "")
        else:
            ok = 200 <= e["estado"] < 300
        if not ok:
            malas[c] = (e["estado"], json.dumps(e["cuerpo"])[:160])
    n = len(caminos)
    sys.stderr.write(f"T19 (a) {n} GET de /api/: {n - len(declaradas) - len(malas)} con 2xx de {n - len(declaradas)}"
                     f" que deben; {len(declaradas)} declaradas con su 422 que nombra el parametro\n")
    assert malas == {}, malas
    # cada ruta que tiene parametro de simbolo, sin las cuatro que piden un precio o una fecha, da 2xx
    assert _con_simbolo() - {A + k for k in FALTA} <= {c for c in caminos if r[f"{c}?symbol=BTC"]["estado"] < 300}


def test_c_btc_minusculas_y_canonico_dan_el_mismo_cuerpo(respuestas):
    _, r = respuestas
    distintas, error_otro = {}, {}
    for c in sorted(_con_simbolo()):
        base = r[f"{c}?symbol=BTC"]
        for s in FORMAS[1:]:
            d = cr.diferencias({"u": base}, {"u": r[f"{c}?symbol={s}"]}).get("u")
            if d:
                distintas[f"{c} {s}"] = d[:3]
        if c.removeprefix(A) in FALTA:
            continue
        x = r[f"{c}?symbol=NOEXISTE"]
        if (x["estado"], x["cuerpo"]) not in ERRORES_DE_HOY:
            error_otro[c] = (x["estado"], x["cuerpo"])
    assert distintas == {}, distintas
    assert error_otro == {}, error_otro


def test_d_fotos_sin_parametros_con_sus_valores_por_defecto(respuestas):
    reloj, r = respuestas
    e = r[A + "libro/fotos"]
    assert e["estado"] == 200, e
    fin = datetime.fromisoformat(reloj).astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    cuerpo = e["cuerpo"]
    assert cuerpo["symbol"] == "BTC"
    assert (cuerpo["desde"], cuerpo["hasta"]) == tuple(
        t.isoformat(timespec="milliseconds").replace("+00:00", "Z") for t in (fin - timedelta(hours=1), fin))
    # el cada: el menor multiplo de 5 s con el que todos los venues caben en el tope de fotos en una hora
    n = len(cuerpo["venues"])
    assert cuerpo["cada"] % 5 == 0 and n * -(-3600 // cuerpo["cada"]) <= cuerpo["tope_fotos"]
    assert n * -(-3600 // (cuerpo["cada"] - 5)) > cuerpo["tope_fotos"]
    assert r[A + "libro/fotos?symbol=BTC"]["cuerpo"] == cuerpo


def test_e_k128_doc4_ventana_con_la_suite_dos_horas_tarde(tmp_path, monkeypatch):
    import datetime as dt

    real = dt.datetime

    class Atrasado(real):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz) - dt.timedelta(hours=2)

    monkeypatch.setattr(dt, "datetime", Atrasado)  # el modulo se importa 2 h antes de que llegue su prueba
    spec = importlib.util.spec_from_file_location("k128_dos_horas_antes", RAIZ / "tests" / "test_k128_despliegue.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.undo()
    mod.datetime = real
    marca = next(m for m in mod.test_sin_despliegue_juzgable.pytestmark if m.name == "parametrize")
    doc, motivo = next(caso for caso in marca.args[1] if caso[1] == "ventana")
    mod.test_sin_despliegue_juzgable(tmp_path, doc, motivo)


def test_b_la_base_contra_este_arbol_con_el_canonico(tmp_path, capsys):
    base, muestra = os.environ.get("RUTAS_BASE"), os.environ.get("MUESTRA_MERCADO")
    if not base or not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("hacen falta RUTAS_BASE (arbol de la base) y MUESTRA_MERCADO")
    from test_compara_rutas import _base, _borra, _con_base

    simbolos = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
    bot = [f"{A}ai/context?symbol={s}&profile=default&bucket_bps=10" for s in simbolos]
    bot += [f"{A}mesa/decide?symbol={s}&frame=scalp" for s in simbolos]
    bot += [f"{A}ohlcv?symbol={s}&interval=5min&limit=288" for s in simbolos]
    bot += [f"{A}ai/context/bundle?symbols={','.join(simbolos)}&profile=default&bucket_bps=10", f"{A}healthz"]
    panel = [f"{A}orderflow/cinta?symbol=BTC&minutos=1&limit=1000", f"{A}libro/ultimo?symbol=BTC",
             f"{A}orderflow/grandes-spot?symbol=ETH&horas=24", f"{A}orderflow/grandes-ahora?symbol=SOL"]
    urls = tmp_path / "urls.json"
    urls.write_text(json.dumps(bot + panel), encoding="utf-8")
    origen, nombre = _base("t19_compara", _llena(muestra))
    try:
        rc = cr.main([base, str(RAIZ), "--dsn", _con_base(origen, nombre), "--urls", str(urls)])
        salida = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
