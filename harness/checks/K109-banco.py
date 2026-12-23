#!/usr/bin/env python3
"""K109-banco · sirve la pagina del FOOTPRINT del ARBOL sobre una base local con celdas de produccion (campana 142).

    K109-banco.py carga <dsn>      crea en <dsn> las tablas que lee el footprint (de sql/schema.sql) y llena tres con
                                   K109-celdas.tsv.gz (celdas, cobertura y pasos de produccion bajados una vez)
    K109-banco.py sirve --puerto P --db <dsn> [--sobre DIR] [--plantado FICHERO] [--diario F]

Lo que sirve:
    /flujo                  static/flujo.html del arbol
    /static/*               static/ del arbol; si --sobre DIR trae el fichero, ese gana (asi se planta una pagina que
                            pinta mal SIN tocar el arbol)
    /api/orderflow/footprint  lo que calcula app/orderflow_lectura.py DEL ARBOL sobre <dsn>, con el `as_of` de la ruta
    /api/orderflow/{perfil,sesiones,vwap,tpo}  lo mismo para las capas y el TPO de OF-3 (campana 143)
    cualquier otra /api/*   503 «banco»
--plantado FICHERO se RELEE en cada peticion (el control cambia el escenario sin reiniciar el banco): si existe, dice
`nivel` o `va` (lo servido se tuerce DESPUES de calcularlo: «lo servido no es lo de las celdas»), `sin_pagina` (/flujo
da 404: el sujeto sin desplegar) o `sin_of3` (las rutas de OF-3 dan 404: un sujeto anterior a la campana 143).
Con la CSP de produccion (copiada de app/api.py): un <script> o un <style> en linea fallaria aqui igual que alli.
No aplica ninguna regla de K109: sirve. Lo usan K109-control.bash y las capturas de la entrega.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

REPO = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).resolve().parent / "K109-celdas.tsv.gz"
TIPOS = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
       "form-action 'none'")
# Las tablas de order-flow que lee el footprint SALEN de sql/schema.sql al cargar (K122-esquema.py: columnas, CHECK,
# clave, indices; las particionadas con una particion DEFAULT): si schema.sql cambia una columna, el banco la sigue.
# orderflow_cinta (el footprint la lee desde 56a131d), orderflow_celda_hora y orderflow_hora_hecha (OF-1b) se crean
# VACIAS: sin marca en orderflow_hora_hecha la 1h y mas se lee de los minutos (app/orderflow_lectura.py:185).
TABLAS_OF = ("orderflow_paso", "orderflow_celda", "orderflow_cobertura", "orderflow_cinta", "orderflow_celda_hora",
             "orderflow_hora_hecha", "data_gap")
# las columnas de K109-celdas.tsv.gz, en su orden (las de schema.sql que no trae, como `escrito`, van con su DEFAULT)
COLUMNAS = {"orderflow_paso": "symbol, paso",
            "orderflow_celda": "ts, venue, symbol, nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas",
            "orderflow_cobertura": "ts, venue, symbol, segundos, operaciones, tardias, fuera, reconexiones, definitivo"}


def ddl_banco() -> str:
    import importlib.util

    spec = importlib.util.spec_from_file_location("k122_esquema", Path(__file__).resolve().parent / "K122-esquema.py")
    esquema = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(esquema)
    return esquema.ddl(TABLAS_OF, REPO / "sql" / "schema.sql")


def carga(dsn: str) -> int:
    filas: dict[str, list[str]] = {"orderflow_paso": [], "orderflow_celda": [], "orderflow_cobertura": []}
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        for linea in f:
            tabla, _, resto = linea.rstrip("\n").partition("|")
            filas[tabla].append(resto)
    guion = ddl_banco() + "".join(f"COPY {t} ({COLUMNAS[t]}) FROM STDIN WITH (DELIMITER '|');\n" + "\n".join(xs)
                                  + "\n\\.\n" for t, xs in filas.items())
    r = subprocess.run(["psql", dsn, "-X", "-q", "-v", "ON_ERROR_STOP=1"], input=guion, text=True,
                       capture_output=True, timeout=300)
    if r.returncode:
        print(f"carga rc={r.returncode}: {r.stderr[:300]}", file=sys.stderr)
        return 2
    print(" · ".join(f"{t} {len(xs)}" for t, xs in filas.items()))
    return 0


# Las rutas que sirve el banco, con los parametros de cada una (los de app/api.py): el footprint (OF-2) y, desde OF-3
# (campana 143), el perfil del rango (el dinamico y el fijo), las sesiones con su compuesto, el VWAP y el TPO.
RUTAS = {"/api/orderflow/footprint": ("footprint", ("symbol", "desde", "hasta", "marco", "paso", "venues", "unidad")),
         "/api/orderflow/perfil": ("perfil", ("symbol", "desde", "hasta", "paso", "venues", "unidad")),
         "/api/orderflow/sesiones": ("sesiones", ("symbol", "desde", "hasta", "sesion", "paso", "venues", "unidad")),
         "/api/orderflow/vwap": ("vwap", ("symbol", "desde", "hasta", "marco", "sesion", "venues")),
         "/api/orderflow/tpo": ("tpo", ("symbol", "desde", "hasta", "sesion", "paso", "venues"))}


def _footprint(dsn: str, q: dict[str, str], ruta: str = "/api/orderflow/footprint") -> tuple[int, dict]:
    sys.path.insert(0, str(REPO))
    import app as paquete
    from app import orderflow_lectura as lec

    if not Path(paquete.__file__).resolve().is_relative_to(REPO):
        raise SystemExit(f"el banco importo app/ de {paquete.__file__}, no del arbol {REPO}")
    nombre, params = RUTAS[ruta]

    async def corre():
        import asyncpg

        conn = await asyncpg.connect(dsn)
        try:
            kw = {k: q.get(k) for k in params}
            kw["symbol"] = kw["symbol"] or ""
            if "marco" in params:
                kw["marco"] = kw["marco"] or "1m"
            return await getattr(lec, nombre)(conn, **kw)
        finally:
            await conn.close()

    try:
        d = asyncio.run(corre())
    except lec.Peticion as exc:
        return 422, {"detail": str(exc)}
    return 200, {**d, "as_of": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")}


def altera(d: dict, como: str) -> dict:
    """Tuerce la ULTIMA vela con niveles de lo servido, de forma CONSISTENTE (la vela sigue cuadrando consigo misma):
    solo el contraste con las celdas puede verlo."""
    v = next((x for x in reversed(d.get("velas") or []) if x["niveles"]), None)
    if v is None:
        return d
    if como == "nivel":
        n = v["niveles"][-1]
        extra = Decimal(1) if d.get("unidad") == "usd" else Decimal("0.5")
        for k in ("compra", "total", "delta"):
            n[k] = format((Decimal(n[k]) + extra).normalize(), "f")
            v[k] = format((Decimal(v[k]) + extra).normalize(), "f")
    elif como == "va" and v.get("value_area"):
        v["value_area"]["vah"] = v["value_area"]["val"]
    return d


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "carga":
        return carga(sys.argv[2])
    ap = argparse.ArgumentParser()
    ap.add_argument("modo", choices=("sirve",))
    ap.add_argument("--puerto", type=int, required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--sobre")
    ap.add_argument("--plantado")
    ap.add_argument("--diario")
    a = ap.parse_args()
    sobre = Path(a.sobre) if a.sobre else None

    def plantado() -> str:
        try:
            return Path(a.plantado).read_text().strip() if a.plantado else ""
        except OSError:
            return ""

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def manda(self, estado: int, cuerpo: bytes, tipo: str) -> None:
            self.send_response(estado)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)
            if a.diario:
                with open(a.diario, "a") as f:
                    f.write(f"{datetime.now(UTC).timestamp():.3f} {estado} {len(cuerpo)} {self.path}\n")

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            if u.path == "/flujo" or u.path.startswith("/static/"):
                rel = "flujo.html" if u.path == "/flujo" else u.path[len("/static/"):]
                if u.path == "/flujo" and plantado() == "sin_pagina":
                    return self.manda(404, b'{"detail":"Not Found"}', TIPOS[".json"])
                for raiz in ([sobre] if sobre else []) + [REPO / "static"]:
                    f = (raiz / rel).resolve()
                    if f.is_relative_to(raiz.resolve()) and f.is_file():
                        return self.manda(200, f.read_bytes(), TIPOS.get(f.suffix, "application/octet-stream"))
                return self.manda(404, b'{"detail":"Not Found"}', TIPOS[".json"])
            if u.path in RUTAS and plantado() == "sin_of3" and RUTAS[u.path][0] in ("sesiones", "vwap", "tpo"):
                return self.manda(404, b'{"detail":"Not Found"}', TIPOS[".json"])  # un sujeto anterior a OF-3
            if u.path in RUTAS:
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                estado, d = _footprint(a.db, q, u.path)
                if estado == 200 and plantado() in ("nivel", "va") and u.path == "/api/orderflow/footprint":
                    d = altera(d, plantado())
                return self.manda(estado, json.dumps(d).encode(), TIPOS[".json"])
            return self.manda(503, b'{"detail":"banco: aqui solo se sirve el footprint"}', TIPOS[".json"])

    ThreadingHTTPServer(("127.0.0.1", a.puerto), H).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
