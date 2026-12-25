"""GET /api/posicion (fase 2, PR 10 / T30b): la posicion abierta que el bot ya publica, con la hora de entrada, el maximo
a favor y en contra desde ella y el funding pagado estimado. Solo lectura: UNA consulta a la fila 'bot' de bot_estado
(estado->'posiciones' y, del libro del bot, las lecturas de sus vidas abiertas; nunca las tablas de su historial), mas las
velas de 1 min y el funding de 5 min del simbolo.

La respuesta se construye SOLO con campos de una lista blanca: lo que el bot (o una fila plantada) traiga de mas no sale.

Las velas y la tasa proceden de la serie *_PERP.A que guarda Coinalyze. Pueden diferir de las del exchange del bot.

- max_favor, max_contra y cobertura solo cuentan velas cerradas de 1 min que empiezan despues de abierta_ts.
  Largo: max(high) - entrada y entrada - min(low). Corto al reves. Cobertura = minutos con vela / minutos esperados.
- funding_pagado estima tasa x cantidad x entrada en cada liquidacion con abierta_ts < T <= ahora. Se suponen las
  00, 08 y 16 UTC. La tasa es fr_close / 100 del primer cubo de funding_rate de 5 min con T + 15 <= ts <= T + 60 min:
  la serie es una escalera y los cubos T, T + 5 y T + 10 pueden llevar aun la tasa anterior; la liquidada esta en T + 15.
  Nunca un cubo con ts < T + 15. cubo_ts dice de que cubo sale cada tasa.
  Positivo = pagado (el largo paga con tasa positiva), negativo = cobrado.
- EL TAMANO Y LA ENTRADA SON LOS DE CADA MOMENTO (BOT-1), no los de ahora: salen de las lecturas de esa vida que el bot
  guarda en su libro (estado->'libro'; app/bot/vidas.py), una por cada tamano y entrada que vio. Un cambio paso entre la
  ultima lectura de antes y el updatedTime de la de despues: una liquidacion ahi dentro no se sabe con que tamano fue, y el
  funding sale null. max_favor y max_contra son los de mayor porcentaje, cada vela contra la entrada de SU tramo; la vela
  del minuto en que la entrada cambia no cuenta (baja la cobertura) y, si el bot no leyo en mas de CAMBIO_S, null. Si el
  libro no tiene esa vida, null y el motivo."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import MARKET_SYMBOL_CATALOG

VIEJA_S = 300  # el mismo umbral de harness/bin/posiciones
LIQUIDACION_H = (0, 8, 16)
CAMBIO_S = 90  # dos lecturas seguidas del bot (una por minuto; vidas.SEGUIDA_MS)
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


def _ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def _de_ms(ms: float) -> datetime:
    return datetime.fromtimestamp(ms / 1000, UTC)


def tramos(claves: Any, x: dict, abierta: datetime) -> tuple[list[tuple], str | None]:
    """[(desde, hasta, cantidad, entrada)], en ms, de la vida abierta en `abierta`: lo que el bot VIO; el ultimo sigue vigente
    (hasta None). Entre el hasta de uno y el desde del siguiente cambio, y no se sabe cuando. O ([], motivo)."""
    k = claves.get(f"{x.get('symbol')}:{'Buy' if x.get('lado') == 'largo' else 'Sell'}") if isinstance(claves, dict) else None
    runs = k.get("runs") if isinstance(k, dict) else None
    if not isinstance(runs, list) or not runs:
        return [], "el bot no guarda con que tamano y entrada estuvo en cada momento"
    try:
        suyas = [r for r in runs if int(str(r[6]).rpartition(":")[2]) // 1000 == _ms(abierta) // 1000]
        if not suyas or suyas[-1] is not runs[-1] or (runs[-1][2], runs[-1][3]) != (x.get("cantidad"), x.get("entrada")):
            raise ValueError
        out: list = []
        for primera, ultima, cantidad, entrada, movida in (r[:5] for r in suyas):
            if out and out[-1][2:] == [cantidad, entrada]:
                out[-1][1] = ultima
                continue
            desde = movida if (out[-1][1] if out else _ms(abierta) - 1) < movida <= primera else primera
            out.append([desde, ultima, cantidad, entrada])
    except (ValueError, TypeError, IndexError):
        return [], "la posicion acaba de cambiar o el libro del bot no la tiene: no se sabe con que tamano y entrada estuvo antes"
    out[-1][1] = None
    if len(out) == 1 or out[0][0] - _ms(abierta) <= CAMBIO_S * 1000:
        out[0][0] = _ms(abierta)
    return [tuple(t) for t in out], None


def vigente(ts: list[tuple], t: datetime) -> tuple[float, float] | None:
    """(cantidad, entrada) en vigor en `t`, o None si cambio alrededor y no se sabe."""
    return next(((q, e) for a, b, q, e in ts if a <= _ms(t) and (b is None or _ms(t) <= b)), None)


async def excursion(conn, sym: str | None, lado: str, entrada: float | None, abierta: datetime | None,
                    ahora: datetime, ts: list[tuple], no_sabe: str | None) -> dict:
    nada = {"max_favor": None, "max_contra": None}
    if abierta is None:
        return nada | {"excursion": {"motivo": "sin abierta_ts: el bot aun no asigna vida a la posicion"}}
    if not entrada or sym is None:
        return nada | {"excursion": {"motivo": "sin entrada o simbolo sin velas en el catalogo"}}
    if no_sabe:
        return nada | {"excursion": {"motivo": no_sabe}}
    desde = abierta.replace(second=0, microsecond=0) + timedelta(minutes=1)
    hasta = ahora.replace(second=0, microsecond=0)
    por_entrada: list = []  # [desde, hasta, entrada]: un cierre parcial no la mueve, y no corta la cuenta
    for a, b, _, e in ts:
        if por_entrada and por_entrada[-1][2] == e:
            por_entrada[-1][1] = b
            continue
        if por_entrada and a - por_entrada[-1][1] > CAMBIO_S * 1000:
            return nada | {"excursion": {"motivo": f"no se sabe la entrada entre {_iso(_de_ms(por_entrada[-1][1]))} y"
                                                   f" {_iso(_de_ms(a))}: el bot no leyo la posicion"}}
        por_entrada.append([a, b, e])
    esperadas = max(int((hasta - desde).total_seconds() // 60), 0)
    n, ultima, favores, contras = 0, None, [], []
    for i, (a, b, e) in enumerate(por_entrada):  # las velas que caben enteras en el tramo
        x0 = _de_ms(-(-a // 60_000) * 60_000) if i else desde
        x1 = hasta if b is None else _de_ms(b // 60_000 * 60_000)
        r = await conn.fetchrow(VELAS_SQL, sym, x0, x1)
        if not r["n"]:
            continue
        n, ultima = n + r["n"], r["hasta"]
        arriba, abajo = r["alto"] - e, e - r["bajo"]
        for xs, v in zip((favores, contras), (arriba, abajo) if lado == "largo" else (abajo, arriba), strict=True):
            xs.append({"precio": v, "pct": round(v / e * 100, 4)})
    info = {"fuente": f"ohlcv 1min {sym}", "desde": _iso(desde), "hasta": _iso(ultima), "velas": n,
            "esperadas": esperadas, "cobertura": round(n / esperadas, 4) if esperadas else None, "motivo": None}
    if not n:
        return nada | {"excursion": info | {"motivo": "sin velas de 1 min desde abierta_ts"}}
    return {"max_favor": max(favores, key=lambda f: f["pct"]), "max_contra": max(contras, key=lambda c: c["pct"]), "excursion": info}


async def funding(conn, sym: str | None, lado: str, cantidad: float | None, entrada: float | None,
                  abierta: datetime | None, ahora: datetime, tr: list[tuple], no_sabe: str | None) -> dict:
    regla = ("tasa x cantidad x entrada en cada liquidacion T de 00, 08 y 16 UTC; tasa = fr_close/100 del primer"
             " cubo de 5 min con T + 15 <= ts <= T + 60 min (cubo_ts); positivo = pagado")
    if abierta is None:
        return {"funding_pagado": None, "funding": {"regla": regla, "motivo": "sin abierta_ts", "liquidaciones": []}}
    if sym is None or not cantidad or not entrada:
        return {"funding_pagado": None, "funding": {"regla": regla, "motivo": "sin cantidad, entrada o simbolo",
                                                   "liquidaciones": []}}
    ts = liquidaciones(abierta, ahora)
    signo, filas, falta, sin_tamano = (1 if lado == "largo" else -1), [], [], []
    for t, pct, cubo in await conn.fetch(TASAS_SQL, sym, ts, ahora):
        if pct is None:
            falta.append(_iso(t))
            continue
        en_t = vigente(tr, t)
        if en_t is None:
            sin_tamano.append(_iso(t))
            continue
        q, e = en_t
        filas.append({"ts": _iso(t), "cubo_ts": _iso(cubo), "tasa_pct": pct, "nocional": q * e, "pagado": signo * pct / 100 * q * e})
    if falta:
        return {"funding_pagado": None, "funding": {"regla": regla, "liquidaciones": filas,
                                                   "motivo": f"falta la tasa de {', '.join(falta)} en funding_rate {sym}"}}
    if sin_tamano:
        return {"funding_pagado": None, "funding": {"regla": regla, "liquidaciones": filas,
                                                   "motivo": no_sabe or f"no se sabe el tamano en {', '.join(sin_tamano)}: cambio alrededor"}}
    return {"funding_pagado": sum(f["pagado"] for f in filas),
            "funding": {"regla": regla, "liquidaciones": filas, "motivo": None}}


async def posicion(conn, ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now(UTC)
    fila = await conn.fetchrow("SELECT estado->'posiciones' AS p, estado->'libro'->'claves' AS claves FROM bot_estado WHERE clave = 'bot'")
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
    claves = json.loads(fila["claves"]) if isinstance(fila["claves"], str) else fila["claves"]
    out = []
    for x in p.get("lista") if isinstance(p.get("lista"), list) else []:
        if not isinstance(x, dict):
            continue
        d = {k: x.get(k) if k in ("symbol", "lado", "actualizada") else _num(x.get(k)) for k in CAMPOS_BOT}
        abierta, sym = _fecha(x.get("abierta")), agregado(x.get("symbol"))
        d["abierta_ts"] = _iso(abierta)
        ts, no_sabe = tramos(claves, d, abierta) if abierta else ([], None)
        d |= await excursion(conn, sym, d["lado"], d["entrada"], abierta, ahora, ts, no_sabe)
        d |= await funding(conn, sym, d["lado"], d["cantidad"], d["entrada"], abierta, ahora, ts, no_sabe)
        out.append(d)
    estado = "vieja" if edad > VIEJA_S else "abierta" if out else "sin_posicion"
    return {"estado": estado, "leida": _iso(leida), "edad_s": edad, "motivo": None, "posiciones": out}
