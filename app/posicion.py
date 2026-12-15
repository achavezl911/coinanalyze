"""GET /api/posicion (fase 2, PR 10 / T30b): la posicion abierta que el bot ya publica, con la hora de entrada, el maximo
a favor y en contra desde ella y el funding pagado estimado. Solo lectura: UNA consulta a estado->'posiciones' de la fila
'bot' de bot_estado (nunca historial ni otras claves), mas las velas de 1 min y el funding de 5 min del simbolo.

La respuesta se construye SOLO con campos de una lista blanca: lo que el bot (o una fila plantada) traiga de mas no sale.

Las velas y la tasa proceden de la serie *_PERP.A que guarda Coinalyze. Pueden diferir de las del exchange del bot.

- max_favor, max_contra y cobertura solo cuentan velas cerradas de 1 min que empiezan despues de abierta_ts.
  Largo: max(high) - entrada y entrada - min(low). Corto al reves. Cobertura = minutos con vela / minutos esperados.
- funding_pagado estima tasa x cantidad x entrada en cada liquidacion con abierta_ts < T <= ahora. Se suponen las
  00, 08 y 16 UTC. La tasa es fr_close / 100 del primer cubo de funding_rate de 5 min con T + 15 <= ts <= T + 60 min:
  la serie es una escalera y los cubos T, T + 5 y T + 10 pueden llevar aun la tasa anterior; la liquidada esta en T + 15.
  Nunca un cubo con ts < T + 15. cubo_ts dice de que cubo sale cada tasa.
  Positivo = pagado (el largo paga con tasa positiva), negativo = cobrado."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import MARKET_SYMBOL_CATALOG

VIEJA_S = 300  # el mismo umbral de harness/bin/posiciones
LIQUIDACION_H = (0, 8, 16)
CAMPOS_BOT = ("symbol", "lado", "cantidad", "entrada", "marca", "liquidacion", "stop", "objetivo", "apalancamiento",
              "pnl_abierto", "actualizada")
VELAS_SQL = (
    "SELECT count(*) AS n, max(high) AS alto, min(low) AS bajo, max(ts) AS hasta FROM ohlcv"
    " WHERE symbol = $1 AND interval = '1min' AND ts >= $2 AND ts < $3")
TASAS_SQL = """
    SELECT t, c.fr_close AS tasa, c.ts AS cubo
    FROM unnest($2::timestamptz[]) AS liquidaciones(t)
    LEFT JOIN LATERAL (SELECT ts, fr_close FROM funding_rate
                       WHERE symbol = $1 AND interval = '5min'
                         AND ts BETWEEN t + interval '15 minutes' AND t + interval '60 minutes' AND ts <= $3
                       ORDER BY ts LIMIT 1) c ON true
    ORDER BY t
"""


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _fecha(x: Any) -> datetime | None:
    if not isinstance(x, str) or not x:
        return None
    try:
        t = datetime.fromisoformat(x.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _num(x: Any) -> float | None:
    return float(x) if isinstance(x, int | float) and not isinstance(x, bool) and x == x else None


def agregado(symbol: Any) -> str | None:
    """El simbolo de ohlcv y funding_rate del par lineal del bot (futures_pair del catalogo)."""
    return next((m.symbol for m in MARKET_SYMBOL_CATALOG if m.futures_pair == symbol), None)


def liquidaciones(desde: datetime, hasta: datetime) -> list[datetime]:
    """Las horas de liquidacion T con desde < T <= hasta."""
    t, out = desde.replace(minute=0, second=0, microsecond=0), []
    while t <= hasta:
        if t > desde and t.hour in LIQUIDACION_H:
            out.append(t)
        t += timedelta(hours=1)
    return out


async def excursion(conn, sym: str | None, lado: str, entrada: float | None, abierta: datetime | None,
                    ahora: datetime) -> dict:
    nada = {"max_favor": None, "max_contra": None}
    if abierta is None:
        return nada | {"excursion": {"motivo": "sin abierta_ts: el bot aun no asigna vida a la posicion"}}
    if not entrada or sym is None:
        return nada | {"excursion": {"motivo": "sin entrada o simbolo sin velas en el catalogo"}}
    desde = abierta.replace(second=0, microsecond=0) + timedelta(minutes=1)
    hasta = ahora.replace(second=0, microsecond=0)
    esperadas = max(int((hasta - desde).total_seconds() // 60), 0)
    r = await conn.fetchrow(VELAS_SQL, sym, desde, hasta)
    info = {"fuente": f"ohlcv 1min {sym}", "desde": _iso(desde), "hasta": _iso(r["hasta"]), "velas": r["n"],
            "esperadas": esperadas, "cobertura": round(r["n"] / esperadas, 4) if esperadas else None, "motivo": None}
    if not r["n"]:
        return nada | {"excursion": info | {"motivo": "sin velas de 1 min desde abierta_ts"}}
    arriba, abajo = r["alto"] - entrada, entrada - r["bajo"]
    favor, contra = (arriba, abajo) if lado == "largo" else (abajo, arriba)
    return {"max_favor": {"precio": favor, "pct": round(favor / entrada * 100, 4)},
            "max_contra": {"precio": contra, "pct": round(contra / entrada * 100, 4)}, "excursion": info}


async def funding(conn, sym: str | None, lado: str, cantidad: float | None, entrada: float | None,
                  abierta: datetime | None, ahora: datetime) -> dict:
    regla = ("tasa x cantidad x entrada en cada liquidacion T de 00, 08 y 16 UTC; tasa = fr_close/100 del primer"
             " cubo de 5 min con T + 15 <= ts <= T + 60 min (cubo_ts); positivo = pagado")
    if abierta is None:
        return {"funding_pagado": None, "funding": {"regla": regla, "motivo": "sin abierta_ts", "liquidaciones": []}}
    if sym is None or not cantidad or not entrada:
        return {"funding_pagado": None, "funding": {"regla": regla, "motivo": "sin cantidad, entrada o simbolo",
                                                   "liquidaciones": []}}
    ts = liquidaciones(abierta, ahora)
    signo, filas, falta = (1 if lado == "largo" else -1), [], []
    for t, pct, cubo in await conn.fetch(TASAS_SQL, sym, ts, ahora):
        if pct is None:
            falta.append(_iso(t))
            continue
        filas.append({"ts": _iso(t), "cubo_ts": _iso(cubo), "tasa_pct": pct, "nocional": cantidad * entrada,
                      "pagado": signo * pct / 100 * cantidad * entrada})
    if falta:
        return {"funding_pagado": None, "funding": {"regla": regla, "liquidaciones": filas,
                                                   "motivo": f"falta la tasa de {', '.join(falta)} en funding_rate {sym}"}}
    return {"funding_pagado": sum(f["pagado"] for f in filas),
            "funding": {"regla": regla, "liquidaciones": filas, "motivo": None}}


async def posicion(conn, ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now(UTC)
    fila = await conn.fetchrow("SELECT estado->'posiciones' AS p FROM bot_estado WHERE clave = 'bot'")
    base = {"estado": "sin_dato", "leida": None, "edad_s": None, "motivo": None, "posiciones": []}
    if fila is None:
        return base | {"motivo": "bot_estado sin la fila del bot"}
    p = json.loads(fila["p"]) if isinstance(fila["p"], str) else fila["p"]
    if not isinstance(p, dict):
        return base | {"motivo": "el bot no publica posiciones"}
    if p.get("motivo"):
        return base | {"motivo": str(p["motivo"])}
    leida = _fecha(p.get("leida"))
    if leida is None:
        return base | {"motivo": "el bot aun no tiene una lectura buena de position/list"}
    edad = int((ahora - leida).total_seconds())
    out = []
    for x in p.get("lista") if isinstance(p.get("lista"), list) else []:
        if not isinstance(x, dict):
            continue
        d = {k: x.get(k) if k in ("symbol", "lado", "actualizada") else _num(x.get(k)) for k in CAMPOS_BOT}
        abierta, sym = _fecha(x.get("abierta")), agregado(x.get("symbol"))
        d["abierta_ts"] = _iso(abierta)
        d |= await excursion(conn, sym, d["lado"], d["entrada"], abierta, ahora)
        d |= await funding(conn, sym, d["lado"], d["cantidad"], d["entrada"], abierta, ahora)
        out.append(d)
    estado = "vieja" if edad > VIEJA_S else "abierta" if out else "sin_posicion"
    return {"estado": estado, "leida": _iso(leida), "edad_s": edad, "motivo": None, "posiciones": out}
