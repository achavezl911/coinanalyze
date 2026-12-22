"""T57 · las GET de funding, base y carry por bolsa; la logica, en app/funding_bolsas.py. app/api.py las monta con
include_router. Describen: ninguna dice que hacer ni adelanta direccion."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.config import activo_pedido
from app.funding_bolsas import base_trimestrales, carry_bolsas, funding_bolsas
from app.funding_pago import ACTIVOS
from app.rutas.comun import rechaza_parametros_desconocidos

router = APIRouter()


@router.get("/api/funding/bolsas")
async def funding_por_bolsa(request: Request, symbol: str) -> dict[str, Any]:
    """El ultimo pago de cada bolsa en % por 8 h con su intervalo real, el previsto, la media de 3 dias y su puesto en 90."""
    rechaza_parametros_desconocidos(request, ("symbol",))
    symbol = activo_pedido(symbol)
    if symbol not in ACTIVOS:
        raise HTTPException(status_code=422, detail=f"symbol: uno de {', '.join(ACTIVOS)}")
    async with request.app.state.pool.acquire() as conn:
        return await funding_bolsas(conn, symbol, await conn.fetchval("SELECT now()"))


@router.get("/api/base/trimestrales")
async def base_de_trimestrales(request: Request, symbol: str) -> dict[str, Any]:
    """La base de cada trimestral contra su indice, en % y al ano, y al lado la del perpetuo y su funding."""
    rechaza_parametros_desconocidos(request, ("symbol",))
    symbol = activo_pedido(symbol)
    if symbol not in ACTIVOS:
        raise HTTPException(status_code=422, detail=f"symbol: uno de {', '.join(ACTIVOS)}")
    async with request.app.state.pool.acquire() as conn:
        return await base_trimestrales(conn, symbol, await conn.fetchval("SELECT now()"))


@router.get("/api/carry/bolsas")
async def carry_por_bolsa(request: Request, symbol: str, dias: Annotated[int, Query(ge=1, le=90)] = 7) -> dict[str, Any]:
    """Lo que cobro el corto en `dias`, lo que cuestan las dos patas y lo que queda. SIN CALIBRAR."""
    rechaza_parametros_desconocidos(request, ("symbol", "dias"))
    symbol = activo_pedido(symbol)
    if symbol not in ACTIVOS:
        raise HTTPException(status_code=422, detail=f"symbol: uno de {', '.join(ACTIVOS)}")
    async with request.app.state.pool.acquire() as conn:
        return await carry_bolsas(conn, symbol, dias, await conn.fetchval("SELECT now()"))
