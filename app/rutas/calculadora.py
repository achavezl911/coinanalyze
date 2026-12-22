"""T53-A · GET /api/calculadora: cuanto sale por el riesgo dado, que se pierde en el stop y si la liquidacion llega antes. La
cuenta, en app/calculadora.py (pura); aqui, la peticion y el funding previsto de Bybit que guarda app/derivados.py."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import APIRouter, HTTPException, Request

from app import calculadora as calc
from app.config import activo_pedido
from app.derivados import ACTIVOS
from app.rutas.comun import rechaza_parametros_desconocidos

router = APIRouter()
LOGGER = logging.getLogger(__name__)
PARAMETROS = ("symbol", "lado", "entrada", "stop", "riesgo", "apalancamiento", "horas", "tamano")
PLAZO_BASE_S = 3.0
SIN_PREVISION = "esta versión no trae la previsión de volatilidad del día"

# Lo que se sabia en $2: ninguna fila recibida despues. El margen de 1 min en ts es por el reloj del exchange.
ULTIMO_SQL = """
SELECT recibido, funding_previsto, funding_proximo FROM derivados_vivo
 WHERE symbol = $1 AND venue = 'bybit_linear' AND recibido <= $2
   AND ts > $2::timestamptz - interval '1 day' AND ts < $2::timestamptz + interval '1 minute'
 ORDER BY ts DESC LIMIT 1"""
# El proximo pago que se anunciaba justo antes de cada hora en que pudo haber uno ($3 menos h horas).
SONDAS_SQL = """
SELECT h.h, d.funding_proximo FROM unnest($4::int[]) AS h(h)
  LEFT JOIN LATERAL (SELECT x.funding_proximo FROM derivados_vivo x
                      WHERE x.symbol = $1 AND x.venue = 'bybit_linear' AND x.recibido <= $2
                        AND x.ts < $3::timestamptz - make_interval(hours => h.h)
                        AND x.ts > $3::timestamptz - make_interval(hours => h.h) - interval '10 minutes'
                      ORDER BY x.ts DESC LIMIT 1) d ON true"""


async def funding_de(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> tuple[calc.Funding | None, str]:
    """(la ultima tasa prevista de Bybit que se sabia en `ahora`, "") o (None, por que no hay)."""
    u = await conn.fetchrow(ULTIMO_SQL, symbol, ahora)
    if u is None or u["funding_previsto"] is None or u["funding_proximo"] is None:
        return None, "no hay tasa prevista de Bybit en las últimas 24 horas"
    edad = (ahora - u["recibido"]).total_seconds()
    if edad > calc.FUNDING_VIEJO_S:
        return None, f"la última tasa prevista de Bybit es de hace {int(edad // 60)} minutos"
    if u["funding_proximo"] <= ahora:
        return None, "acaba de pasar un pago y todavía no ha llegado la tasa del siguiente"
    filas = await conn.fetch(SONDAS_SQL, symbol, ahora, u["funding_proximo"], list(calc.SONDAS_H))
    intervalo = calc.intervalo_medido(u["funding_proximo"], {f["h"]: f["funding_proximo"] for f in filas}, ahora)
    origen = "medido entre los dos últimos pagos"
    if intervalo is None:
        intervalo = timedelta(hours=float(calc.MERCADOS[symbol].funding_h))
        origen = f"el que publica Bybit, leído el {calc.MERCADOS[symbol].hora[:10]}"
    return calc.Funding(u["funding_previsto"], u["funding_proximo"], intervalo, origen, u["recibido"]), ""


@router.get("/api/calculadora")
async def calculadora(
    request: Request, symbol: str, lado: str, entrada: str, stop: str, riesgo: str, apalancamiento: str, horas: str,
    tamano: str | None = None,
) -> dict[str, Any]:
    """Los numeros llegan como texto para que uno que no vale tenga su frase, y se validan ANTES de leer la base."""
    rechaza_parametros_desconocidos(request, PARAMETROS)
    repetidos = sorted({k for k in PARAMETROS if len(request.query_params.getlist(k)) > 1})
    if repetidos:
        raise HTTPException(status_code=422, detail=f"parámetros repetidos: {', '.join(repetidos)}")
    symbol = activo_pedido(symbol)  # T19: tambien el simbolo canonico
    if symbol not in ACTIVOS:
        raise HTTPException(status_code=422, detail=f"symbol: uno de {', '.join(ACTIVOS)}")
    ahora = datetime.now(UTC)
    datos = (symbol, lado, entrada, stop, riesgo, apalancamiento, horas)
    try:
        calc.calcula(*datos, ahora=ahora, tamano=tamano)
    except calc.Peticion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        async with asyncio.timeout(PLAZO_BASE_S), request.app.state.pool.acquire() as conn:
            funding, motivo = await funding_de(conn, symbol, ahora)
    except (TimeoutError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        # el tamano no sale de la base: se sirve, y el funding queda sin dato
        LOGGER.warning("calculadora: sin funding, la base no contesto (%s)", type(exc).__name__)
        funding, motivo = None, "la base no contestó a tiempo"
    return calc.a_json(calc.calcula(*datos, ahora=ahora, tamano=tamano, funding=funding, funding_motivo=motivo,
                                    sigma_motivo=SIN_PREVISION))
