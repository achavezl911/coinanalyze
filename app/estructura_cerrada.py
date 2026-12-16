"""Estructura de la mesa sobre velas completas, con un único corte para ambos marcos."""

from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import HTTPException

from app.config import WS_SYMBOL_MAP

POR_ACTIVO = {activo: simbolo for simbolo, activo in WS_SYMBOL_MAP.items()}
DURACION = {"15m": timedelta(minutes=15), "4h": timedelta(hours=4)}
TOPE = timedelta(days=30)  # antiguedad maxima de la busqueda tras un hueco
REGLA = {
    "texto": "la tesis sigue viva mientras la ultima vela cerrada no cierre mas alla del SL; "
    "maximos y minimos de las 3 ultimas cerradas",
    "estado": "sin_calibrar",
}


async def leer(
    conn: asyncpg.Connection, symbol: str, tf: str, n: int, ahora: datetime
) -> dict[str, Any]:
    marcos = tf.split(",")
    if any(m not in DURACION for m in marcos) or len(set(marcos)) != len(marcos):
        raise HTTPException(status_code=422, detail="Marcos admitidos: 15m,4h")

    resultado = {}
    for marco in marcos:
        # Ambos marcos salen de 5 min: la fila '4hour' se reescribe mientras la vela esta en curso.
        # Una vela existe solo con todas sus aperturas exactas de 5 min y su intervalo acabado
        # (apertura < hasta); la ventana trae n intervalos y uno de margen.
        duracion = DURACION[marco]
        paso = duracion.total_seconds()
        hasta = datetime.fromtimestamp(ahora.timestamp() // paso * paso, UTC)
        aperturas = int(paso // 300)
        filas = await conn.fetch(
            """
            SELECT date_bin($2, ts, 'epoch') AS ts, (array_agg(open ORDER BY ts))[1] AS abre,
                   max(high) AS max, min(low) AS min, (array_agg(close ORDER BY ts DESC))[1] AS cierra
            FROM ohlcv
            WHERE symbol=$1 AND interval='5min' AND ts >= $3 AND ts < $4
              AND ts=date_bin('5 minutes', ts, 'epoch')
            GROUP BY 1 HAVING count(*) = $5
            ORDER BY 1 DESC LIMIT $6
            """,
            symbol,
            duracion,
            hasta - (n + 1) * duracion,
            hasta,
            aperturas,
            n,
        )
        if len(filas) < n:
            # Huecos de mas de un intervalo dentro de la ventana: se buscan las n ultimas completas
            # hacia atras por el indice, desde la apertura de cada intervalo, hasta TOPE; si en
            # TOPE no hay n, se sirven las que haya.
            filas = await conn.fetch(
                """
                SELECT a.ts, v.abre, v.max, v.min, v.cierra
                FROM ohlcv a CROSS JOIN LATERAL (
                    SELECT count(*) AS velas, (array_agg(open ORDER BY ts))[1] AS abre,
                           max(high) AS max, min(low) AS min,
                           (array_agg(close ORDER BY ts DESC))[1] AS cierra
                    FROM ohlcv
                    WHERE symbol=$1 AND interval='5min' AND ts >= a.ts AND ts < a.ts + $2
                      AND ts=date_bin('5 minutes', ts, 'epoch')
                ) v
                WHERE a.symbol=$1 AND a.interval='5min' AND a.ts >= $3 AND a.ts < $4
                  AND a.ts=date_bin($2, a.ts, 'epoch') AND v.velas = $5
                ORDER BY a.ts DESC LIMIT $6
                """,
                symbol,
                duracion,
                hasta - TOPE,
                hasta,
                aperturas,
                n,
            )
        cierre = filas[0]["ts"] + DURACION[marco] if filas else None
        resultado[marco] = {
            "cerrada_hasta": cierre,
            "edad_s": int((ahora - cierre).total_seconds()) if cierre else None,
            "velas": [dict(fila) for fila in reversed(filas)],
            "regla": REGLA,
        }
    return {"symbol": WS_SYMBOL_MAP[symbol], "tf": resultado}
