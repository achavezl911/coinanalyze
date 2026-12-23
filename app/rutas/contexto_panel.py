"""T56-B · GET /api/correlacion: un panel de contexto. Describe; no dice hacia dónde."""

from __future__ import annotations

from typing import Any

import asyncpg
from fastapi import APIRouter, Request

from app import correlacion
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
