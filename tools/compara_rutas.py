"""COMPARADOR DE RESPUESTAS (fase 2, PR 24 · T16a): la red de PR 25-27, que mueven las rutas de app/api.py.

Levanta la app de un arbol A (p. ej. un worktree de main) y de uno o mas arboles B (la rama), cada uno en su
proceso, contra la MISMA base y con el MISMO reloj plantado; pide todas las GET del contrato
(tests/contrato_rutas.json) con parametros de muestra, mas las URL de --urls (p. ej. las 22 de K31);
reserializa (claves ordenadas, flotantes a 10 cifras, texto por lineas) y lista las diferencias por ruta y campo.

    python tools/compara_rutas.py ARBOL_A ARBOL_B [ARBOL_B2 ...] --dsn postgresql:///base?host=/var/run/postgresql \
        [--reloj 2026-12-14T14:28:00+00:00] [--urls harness/estado/k31-fixtures/_urls.json]

EL DATO MANDA. Sin --reloj, el reloj es el minuto siguiente a la ultima fila de la base; cada ruta con ventana
(desde/hasta) pide la ultima hora CERRADA con filas de la tabla de la que lee (VENTANA_TABLA); los dos se
imprimen. Una URL que responde lo mismo que con la base VACIA (el esquema de A, mismo reloj, creada y borrada
aqui) compara vacio contra vacio: sale como SIN DATO. SIN_DATO declara, con su motivo, SOLO las que no leen tablas
de dato; cualquier otra que salga sin dato es SIN JUICIO: la red no la ha comparado y no da verde (rc 3).

SIN JUICIO TAMBIEN POR TABLA (R3). dato_sintetico.MAPA dice que tablas de dato lee cada ruta y en que ventana; en
cada corrida se cuentan sus filas (TABLAS <ruta>: tabla filas, ...) y una ruta con UNA de sus tablas a 0 es SIN
JUICIO aunque su URL difiera de la base vacia: un cambio en la parte que lee esa tabla no se veria. Las de HUECO
(data_gap) se listan y no deciden: 0 huecos es lo sano.

DATO SINTETICO (tools/dato_sintetico.py). Las tablas que la muestra de mercado no trae (senales, sesiones diarias,
veredictos, baselines, macro externo, registro de entradas) y las velas de 4 h cerradas que falten se plantan en la
base de la corrida, con el reloj ya plantado y antes de servir: las mismas filas para A y para B, deterministas, con
MARCA donde la tabla tiene un texto libre. Se planta por TABLA: cada una vacia, aunque otra de su ruta tenga filas;
una que ya tiene filas no se toca. --sin-sintetico TABLA no planta esa tabla: para ver que la red lo dice.

INESTABLE, POR CAMPO. Orden A, B..., A: un campo que cambia entre las dos corridas de A (un reloj no plantado,
una edad, un id) se enmascara con su ruta de campo en esa URL, y el resto de la URL se compara. La mascara tapa el
VALOR, no el campo: si en B falta, sobra o cambia de forma, es una diferencia aunque su valor varie. Lo que no se
puede enmascarar (el estado, la forma, un cuerpo binario) es NO ESTABLE: rc 1. Ninguna URL sale del veredicto
salvo las EXCLUIDAS, con su motivo.

rc 0: todas comparadas con dato (salvo SIN_DATO) y ninguna diferencia; rc 1: alguna diferencia o un NO ESTABLE;
rc 3: sin diferencias pero SIN JUICIO en alguna ruta que lee la base y comparo vacio contra vacio, o con una de
sus tablas de dato vacia (nunca 0);
rc 2: no se pudo comparar.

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
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import dato_sintetico  # noqa: E402
from contrato_rutas import FICHERO as CONTRATO  # noqa: E402

RELOJ = "2026-12-10T12:00:00+00:00"  # solo si la base no tiene ninguna fila de la que sacarlo
TOKEN = "compara-rutas"  # token de prueba del proceso hijo; no es el de ninguna maquina
ESQUEMA_RELOJ = "reloj_compara"
# Una suma de flotantes depende del orden en que llegan las filas: con trabajadores en paralelo o un barrido que
# empieza donde va otro, cambia la ultima cifra entre dos corridas del MISMO codigo. Se fija el orden en la base.
AJUSTES_BASE = {"max_parallel_workers_per_gather": "0", "synchronize_seqscans": "off"}
EXCLUIDAS = {
    "GET /api/stream": "SSE sin fin: no hay cuerpo que comparar",
    "WS /api/libro/vivo": "websocket: no es una GET",
    "OTRA /static": "ficheros de static/: los compara el diff del arbol",
}
# Valor de muestra de los parametros OBLIGATORIOS; los opcionales van con su defecto. «desde» sale del reloj.
MUESTRA = {"symbol": "BTCUSDT_PERP.A", "level": "50000", "low": "40000", "high": "60000",
           # /api/calculadora (T53-A): un plan entero, que no se puede dejar por omision
           "lado": "largo", "entrada": "50000", "stop": "49000", "riesgo": "5", "apalancamiento": "10", "horas": "8"}
# Las de orderflow y libro piden el activo (app/orderflow_lectura.py, ACTIVOS), no el simbolo.
MUESTRA_ACTIVO = ("/api/orderflow/", "/api/libro/")
ACTIVO = "BTC"
# La tabla de la que lee cada ruta con ventana y el simbolo con que la guarda: su ventana es la ultima hora cerrada
# con filas. Una ruta nueva con desde/hasta tiene que entrar aqui (si no, el comparador se para y lo dice).
VENTANA_TABLA = {
    "/api/orderflow/footprint": ("orderflow_celda", ACTIVO),
    "/api/orderflow/perfil": ("orderflow_celda", ACTIVO),
    "/api/orderflow/sesiones": ("orderflow_celda", ACTIVO),
    "/api/orderflow/tpo": ("orderflow_celda", ACTIVO),
    "/api/orderflow/vwap": ("orderflow_celda", ACTIVO),
    "/api/orderflow/grandes": ("orderflow_grande", ACTIVO),
    "/api/orderflow/cobertura": ("orderflow_cobertura", ACTIVO),
    "/api/orderflow/indicadores": ("open_interest", MUESTRA["symbol"]),
    "/api/orderflow/ordenes": ("orderflow_cinta", ACTIVO),
    "/api/orderflow/grandes-zona": ("orderflow_orden", ACTIVO),
    "/api/orderflow/grandes-capa": ("orderflow_orden", ACTIVO),
    "/api/libro/fotos": ("libro_foto", ACTIVO),
    "/api/libro/mapa": ("libro_foto", ACTIVO),
    "/api/libro/honda": ("libro_honda", ACTIVO),
    "/api/libro/cobertura": ("libro_cobertura", ACTIVO),
}
# Parametros OPCIONALES que una ruta necesita para dar dato: libro/fotos pasa de su tope de 2000 fotos con una por
# segundo y venue (422); carry/matriz filtra con current_date, que es la fecha de la MAQUINA y no el reloj plantado (una
# palabra de SQL, no una funcion que el esquema del reloj pueda tapar): 90 dias, su tope, para que una muestra de unas
# semanas siga cayendo dentro.
# Las del lote 2 que piden el ACTIVO sin ser de orderflow ni libro (PR 25): con el simbolo del perpetuo dan 422.
# libro/fotos lleva symbol aunque desde T19 tenga BTC por defecto: la base de antes lo exige.
MUESTRA_RUTA = {"/api/libro/fotos": {"cada": "60", "symbol": ACTIVO}, "/api/carry/matriz": {"dias": "90"},
                "/api/derivados/vivo": {"symbol": ACTIVO}, "/api/flujo/neto": {"symbol": ACTIVO}}
# Las UNICAS que pueden responder lo mismo con la base vacia: no leen ninguna tabla de dato. Cualquier otra que compare
# vacio contra vacio es SIN JUICIO (rc 3).
SIN_DATO = {
    "pagina HTML servida de static/: no lee la base": ("/", "/mesa", "/panel", "/flujo", "/libro", "/espacio"),
    "perfiles de app/ai_profiles: configuracion del codigo": ("/api/ai/profiles",),
    "catalogo de simbolos de app/config.py: configuracion del codigo": ("/api/symbols",),
    "referencia fija del codigo (escala y rejilla): no lee la base": ("/api/orderflow/referencia",
                                                                       "/api/libro/referencia"),
    "el libro vivo que la API oyo del relevo, en memoria del proceso: no lee tablas de dato": ("/api/libro/ultimo",),
}
# Dependen del fichero en disco del arbol (mtime) o del instante de la peticion, no del codigo.
CABECERAS_FUERA = {"date", "etag", "last-modified", "content-length"}
TOPE_POR_RUTA = 20


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def urls_del_contrato(contrato: dict, ventanas: dict[str, tuple[str, str]] | None = None,
                      reloj: str = RELOJ) -> tuple[list[str], dict[str, str]]:
    """Las URL de las GET del contrato y las rutas excluidas con su motivo. `ventanas`: (desde, hasta) por camino,
    de `ventanas_del_dato`; sin ella, la hora anterior al reloj."""
    ahora = datetime.fromisoformat(reloj)
    hora = ahora.replace(minute=0, second=0, microsecond=0)
    muestra_base = {**MUESTRA, "desde": _iso(hora - timedelta(days=1))}
    urls, excluidas = [], {}
    for clave, ruta in sorted(contrato.items()):
        if clave in EXCLUIDAS:
            excluidas[clave] = EXCLUIDAS[clave]
            continue
        metodo, camino = clave.split(" ", 1)
        if metodo != "GET":
            excluidas[clave] = f"metodo {metodo}: solo se piden GET"
            continue
        nombres = {p["nombre"] for p in ruta["parametros"]}
        obligatorios = [p["nombre"] for p in ruta["parametros"] if p["obligatorio"]]
        sin = [n for n in obligatorios if n not in muestra_base]
        if sin:
            raise SystemExit(f"{clave}: parametro obligatorio sin muestra en MUESTRA: {sin}")
        muestra = muestra_base
        if camino.startswith(MUESTRA_ACTIVO):  # y su ventana, opcional en la firma, la exige el cuerpo
            muestra = {**muestra_base, "symbol": ACTIVO}
            if {"desde", "hasta"} <= nombres:
                if camino not in VENTANA_TABLA:
                    raise SystemExit(f"{clave}: pide ventana y no tiene tabla en VENTANA_TABLA")
                desde, hasta = (ventanas or {}).get(camino, (_iso(hora - timedelta(hours=1)), _iso(hora)))
                muestra = {**muestra, "desde": desde, "hasta": hasta}
                obligatorios += ["desde", "hasta"]
        q = urllib.parse.urlencode({**{n: muestra[n] for n in obligatorios}, **MUESTRA_RUTA.get(camino, {})})
        urls.append(camino + (f"?{q}" if q else ""))
    return urls, excluidas


ORIGEN_VELAS = datetime.fromisoformat("2000-01-01T00:00:00+00:00")  # el de app/orderflow_lectura.py
UNIDAD_MARCO = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def urls_de_mas(entradas: list, ventanas: dict[str, tuple[str, str]] | None = None,
                reloj: str = RELOJ) -> tuple[list[str], dict[str, tuple[int, str]]]:
    """Las URL de --urls: (URL, {URL: (estado, motivo)} de las que DECLARAN su error). Una entrada es la URL o
    {"url", "estado", "motivo", "minutos"}: un 4xx pedido a proposito (un valor invalido) se compara igual y no es SIN
    JUICIO, pero si A no da ese estado, rc 1. Una de VENTANA_TABLA sin desde/hasta lleva la ventana del dato de su ruta
    (la de las URL del contrato) ensanchada a los bordes de su marco (el de 4 h o 1 d no cabe en una hora); con
    `sesion`, desde el inicio de su dia UTC (asia acaba a las 08:00 y la hora del dato es posterior); con `minutos`,
    solo los ultimos de esa hora (un marco de 5 s con todos los venues pasa del tope de fotos de una hora)."""
    hora = datetime.fromisoformat(reloj).replace(minute=0, second=0, microsecond=0)
    urls, declarados = [], {}
    for entrada in entradas:
        url = entrada if isinstance(entrada, str) else entrada["url"]
        camino, _, consulta = url.partition("?")
        q = dict(urllib.parse.parse_qsl(consulta))
        if camino in VENTANA_TABLA and not {"desde", "hasta"} & set(q):
            a, b = ((datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (ventanas or {})[camino])
                    if camino in (ventanas or {}) else (hora - timedelta(hours=1), hora))
            m = re.fullmatch(r"(\d+)([smhd])", q.get("marco", "1m"))
            paso = timedelta(seconds=int(m[1]) * UNIDAD_MARCO[m[2]]) if m else timedelta(minutes=1)
            if "sesion" in q:
                a -= (a - ORIGEN_VELAS) % timedelta(days=1)
            if not isinstance(entrada, str) and "minutos" in entrada:
                a = b - timedelta(minutes=int(entrada["minutos"]))
            a -= (a - ORIGEN_VELAS) % paso
            b += -(b - ORIGEN_VELAS) % paso
            url = camino + "?" + urllib.parse.urlencode({**q, "desde": _iso(a), "hasta": _iso(b)})
        urls.append(url)
        if not isinstance(entrada, str) and "estado" in entrada:
            declarados[url] = (int(entrada["estado"]), entrada.get("motivo", ""))
    return urls, declarados


def normaliza(v: Any) -> Any:
    if isinstance(v, float):
        return v if math.isnan(v) or math.isinf(v) else float(f"{v:.10g}")
    if isinstance(v, dict):
        return {str(k): normaliza(x) for k, x in v.items()}
    if isinstance(v, list):
        return [normaliza(x) for x in v]
    return v


def _cuerpo(respuesta) -> Any:
    tipo = respuesta.headers.get("content-type", "")
    if "json" in tipo:
        try:
            return normaliza(json.loads(respuesta.content))
        except ValueError:
            pass
    if tipo.startswith("text/"):  # /metrics, las paginas: por lineas, para nombrar la que cambia
        return {"lineas": respuesta.text.split("\n")}
    return {"bytes": len(respuesta.content), "sha256": hashlib.sha256(respuesta.content).hexdigest()}


# ----------------------------------------------------------------- el reloj y las ventanas, del dato

async def _del_dato(dsn: str, reloj: str | None) -> tuple[str, str, dict[tuple[str, str], tuple[datetime, int]]]:
    """(reloj, de donde sale, {(tabla, simbolo): (inicio de la ultima hora cerrada con filas, filas en ella)})."""
    import asyncpg

    c = await asyncpg.connect(dsn)
    try:
        pares = sorted(set(VENTANA_TABLA.values()))
        origen = "dado"
        if reloj is None:
            ultimas = [await c.fetchval(f"SELECT max(ts) FROM {t}") for t in sorted({t for t, _ in pares} | {"ohlcv"})]
            ultimas = [u for u in ultimas if u is not None]
            reloj = (max(ultimas).replace(second=0, microsecond=0) + timedelta(minutes=1)).isoformat() if ultimas \
                else RELOJ
            origen = "del dato" if ultimas else "fijo: la base no tiene filas"
        ahora = datetime.fromisoformat(reloj)
        salida = {}
        for tabla, simbolo in pares:
            h = await c.fetchval(f"SELECT date_trunc('hour', max(ts)) FROM {tabla} WHERE symbol = $1"
                                 " AND ts < date_trunc('hour', $2::timestamptz)", simbolo, ahora)
            h = h if h is not None else ahora.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
            n = await c.fetchval(f"SELECT count(*) FROM {tabla} WHERE symbol = $1 AND ts >= $2 AND ts < $3",
                                 simbolo, h, h + timedelta(hours=1))
            salida[(tabla, simbolo)] = (h, n)
        return reloj, origen, salida
    finally:
        await c.close()


def ventanas_del_dato(dsn: str, reloj: str | None) -> tuple[str, dict[str, tuple[str, str]], list[str]]:
    """(reloj, (desde, hasta) por camino, lineas que lo dicen)."""
    reloj, origen, horas = asyncio.run(_del_dato(dsn, reloj))
    ventanas, lineas = {}, [f"RELOJ {reloj} ({origen})"]
    for (tabla, simbolo), (h, n) in sorted(horas.items()):
        caminos = sorted(c for c, par in VENTANA_TABLA.items() if par == (tabla, simbolo))
        for camino in caminos:
            ventanas[camino] = (_iso(h), _iso(h + timedelta(hours=1)))
        lineas.append(f"VENTANA {tabla} {simbolo} {_iso(h)} - {_iso(h + timedelta(hours=1))}: {n} filas;"
                      f" {', '.join(caminos)}")
    return reloj, ventanas, lineas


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
    # La FastAPI fijada resuelve la firma de las rutas de un include_router en la primera peticion que recorre el
    # router, con los nombres de SU modulo en ese momento: un parametro anotado `datetime` (/api/entradas, PR 27) se
    # resolveria contra el Reloj plantado y toda peticion daria 500. Una a un camino que no existe, ANTES de plantar,
    # las resuelve todas con el datetime de verdad (sin lifespan: no toca la base).
    TestClient(api.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)).get("/__compara_rutas_calienta__")
    _planta_datetime(instante)
    salida: dict[str, Any] = {}
    with TestClient(api.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000), raise_server_exceptions=False) as cliente:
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
        "API_INTERNAL_TOKEN": TOKEN, "API_INTERNAL_ALLOWED_CIDRS": "127.0.0.1/32", "TRUSTED_HOSTS": "127.0.0.1",
        "PYTHONHASHSEED": "0",  # el orden de un set de textos (y de lo que se suma recorriendolo), el mismo en A y B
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
            for ajuste in ("search_path", *AJUSTES_BASE):
                await c.execute(f"ALTER DATABASE {ident} RESET {ajuste}")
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
        for ajuste, valor in AJUSTES_BASE.items():
            await c.execute(f"ALTER DATABASE {ident} SET {ajuste} = {valor}")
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


# ----------------------------------------------------------------- el dato sintetico (solo en la base de la corrida)

def sintetico(dsn: str, reloj: str, fuera: set[str]) -> list[str]:
    """Planta (tools/dato_sintetico.py) con el reloj de la base ya plantado: lo que un disparador fija con
    clock_timestamp() sale del reloj de la corrida."""
    import asyncpg

    async def planta() -> list[str]:
        c = await asyncpg.connect(dsn)
        try:
            return await dato_sintetico.planta(c, datetime.fromisoformat(reloj), fuera)
        finally:
            await c.close()

    return asyncio.run(planta())


def tablas_de_rutas(dsn: str, reloj: str, caminos: set[str]) -> dict[str, list[tuple[str, int]]]:
    """Por camino de dato_sintetico.MAPA pedido, (tabla, filas en la ventana que la ruta lee) de cada tabla suya."""
    import asyncpg

    async def cuenta() -> dict[str, list[tuple[str, int]]]:
        c = await asyncpg.connect(dsn)
        try:
            salida: dict[str, list[tuple[str, int]]] = {}
            for tabla, rutas in dato_sintetico.MAPA.items():
                for camino, ventana in rutas.items():
                    if camino in caminos:
                        sql = f"SELECT count(*) FROM {tabla}" + (f" WHERE {ventana}" if ventana else "")
                        n = await c.fetchval(sql, *([datetime.fromisoformat(reloj)] if "$1" in sql else []))
                        salida.setdefault(camino, []).append((tabla, n))
            return salida
        finally:
            await c.close()

    return asyncio.run(cuenta())


# ----------------------------------------------------------------- la base vacia (la referencia de «sin dato»)

async def _vacia(dsn: str, arbol: Path, crea: bool) -> str:
    import asyncpg

    c = await asyncpg.connect(dsn)
    try:
        base = await c.fetchval("SELECT current_database()")
        nombre = f"{base[:40]}_vacia_compara"
        ident = '"' + nombre.replace('"', '""') + '"'
        try:
            await c.execute(f"DROP DATABASE IF EXISTS {ident} WITH (FORCE)")
        except asyncpg.InsufficientPrivilegeError:  # FORCE no echa a un autovacuum sin rol; el DROP a secas lo cancela
            await c.execute(f"DROP DATABASE IF EXISTS {ident}")
        if crea:
            await c.execute(f"CREATE DATABASE {ident} TEMPLATE template0")
    finally:
        await c.close()
    p = urllib.parse.urlsplit(dsn)
    otra = urllib.parse.urlunsplit(p._replace(path="/" + nombre))
    if crea:
        v = await asyncpg.connect(otra)
        try:
            await v.execute((arbol / "sql" / "schema.sql").read_text(encoding="utf-8"))
        finally:
            await v.close()
    return otra


@contextmanager
def base_vacia(dsn: str, arbol: Path):
    """Una base nueva junto a la de `dsn` con el esquema de `arbol` y nada mas; se borra al salir."""
    otra = asyncio.run(_vacia(dsn, arbol, True))
    try:
        yield otra
    finally:
        asyncio.run(_vacia(dsn, arbol, False))


# ----------------------------------------------------------------- la comparacion

def _corto(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False)[:120]


def _campos(a: Any, b: Any, camino: str, salida: list[tuple[str, str]]) -> None:
    """(ruta de campo, que cambia). Una hoja que cambia de valor: «a -> b»; lo demas cambia la forma."""
    if type(a) is not type(b) or (not isinstance(a, (dict, list)) and a != b):
        forma = isinstance(a, (dict, list)) or isinstance(b, (dict, list))
        salida.append((camino, f"{'forma: ' if forma else ''}{_corto(a)} -> {_corto(b)}"))
    elif isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in b:
                salida.append((f"{camino}.{k}", "forma: falta en B"))
            elif k not in a:
                salida.append((f"{camino}.{k}", "forma: sobra en B"))
            else:
                _campos(a[k], b[k], f"{camino}.{k}", salida)
    elif isinstance(a, list):
        if len(a) != len(b):
            salida.append((camino, f"forma: longitud {len(a)} -> {len(b)}"))
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            _campos(x, y, f"{camino}[{i}]", salida)


def diferencias(a: dict[str, Any], b: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """Por URL, los campos que difieren (estado, cabeceras.<h>, cuerpo.<camino>) y que cambia en cada uno."""
    salida = {}
    for url in sorted(set(a) | set(b)):
        lineas: list[tuple[str, str]] = []
        if url not in a or url not in b:
            lineas.append(("", "forma: falta en " + ("A" if url not in a else "B")))
        else:
            for parte in ("estado", "cabeceras", "cuerpo"):
                _campos(a[url][parte], b[url][parte], parte, lineas)
        if lineas:
            salida[url] = lineas
    return salida


def mascara(inestables: dict[str, list[tuple[str, str]]]) -> tuple[dict[str, set[str]], dict[str, list]]:
    """(campos que se enmascaran por URL, lo que NO se puede enmascarar por URL). Se enmascara una HOJA que cambia de
    valor entre A y A; el estado, la forma o un cuerpo que no es JSON ni texto no se enmascaran: eso es NO ESTABLE."""
    campos: dict[str, set[str]] = {}
    no_estables: dict[str, list] = {}
    for url, lineas in inestables.items():
        for camino, que in lineas:
            if que.startswith("forma:") or camino == "estado" or camino.startswith(("cuerpo.bytes", "cuerpo.sha256")):
                no_estables.setdefault(url, []).append((camino, que))
            else:
                campos.setdefault(url, set()).add(camino)
    return campos, no_estables


def enmascara(difs: dict[str, list[tuple[str, str]]], campos: dict[str, set[str]]) -> dict[str, list]:
    """Sin las hojas de `campos` que solo cambian de VALOR; un campo que falta, sobra o cambia de forma se queda."""
    salida = {}
    for url, lineas in difs.items():
        quedan = [(c, q) for c, q in lineas if q.startswith("forma:") or c not in campos.get(url, ())]
        if quedan:
            salida[url] = quedan
    return salida


def sin_dato_declarada(url: str) -> str | None:
    camino = url.split("?", 1)[0]
    return next((motivo for motivo, caminos in SIN_DATO.items() if camino in caminos), None)


def _imprime(titulo: str, difs: dict[str, list[tuple[str, str]]]) -> None:
    for url, lineas in difs.items():
        print(f"{titulo} {url}")
        for camino, que in lineas[:TOPE_POR_RUTA]:
            print(f"    {camino}: {que}")
        if len(lineas) > TOPE_POR_RUTA:
            print(f"    ... y {len(lineas) - TOPE_POR_RUTA} campos mas")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("arboles", nargs="*", type=Path)
    p.add_argument("--dsn", default=os.environ.get("TEST_DATABASE_URL"))
    p.add_argument("--reloj", help="por defecto, el minuto siguiente a la ultima fila de la base")
    p.add_argument("--urls", type=Path, help="JSON con una lista de URL de mas (p. ej. las de K31)")
    p.add_argument("--solo", help="expresion regular: solo las URL que casan (para mirar unas rutas)")
    p.add_argument("--sin-sintetico", action="append", default=[], metavar="TABLA", choices=dato_sintetico.PLANTAS,
                   help="no plantar el dato sintetico de TABLA; se puede repetir")
    p.add_argument("--sirve", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--salida", type=Path, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.sirve:
        respuestas = _sirve(a.sirve, a.reloj, json.loads(sys.stdin.read()))
        a.salida.write_text(json.dumps(respuestas, sort_keys=True), encoding="utf-8")
        return 0
    if len(a.arboles) < 2 or not a.dsn:
        p.error("hacen falta dos arboles o mas (A y uno o mas B) y --dsn (o TEST_DATABASE_URL)")
    t0 = time.monotonic()
    reloj, ventanas, lineas_ventana = ventanas_del_dato(a.dsn, a.reloj)
    urls, excluidas = urls_del_contrato(json.loads(CONTRATO.read_text(encoding="utf-8")), ventanas, reloj)
    declarados: dict[str, tuple[int, str]] = {}
    if a.urls:
        de_mas, declarados = urls_de_mas(json.loads(a.urls.read_text(encoding="utf-8")), ventanas, reloj)
        urls += [u for u in de_mas if u not in urls]
    if a.solo:
        urls = [u for u in urls if re.search(a.solo, u)]
    arbol_a, arboles_b = a.arboles[0], a.arboles[1:]
    with base_vacia(a.dsn, arbol_a.resolve()) as dsn_vacia, reloj_plantado(a.dsn, reloj), \
            reloj_plantado(dsn_vacia, reloj):
        lineas_sintetico = sintetico(a.dsn, reloj, set(a.sin_sintetico))
        tablas = tablas_de_rutas(a.dsn, reloj, {u.split("?", 1)[0] for u in urls})  # lo que leeran, antes de servir
        ra = corre(arbol_a, a.dsn, reloj, urls)
        rbs = [corre(b, a.dsn, reloj, urls) for b in arboles_b]
        ra2 = corre(arbol_a, a.dsn, reloj, urls)
        rv = corre(arbol_a, dsn_vacia, reloj, urls)
    campos, no_estables = mascara(diferencias(ra, ra2))
    con_vacia = enmascara(diferencias(ra, rv), campos)
    declarados = {u: e for u, e in declarados.items() if u in urls}
    estado_otro = {u: ra[u]["estado"] for u, (e, _) in declarados.items() if ra[u]["estado"] != e}
    sin_dato = {u: ("igual que con la base vacia" if u not in con_vacia else f"estado {ra[u]['estado']}")
                for u in urls if (u not in con_vacia or ra[u]["estado"] >= 400) and u not in declarados}
    vacias = {u: [t for t, n in tablas.get(u.split("?", 1)[0], []) if n == 0 and t not in dato_sintetico.HUECO]
              for u in urls}
    vacias = {u: ts for u, ts in vacias.items() if ts}
    sin_juicio = [u for u in urls if (u in sin_dato and sin_dato_declarada(u) is None) or u in vacias]
    lista = ", ".join(u + (f" (tabla vacia: {', '.join(vacias[u])})" if u in vacias else "") for u in sin_juicio)
    if a.solo:
        print(f"SOLO {a.solo}")
    for linea in lineas_ventana:
        print(linea)
    for linea in lineas_sintetico:
        print(f"SINTETICO {linea}")
    for clave, motivo in sorted(excluidas.items()):
        print(f"EXCLUIDA {clave}: {motivo}")
    for url, (estado, motivo) in declarados.items():
        print(f"ERROR DECLARADO {url}: estado {estado} ({motivo}); A dio {ra[url]['estado']}"
              + ("" if url not in estado_otro else ": NO ES EL DECLARADO (rc 1)"))
    for url, como in sin_dato.items():
        motivo = sin_dato_declarada(url)
        print(f"SIN DATO {url}: {como}; " + (f"declarada: {motivo}" if motivo else "SIN JUICIO: lee la base"))
    for camino, filas in sorted(tablas.items()):
        print(f"TABLAS {camino}: " + ", ".join(f"{t} {n}" + (" (hueco: no decide)" if t in dato_sintetico.HUECO else "")
                                               for t, n in filas))
    for url, ts in vacias.items():
        print(f"SIN JUICIO {url}: tabla vacia: {', '.join(ts)} (0 filas en lo que la ruta lee)")
    for url, cs in sorted(campos.items()):
        print(f"ENMASCARADO {url}: {', '.join(sorted(cs))}")
    _imprime("NO ESTABLE (cambia entre dos corridas de A y no es una hoja: rc 1)", no_estables)
    n_difs = 0
    for b, rb in zip(arboles_b, rbs, strict=True):
        difs = enmascara(diferencias(ra, rb), campos)
        n_difs += len(difs)
        _imprime(f"DIFERENCIA [{b}]" if len(arboles_b) > 1 else "DIFERENCIA", difs)
        print(f"ARBOL {b}: {len(difs)} URL con diferencias")
    estados = Counter(v["estado"] for v in ra.values())
    rc = 1 if n_difs or no_estables or estado_otro else 3 if sin_juicio else 0
    print({1: f"RC 1: {n_difs} URL con diferencias, {len(no_estables)} no estables"
              + (f", {len(estado_otro)} con un estado que no es el declarado" if estado_otro else ""),
           3: f"RC 3: sin juicio en {len(sin_juicio)} rutas: {lista}",
           0: "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias"}[rc]
          + (f"; y sin juicio en {len(sin_juicio)} rutas: {lista}" if rc == 1 and sin_juicio else ""))
    print(f"{len(urls)} URL pedidas, {len(urls)} comparadas, {len(urls) - len(sin_dato) - len(declarados)} con dato,"
          f" {len(sin_dato)} sin dato ({len(sin_juicio)} sin juicio), {len(no_estables)} no estables,"
          f" {sum(map(len, campos.values()))} campos enmascarados en {len(campos)} URL, {len(excluidas)} rutas"
          f" excluidas, {n_difs} con diferencias; estados de A {dict(sorted(estados.items()))};"
          f" {time.monotonic() - t0:.0f} s" + (f"; {len(declarados)} con su error declarado" if declarados else ""))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
