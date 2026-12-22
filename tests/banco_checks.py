"""Banco para correr un check de harness/checks TAL CUAL, sin 140 ni 143.

El check se copia a un directorio de la prueba con sus dos rutas fijas cambiadas -/srv/coinanalyze/harness por un arnes de
dobles y /srv/coinanalyze/repo por el arbol- y nada mas. Los dobles de bin/prodsql, bin/prod y bin/api los da la prueba:
`SQL_DE_VERDAD` lanza la consulta del check contra Postgres con los formatos y el tope de 60 s de harness/bin/prodsql.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "harness" / "checks"
SQL_DE_VERDAD = """#!/bin/sh
[ -n "${SQL_LOG:-}" ] && printf '%s\\n;;\\n' "$1" >> "$SQL_LOG"
exec psql "$BANCO_DSN" -X -A -F'|' -t -q -v ON_ERROR_STOP=1 -c "SET TIME ZONE 'UTC'" \\
  -c "SET statement_timeout = '60s'" -c "$1"
"""


def ejecutable(ruta: Path, texto: str) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    ruta.chmod(0o755)
    return ruta


def arnes(tmp: Path, prodsql: str = SQL_DE_VERDAD, prod: str = "#!/bin/sh\nexit 9\n", api: str = "#!/bin/sh\nexit 9\n",
          env: str = "") -> Path:
    h = tmp / "harness"
    for nombre, texto in (("prodsql", prodsql), ("prod", prod), ("api", api)):
        ejecutable(h / "bin" / nombre, texto)
    (h / "env").write_text(env, encoding="utf-8")
    return h


def corre(tmp: Path, check: str, *, repo: Path = ROOT, dsn: str = "", **env: str) -> tuple[int, str]:
    """(rc, salida) del check copiado. Antes hay que haber montado arnes(tmp)."""
    texto = (CHECKS / check).read_text(encoding="utf-8")
    texto = texto.replace("/srv/coinanalyze/harness", str(tmp / "harness")).replace("/srv/coinanalyze/repo", str(repo))
    texto = texto.replace(f"{repo}/.venv/bin/python", sys.executable).replace('"$REPO/.venv/bin/python"', sys.executable)
    guion = ejecutable(tmp / "checks" / check, texto)
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    r = subprocess.run(["bash", str(guion)], env={**entorno, "BANCO_DSN": dsn, "REPO": str(repo), **env}, capture_output=True, text=True,
                       timeout=240, check=False)
    return r.returncode, r.stdout + r.stderr


def arbol(tmp: Path, *carpetas: str) -> Path:
    """Un arbol aparte con copia de lo pedido, para plantar un cambio en el codigo."""
    raiz = tmp / "arbol"
    for c in carpetas:
        origen, destino = ROOT / c, raiz / c
        destino.parent.mkdir(parents=True, exist_ok=True)
        if origen.is_dir():
            shutil.copytree(origen, destino, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(origen, destino)
    return raiz


@asynccontextmanager
async def esquema(*tablas: str):
    """(conexion, dsn) de un esquema propio con esas tablas VACIAS y las columnas y los CHECK de las de public. psql y los
    checks lo ven por el search_path del dsn: nada de lo que se planta toca public."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"chk_{uuid.uuid4().hex[:12]}"
    con = await asyncpg.connect(dsn)
    try:
        await con.execute(f"CREATE SCHEMA {nombre}")
        for t in tablas:
            await con.execute(f"CREATE UNLOGGED TABLE {nombre}.{t} (LIKE public.{t} INCLUDING ALL)")
        await con.execute(f"SET search_path TO {nombre}, public")
        await con.execute("SET TIME ZONE 'UTC'")
        yield con, f"{dsn}{'&' if '?' in dsn else '?'}options=-csearch_path%3D{nombre},public"
    finally:
        await con.execute(f"DROP SCHEMA IF EXISTS {nombre} CASCADE")
        await con.close()
