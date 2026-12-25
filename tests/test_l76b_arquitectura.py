"""MED-6 item 13 · el catalogo del generador lee los ALTER que van dentro de esquema_ddl($ddl$...$ddl$).

La falta que escaparia: un patron tan ancho que tome columnas de un comentario o de un DROP. El arbitro es Postgres: lo que
el generador dice de cada tabla de sql/schema.sql tiene que ser lo que la base tiene tras aplicarlo."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import re

import asyncpg
import pytest
from banco_checks import ROOT

LAS_31 = {"daily_session_agg": 23, "futures_trades_agg": 2, "futures_trades_realtime": 1, "orderbook_snapshot": 2,
          "spot_trades_agg": 2, "spot_trades_realtime": 1}
# Las que han entrado despues con el mismo prefijo, una por tabla: REV-4 y CAB-2 (CAP6-N11).
DESPUES = {"daily_session_agg": "inst_2v_minutes", "orderflow_orden_hecha": "falta"}


@pytest.fixture(scope="module")
def generador():
    ruta = str(ROOT / "harness/bin/arquitectura")
    spec = importlib.util.spec_from_loader("arquitectura_l76b", importlib.machinery.SourceFileLoader("arquitectura_l76b", ruta))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _catalogo(generador, tmp_path, sql: str) -> dict:
    (tmp_path / "sql").mkdir(exist_ok=True)
    (tmp_path / "sql/schema.sql").write_text(sql, encoding="utf-8")
    return {t: v["columnas"] for t, v in generador.lee_catalogo(tmp_path)["tablas"].items()}


TABLA = "CREATE TABLE IF NOT EXISTS t (\n  a int,\n  b int\n);\n"


@pytest.mark.parametrize("orden", [
    "SELECT esquema_ddl($ddl$ALTER TABLE t ADD COLUMN IF NOT EXISTS c int$ddl$);",
    "SELECT esquema_ddl($ddl$ALTER TABLE t\n  ADD COLUMN IF NOT EXISTS c int CHECK (c > 0)$ddl$);",
    "SELECT esquema_ddl( $ddl$\nALTER TABLE t ADD COLUMN c int$ddl$, 'otra');",
    "ALTER TABLE t ADD COLUMN IF NOT EXISTS c int;",
])
def test_las_dos_formas_de_anadir_una_columna_entran(generador, tmp_path, orden):
    assert _catalogo(generador, tmp_path, TABLA + orden + "\n") == {"t": ["a", "b", "c"]}


@pytest.mark.parametrize("texto", [
    "-- SELECT esquema_ddl($ddl$ALTER TABLE t ADD COLUMN IF NOT EXISTS c int$ddl$);",
    "/* de antes:\nSELECT esquema_ddl($ddl$ALTER TABLE t ADD COLUMN IF NOT EXISTS c int$ddl$);\n*/",
    "SELECT esquema_ddl($ddl$ALTER TABLE t DROP COLUMN IF EXISTS c$ddl$);",
    "SELECT esquema_ddl($ddl$ALTER TABLE t DROP CONSTRAINT IF EXISTS c$ddl$);",
    "SELECT esquema_ddl($ddl$ALTER TABLE t ADD CONSTRAINT c CHECK (a > 0)$ddl$);",
    "SELECT esquema_ddl($ddl$ALTER TABLE t ALTER COLUMN c SET NOT NULL$ddl$);",
    "COMMENT ON TABLE t IS 'se le quito con ALTER TABLE t ADD COLUMN c int';",
    "SELECT otra_cosa($ddl$ALTER TABLE t ADD COLUMN c int$ddl$);",
    "SELECT esquema_ddl($ddl$ALTER TABLE otra ADD COLUMN c int$ddl$);",
])
def test_ni_un_comentario_ni_un_drop_ni_otra_orden_ponen_columnas(generador, tmp_path, texto):
    assert _catalogo(generador, tmp_path, TABLA + texto + "\n") == {"t": ["a", "b"]}


def test_una_columna_repetida_entra_una_vez(generador, tmp_path):
    dos = "SELECT esquema_ddl($ddl$ALTER TABLE t ADD COLUMN IF NOT EXISTS b int$ddl$);\n" * 2
    assert _catalogo(generador, tmp_path, TABLA + dos) == {"t": ["a", "b"]}


def test_son_31_columnas_de_6_tablas(generador, monkeypatch):
    """Con el patron de antes y con el de ahora sobre el sql/schema.sql del arbol: lo que entra es eso y nada mas."""
    ahora = generador.lee_catalogo(ROOT)["tablas"]
    prefijo = r"(?:SELECT\s+esquema_ddl\(\s*\$ddl\$\s*)?"
    assert generador.RE_ALTER_ADD.pattern.count(prefijo) == 1
    monkeypatch.setattr(generador, "RE_ALTER_ADD", re.compile(generador.RE_ALTER_ADD.pattern.replace(prefijo, ""),
                                                              generador.RE_ALTER_ADD.flags))
    antes = generador.lee_catalogo(ROOT)["tablas"]
    nuevas = {t: len(v["columnas"]) - len(antes[t]["columnas"]) for t, v in ahora.items()
              if v["columnas"] != antes[t]["columnas"]}
    assert sum(LAS_31.values()) == 31 and all(c in ahora[t]["columnas"] for t, c in DESPUES.items())
    assert ahora.keys() == antes.keys() and nuevas == {t: LAS_31.get(t, 0) + (t in DESPUES) for t in LAS_31 | DESPUES}


async def test_el_catalogo_es_el_de_postgres(generador):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    con = await asyncpg.connect(dsn)
    try:
        filas = await con.fetch("SELECT table_name t, column_name c FROM information_schema.columns WHERE table_schema='public'")
    finally:
        await con.close()
    base: dict = {}
    for f in filas:
        base.setdefault(f["t"], set()).add(f["c"])
    catalogo = generador.lee_catalogo(ROOT)["tablas"]
    assert len(catalogo) > 60
    inventadas = {t: sorted(set(v["columnas"]) - base[t]) for t, v in catalogo.items() if t in base
                  and set(v["columnas"]) - base[t]}
    faltan = {t: sorted(base[t] - set(v["columnas"])) for t, v in catalogo.items() if t in base and base[t] - set(v["columnas"])}
    assert inventadas == {} and faltan == {}
