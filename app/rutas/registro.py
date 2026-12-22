"""T51 · las GET del registro de operaciones: PRIVADAS del dueno, detras del token interno y con no-store (el middleware de
app/api.py, como /api/posicion). La logica, en app/registro/analitica.py. Describen lo que paso: ninguna dice que hacer."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.config import MARKET_SYMBOL_CATALOG
from app.registro import analitica
from app.rutas.comun import rechaza_parametros_desconocidos, validate_symbol

router = APIRouter()


@router.get("/api/registro")
async def registro_de_operaciones(request: Request, symbol: str | None = None,
                                  limite: Annotated[int, Query(ge=1, le=500)] = 100) -> dict[str, Any]:
    """Las operaciones, la mas reciente primero, con lo que se sabia al abrir y como acabo cada una."""
    rechaza_parametros_desconocidos(request, ("symbol", "limite"))
    par = None
    if symbol is not None:
        elegido = validate_symbol(symbol)
        par = next(m.futures_pair for m in MARKET_SYMBOL_CATALOG if m.symbol == elegido)
    async with request.app.state.pool.acquire() as conn:
        return await analitica.registro(conn, par, limite, await conn.fetchval("SELECT now()"))


@router.get("/api/registro/analitica")
async def registro_analitica(request: Request, corte: str = "tendencia") -> dict[str, Any]:
    """Como salieron, partidas por un campo de su contexto. SIN CALIBRAR con menos de 30."""
    rechaza_parametros_desconocidos(request, ("corte",))
    if corte not in analitica.CORTES:
        raise HTTPException(status_code=422, detail=f"corte: uno de {', '.join(analitica.CORTES)}")
    async with request.app.state.pool.acquire() as conn:
        return await analitica.analitica(conn, corte, await conn.fetchval("SELECT now()"))
