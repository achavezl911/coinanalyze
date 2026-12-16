from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from ipaddress import ip_address, ip_network
from typing import Annotated, Any

import asyncpg
from fastapi import FastAPI, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import derivados_lectura, estructura_cerrada, libro_lectura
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
    rechaza_parametros_desconocidos,
    validate_symbol,
)
from app.scalp_logic import resolve_matrix_as_of

LOGGER = logging.getLogger(__name__)
configure_logging(SETTINGS.LOG_LEVEL)


# Ventanas que alimentan la jerarquia de perfiles y la hipotesis. Una sola definicion: si
# /api/profile y /api/hypothesis usaran listas distintas podrian contradecirse.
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


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = await create_pool(SETTINGS, application_name="coinalyze-api")
    app.state.pool = pool
    async with pool.acquire() as conn:
        await heartbeat(conn, "api")
    asienta = asyncio.create_task(_asienta_resultados(pool))
    try:
        yield
    finally:
        asienta.cancel()
        with suppress(asyncio.CancelledError):
            await asienta
        await pool.close()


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
    token = request.headers.get("X-Internal-Token") or ""
    return bool(SETTINGS.API_INTERNAL_TOKEN) and hmac.compare_digest(
        token, SETTINGS.API_INTERNAL_TOKEN
    )


def client_ip_allowed(request: Request) -> bool:
    allowed_cidrs = tuple(SETTINGS.API_INTERNAL_ALLOWED_CIDRS or ())
    if not allowed_cidrs:
        return True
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
    response = await call_next(request)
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
async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error": "Invalid parameters"})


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


@app.get("/api/estructura/cerrada")
async def estructura_cerrada_endpoint(
    request: Request, symbol: str, tf: str = "15m,4h", n: Annotated[int, Query(ge=1, le=20)] = 3,
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "tf", "n"))
    selected = validate_symbol(estructura_cerrada.POR_ACTIVO.get(symbol, symbol))
    async with app.state.pool.acquire() as conn:
        ahora = await resolve_matrix_as_of(conn)
        return await estructura_cerrada.leer(conn, selected, tf, n, ahora)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
