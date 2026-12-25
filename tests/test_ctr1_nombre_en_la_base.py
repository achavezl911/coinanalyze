"""Toda conexion que se abre contra la base de produccion dice quien es (CTR1-N1).

La noche del 2026-12-25 K77 salio rojo («1 de 16 conexiones agrupadas con application_name VACIO») sin que el pool hubiera perdido nada: era la de
`coin-op repone-cinta`, que estaba escribiendo a esa hora sin decir su nombre. Un control que se pone rojo por una reparacion no sirve para la puerta."""
from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
# Las que no dicen el nombre en la propia llamada, y por que no hace falta.
EXENTAS = {
    "app/entradas/servicio.py": "lo trae _conexion_kw, que la prueba de abajo mira",
    "tools/archivo/prepara_reparacion.py": "abre una base de trabajo suya que borra al acabar: nunca la de 140",
}


def sin_nombre(texto: str) -> list[int]:
    """Las lineas donde se abre una conexion de asyncpg sin application_name en la propia llamada."""
    malas = []
    for n in ast.walk(ast.parse(texto)):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in {"connect", "create_pool", "abre"}
                and isinstance(n.func.value, ast.Name) and n.func.value.id in {"asyncpg", "conexiones"}
                and not any(isinstance(x, ast.Constant) and x.value == "application_name" for x in ast.walk(n))):
            malas.append(n.lineno)
    return malas


def test_ninguna_conexion_sin_nombre():
    malas, vistas = [], 0
    for carpeta in ("app", "scripts", "tools/archivo"):
        for f in sorted((RAIZ / carpeta).rglob("*.py")):
            texto, rel = f.read_text(encoding="utf-8"), f.relative_to(RAIZ).as_posix()
            vistas += "asyncpg.connect(" in texto or "conexiones.abre(" in texto
            if rel not in EXENTAS:
                malas += [f"{rel}:{n}" for n in sin_nombre(texto)]
    assert vistas > 15, "la busqueda no ha mirado nada"
    assert not malas, malas


def test_la_busqueda_distingue():
    assert sin_nombre("async def f():\n    return await asyncpg.connect(dsn, server_settings={'timezone': 'UTC'})\n") == [2]
    assert sin_nombre("async def f():\n    return await asyncpg.connect(dsn, server_settings={'application_name': 'x'})\n") == []


def test_las_exentas_siguen_haciendo_falta():
    for rel in EXENTAS:
        assert sin_nombre((RAIZ / rel).read_text(encoding="utf-8")), f"{rel} ya dice su nombre: fuera de EXENTAS"


def test_la_de_entradas_lo_trae_en_su_configuracion():
    from types import SimpleNamespace

    from app.entradas import servicio

    assert servicio._conexion_kw(SimpleNamespace(pg_dsn="x"))["server_settings"]["application_name"] == "coinalyze-entradas"


@pytest.mark.asyncio
@pytest.mark.parametrize("guion", ["orderflow_repone", "spot_repone", "repone_velas"])
async def test_la_base_ve_el_nombre_del_guion(guion, monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("requiere TEST_DATABASE_URL")
    from scripts import orderflow_repone as R

    monkeypatch.setattr(sys, "argv", [f"/opt/coinalyze/current/scripts/{guion}.py", "--desde", "2026-12-24"])
    async with R._conexion(dsn) as conn:
        fila = await conn.fetchrow("SELECT application_name, current_setting('TimeZone') AS zona FROM pg_stat_activity WHERE pid = pg_backend_pid()")
    assert dict(fila) == {"application_name": guion, "zona": "UTC"}
