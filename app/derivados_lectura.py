"""T30a (fase 2, PR 9) · GET /api/derivados/vivo?symbol=BTC: el ultimo valor guardado de cada venue (derivados_vivo,
app/derivados.py) con su edad y su estado: ok | viejo (edad > VIEJO_S) | sin_dato (ninguna fila). La edad va desde la
ultima vez que el colector RECIBIO ese valor (`recibido`; su reloj y el de la base son el mismo, el de 140), aunque lleve rato sin
cambiar: `ts` es de cuando cambio (REV-3). no-store: el middleware de app/api.py
lo pone en todo /api/. La difusion en vivo (/api/stream) es el PR 15."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.config import activo_pedido
from app.derivados import ACTIVOS, VENUES, VIEJO_S

router = APIRouter()

ULTIMO_SQL = """
SELECT v.venue, d.ts, d.recibido, d.oi_base, d.oi_usd, d.marca, d.indice, d.funding_previsto, d.funding_proximo,
       extract(epoch FROM now() - d.recibido)::float8 AS edad_s
  FROM unnest($2::text[]) WITH ORDINALITY AS v(venue, n)
  LEFT JOIN LATERAL (SELECT * FROM derivados_vivo x WHERE x.symbol = $1 AND x.venue = v.venue
                      ORDER BY x.ts DESC LIMIT 1) d ON true
 ORDER BY v.n"""
CAMPOS = ("ts", "recibido", "oi_base", "oi_usd", "marca", "indice", "funding_previsto", "funding_proximo")


def _texto(valor: Any) -> Any:
    if isinstance(valor, datetime):
        return valor.isoformat().replace("+00:00", "Z")
    if isinstance(valor, Decimal):
        return format(valor, "f")
    return valor


def venue(fila: Any) -> dict[str, Any]:
    edad = fila["edad_s"]
    estado = "sin_dato" if edad is None else "viejo" if edad > VIEJO_S else "ok"
    return {"venue": fila["venue"], "estado": estado, "edad_s": None if edad is None else round(edad, 1),
            **{c: _texto(fila[c]) for c in CAMPOS}}


@router.get("/api/derivados/vivo")
async def derivados_vivo(request: Request, symbol: str) -> dict[str, Any]:
    desconocidos = sorted(set(request.query_params) - {"symbol"})
    if desconocidos:
        raise HTTPException(status_code=422, detail=f"parametros desconocidos: {', '.join(desconocidos)}")
    symbol = activo_pedido(symbol)  # T19: tambien el simbolo canonico
    if symbol not in ACTIVOS:
        raise HTTPException(status_code=422, detail=f"symbol: uno de {', '.join(ACTIVOS)}")
    async with request.app.state.pool.acquire() as conn:
        filas = await conn.fetch(ULTIMO_SQL, symbol, list(VENUES))
    return {"symbol": symbol, "viejo_s": VIEJO_S, "venues": [venue(f) for f in filas]}
