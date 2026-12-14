"""COMPARADOR DE RESPUESTAS (fase 2, PR 24 · T16a): la red de PR 25-27, que mueven las rutas de app/api.py.

Levanta la app de DOS arboles (p. ej. un worktree de main y el de la rama), cada uno en su proceso,
contra la MISMA base y con el MISMO reloj plantado; pide todas las GET del contrato
(tests/contrato_rutas.json) con parametros de muestra, mas las URL de --urls (p. ej. las 22 de K31);
reserializa (claves ordenadas, flotantes a 10 cifras) y lista las diferencias por ruta y campo.

    python tools/compara_rutas.py ARBOL_A ARBOL_B --dsn postgresql:///base?host=/var/run/postgresql \
        [--reloj 2026-12-10T12:00:00+00:00] [--urls harness/estado/k31-fixtures/_urls.json]

rc 0: ninguna diferencia; rc 1: alguna; rc 2: no se pudo comparar. Orden A, B, A: lo que cambia entre
las dos corridas de A no depende del codigo y sale como INESTABLE (dicho, con su campo, y fuera del
veredicto). Las rutas que no se pueden comparar estan en EXCLUIDAS, con su motivo.

EL RELOJ (sin tocar app/): en el proceso de cada arbol, `time.time` y el `datetime` de cada modulo de
app/ devuelven el instante plantado; en la base, `now()` y `clock_timestamp()` de un esquema propio
van delante de pg_catalog en el search_path de ESA base (ALTER DATABASE), y se quitan al acabar. Por
eso la base es desechable: una de prueba o una COPIA del espejo, nunca la viva. `time.monotonic` no se
planta (solo mide caducidades de caches dentro de un proceso, que arranca vacio).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from contrato_rutas import FICHERO as CONTRATO  # noqa: E402

RELOJ = "2026-12-10T12:00:00+00:00"
TOKEN = "compara-rutas"  # token de prueba del proceso hijo; no es el de ninguna maquina
ESQUEMA_RELOJ = "reloj_compara"
EXCLUIDAS = {
    "GET /api/stream": "SSE sin fin: no hay cuerpo que comparar",
    "WS /api/libro/vivo": "websocket: no es una GET",
    "GET /metrics": "contadores y tiempos del proceso, distintos en cada proceso",
    "OTRA /static": "ficheros de static/: los compara el diff del arbol",
}
# Valor de muestra de los parametros OBLIGATORIOS; los opcionales van con su defecto.
MUESTRA = {"symbol": "BTCUSDT_PERP.A", "level": "50000", "low": "40000", "high": "60000",
           "desde": "2026-12-09T00:00:00Z"}
# Las de orderflow y libro piden el activo (app/orderflow_lectura.py, ACTIVOS), no el simbolo.
MUESTRA_ACTIVO = ("/api/orderflow/", "/api/libro/")
MUESTRA_VENTANA = {"desde": "2026-12-10T10:00:00Z", "hasta": "2026-12-10T11:00:00Z"}  # una vela de hora, 60 min
# Dependen del fichero en disco del arbol (mtime) o del instante de la peticion, no del codigo.
CABECERAS_FUERA = {"date", "etag", "last-modified", "content-length"}
TOPE_POR_RUTA = 20


def urls_del_contrato(contrato: dict) -> tuple[list[str], dict[str, str]]:
    urls, excluidas = [], {}
    for clave, ruta in sorted(contrato.items()):
        if clave in EXCLUIDAS:
            excluidas[clave] = EXCLUIDAS[clave]
            continue
        metodo, camino = clave.split(" ", 1)
        if metodo != "GET":
            excluidas[clave] = f"metodo {metodo}: solo se piden GET"
            continue
        obligatorios = [p["nombre"] for p in ruta["parametros"] if p["obligatorio"]]
        sin = [n for n in obligatorios if n not in MUESTRA]
        if sin:
            raise SystemExit(f"{clave}: parametro obligatorio sin muestra en MUESTRA: {sin}")
        muestra = MUESTRA
        if camino.startswith(MUESTRA_ACTIVO):  # y su ventana, opcional en la firma, la exige el cuerpo
            muestra = {**MUESTRA, **MUESTRA_VENTANA, "symbol": "BTC"}
            obligatorios += [p["nombre"] for p in ruta["parametros"] if p["nombre"] in MUESTRA_VENTANA]
        q = urllib.parse.urlencode({n: muestra[n] for n in obligatorios})
        urls.append(camino + (f"?{q}" if q else ""))
    return urls, excluidas


def normaliza(v: Any) -> Any:
    if isinstance(v, float):
        return v if math.isnan(v) or math.isinf(v) else float(f"{v:.10g}")
    if isinstance(v, dict):
        return {str(k): normaliza(x) for k, x in v.items()}
    if isinstance(v, list):
        return [normaliza(x) for x in v]
    return v


def _cuerpo(respuesta) -> Any:
    if "json" in respuesta.headers.get("content-type", ""):
        try:
            return normaliza(json.loads(respuesta.content))
        except ValueError:
            pass
    return {"bytes": len(respuesta.content), "sha256": hashlib.sha256(respuesta.content).hexdigest()}


# ----------------------------------------------------------------- el proceso de UN arbol (--sirve)

def _planta_datetime(instante: datetime) -> None:
    import datetime as _dt

    class _Tipo(type):  # isinstance(<datetime de asyncpg>, datetime) tiene que seguir siendo True
        def __instancecheck__(cls, valor):
            return isinstance(valor, _dt.datetime)

        def __subclasscheck__(cls, otra):
            return issubclass(otra, _dt.datetime)

    class Reloj(_dt.datetime, metaclass=_Tipo):
        @classmethod
        def now(cls, tz=None):
            return instante.astimezone(tz) if tz else instante.replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return instante.replace(tzinfo=None)

    for nombre, modulo in list(sys.modules.items()):
        if (nombre == "app" or nombre.startswith("app.")) and getattr(modulo, "datetime", None) is _dt.datetime:
            modulo.datetime = Reloj


def _sirve(arbol: Path, reloj: str, urls: list[str]) -> dict[str, Any]:
    instante = datetime.fromisoformat(reloj)
    time.time = lambda: instante.timestamp()
    os.chdir(arbol)  # Settings lee el .env del cwd: el del arbol, que no lo tiene
    sys.path.insert(0, str(arbol))
    from fastapi.testclient import TestClient

    import app.api as api

    if not Path(api.__file__).resolve().is_relative_to(arbol.resolve()):
        raise SystemExit(f"app.api se importo de {api.__file__}, no de {arbol}")
    _planta_datetime(instante)
    salida: dict[str, Any] = {}
    with TestClient(api.app, base_url="http://127.0.0.1", raise_server_exceptions=False) as cliente:
        for url in urls:
            for _ in range(2):  # un modulo de app/ que se importa DURANTE la peticion trae su datetime sin plantar
                antes = len(sys.modules)
                r = cliente.get(url, headers={"x-internal-token": TOKEN})
                if len(sys.modules) == antes:
                    break
                _planta_datetime(instante)
            salida[url] = {"estado": r.status_code, "cuerpo": _cuerpo(r),
                           "cabeceras": {k: v for k, v in sorted(r.headers.items()) if k not in CABECERAS_FUERA}}
    return salida


def _entorno(dsn: str) -> dict[str, str]:
    p = urllib.parse.urlsplit(dsn)
    q = dict(urllib.parse.parse_qsl(p.query))
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("PG_", "API_INTERNAL_"))}
    entorno.update({
        "PG_HOST": q.get("host") or p.hostname or "127.0.0.1", "PG_PORT": str(q.get("port") or p.port or 5432),
        "PG_DB": p.path.lstrip("/"), "PG_USER": urllib.parse.unquote(p.username or ""),
        "PG_PASSWORD": urllib.parse.unquote(p.password or ""), "PG_POOL_MIN": "1", "PG_POOL_MAX": "4",
        "API_INTERNAL_TOKEN": TOKEN, "API_INTERNAL_ALLOWED_CIDRS": "", "TRUSTED_HOSTS": "127.0.0.1",
    })
    return entorno


def corre(arbol: Path, dsn: str, reloj: str, urls: list[str]) -> dict[str, Any]:
    """Las respuestas de un arbol, en su propio proceso (el reloj plantado en la base lo pone `reloj_plantado`)."""
    arbol = arbol.resolve()
    with tempfile.TemporaryDirectory(prefix="compara-rutas-") as d:
        salida = Path(d) / "respuestas.json"  # en un fichero: la app tambien escribe en stdout
        r = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--sirve", str(arbol), "--reloj", reloj,
             "--salida", str(salida)],
            input=json.dumps(urls), capture_output=True, text=True, env=_entorno(dsn), cwd=arbol, timeout=1800,
        )
        if r.returncode != 0:
            raise RuntimeError(f"el arbol {arbol} no sirvio (rc {r.returncode}): {r.stderr[-2000:]}")
        return json.loads(salida.read_text(encoding="utf-8"))


# ----------------------------------------------------------------- el reloj de la base

async def _reloj_base(dsn: str, reloj: str | None) -> None:
    import asyncpg

    c = await asyncpg.connect(dsn)
    try:
        base = await c.fetchval("SELECT current_database()")
        ident = '"' + base.replace('"', '""') + '"'
        if reloj is None:
            await c.execute(f"ALTER DATABASE {ident} RESET search_path")
            await c.execute(f"DROP SCHEMA IF EXISTS {ESQUEMA_RELOJ} CASCADE")
            return
        previo = await c.fetchval(
            "SELECT array_to_string(setconfig, ',') FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase"
            " WHERE d.datname = current_database() AND s.setrole = 0")
        if previo and "search_path" in previo:
            raise SystemExit(f"la base {base} ya tiene un search_path propio ({previo}): no se pisa")
        literal = "'" + datetime.fromisoformat(reloj).isoformat() + "'"
        await c.execute(f"CREATE SCHEMA IF NOT EXISTS {ESQUEMA_RELOJ}")
        for funcion in ("now", "clock_timestamp", "statement_timestamp", "transaction_timestamp"):
            await c.execute(f"CREATE OR REPLACE FUNCTION {ESQUEMA_RELOJ}.{funcion}() RETURNS timestamptz"
                            f" LANGUAGE sql STABLE AS $$ SELECT timestamptz {literal} $$")
        await c.execute(f"ALTER DATABASE {ident} SET search_path = {ESQUEMA_RELOJ}, pg_catalog, \"$user\", public")
    finally:
        await c.close()


class reloj_plantado:  # noqa: N801 - se usa como `with reloj_plantado(dsn, reloj):`
    def __init__(self, dsn: str, reloj: str):
        self.dsn, self.reloj = dsn, reloj

    def __enter__(self):
        asyncio.run(_reloj_base(self.dsn, self.reloj))
        return self

    def __exit__(self, *_):
        asyncio.run(_reloj_base(self.dsn, None))


# ----------------------------------------------------------------- la comparacion

def _campos(a: Any, b: Any, camino: str, salida: list[str]) -> None:
    if type(a) is not type(b):
        salida.append(f"{camino}: {json.dumps(a, sort_keys=True)[:120]} -> {json.dumps(b, sort_keys=True)[:120]}")
    elif isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in b:
                salida.append(f"{camino}.{k}: falta en B")
            elif k not in a:
                salida.append(f"{camino}.{k}: sobra en B")
            else:
                _campos(a[k], b[k], f"{camino}.{k}", salida)
    elif isinstance(a, list):
        if len(a) != len(b):
            salida.append(f"{camino}: longitud {len(a)} -> {len(b)}")
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            _campos(x, y, f"{camino}[{i}]", salida)
    elif a != b:
        salida.append(f"{camino}: {json.dumps(a)[:120]} -> {json.dumps(b)[:120]}")


def diferencias(a: dict[str, Any], b: dict[str, Any]) -> dict[str, list[str]]:
    """Por URL, los campos que difieren (estado, cabeceras.<h>, cuerpo.<camino>)."""
    salida = {}
    for url in sorted(set(a) | set(b)):
        lineas: list[str] = []
        if url not in a or url not in b:
            lineas.append("falta en " + ("A" if url not in a else "B"))
        else:
            for parte in ("estado", "cabeceras", "cuerpo"):
                _campos(a[url][parte], b[url][parte], parte, lineas)
        if lineas:
            salida[url] = lineas
    return salida


def _imprime(titulo: str, difs: dict[str, list[str]]) -> None:
    for url, lineas in difs.items():
        print(f"{titulo} {url}")
        for linea in lineas[:TOPE_POR_RUTA]:
            print(f"    {linea}")
        if len(lineas) > TOPE_POR_RUTA:
            print(f"    ... y {len(lineas) - TOPE_POR_RUTA} campos mas")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("arboles", nargs="*", type=Path)
    p.add_argument("--dsn", default=os.environ.get("TEST_DATABASE_URL"))
    p.add_argument("--reloj", default=RELOJ)
    p.add_argument("--urls", type=Path, help="JSON con una lista de URL de mas (p. ej. las de K31)")
    p.add_argument("--sirve", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--salida", type=Path, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.sirve:
        respuestas = _sirve(a.sirve, a.reloj, json.loads(sys.stdin.read()))
        a.salida.write_text(json.dumps(respuestas, sort_keys=True), encoding="utf-8")
        return 0
    if len(a.arboles) != 2 or not a.dsn:
        p.error("hacen falta dos arboles y --dsn (o TEST_DATABASE_URL)")
    urls, excluidas = urls_del_contrato(json.loads(CONTRATO.read_text(encoding="utf-8")))
    if a.urls:
        urls += [u for u in json.loads(a.urls.read_text(encoding="utf-8")) if u not in urls]
    t0 = time.monotonic()
    with reloj_plantado(a.dsn, a.reloj):
        ra = corre(a.arboles[0], a.dsn, a.reloj, urls)
        rb = corre(a.arboles[1], a.dsn, a.reloj, urls)
        ra2 = corre(a.arboles[0], a.dsn, a.reloj, urls)
    inestables = diferencias(ra, ra2)
    difs = {u: v for u, v in diferencias(ra, rb).items() if u not in inestables}
    for clave, motivo in sorted(excluidas.items()):
        print(f"EXCLUIDA {clave}: {motivo}")
    _imprime("INESTABLE (cambia entre dos corridas de A; fuera del veredicto)", inestables)
    _imprime("DIFERENCIA", difs)
    estados = Counter(v["estado"] for v in ra.values())
    print(f"{len(urls)} URL pedidas, {len(urls) - len(inestables)} comparadas, {len(inestables)} inestables,"
          f" {len(excluidas)} rutas excluidas, {len(difs)} con diferencias; estados de A {dict(sorted(estados.items()))};"
          f" {time.monotonic() - t0:.0f} s")
    return 1 if difs else 0


if __name__ == "__main__":
    raise SystemExit(main())
