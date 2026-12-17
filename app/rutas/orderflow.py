"""Las GET de /api/orderflow/* (fase 2, PR 25 · T16b), movidas de app/api.py sin cambiar ninguna respuesta; la
logica, en app/orderflow_lectura.py. app/api.py las monta con include_router."""

from __future__ import annotations

from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, HTTPException, Query, Request

from app import orderflow_lectura
from app.rutas.comun import _orderflow, ventana_por_defecto

router = APIRouter()


@router.get("/api/orderflow/referencia")
async def orderflow_referencia(request: Request) -> dict[str, Any]:
    return await _orderflow(request, (), orderflow_lectura.referencia)


FOOTPRINT_TIEMPO_AGOTADO = "la consulta paso de 20 s: pide menos velas o un marco menor"


@router.get("/api/orderflow/footprint")
async def orderflow_footprint(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    paso: str | None = None,
    venues: str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    # REMATE 3 (148): ETH 1d dio «HTTP 500» (medido por el operador el 2026-11-03): la consulta paso del statement_timeout
    # de 20 s (app/db.py) y asyncpg la cancelo. Un tiempo agotado no es un fallo del servidor: 503 con su porque.
    try:
        return await _orderflow(
            request, ("symbol", "desde", "hasta", "marco", "paso", "venues", "unidad"), orderflow_lectura.footprint,
            symbol=symbol, desde=desde, hasta=hasta, marco=marco, paso=paso, venues=venues, unidad=unidad,
        )
    except asyncpg.QueryCanceledError as exc:
        raise HTTPException(status_code=503, detail=FOOTPRINT_TIEMPO_AGOTADO) from exc


@router.get("/api/orderflow/perfil")
async def orderflow_perfil(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    paso: str | None = None,
    venues: str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "paso", "venues", "unidad"), orderflow_lectura.perfil,
        symbol=symbol, desde=desde, hasta=hasta, paso=paso, venues=venues, unidad=unidad,
    )


@router.get("/api/orderflow/cinta")
async def orderflow_cinta(
    request: Request,
    symbol: str,
    venues: str | None = None,
    min_usd: str | None = None,
    minutos: Annotated[int, Query(ge=1, le=2880)] = 60,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "venues", "min_usd", "minutos", "limit"), orderflow_lectura.cinta,
        symbol=symbol, venues=venues, min_usd=min_usd, minutos=minutos, limit=limit,
    )


@router.get("/api/orderflow/grandes")
async def orderflow_grandes(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues", "limit"), orderflow_lectura.grandes,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues, limit=limit,
    )


@router.get("/api/orderflow/cobertura")
async def orderflow_cobertura(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "venues"), orderflow_lectura.cobertura,
        symbol=symbol, desde=desde, hasta=hasta, venues=venues,
    )


# OF-3 · LOS PERFILES (campana 143): el perfil de cada sesion y su compuesto, el TPO y el VWAP de la sesion con sus
# bandas. Solo se anaden rutas; la logica, en app/orderflow_lectura.py, y aqui, como en OF-1, se rechaza lo desconocido.
@router.get("/api/orderflow/sesiones")
async def orderflow_sesiones(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    sesion: str | None = None,
    paso: str | None = None,
    venues: str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "sesion", "paso", "venues", "unidad"), orderflow_lectura.sesiones,
        symbol=symbol, desde=desde, hasta=hasta, sesion=sesion, paso=paso, venues=venues, unidad=unidad,
    )


@router.get("/api/orderflow/tpo")
async def orderflow_tpo(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    sesion: str | None = None,
    paso: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "sesion", "paso", "venues"), orderflow_lectura.tpo,
        symbol=symbol, desde=desde, hasta=hasta, sesion=sesion, paso=paso, venues=venues,
    )


@router.get("/api/orderflow/vwap")
async def orderflow_vwap(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    sesion: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "marco", "sesion", "venues"), orderflow_lectura.vwap,
        symbol=symbol, desde=desde, hasta=hasta, marco=marco, sesion=sesion, venues=venues,
    )


# OF-5a · LOS INDICADORES (campana 146): las series de 5 min de Coinalyze y las liquidaciones sueltas en la ventana y el
# marco del footprint, y la ORDEN AGREGADA de la cinta (vivo: solo lo nuevo). Solo se anaden rutas; la logica, en
# app/orderflow_lectura.py, y aqui, como en OF-1, se rechaza lo desconocido.
@router.get("/api/orderflow/indicadores")
async def orderflow_indicadores(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "marco"), orderflow_lectura.indicadores,
        symbol=symbol, desde=desde, hasta=hasta, marco=marco,
    )


@router.get("/api/orderflow/ordenes")
async def orderflow_ordenes(
    request: Request,
    symbol: str,
    venues: str | None = None,
    min_usd: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    return await _orderflow(
        request, ("symbol", "venues", "min_usd", "desde", "hasta", "limit"), orderflow_lectura.ordenes,
        symbol=symbol, venues=venues, min_usd=min_usd, desde=desde, hasta=hasta, limit=limit,
    )


# T41 PR-3a · las lecturas de «orden grande» (barra Ahora y Zona, matriz de tamanos, tabla spot), cada una con su edad
# y su estado. Solo se anaden rutas; la logica, en app/orderflow_lectura.py, y aqui, como en OF-1, se rechaza lo
# desconocido. dias y horas se validan alli: el 422 dice el tope.
@router.get("/api/orderflow/grandes-ahora")
async def orderflow_grandes_ahora(request: Request, symbol: str) -> dict[str, Any]:
    return await _orderflow(request, ("symbol",), orderflow_lectura.grandes_ahora, symbol=symbol)


@router.get("/api/orderflow/grandes-zona")
async def orderflow_grandes_zona(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    paso: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    return await _orderflow(
        request, ("symbol", "desde", "hasta", "paso"), orderflow_lectura.grandes_zona,
        symbol=symbol, desde=desde, hasta=hasta, paso=paso,
    )


@router.get("/api/orderflow/tamanos")
async def orderflow_tamanos(request: Request, symbol: str, dias: int = 7) -> dict[str, Any]:
    return await _orderflow(request, ("symbol", "dias"), orderflow_lectura.tamanos, symbol=symbol, dias=dias)


@router.get("/api/orderflow/grandes-spot")
async def orderflow_grandes_spot(request: Request, symbol: str, horas: int = 24) -> dict[str, Any]:
    return await _orderflow(request, ("symbol", "horas"), orderflow_lectura.grandes_spot, symbol=symbol, horas=horas)


# T41 PR-3b · la capa «ordenes grandes» del footprint: mismas reglas de ventana, marco, paso y venues que
# /api/orderflow/footprint, para superponerla celda a celda. Un tiempo agotado, 503 como el footprint.
@router.get("/api/orderflow/grandes-capa")
async def orderflow_grandes_capa(
    request: Request,
    symbol: str,
    desde: str | None = None,
    hasta: str | None = None,
    marco: str = "1m",
    paso: str | None = None,
    venues: str | None = None,
) -> dict[str, Any]:
    desde, hasta = ventana_por_defecto(desde, hasta)  # T19
    try:
        return await _orderflow(
            request, ("symbol", "desde", "hasta", "marco", "paso", "venues"), orderflow_lectura.grandes_capa,
            symbol=symbol, desde=desde, hasta=hasta, marco=marco, paso=paso, venues=venues,
        )
    except asyncpg.QueryCanceledError as exc:
        raise HTTPException(status_code=503, detail=FOOTPRINT_TIEMPO_AGOTADO) from exc
