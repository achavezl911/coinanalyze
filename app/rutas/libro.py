"""Las GET de /api/libro/* (fase 2, PR 25 · T16b), movidas de app/api.py sin cambiar ninguna respuesta; la logica,
en app/libro_lectura.py. El websocket /api/libro/vivo se queda en app/api.py (el middleware no corre en un
websocket: su puerta esta alli). app/api.py las monta con include_router."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app import libro_lectura, orderflow_lectura
from app.config import activo_pedido
from app.libro import FOTO_S
from app.rutas.comun import (
    SETTINGS,
    VENTANA_POR_DEFECTO,
    _orderflow,
    _utc_iso,
    rechaza_parametros_desconocidos,
    ventana_por_defecto,
)

router = APIRouter()


# OF-4a · EL DATO DEL LIBRO (campana 144): la foto agregada de un rango (el mapa de liquidez) y el libro VIVO por
# websocket (la escalera). La logica vive en app/libro_lectura.py; aqui, como en OF-1, se rechaza lo desconocido y un
# parametro imposible es 422 con su motivo.
@router.get("/api/libro/referencia")
async def libro_referencia(request: Request) -> dict[str, Any]:
    return await _orderflow(request, (), libro_lectura.referencia)


def cada_para(venues: str | None, ventana: timedelta) -> int:
    """El menor multiplo de FOTO_S con el que la ventana cabe en el tope de fotos (venues x instantes): la regla del
    panel (static/libro/libro-calculo.js, cadaPara). Los venues, con el MISMO venues_de de la lectura (un repetido
    cuenta una vez; uno desconocido o la lista vacia, su Peticion). Forma cerrada, sin bucle (L19): n venues caben en
    k = TOPE_FOTOS // n instantes, y ceil(s / cada) <= k pide cada >= ceil(s / k). Con k = 0 ni una foto por venue
    cabe: Peticion, no un bucle sin fin (ceil(s / cada) nunca baja de 1)."""
    n = len(libro_lectura.venues_de(venues))
    instantes = libro_lectura.TOPE_FOTOS // n
    if not instantes:
        raise orderflow_lectura.Peticion(
            f"mas de {libro_lectura.TOPE_FOTOS} fotos aun con un solo instante: pide menos venues")
    minimo = -(-int(ventana.total_seconds()) // instantes)
    return max(FOTO_S, -(-minimo // FOTO_S) * FOTO_S)


FOTOS_PARAMETROS = ("symbol", "desde", "hasta", "venues", "paso", "cada")


@router.get("/api/libro/fotos")
async def libro_fotos(
    request: Request,
    symbol: str = "BTC",
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
    paso: str | None = None,
    cada: Annotated[int | None, Query(ge=1, le=86400)] = None,
) -> dict[str, Any]:
    # T19 (C3): sin parametros, BTC, la ultima hora cerrada y el cada con que cabe en el tope de fotos
    if desde is None and hasta is None and cada is None:
        # L19: antes de la base y en el orden de la lectura (parametros, symbol, venues), su mismo 422
        rechaza_parametros_desconocidos(request, FOTOS_PARAMETROS)
        try:
            orderflow_lectura.activo_de(activo_pedido(symbol))
            cada = cada_para(venues, VENTANA_POR_DEFECTO)
        except orderflow_lectura.Peticion as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    desde, hasta = ventana_por_defecto(desde, hasta)
    return await _orderflow(
        request, FOTOS_PARAMETROS, libro_lectura.fotos,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues, paso=paso, cada=cada,
    )


@router.get("/api/libro/mapa")
async def libro_mapa(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    paso: str | None = None,
    venues: str | None = None,
    estadistica: str = "media",
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "marco", "paso", "venues", "estadistica"), libro_lectura.mapa,
        symbol=symbol, desde=desde, hasta=hasta, marco=marco, paso=paso, venues=venues, estadistica=estadistica,
    )


# 151-A · la capa HONDA del libro (libro_honda), aparte de lo vivo.
@router.get("/api/libro/honda")
async def libro_honda(
    request: Request,
    symbol: str,
    venues: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "venues", "desde", "hasta"), libro_lectura.honda,
        symbol=symbol, venues=venues, desde=desde, hasta=hasta,
    )


@router.get("/api/libro/cobertura")
async def libro_cobertura(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues"), libro_lectura.cobertura,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues,
    )


# OF-4b (campana 145) · el libro VIVO por GET, para cuando el websocket no pasa (el nginx de 140 no lleva Upgrade): lo
# ultimo que la API oyo del relevo, sin tocar la base por peticion; los parametros, los del websocket. La pantalla lo
# sondea cada segundo.
@router.get("/api/libro/ultimo")
async def libro_ultimo(
    request: Request,
    symbol: str,
    venues: str | None = None,
    paso: str | None = None,
    niveles: str | None = None,
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "venues", "paso", "niveles"))
    symbol = activo_pedido(symbol)  # T19: tambien el simbolo canonico
    q = {k: v for k, v in (("symbol", symbol), ("venues", venues), ("paso", paso), ("niveles", niveles)) if v}
    try:
        respuesta = await libro_lectura.ultimo(request.app.state.pool, SETTINGS.pg_dsn, q)
    except orderflow_lectura.Peticion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**respuesta, "as_of": _utc_iso(datetime.now(UTC))}
