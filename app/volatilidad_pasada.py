"""T24-A · quién escribe el pronóstico de volatilidad: una tarea que lanza cada pasada de coinalyze-daily (app/daily_agg.py,
_corre: cada hora al segundo 45, y la primera del día a las 00:00:45Z).

Va AL LADO del ciclo diario y no dentro: ni lo espera, ni comparte su transacción, ni su fallo lo toca. A las 00:00:45Z la
última vela de 5 min del día cerrado (23:55Z) puede no haber llegado: se mira cada ESPERA_S hasta las 00:28Z, y si para
entonces no está, ese día se guarda con los retornos que tenga (la regla de los días cortos decide si cuenta). El resto
del día la tarea no encuentra nada que hacer, salvo tras una parada: recupera los días sin escribir y, si hoy no tiene
pronóstico, escribe el de hoy, que queda como tarde. Un pronóstico de un día pasado no se escribe nunca."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

import asyncpg

from app import volatilidad as v
from app.config import WS_SYMBOL_MAP
from app.datos import volatilidad as datos
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)

ESPERA_S = 20.0
ESPERA_HASTA = timedelta(minutes=28)  # dos minutos antes de v.PLAZO


async def _recupera_dias(conn: asyncpg.Connection, symbol: str, antes_de: date) -> list[date]:
    dias = await datos.pendientes(conn, symbol, antes_de)
    if not dias:
        return []
    cierres = await datos.cierres(conn, symbol, dias)
    filas = [(d, varianza, n) for d in dias for varianza, n in [v.varianza_dia(cierres, d)] if varianza is not None]
    return await datos.guarda_dias(conn, symbol, filas) if filas else []


async def _pronostica(conn: asyncpg.Connection, symbol: str, hoy: date) -> str:
    """Los tres métodos o ninguno: se puntúan en los mismos días."""
    if await datos.del_dia(conn, symbol, hoy, v.VERSIONES["har"]) is not None:
        return "ya_estaba"
    coef = v.coeficientes()["activos"].get(WS_SYMBOL_MAP.get(symbol, symbol))
    if coef is None:
        return "sin_coeficientes"
    primero = hoy - timedelta(days=v.HISTORIA)
    guardados = {f["dia"]: (f["varianza"], f["retornos"]) for f in await datos.historia(conn, symbol, hoy)}
    entrada = [guardados.get(primero + timedelta(days=k), (None, 0)) for k in range(v.HISTORIA)]
    logs = [v.log_usable(*x, v.REGLA) for x in entrada]
    har = v.camino(logs, coef["w"], v.REGLA)
    if har is None:
        return "sin_entrada"
    previo = v.ewma_log(v.log_usable(*guardados[d], v.REGLA) for d in sorted(guardados) if d < primero)
    ewma = v.ewma_log(logs, previo)
    varianzas, retornos = [x[0] for x in entrada], [x[1] for x in entrada]
    tarde = {}  # los rivales solo dicen el día, como en M1; None = otra pasada llegó antes
    for metodo, f, estado in (("har", har, None), ("ayer", [math.exp(logs[-1])], None), ("ewma", [math.exp(ewma)], previo)):
        tarde[metodo] = await datos.guarda_pronostico(
            conn, symbol, hoy, metodo, v.VERSIONES[metodo], f, varianzas, retornos, estado)
    return {None: "ya_estaba", True: "tarde", False: "a_tiempo"}[tarde["har"]]


async def pasada(conn: asyncpg.Connection, symbols: Sequence[str], ownership: ServiceOwnership | None = None) -> bool:
    """Una vuelta por los activos, con el reloj de la base. True si hay que volver: falta la última vela de ayer y aún
    hay plazo, o algo falló y aún se llega a tiempo. Lo de un activo no para a los demás."""
    vuelve = False
    for symbol in symbols:
        ahora: datetime = (await conn.fetchval("SELECT clock_timestamp()")).astimezone(UTC)
        hoy = ahora.date()
        cero = v.medianoche(hoy)
        try:
            async with fenced_transaction(conn, ownership):
                espera = ahora < cero + ESPERA_HASTA and not await datos.hay_vela(conn, symbol, cero - v.PASO)
                dias = await _recupera_dias(conn, symbol, hoy - timedelta(days=1) if espera else hoy)
            hecho = "espera_vela"
            if not espera:
                async with fenced_transaction(conn, ownership):
                    hecho = await _pronostica(conn, symbol, hoy)
        except ServiceOwnershipLost:
            raise
        except Exception:  # noqa: BLE001 - se apunta: ni los demás activos ni el ciclo diario pagan por este
            LOGGER.exception("volatilidad_failed symbol=%s", symbol)
            vuelve = vuelve or ahora < cero + v.PLAZO
            continue
        vuelve = vuelve or espera
        if dias or hecho in ("a_tiempo", "tarde", "sin_entrada"):
            LOGGER.info("volatilidad_pasada symbol=%s dia=%s dias_escritos=%d pronostico=%s", symbol, hoy, len(dias), hecho)
    return vuelve


async def vigila(pool: asyncpg.Pool, symbols: Sequence[str], ownership: ServiceOwnership | None = None) -> None:
    """Pasadas hasta que no quede nada que esperar. No lanza nunca, salvo su cancelación."""
    fin = asyncio.get_running_loop().time() + v.PLAZO.total_seconds()
    while True:
        try:
            async with pool.acquire() as conn:
                vuelve = await pasada(conn, symbols, ownership)
        except ServiceOwnershipLost:
            LOGGER.warning("volatilidad_parada reason=ownership_lost")
            return
        except Exception:  # noqa: BLE001 - la base no está: lo dice el ciclo diario; aquí se reintenta
            LOGGER.exception("volatilidad_failed")
            vuelve = True
        if not vuelve or asyncio.get_running_loop().time() + ESPERA_S > fin:
            return
        await asyncio.sleep(ESPERA_S)


def lanza(
    anterior: asyncio.Task[None] | None, pool: asyncpg.Pool, symbols: Sequence[str], ownership: ServiceOwnership | None
) -> asyncio.Task[None]:
    """La tarea de esta pasada, o la anterior si sigue esperando: nunca dos."""
    if anterior is not None and not anterior.done():
        return anterior
    return asyncio.create_task(vigila(pool, symbols, ownership), name="volatilidad")
