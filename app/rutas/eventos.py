"""T54-B · GET /api/eventos: los eventos del calendario (IPC, empleo, Fed...), cuánto se mueve el precio alrededor de uno y qué ha hecho
este hasta ahora. La cuenta, en app/eventos.py; aquí, la petición."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app import eventos
from app.rutas.comun import rechaza_parametros_desconocidos, validate_symbol, ventana_pedida

router = APIRouter()
PARAMETROS = ("symbol", "desde", "hasta")


@router.get("/api/eventos")
async def eventos_del_calendario(request: Request, symbol: str, desde: str | None = None, hasta: str | None = None) -> dict[str, Any]:
    """Por omisión, 7 días atrás y 45 adelante. Un `hasta` ya pasado es también el corte: nada posterior entra en la respuesta."""
    rechaza_parametros_desconocidos(request, PARAMETROS)
    selected = validate_symbol(symbol)
    ahora = datetime.now(UTC)
    a, b = ventana_pedida(desde, hasta)
    a, b = a or ahora - eventos.ATRAS, b or ahora + eventos.ADELANTE
    if b <= a:
        raise HTTPException(status_code=422, detail="«desde» cae después del último día que se enseña: hace falta «hasta»")
    if b - a > eventos.MAXIMO:
        raise HTTPException(status_code=422, detail=f"como mucho {eventos.MAXIMO.days} días por petición")
    async with request.app.state.pool.acquire() as conn:
        return await eventos.lee(conn, selected, a, b, ahora)
