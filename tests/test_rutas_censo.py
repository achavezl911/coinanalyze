"""TODA RUTA CON SU PRUEBA (L69): las rutas salen de la app, no de una busqueda en el texto.

(a) cada ruta montada -con cualquier metodo, websocket o fichero- tiene su CASO en tests/test_ruta_a_ruta_*.py, o su prueba
    en VIVAS. Una ruta nueva sin prueba cae; una prueba de una ruta que ya no esta, tambien. No hay lista de pendientes.
(b) ningun fichero de esos deja de colgar una de las pruebas ni la salta.
(c) lo que se sirve sin haberlo medido (`sin_medir`) solo encoge.
(d) los controles: cada cosa que las pruebas dicen vigilar, plantada en una respuesta, sale.
"""

from __future__ import annotations

import copy
import importlib
import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from rutas_banco import (
    FORMAS,
    RAIZ,
    A,
    Caso,
    _junta,
    casos,
    difiere,
    forma,
    juzga_con_dato,
    juzga_invalido,
    juzga_vacia,
)

import app.api as api

sys.path.insert(0, str(RAIZ / "tools"))
from contrato_rutas import rutas_montadas  # noqa: E402

FICHEROS = sorted(p.stem for p in Path(__file__).parent.glob("test_ruta_a_ruta_*.py"))
TOPE_SIN_MEDIR = 123  # campos servidos sin medir, sumadas las rutas. SOLO BAJA: al arreglar uno se quita y se baja aqui


def montadas(app: FastAPI) -> set[str]:
    """Cada ruta con el nombre de su CASO; una que no es GET lleva delante su metodo."""
    fuera = set()
    for camino, ruta in rutas_montadas(app):
        corta = camino.removeprefix(A)
        fuera |= {corta if m == "GET" else f"{m} {corta}" for m in (getattr(ruta, "methods", None) or {"GET"}) - {"HEAD"}}
    return fuera


def con_prueba() -> set[str]:
    return set(casos()) | set(importlib.import_module("test_ruta_a_ruta_vivo").VIVAS)


# ------------------------------------------------------------------------------------------------------------- (a)
def test_a_cada_ruta_montada_tiene_su_prueba():
    hay, con = montadas(api.app), con_prueba()
    assert hay - con == set(), "rutas sin prueba: anade su Caso al test_ruta_a_ruta_ de su fichero"
    assert con - hay == set(), "pruebas de rutas que la app ya no monta"
    assert len(hay) >= 107


def test_a_una_ruta_nueva_sin_prueba_cae():
    nueva = FastAPI(openapi_url=None)
    nueva.include_router(api.app.router)

    @nueva.get(A + "nueva")
    async def _nueva() -> dict[str, str]:
        return {}

    @nueva.post(A + "ohlcv")  # el camino es viejo; el metodo, no
    async def _por_post() -> dict[str, str]:
        return {}

    @nueva.websocket(A + "nuevo/vivo")
    async def _vivo(ws) -> None:
        return None

    assert montadas(nueva) - con_prueba() == {"nueva", "POST ohlcv", "nuevo/vivo"}


# ------------------------------------------------------------------------------------------------------------- (b)
@pytest.mark.parametrize("fichero", [f for f in FICHEROS if f != "test_ruta_a_ruta_vivo"])
def test_b_cada_fichero_cuelga_sus_pruebas(fichero):
    modulo = importlib.import_module(fichero)
    esperan = {"test_con_dato": set(modulo.CASOS), "test_base_vacia": set(modulo.CASOS),
               "test_invalido": {r for r, c in modulo.CASOS.items() if c.malo}}
    for nombre, rutas in esperan.items():
        marcas = {m.name: m for m in getattr(getattr(modulo, nombre), "pytestmark", [])}
        assert set(marcas) == ({"parametrize"} if rutas else set()), (nombre, sorted(marcas))
        assert (set(marcas["parametrize"].args[1]) if rutas else set()) == rutas, nombre
    assert callable(modulo.test_corte) and not hasattr(modulo, "pytestmark")


def test_b_solo_una_ruta_sin_parametros_va_sin_invalido():
    con_parametros = {c.removeprefix(A) for c, r in rutas_montadas(api.app)
                      if hasattr(r, "dependant") and r.dependant.query_params}
    assert {r for r, c in casos().items() if not c.malo} & con_parametros == set()


def test_b_las_formas_escritas_son_las_de_los_casos():
    assert set(json.loads(FORMAS.read_text(encoding="utf-8"))) == set(casos())


# ------------------------------------------------------------------------------------------------------------- (c)
def test_c_lo_servido_sin_medir_solo_encoge():
    cuenta = {(r, campo): causa for r, c in casos().items() for campo, causa in c.sin_medir.items()}
    assert len(cuenta) == TOPE_SIN_MEDIR, "solo puede bajar"
    assert all(causa.startswith("app/") and len(causa) > 30 for causa in cuenta.values())


# ------------------------------------------------------------------------------------------------------------- (d)
DATO = {"symbol": "BTC", "sesgo": "alcista", "filas": [{"ts": "2026-12-16T15:00:00Z", "px": 1.5, "oi": None}, {"ts": "x", "px": 2, "oi": 3}]}
VACIA = {"symbol": "BTC", "sesgo": None, "filas": [], "tope": 100, "n": 0}
CASO = Caso({"symbol": "BTC"}, malo={"symbol": "NADA"})


def r(cuerpo, estado=200):
    return {"estado": estado, "cuerpo": cuerpo}


def con(cuerpo, **cambios):
    return {**copy.deepcopy(cuerpo), **cambios}


@pytest.mark.parametrize(("dato", "dice"), [
    (r({"detail": "boom"}, 500), "da 500"),
    (r(VACIA), "contesta lo mismo que sin el"),
    (r(con(DATO, sesgo=None)), "sesgo: era texto, es null"),
    (r(con(DATO, symbol=1)), "symbol: era texto, es num"),
    (r({k: v for k, v in DATO.items() if k != "sesgo"}), "sesgo: falta"),
    (r(con(DATO, nueva=1)), "nueva: clave nueva"),
    (r(con(DATO, filas=[])), "filas: era un objeto, es []"),
    (r(con(DATO, filas=[{"ts": "x", "px": 1}])), "filas.[].oi: falta"),
    (r(con(DATO, filas=[{"ts": "x", "px": None, "oi": 1}])), "filas.[].px: era num, es null"),
    (r(con(DATO, filas=[*DATO["filas"], {"ts": "x", "px": 1}])), "filas.[].oi: no sale siempre"),
])
def test_d_con_dato(dato, dice):
    escrita = _junta(forma(DATO))
    assert juzga_con_dato("x", CASO, r(DATO), r(VACIA), escrita) == []
    assert any(dice in linea for linea in juzga_con_dato("x", CASO, dato, r(VACIA), escrita))


def test_d_una_ruta_que_no_lee_dato_lo_dice():
    fija = Caso(no_lee_dato="constantes")
    assert juzga_con_dato("x", fija, r(DATO), r(DATO), _junta(forma(DATO))) == []
    assert "ya lee dato: quita no_lee_dato" in juzga_con_dato("x", fija, r(DATO), r(VACIA), _junta(forma(DATO)))


@pytest.mark.parametrize(("vacia", "dice"), [
    (r({"error": "x"}, 500), "sin una fila da 500"),
    (r({"detail": "No data"}, 404), "sin una fila da 404"),
    (r(con(VACIA, n=1)), "n: era 0, es 1"),  # una unidad mas
    (r(con(VACIA, tope=0)), "tope: era 100, es 0"),
    (r(con(VACIA, sesgo=0)), "sesgo: era null, es 0"),  # la cifra que falta, servida como 0
    (r(con(VACIA, sesgo=0.0)), "sesgo: era null, es 0.0"),
    (r(con(VACIA, cambio_pct=0)), "cambio_pct: clave nueva (0)"),
    (r(con(VACIA, filas=[{"px": 0}])), "filas: era [], es un objeto"),
    (r(con(VACIA, sesgo="neutral")), "sesgo: dice «neutral» sin una fila medida"),
    (r(con(VACIA, symbol="Long")), "symbol: dice «Long» sin una fila medida"),
])
def test_d_base_vacia(vacia, dice):
    escrita = _junta(forma(VACIA, cifras=True))
    assert juzga_vacia("x", CASO, r(VACIA), escrita) == []
    assert any(dice in linea for linea in juzga_vacia("x", CASO, vacia, escrita))


def test_d_lo_que_esta_mal_se_declara_y_al_arreglarse_se_quita():
    mal = con(VACIA, marcos={"1h": {"sesgo": "neutral"}, "4h": {"sesgo": "neutral"}}, filas=[{"delta": 0.0}])
    bien = con(VACIA, marcos={"1h": {"sesgo": "sin_datos"}, "4h": {"sesgo": "sin_datos"}}, filas=[{"delta": None}])
    caso = Caso(sin_medir={"marcos.*.sesgo": "app/x.py", "filas[].delta": "app/x.py"})
    assert juzga_vacia("x", caso, r(mal), _junta(forma(mal, cifras=True))) == []
    assert len(juzga_vacia("x", Caso(), r(mal), _junta(forma(mal, cifras=True)))) == 2
    assert juzga_vacia("x", caso, r(bien), _junta(forma(bien, cifras=True))) == [
        "sin_medir[marcos.*.sesgo]: ya no sale; quitalo", "sin_medir[filas[].delta]: ya no sale; quitalo"]
    assert juzga_vacia("x", Caso({"direction": "long"}), r({"lado": "Long"}), {"lado": "texto"}) == []  # repite lo pedido


@pytest.mark.parametrize(("respuesta", "falla"), [
    (r({"detail": "Unknown symbol"}, 422), False), (r({"error": "Invalid parameters", "faltan": ["symbol"]}, 422), False),
    (r({"detail": "x"}, 404), True), (r({"detail": "x"}, 500), True), (r({"filas": []}, 200), True),
    (r({"detail": ""}, 422), True), (r({"detail": "x", "filas": [1]}, 422), True)])
def test_d_invalido(respuesta, falla):
    assert bool(juzga_invalido(CASO, respuesta)) == falla


def test_d_la_forma_de_un_objeto_que_a_veces_falta():
    """Las filas con y sin el bloque se unen: null se admite en unas, pero un tipo que nadie escribio no."""
    escrita = forma([{"b": {"x": 1}}, {"b": None}])
    assert difiere(escrita, forma([{"b": None}])) == difiere(escrita, forma([{"b": {"x": 2}}])) == []
    assert difiere(escrita, forma([{"b": {"x": 1}}, {"b": 0}])) == ["[].b: a veces es ['num']"]
    assert difiere(forma([{"b": {"x": 1}}]), forma([{"b": {"x": 1}}, {"b": None}])) == ["[].b: a veces es ['null']"]
