"""Estructura de la mesa sobre velas completas, con un único corte para ambos marcos."""

from datetime import datetime, timedelta
from typing import Any

import asyncpg
from fastapi import HTTPException

from app.config import WS_SYMBOL_MAP

POR_ACTIVO = {activo: simbolo for simbolo, activo in WS_SYMBOL_MAP.items()}
DURACION = {"15m": timedelta(minutes=15), "4h": timedelta(hours=4)}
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
        ultima_apertura = ahora - DURACION[marco]
        if marco == "15m":
            # La clave (symbol, interval, ts) exige una fila por apertura exacta antes del LIMIT.
            filas = await conn.fetch(
                """
                SELECT a.ts, a.open AS abre, greatest(a.high, b.high, c.high) AS max,
                       least(a.low, b.low, c.low) AS min, c.close AS cierra
                FROM ohlcv a
                JOIN ohlcv b ON b.symbol=a.symbol AND b.interval=a.interval
                            AND b.ts=a.ts + interval '5 minutes'
                JOIN ohlcv c ON c.symbol=a.symbol AND c.interval=a.interval
                            AND c.ts=a.ts + interval '10 minutes'
                WHERE a.symbol=$1 AND a.interval='5min' AND a.ts <= $2
                  AND a.ts=date_bin('15 minutes', a.ts, 'epoch')
                ORDER BY a.ts DESC LIMIT $3
                """,
                symbol,
                ultima_apertura,
                n,
            )
        else:
            filas = await conn.fetch(
                """
                SELECT ts, open AS abre, high AS max, low AS min, close AS cierra
                FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND ts <= $2
                ORDER BY ts DESC LIMIT $3
                """,
                symbol,
                ultima_apertura,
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
