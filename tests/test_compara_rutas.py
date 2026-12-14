"""COMPARADOR DE RESPUESTAS (fase 2, PR 24 · T16a): este arbol contra si mismo da 0 diferencias; contra
un arbol plantado que cambia UN campo de UNA ruta, la caza con ruta y campo.

Base propia del modulo (sql/schema.sql en una base nueva), porque el comparador planta el reloj de la
base con ALTER DATABASE y la app escribe al arrancar.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402
from conftest import _borra, _con_base  # noqa: E402
from test_contrato_rutas import _arbol_plantado  # noqa: E402

CAMPO = '"default": {"purpose": "operativa diaria",'  # GET /api/ai/profiles, app/api.py


@pytest.fixture(scope="module")
def dsn():
    origen = os.environ.get("TEST_DATABASE_URL")
    if not origen:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"compara_rutas_{uuid.uuid4().hex[:10]}"

    async def crea():
        adm = await asyncpg.connect(origen)
        try:
            await adm.execute(f"CREATE DATABASE {nombre} TEMPLATE template0")
        finally:
            await adm.close()
        c = await asyncpg.connect(_con_base(origen, nombre))
        try:
            await c.execute((RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8"))
        finally:
            await c.close()

    asyncio.run(crea())
    try:
        yield _con_base(origen, nombre)
    finally:
        asyncio.run(_borra(origen, nombre))


def test_el_arbol_contra_si_mismo_y_contra_un_campo_plantado(dsn, tmp_path, capsys):
    plantado = _arbol_plantado(tmp_path, CAMPO, CAMPO.replace("operativa diaria", "operativa plantada"))
    assert cr.main([str(RAIZ), str(RAIZ), "--dsn", dsn]) == 0
    salida = capsys.readouterr().out
    resumen = salida.strip().splitlines()[-1]
    n = len(cr.urls_del_contrato(json.loads(cr.CONTRATO.read_text(encoding="utf-8")))[0])
    assert n >= 95, n
    assert resumen.startswith(f"{n} URL pedidas, {n} comparadas, 0 inestables, {len(cr.EXCLUIDAS)} rutas excluidas,"
                              " 0 con diferencias;"), salida
    estados = ast.literal_eval(resumen.split("estados de A ")[1].split(";")[0])
    # la base vacia no tumba las rutas: comparar 500 contra 500 no probaria nada
    assert not any(e >= 500 for e in estados) and estados[200] >= n - 2, resumen
    assert sum(linea.startswith("EXCLUIDA ") for linea in salida.splitlines()) == len(cr.EXCLUIDAS)

    assert cr.main([str(RAIZ), str(plantado), "--dsn", dsn]) == 1
    salida = capsys.readouterr().out
    assert ("DIFERENCIA /api/ai/profiles\n"
            "    cuerpo.profiles.default.purpose: \"operativa diaria\" -> \"operativa plantada\"\n") in salida, salida
    assert ", 1 con diferencias;" in salida.splitlines()[-1], salida
    assert sum(linea.startswith("DIFERENCIA ") for linea in salida.splitlines()) == 1, salida


def test_el_reloj_de_la_base_se_planta_y_se_quita(dsn):
    async def ahora():
        c = await asyncpg.connect(dsn)
        try:
            return await c.fetchval("SELECT now() = clock_timestamp() AND now() = timestamptz '2026-12-10 12:00 UTC'")
        finally:
            await c.close()

    with cr.reloj_plantado(dsn, cr.RELOJ):
        assert asyncio.run(ahora()) is True
    assert asyncio.run(ahora()) is False


def test_las_diferencias_nombran_ruta_y_campo():
    a = {"/x": {"estado": 200, "cabeceras": {"cache-control": "no-store"}, "cuerpo": {"v": [1.0, 2.0], "k": 1}}}
    b = {"/x": {"estado": 200, "cabeceras": {"cache-control": "no-cache"}, "cuerpo": {"v": [1.0, 2.5], "j": 1}}}
    assert cr.diferencias(a, b) == {"/x": [
        'cabeceras.cache-control: "no-store" -> "no-cache"', "cuerpo.j: sobra en B", "cuerpo.k: falta en B",
        "cuerpo.v[1]: 2.0 -> 2.5"]}
    assert cr.normaliza(0.1 + 0.2) == cr.normaliza(0.3)
