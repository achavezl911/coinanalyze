"""LREP · lo comun de tests/test_repara_diario*.py: el modulo cargado por ruta, un esquema por prueba y las filas plantadas."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import os
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg
import pytest

from app import daily_agg as d
from app.ingest import LIQUIDATION_HISTORY_HEARTBEAT, _liquidation_history_observation

RAIZ = Path(__file__).resolve().parents[1]
GUION = RAIZ / "tools/archivo/repara_diario.py"
SCHEMA_SQL = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
rd = sys.modules.get("repara_diario")  # si otra prueba ya lo cargo, el mismo: dos copias son dos clases `Para` distintas
if rd is None:
    _spec = importlib.util.spec_from_file_location("repara_diario", GUION)
    rd = importlib.util.module_from_spec(_spec)
    sys.modules["repara_diario"] = rd  # @dataclass busca su modulo en sys.modules
    _spec.loader.exec_module(rd)

BTC, ETH, SOL = rd.SIMBOLOS
MIN = timedelta(minutes=1)
SELLO = datetime.fromisoformat("2026-10-21T02:07:09.123457+00:00")


def dsn() -> str:
    valor = os.environ.get("TEST_DATABASE_URL")
    if not valor:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return valor


@asynccontextmanager
async def esquema():
    """Conexion a un esquema propio con sql/schema.sql; su nombre en conn_esquema(c)."""
    nombre = f"lrep_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn())
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.execute(f'SET search_path TO "{nombre}", public')
    await c.execute("SET TIME ZONE 'UTC'; SET lock_timeout = '8s'")  # una espera de mas cae en vez de colgar la suite
    await c.execute(SCHEMA_SQL)
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


async def otra(c: asyncpg.Connection) -> asyncpg.Connection:
    """Una segunda conexion al mismo esquema."""
    nombre = await c.fetchval("SELECT current_schema()")
    return await asyncpg.connect(dsn(), server_settings={"search_path": f"{nombre},public", "timezone": "UTC"})


async def dsn_de(c: asyncpg.Connection) -> str:
    """El DSN del esquema de la prueba, para correr el guion en otro proceso."""
    nombre = await c.fetchval("SELECT current_schema()")
    return f"{dsn()}{'&' if '?' in dsn() else '?'}search_path={nombre},public"


# ----------------------------------------------------------------- filas de los dos resumenes


async def fila_oi(c, clave: str, *, valores=(100.0, 101.0, 99.0, 100.5), samples=18, sello=SELLO) -> None:
    symbol, source, dia = clave.split("/")
    await c.execute("INSERT INTO open_interest_daily VALUES ($1,$2,$3,$4,$5,$6,$7,$8,288,$9)",
                    date.fromisoformat(dia), symbol, source, *valores, samples, sello)


async def fila_sesion(c, clave: str, **valores) -> None:
    """Sesion en version 2 con spot, futuros y OI; lo que se pase como None queda NULL."""
    symbol, dia = clave.split("/")
    sesion = date.fromisoformat(dia)
    inicio, fin = d.session_bounds(sesion)
    minutos = int((fin - inicio) / MIN)
    fila = {
        "session_date": sesion, "symbol": symbol, "cvd_spot_usd": 1234.5, "inst_delta_usd": 12.25, "spot_2v_minutes": minutos,
        "cvd_fut_usd": -987.125, "price_open": 100.0, "price_high": 103.0, "price_low": 98.0, "price_close": 101.0,
        "volume_usd": 5e6, "futures_ohlcv_minutes": minutos, "tx_count": 10, "cvd_fut_2v_usd": 1.0,
        "cvd_fut_2v_minutes": minutos, "oi_open": 1.0, "oi_close": 2.0, "oi_high": 3.0, "oi_low": 0.5, "fr_avg": 0.01,
        "session_coverage_version": 2, "session_expected_minutes": minutos, "session_expected_5m_samples": minutos // 5,
        "oi_5m_samples": minutos // 5, "funding_5m_samples": minutos // 5, "updated_at": fin + timedelta(hours=1),
    } | valores
    cols = list(fila)
    await c.execute(f"INSERT INTO daily_session_agg({','.join(cols)}) VALUES "
                    f"({','.join(f'${i}' for i in range(1, len(cols) + 1))})", *fila.values())


SIN_SPOT = {"cvd_spot_usd": None, "inst_delta_usd": None, "spot_2v_minutes": 700}
SIN_PRECIO = {**dict.fromkeys(rd.PRECIO), "futures_ohlcv_minutes": 600, "tx_count": None}


def lineas_liq(clave: str, largo=1000.5, corto=2000.25) -> list[tuple]:
    sesion = date.fromisoformat(clave[-10:])
    inicio, fin = d.session_bounds(sesion)
    nuevos = (largo, corto, 2, fin + timedelta(days=30), inicio, fin)
    return [("daily_session_agg", clave, col, "\\N", rd.texto(v), "espejo 08-13")
            for col, v in zip(rd.LIQUIDACIONES, nuevos, strict=True)]


# La cuenta de minutos (spot_2v_minutes, futures_ohlcv_minutes) no va en el fichero: hoy trae un numero que se midio.
def lineas_spot(clave: str) -> list[tuple]:
    return [("daily_session_agg", clave, col, "\\N", nuevo, "minutos propios")
            for col, nuevo in (("cvd_spot_usd", "-55.5"), ("inst_delta_usd", "7.0"))]


def lineas_precio(clave: str, cierre="101.5") -> list[tuple]:
    nuevos = ("-10.5", "100.0", "104.0", "97.0", cierre, "9000000.0")
    return [("daily_session_agg", clave, col, "\\N", v, "binance 1 min")
            for col, v in zip(rd.PRECIO[:-1], nuevos, strict=True)]


def lineas_oi(clave: str) -> list[tuple]:
    return [("open_interest_daily", clave, col, viejo, nuevo, "espejo 08-13") for col, viejo, nuevo in (
        ("oi_open", "100.0", "90.1"), ("oi_high", "101.0", "110.0"), ("oi_low", "99.0", "88.0"), ("samples", "18", "288"),
        ("built_at", "2026-10-21T02:07:09.123457+00:00", "2026-12-22T06:00:00+00:00"))]


def contenido(lineas: list[tuple]) -> str:
    return "\n".join("\t".join(x) for x in [rd.CABECERA, *lineas]) + "\n"


def fichero(ruta: Path, lineas: list[tuple]) -> tuple[Path, str]:
    crudo = contenido(lineas).encode()
    ruta.write_bytes(crudo)
    return ruta, hashlib.sha256(crudo).hexdigest()


async def foto(c, *tablas: str) -> dict[str, list[tuple]]:
    """Cada fila con su xmin: una fila reescrita con lo mismo tambien se ve."""
    return {t: [tuple(r) for r in await c.fetch(f"SELECT xmin::text, ctid::text, t.* FROM {t} t ORDER BY 2")]
            for t in tablas or ("daily_session_agg", "open_interest_daily", "reparacion_diaria")}


# ----------------------------------------------------------------- las series de 5 min y de 1 min


async def certifica(c, desde: datetime, hasta: datetime, symbol: str = BTC) -> None:
    """El latido con el que ingest publica la ventana de liquidaciones que acaba de leer entera."""
    estado, detalle = _liquidation_history_observation(
        {symbol: [{}]}, (symbol,), accepted_rows=1, source_start=desde, source_cutoff=hasta)
    await c.execute("INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES($1,$2,$3,$4) "
                    "ON CONFLICT(service) DO UPDATE SET updated_at=EXCLUDED.updated_at,status=EXCLUDED.status,"
                    "detail=EXCLUDED.detail", LIQUIDATION_HISTORY_HEARTBEAT, hasta + MIN, estado, detalle)


async def series(c, inicio: datetime, fin: datetime, symbol: str = BTC) -> None:
    """Un tramo entero de las seis fuentes, con valores que no son redondos en binario."""
    minutos = int((fin - inicio) / MIN)
    activo = d.WS_SYMBOL_MAP[symbol]
    for tabla in ("open_interest", "oi_bybit"):
        await c.execute(
            f"INSERT INTO {tabla} SELECT ts,$2,'5min',v,v*1.01,v*0.99,v*1.003 FROM (SELECT $1::timestamptz + i * interval "
            "'5 min' AS ts, 1e9 + 1e7 * sin(i * 0.37 + $4) AS v FROM generate_series(0,$3::int-1) i) x",
            inicio, symbol, minutos // 5, 0.0 if tabla == "open_interest" else 1.0)
    await c.execute("INSERT INTO funding_rate SELECT $1::timestamptz + i * interval '5 min',$2,'5min',.01,.01,.01,.01 "
                    "FROM generate_series(0,$3::int-1) i", inicio, symbol, minutos // 5)
    # las liquidaciones no traen todos los cubos: el feed solo da los que tuvieron alguna
    await c.execute("INSERT INTO liquidations SELECT $1::timestamptz + i * interval '5 min',$2,'5min',1e3*abs(sin(i)),"
                    "1e3*abs(cos(i*0.7)) FROM generate_series(0,$3::int-1) i WHERE i % 7 <> 3", inicio, symbol, minutos // 5)
    await c.execute(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) SELECT $1::timestamptz + i * "
        "interval '1 min',$2,'1min',p,p*1.001,p*0.999,p*1.0003,7.1+sin(i),3.3+sin(i)/2,9,4 FROM (SELECT i, 6e4+300*sin(i*0.01) "
        "AS p FROM generate_series(0,$3::int-1) i) x", inicio, symbol, minutos)
    await c.execute(
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,"
        "mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,venue_count,covered_seconds) SELECT "
        "$1::timestamptz + i * interval '1 min',$2,'combined','1min',1e5+1e4*sin(i*.3),1e5+1e4*cos(i*.2),1e3*abs(sin(i)),"
        "1e3*abs(cos(i)),0,0,0,0,5,2,60 FROM generate_series(0,$3::int-1) i", inicio, activo, minutos)
    await c.execute(
        "INSERT INTO futures_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,"
        "trade_count,venue_count,covered_seconds) SELECT $1::timestamptz + i * interval '1 min',$2,'combined','1min',10,3,0,0,"
        "2,2,60 FROM generate_series(0,$3::int-1) i", inicio, symbol, minutos)


async def a_csv(c, tabla: str, ruta: Path, filtro: str = "true") -> Path:
    """Lo mismo que el COPY ... TO STDOUT CSV HEADER con el que el operador saca las filas."""
    with ruta.open("wb") as f:
        await c.copy_from_query(f"SELECT * FROM {tabla} WHERE {filtro}", output=f, format="csv", header=True)
    return ruta


# ----------------------------------------------------------------- una conexion que se pierde donde se le diga


@asynccontextmanager
async def corta_en(c, marca: bytes, *, llega: bool):
    """Un DSN al esquema de la prueba que pasa por un intermediario. En cuanto el cliente manda `marca` la conexion se corta:
    con `llega`, la base recibio la orden y la hizo, y lo que se pierde es su respuesta; sin el, la orden no llego."""
    direccion = c._addr
    puestos: list[asyncio.StreamWriter] = []

    async def atiende(lee_cli, escribe_cli) -> None:
        lee_srv, escribe_srv = await (asyncio.open_unix_connection(direccion) if isinstance(direccion, str)
                                      else asyncio.open_connection(*direccion))
        puestos.extend((escribe_cli, escribe_srv))
        cortada = asyncio.Event()

        async def ida() -> None:
            while datos := await lee_cli.read(65536):
                if marca in datos:
                    cortada.set()
                    if not llega:
                        break
                escribe_srv.write(datos)
                await escribe_srv.drain()

        async def vuelta() -> None:
            while datos := await lee_srv.read(65536):
                if cortada.is_set():
                    break  # la respuesta a esa orden: hecha, y se pierde
                escribe_cli.write(datos)
                await escribe_cli.drain()

        tareas = [asyncio.create_task(ida()), asyncio.create_task(vuelta())]
        await asyncio.wait(tareas, return_when=asyncio.FIRST_COMPLETED)
        for t in tareas:
            t.cancel()
        for w in (escribe_cli, escribe_srv):
            w.close()

    servidor = await asyncio.start_server(atiende, "127.0.0.1", 0)
    puerto = servidor.sockets[0].getsockname()[1]
    partes = urlsplit(await dsn_de(c))
    quien = partes.netloc.rpartition("@")[0]
    pide = [(k, v) for k, v in parse_qsl(partes.query) if k not in ("host", "port", "sslmode")]
    try:
        yield urlunsplit((partes.scheme, f"{quien}{'@' if quien else ''}127.0.0.1:{puerto}", partes.path,
                          urlencode([*pide, ("sslmode", "disable")]), ""))
    finally:
        servidor.close()
        for w in puestos:
            w.close()
