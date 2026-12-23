"""T56-B · GET /api/correlacion y GET /api/estacional: dos paneles de contexto. Describen; ninguno dice hacia dónde.

Con /api/cross-asset y /api/orderflow/sesiones no comparten ni un nombre de cifra: aquella da ventanas móviles de 1 h, 4 h y 24 h, y
/api/correlacion, el día UTC y sus 30 días; aquella otra, perfiles de precio, y /api/estacional, la hora contra lo normal."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Query, Request

from app import correlacion, estacional
from app.rutas.comun import rechaza_parametros_desconocidos, validate_symbol
from app.scalp_logic import resolve_matrix_as_of

router = APIRouter()


def _foto(conn: asyncpg.Connection) -> Any:
    return conn.transaction(isolation="repeatable_read", readonly=True)


@router.get("/api/correlacion")
async def correlacion_ruta(request: Request, symbol: str) -> dict[str, Any]:
    """BTC, ETH y SOL entre sí, y BTC con el Nasdaq, el S&P 500, el VIX, el dólar y ETH/BTC, cada cifra con su n."""
    rechaza_parametros_desconocidos(request, ("symbol",))
    canonico = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        t = await resolve_matrix_as_of(conn)
        async with _foto(conn):
            return await correlacion.respuesta(conn, canonico, t)


@router.get("/api/estacional")
async def estacional_ruta(
    request: Request, symbol: str, variable: Literal["volumen", "volatilidad"] = "volumen",
    fecha: Annotated[date | None, Query(description="día UTC del que se piden el tipo de día y la apertura de Nueva York")] = None,
) -> dict[str, Any]:
    """Lo normal por hora UTC, laborables y fin de semana aparte, y la hora en curso contra sus mismos minutos."""
    rechaza_parametros_desconocidos(request, ("symbol", "variable", "fecha"))
    canonico = validate_symbol(symbol)
    async with request.app.state.pool.acquire() as conn:
        t = await resolve_matrix_as_of(conn)
        async with _foto(conn):
            return await estacional.respuesta(conn, canonico, variable, t, fecha)
