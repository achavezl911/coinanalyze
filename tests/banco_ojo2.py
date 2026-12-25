"""Banco de la revision OJO-2: corre un check de harness/checks TAL CUAL (tests/banco_checks.py) con canales de mentira que
contestan con la forma de los de verdad, y bases propias `ojo2_*` cuando el que contesta es PostgreSQL."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parents[1]
for p in (RAIZ, RAIZ / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from banco_checks import arnes, corre, ejecutable  # noqa: E402,F401

# Un canal que decide por el texto de lo que se le pide: la primera regla cuyo patron este contenido manda. rc != 0 es un fallo
# como los de harness/bin/prodsql: nada por stdout, el motivo por stderr y el rc de psql.
CANAL = """#!{py}
import json, os, sys
q = " ".join(sys.argv[1:])
for patron, rc, sale in json.load(open({reglas!r})):
    if patron in q:
        (sys.stdout if rc == 0 else sys.stderr).write(sale)
        sys.exit(rc)
sys.stderr.write("canal de mentira: nadie contesta a " + q[:200] + chr(10))
sys.exit(97)
"""


def canal(tmp: Path, nombre: str, reglas: list[tuple[str, int, str]]) -> str:
    f = tmp / f"{nombre}.json"
    f.write_text(json.dumps(reglas), encoding="utf-8")
    return CANAL.format(py=sys.executable, reglas=str(f))


DIR_SOCKET = parse_qs(urlsplit(os.environ.get("TEST_DATABASE_URL", "")).query).get("host", ["/var/run/postgresql"])[0]  # el de la prueba
ADMIN = os.environ.get("OJO2_ADMIN", f"postgresql:///postgres?host={DIR_SOCKET}")


def psql(dsn: str, *sql: str) -> str:
    orden = ["psql", dsn, "-X", "-A", "-t", "-q", "-v", "ON_ERROR_STOP=1"]
    for s in sql:
        orden += ["-c", s]
    r = subprocess.run(orden, check=False, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


@contextmanager
def bases(cuantas: int = 1):
    """DSN de bases propias con el sql/schema.sql del arbol, que se borran al salir."""
    nombres = [f"ojo2_{os.getpid()}_{uuid.uuid4().hex[:6]}" for _ in range(cuantas)]
    dsn = [f"postgresql:///{n}?host={DIR_SOCKET}" for n in nombres]
    try:
        for n, d in zip(nombres, dsn, strict=True):
            psql(ADMIN, f'CREATE DATABASE "{n}"')
            subprocess.run(["psql", d, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", str(RAIZ / "sql/schema.sql")],
                           check=True, capture_output=True)
        yield dsn
    finally:
        for n in nombres:
            psql(ADMIN, f'DROP DATABASE IF EXISTS "{n}"')


# psql con los formatos de harness/bin/prodsql y espejosql, contra una base fija.
def de_verdad(dsn: str) -> str:
    return (f"#!/bin/sh\nexec psql '{dsn}' -X -A -F'|' -t -q -v ON_ERROR_STOP=1 -c \"SET TIME ZONE 'UTC'\" "
            "-c \"SET statement_timeout = '60s'\" -c \"$1\"\n")
