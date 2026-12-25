from __future__ import annotations

import asyncio
import hmac
import logging
import signal
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from ipaddress import ip_address, ip_network

import asyncpg
from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import conexiones, derivados_lectura, libro_lectura, rutas_marcadas
from app.db import (
    create_pool,
    heartbeat,
)
from app.entradas import resultados as entradas_resultados
from app.logging_setup import configure_logging
from app.rutas import contexto as rutas_contexto
from app.rutas import estructura as rutas_estructura
from app.rutas import libro as rutas_libro
from app.rutas import operacion as rutas_operacion
from app.rutas import orderflow as rutas_orderflow
from app.rutas import paginas as rutas_paginas
from app.rutas import scalp as rutas_scalp
from app.rutas import senales as rutas_senales
from app.rutas import series as rutas_series
from app.rutas.comun import (
    SETTINGS,
    STATIC_DIR,
)

LOGGER = logging.getLogger(__name__)
configure_logging(SETTINGS.LOG_LEVEL)


async def _asienta_resultados(pool: asyncpg.Pool) -> None:
    """EL RESULTADO DE CADA DISPARADO SE GUARDA AUNQUE NADIE MIRE (campana 139, E3): cada RESULTADOS_CADA_S,
    lo FINAL que aun no esta en entrada_resultado (app/entradas/resultados.py). Un fallo se apunta y se
    reintenta en la vuelta siguiente: ningun resultado se pierde por esperar, porque se guarda desde la base."""
    while True:
        try:
            async with pool.acquire() as conn:
                await entradas_resultados.asentar_pendientes(conn)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - se apunta y se reintenta
            LOGGER.exception("entradas: asentar los resultados finales fallo; se reintenta")
        await asyncio.sleep(entradas_resultados.RESULTADOS_CADA_S)


# LA PARADA ENTERA, CONTADA DESDE LA SENAL (L35-P): a los PARADA_S se corta lo que quede, y el proceso acaba antes de 12 s.
# De ahi salen hasta 10 s que uvicorn da a las peticiones en vuelo (--timeout-graceful-shutdown 10) y, con lo que sobre, el
# ultimo volcado y el cierre de las conexiones. Sin tope, con una base que no contesta systemd lo mataba a los 20 s.
PARADA_S = 11.0


def _anota_la_senal(vistas: list[float]) -> Callable[[], None]:
    """Apunta en ``vistas`` cuando llega cada SIGTERM o SIGINT y se la pasa al manejador que hubiera (el de uvicorn), que
    es quien para. El cierre del lifespan empieza despues de esperar a las peticiones y no sabe cuanto espero. Devuelve
    como dejarlo todo como estaba. Fuera del hilo principal (las pruebas) no hay senales que mirar."""
    puestos = []
    if threading.current_thread() is threading.main_thread():
        for senal in (signal.SIGTERM, signal.SIGINT):
            anterior = signal.getsignal(senal)
            if not callable(anterior):
                continue

            def anota(numero, marco, anterior=anterior):
                vistas.append(time.monotonic())
                anterior(numero, marco)

            signal.signal(senal, anota)
            puestos.append((senal, anota, anterior))

    def repone() -> None:
        for senal, puesto, anterior in puestos:
            if signal.getsignal(senal) is puesto:
                signal.signal(senal, anterior)

    return repone


async def _para(tareas: tuple[asyncio.Task, ...], pool: asyncpg.Pool, hasta: float) -> None:
    """Cancela las tareas, espera a que acaben (la de las rutas marcadas hace su ultimo volcado) y cierra las conexiones,
    todo antes de ``hasta`` (reloj monotonico). Lo que no haya acabado entonces se corta, y se apunta."""
    for tarea in tareas:
        tarea.cancel()
    _, colgadas = await asyncio.wait(tareas, timeout=max(0.0, hasta - time.monotonic()))
    try:
        await asyncio.wait_for(pool.close(), max(0.0, hasta - time.monotonic()))
    except TimeoutError:
        for tarea in colgadas:
            tarea.cancel()
        pool.terminate()
        LOGGER.warning("parada: la base no contesto a tiempo; se cortan sus conexiones (%d tareas sin acabar)", len(colgadas))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = await create_pool(SETTINGS, application_name="coinalyze-api", espera_s=conexiones.ESPERA_API_S)
    app.state.pool = pool
    async with pool.acquire() as conn:
        await heartbeat(conn, "api")
    asienta = asyncio.create_task(_asienta_resultados(pool))
    marcadas = asyncio.create_task(rutas_marcadas.vigila(pool))  # T20: el uso de las rutas marcadas
    senales: list[float] = []
    repone = _anota_la_senal(senales)
    try:
        yield
    finally:
        repone()
        await _para((asienta, marcadas), pool, (senales[0] if senales else time.monotonic()) + PARADA_S)


app = FastAPI(
    title="Coinalyze Operator Dashboard",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    default_response_class=JSONResponse,
    lifespan=lifespan,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(SETTINGS.TRUSTED_HOSTS))


def valid_internal_token(request: Request) -> bool:
    # En bytes, que compare_digest no admite texto con acentos: starlette lee la cabecera como latin-1 y con eso vuelve a ser la que llego.
    token = (request.headers.get("X-Internal-Token") or "").encode("latin-1")
    return bool(SETTINGS.API_INTERNAL_TOKEN) and hmac.compare_digest(token, SETTINGS.API_INTERNAL_TOKEN.encode())


def client_ip_allowed(request: Request) -> bool:
    allowed_cidrs = tuple(SETTINGS.API_INTERNAL_ALLOWED_CIDRS or ())
    if not allowed_cidrs:
        return False
    host = request.client.host if request.client else ""
    if not host:
        return False
    try:
        client_ip = ip_address(host)
    except ValueError:
        return False
    return any(client_ip in ip_network(cidr, strict=False) for cidr in allowed_cidrs)


@app.middleware("http")
async def response_headers(request: Request, call_next):
    protected = request.url.path.startswith("/api/") or request.url.path == "/metrics"
    if protected:
        if not SETTINGS.API_INTERNAL_TOKEN:
            return JSONResponse(
                status_code=503,
                content={"error": "API_INTERNAL_TOKEN is not configured"},
            )
        if not client_ip_allowed(request):
            return JSONResponse(status_code=403, content={"error": "Forbidden source address"})
        if not valid_internal_token(request):
            return JSONResponse(status_code=403, content={"error": "Forbidden"})
    marca = rutas_marcadas.MARCADAS.get(request.url.path)  # T20: la ruta marcada se cuenta y lo dice
    if marca:
        rutas_marcadas.anota(request.url.path, request.headers.get("user-agent"))
    response = await call_next(request)
    if marca:
        response.headers[rutas_marcadas.CABECERA] = f"marcada-{marca}"
    # OF-6b: SOLO /flujo se deja enmarcar, y solo por el mismo origen (los marcos de /espacio); todo lo demas, nadie
    enmarcable = request.url.path == "/flujo"
    ancestros = "'self'" if enmarcable else "'none'"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "style-src-attr 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
        "font-src 'self'; object-src 'none'; base-uri 'none'; "
        f"frame-ancestors {ancestros}; "
        "form-action 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN" if enmarcable else "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = (
        "no-store" if request.url.path.startswith("/api/") else "no-cache"
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # T19: el 422 nombra el parametro obligatorio que falta
    faltan = [str(e["loc"][-1]) for e in exc.errors() if e.get("type") == "missing" and e.get("loc")]
    return JSONResponse(status_code=422, content={"error": "Invalid parameters", **({"faltan": faltan} if faltan else {})})


@app.exception_handler(conexiones.SinConexion)
async def sin_conexion(request: Request, exc: conexiones.SinConexion) -> JSONResponse:
    """La base no dio conexion (POOL-1): 503 con la frase, tambien en /api/healthz. La causa queda en el log."""
    LOGGER.warning("sin conexion a la base en %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={
        "error": "la base de datos no da conexion y esta peticion se queda sin respuesta; plazas del pool vivas: "
                 f"{conexiones.plazas_dichas(request.app.state.pool) or 'no se sabe'}"})


# Fase 2, PR 25 (T16b) · las series de mercado (velas, cvd, oi, liquidaciones, whale): viven en app/rutas/series.py.
app.include_router(rutas_series.router)


app.include_router(rutas_scalp.router)


app.include_router(rutas_estructura.router)


app.include_router(rutas_senales.router)
app.include_router(rutas_contexto.router)
app.include_router(rutas_operacion.router)  # PR 27: operacion, salud, ia y mesa
app.include_router(rutas_paginas.router)  # PR 27: las paginas


# Fase 2, PR 25 (T16b) · las GET de /api/orderflow/*: viven en app/rutas/orderflow.py.
app.include_router(rutas_orderflow.router)


# Fase 2, PR 25 (T16b) · las GET de /api/libro/*: viven en app/rutas/libro.py (el websocket, aqui abajo).
app.include_router(rutas_libro.router)


# T30a (fase 2, PR 9) · los derivados en vivo: la ruta vive en app/derivados_lectura.py.
app.include_router(derivados_lectura.router)


def websocket_prohibido(websocket: WebSocket) -> str | None:
    """El middleware http de arriba NO corre en un websocket: el token interno y la lista de origenes se miran aqui."""
    if not SETTINGS.API_INTERNAL_TOKEN:
        return "API_INTERNAL_TOKEN is not configured"
    if not client_ip_allowed(websocket):  # type: ignore[arg-type] - lee .client y .headers, que los dos tienen
        return "Forbidden source address"
    if not valid_internal_token(websocket):  # type: ignore[arg-type]
        return "Forbidden"
    return None


@app.websocket("/api/libro/vivo")
async def libro_vivo(websocket: WebSocket) -> None:
    await libro_lectura.vivo(websocket, app.state.pool, SETTINGS.pg_dsn, websocket_prohibido(websocket))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
