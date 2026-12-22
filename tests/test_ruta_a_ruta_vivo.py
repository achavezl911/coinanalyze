"""RUTA A RUTA · las que no caben en una peticion y su respuesta (tests/rutas_banco.py sirve las demas): el SSE de
app/rutas/operacion.py, el libro vivo por websocket (app/api.py) y por GET (app/rutas/libro.py), que dan lo que la API oye
por NOTIFY, y los ficheros de static/. Aqui la app corre en este proceso, con el reloj de verdad.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import asyncpg
import httpx
import pytest
from rutas_banco import A

import app.api as api
from app import libro_lectura
from app.libro import CANAL, VENUES
from app.rutas import libro as rutas_libro

CABECERAS = {"x-internal-token": "t", "host": "localhost"}
VENUE = "binance_usdm"
# el aviso que publica el colector (app/libro.py): dos niveles conocidos por lado; el segundo de la compra, vacio
AVISO = {"v": VENUE, "s": "BTC", "t": 1, "r": 2, "e": 3, "p": "1", "b": "100000", "a": "100001", "kc": 2, "kv": 2,
         "c": [["100000", "1.5"]], "w": [["100001", "2"], ["100002", "0.25"]]}
LIBRO = {"tipo": "libro", "venue": VENUE, "symbol": "BTC", "ts_libro_ms": 1, "recibido_ms": 2, "emitido_ms": 3,
         "compra": "100000", "venta": "100001", "paso": "1", "compras": [["100000", "1.5"], ["99999", "0"]],
         "ventas": [["100001", "2"], ["100002", "0.25"]]}


@pytest.fixture
async def base(monkeypatch):
    """La conexion de la prueba, que es tambien la del pool de la app; las tablas del SSE, temporales y vacias."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn)
    for tabla in ("spot_trades_realtime", "futures_trades_realtime", "orderbook_snapshot", "orderflow_paso"):
        await conn.execute(f"CREATE TEMP TABLE {tabla} AS TABLE public.{tabla} WITH NO DATA")
    await conn.execute("INSERT INTO orderflow_paso (symbol, paso) VALUES ('BTC', 1), ('ETH', 0.1), ('SOL', 0.01)")
    ajustes = SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",), pg_dsn=dsn)
    for modulo in (api, rutas_libro):
        monkeypatch.setattr(modulo, "SETTINGS", ajustes)
    monkeypatch.setattr(libro_lectura, "RELEVO", libro_lectura.Relevo())
    monkeypatch.setattr(libro_lectura, "BASES", {})
    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
    try:
        yield conn
    finally:
        tarea = libro_lectura.RELEVO.tarea
        if tarea:
            tarea.cancel()
            await asyncio.gather(tarea, return_exceptions=True)
        await conn.close()


@contextlib.asynccontextmanager
async def abierta(tipo: str, camino: str, consulta: str = "", **cabeceras: str):
    """La peticion en marcha: `dame()` es el siguiente mensaje de la app. Al salir se cuelga."""
    entra: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    sale: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    ws = tipo == "websocket"
    entra.put_nowait({"type": "websocket.connect"} if ws else {"type": "http.request", "body": b"", "more_body": False})
    scope = {"type": tipo, "path": camino, "raw_path": camino.encode(), "query_string": consulta.encode(), "root_path": "",
             "headers": [(k.encode(), v.encode()) for k, v in {**CABECERAS, **cabeceras}.items()], "scheme": "ws" if ws else "http",
             "client": ("127.0.0.1", 1), "server": ("localhost", 80), "http_version": "1.1", "subprotocols": [],
             **({"extensions": {"websocket.http.response": {}}} if ws else {"method": "GET"})}
    tarea = asyncio.create_task(api.app(scope, entra.get, sale.put))
    try:
        yield lambda: asyncio.wait_for(sale.get(), 20)
    finally:
        entra.put_nowait({"type": "websocket.disconnect", "code": 1000} if ws else {"type": "http.disconnect"})
        tarea.cancel()
        await asyncio.gather(tarea, return_exceptions=True)


async def _primer_tick() -> dict[str, Any]:
    async with abierta("http", A + "stream") as dame:
        inicio = await dame()
        assert inicio["status"] == 200, inicio
        assert dict(inicio["headers"])[b"content-type"].startswith(b"text/event-stream")
        cuerpo = (await dame())["body"].decode()
    assert cuerpo.startswith("data: ") and cuerpo.endswith("\n\n"), cuerpo
    return json.loads(cuerpo.removeprefix("data: "))


async def test_stream(base):
    """Sin una fila: tres listas vacias, no ceros. Con ellas, lo de los dos venues juntos de los ultimos 30 s."""
    assert await _primer_tick() == {"type": "tick", "rows": [], "scalp": [], "books": []}
    for hace, compra in ((40, 9.0), (5, 7.0), (10, 8.0)):  # vieja, y despues la ultima antes que la penultima
        for tabla, simbolo, grande in (("spot_trades_realtime", "BTC", "inst"),
                                       ("futures_trades_realtime", "BTCUSDT_PERP.A", "large")):
            await base.execute(
                f"INSERT INTO {tabla} (ts, symbol, exchange, buy_vol_usd, sell_vol_usd, {grande}_buy_usd, {grande}_sell_usd,"
                " trade_count, last_px, venue_count) VALUES (now() - $1 * interval '1 second', $2, 'combined', $3, 5, 2, 0.5, 3,"
                " 100000, 2)", hace, simbolo, compra)
        await base.execute(
            "INSERT INTO orderbook_snapshot (ts, symbol, exchange, spread_bps, imbalance_l5, venue_count)"
            " VALUES (now() - $1 * interval '1 second', 'BTCUSDT_PERP.A', 'combined', $2, 0.25, 2)", hace, compra)
    tick = await _primer_tick()
    for clave in ("rows", "scalp", "books"):
        fila, = tick[clave]
        assert isinstance(fila.pop("ts"), str)
    assert tick["rows"] == [{"symbol": "BTC", "last_px": 100000.0, "delta_5s": 2.0, "whale_delta_5s": 1.5, "trade_count": 3}]
    assert tick["scalp"] == [{"symbol": "BTCUSDT_PERP.A", "last_px": 100000.0, "fut_delta_5s": 2.0, "large_delta_5s": 1.5,
                              "trade_count": 3}]
    assert tick["books"] == [{"symbol": "BTCUSDT_PERP.A", "spread_bps": 7.0, "imbalance_l5": 0.25}]


async def _publica(conn: asyncpg.Connection) -> None:
    """El NOTIFY del colector, cuando la API ya escucha."""
    for _ in range(200):
        if libro_lectura.RELEVO.estado == "escuchando":
            break
        await asyncio.sleep(0.05)
    assert libro_lectura.RELEVO.estado == "escuchando"
    await conn.execute("SELECT pg_notify($1, $2)", CANAL, json.dumps(AVISO))


async def test_libro_vivo(base):
    """Por websocket: `inicio` sin ningun libro, y el libro en cuanto el colector lo publica."""
    async with abierta("websocket", A + "libro/vivo", f"symbol=BTC&venues={VENUE}&niveles=2") as dame:
        assert (await dame())["type"] == "websocket.accept"
        inicio = json.loads((await dame())["text"])
        assert isinstance(inicio.pop("as_of"), str) and isinstance(inicio.pop("relevo"), str)
        assert inicio == {"tipo": "inicio", "symbol": "BTC", "venues": [VENUE], "paso": "1", "paso_base": "1", "niveles": 2}
        await _publica(base)
        libro = json.loads((await dame())["text"])
        assert isinstance(libro.pop("api_ms"), int) and libro == LIBRO


@pytest.mark.parametrize(("consulta", "token", "estado"), [
    ("symbol=NADA", "t", 422), ("symbol=BTC&niveles=0", "t", 422), ("symbol=BTC", "otro", 403)])
async def test_libro_vivo_invalido(base, consulta, token, estado):
    async with abierta("websocket", A + "libro/vivo", consulta, **{"x-internal-token": token}) as dame:
        inicio = await dame()
        assert (inicio["type"], inicio["status"]) == ("websocket.http.response.start", estado)


async def test_libro_ultimo(base):
    """Por GET: antes de oir nada, `sin_dato` con su motivo en cada venue y ninguna cifra; despues, lo ultimo oido."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost", headers=CABECERAS) as c:
        r = await c.get(A + "libro/ultimo", params={"symbol": "BTC"})
        assert r.status_code == 200, r.text
        assert r.json()["libros"] == [{"tipo": "sin_dato", "venue": v, "symbol": "BTC", "motivo": libro_lectura.SIN_DATO}
                                      for v in VENUES]
        await _publica(base)
        for _ in range(200):
            if libro_lectura.RELEVO.ultimo:
                break
            await asyncio.sleep(0.05)
        r = await c.get(A + "libro/ultimo", params={"symbol": "BTC", "venues": VENUE})
        libro, = r.json()["libros"]
        assert libro.pop("edad_ms") >= 0 and isinstance(libro.pop("api_ms"), int) and libro == LIBRO
        assert {k: type(v).__name__ for k, v in r.json().items()} == {
            "as_of": "str", "que": "str", "symbol": "str", "venues": "list", "paso": "str", "paso_base": "str", "niveles": "int",
            "relevo": "str", "libros": "list"}
        for malo in ({"niveles": 0}, {"venues": "nadie"}, {"symbol": "NADA"}):
            r = await c.get(A + "libro/ultimo", params={"symbol": "BTC", **malo})
            assert r.status_code == 422 and set(r.json()) == {"detail"}, (malo, r.text)


async def test_static():
    """Un fichero de static/ por su camino, tal cual; el que no existe, 404."""
    hoja = next(f for f in sorted(api.STATIC_DIR.rglob("*.css")) if f.stat().st_size)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost") as c:
        r = await c.get(f"/static/{hoja.relative_to(api.STATIC_DIR)}")
        assert r.status_code == 200 and r.content == hoja.read_bytes()
        assert r.headers["content-type"].startswith("text/css")
        assert (await c.get("/static/no-existe.css")).status_code == 404


# ruta -> la prueba de aqui que la pide (lo comprueba tests/test_ruta_a_ruta_censo.py)
CASOS: dict[str, Any] = {}
VIVAS = {"stream": test_stream, "libro/vivo": test_libro_vivo, "libro/ultimo": test_libro_ultimo, "/static": test_static}
