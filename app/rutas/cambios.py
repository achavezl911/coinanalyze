"""T52-A · GET /api/cambios: los cambios de estado de una moneda (tabla `cambio`, app/cambios_pasada.py), con lo que se midio de cada
clase. Solo lee; la tabla lo guarda todo y el tope de tres por hora es de lo que se ENSEÑA: lo que no cabe va en `mas`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import APIRouter, HTTPException, Request

from app import cambios as k
from app.cambios_pasada import LATIDO, lee_detalle
from app.config import WS_SYMBOL_MAP
from app.rutas.comun import rechaza_parametros_desconocidos, validate_symbol
from app.scalp_logic import resolve_matrix_as_of

router = APIRouter()

DIAS_DEFECTO, DIAS_MAX = 1, 31
PARADA = timedelta(minutes=5)  # la pasada va cada minuto

FILAS_SQL = """
SELECT DISTINCT ON (clase, conocido_en) id, conocido_en, escrito_en, clase, de, a, lado, fuente, n, caso::text AS caso, version
  FROM cambio
 WHERE symbol = $1 AND conocido_en >= $2 AND conocido_en <= $3
 ORDER BY clase, conocido_en, version DESC
"""
ESTADO_SQL = "SELECT mirado_en, fallo_desde, sin_mirar::text AS sin_mirar FROM cambio_estado WHERE symbol = $1"
# Por corte y bolsa ($2 id, $3 bolsa, $4 inicio, $5 hasta donde se mira): su primer tramo de cinco minutos o mas sin escuchar
COBERTURA_SQL = """
SELECT c.id, c.venue, extract(epoch FROM g.desde)::bigint AS desde, extract(epoch FROM g.hasta)::bigint AS hasta
  FROM unnest($2::bigint[], $3::text[], $4::timestamptz[], $5::timestamptz[]) AS c(id, venue, inicio, fin)
  LEFT JOIN LATERAL (
    SELECT q.desde, q.hasta
      FROM (SELECT m.ts + interval '1 minute' AS desde, lead(m.ts, 1, c.fin) OVER (ORDER BY m.ts) AS hasta
              FROM (SELECT c.inicio - interval '1 minute' AS ts
                    UNION ALL
                    SELECT o.ts FROM orderflow_cobertura o
                     WHERE o.symbol = $1 AND o.venue = c.venue AND o.ts >= c.inicio AND o.ts < c.fin AND o.segundos >= 30) m) q
     WHERE q.hasta - q.desde >= interval '5 minutes'
     ORDER BY q.desde LIMIT 1) g ON true
"""
SIGUE = k.DIA  # lo que se mira detras de un corte, si no hay otro antes
PODA_SQL = "SELECT min(ts) FROM orderflow_cobertura WHERE symbol = $1 AND segundos = 60"  # lo de antes ya se podo: no es un hueco


def _hora(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


def clases_pedidas(clases: str | None) -> list[str]:
    """Las de la lista, separadas por comas; `hueco` y `tendencia`, `pasivo`, `divergencia` o `funding` son todas las suyas."""
    if clases is None:
        return list(k.CLASES)
    out = []
    for pedida in dict.fromkeys(clases.split(",")):
        suyas = [c for c in k.CLASES if c == pedida or c.partition("_")[0] == pedida]
        if not suyas:
            raise HTTPException(status_code=422, detail=f"clases: no conozco «{pedida[:40]}»; hay {', '.join(k.CLASES)}")
        out += [c for c in suyas if c not in out]
    return out


def sin_mirar(latido: Any, clases: list[str], ahora: datetime) -> list[dict[str, Any]]:
    """Las clases que no se pudieron mirar, desde cuando y por que. Si la pasada no corre, ninguna se esta mirando."""
    if latido is None:
        return [{"clase": c, "desde": None, "motivo": "la pasada que mira los cambios no ha corrido nunca en esta base"} for c in clases]
    if latido["status"] != "ok" or ahora - latido["updated_at"] > PARADA:
        desde = _hora(latido["updated_at"])
        por = "la última pasada falló" if latido["status"] != "ok" else "la pasada que mira los cambios está parada"
        return [{"clase": c, "desde": desde, "motivo": por} for c in clases]
    return [{"clase": c, "desde": None if letra == "r" else k.iso(e), "motivo": k.MOTIVOS[letra]}  # sin registro no hay un «desde»
            for c, e, letra in lee_detalle(latido["detail"]) if c in clases]


async def leer(conn: asyncpg.Connection, symbol: str, desde: datetime, clases: list[str], ahora: datetime) -> dict[str, Any]:
    activo = WS_SYMBOL_MAP[symbol]
    # una hora antes: el primero de la lista puede contradecir a uno que ya no sale
    crudas = await conn.fetch(FILAS_SQL, symbol, desde - timedelta(seconds=k.CONTRA_S), ahora)
    filas = [{**dict(f), "e": int(f["conocido_en"].timestamp())} for f in crudas]
    valen = [f for f in filas if f["de"] != f["a"]]
    contra, horas = k.contradicciones(valen), {f["id"]: f["e"] for f in valen}
    dentro = [f for f in filas if f["conocido_en"] >= desde and f["clase"] in clases]
    caben, mas = k.reparte([f for f in dentro if f["de"] != f["a"]])
    cambios = []
    for f in caben:
        caso, medido = k.json.loads(f["caso"]), k.medido(f["clase"], f["a"])
        otros = contra.get(f["id"], [])
        cambios.append({
            "id": f["id"], "hora": _hora(f["conocido_en"]), "escrito_en": _hora(f["escrito_en"]), "symbol": symbol, "clase": f["clase"],
            "de": f["de"], "a": f["a"], "lado": f["lado"], "fuente": f["fuente"], "n": f["n"], "version": f["version"],
            "clase_medida": medido["clase_medida"], "medido": medido, "caso": caso,
            "texto": k.texto(activo, f["clase"], f["de"], f["a"], caso), "contradice": otros,
            "aviso_en_contra": k.en_contra([horas[i] for i in otros]),
        })
    estado = await conn.fetchrow(ESTADO_SQL, symbol)
    return {
        "symbol": symbol, "ahora": _hora(ahora), "desde": _hora(desde), "clases": clases, "tope_por_hora": k.TOPE_HORA, "cambios": cambios,
        "mas": mas,
        "retirados": [{"id": f["id"], "hora": _hora(f["conocido_en"]), "clase": f["clase"], "escrito_en": _hora(f["escrito_en"]),
                       "motivo": "con los datos corregidos después, ese cambio ya no sale"} for f in dentro if f["de"] == f["a"]],
        "sin_mirar": sin_mirar(latido, clases, ahora),
    }


@router.get("/api/cambios")
async def cambios_endpoint(request: Request, symbol: str, desde: datetime | None = None, clases: str | None = None) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "desde", "clases"))
    selected, pedidas = validate_symbol(symbol), clases_pedidas(clases)
    if desde is not None and desde.tzinfo is None:
        raise HTTPException(status_code=422, detail="desde: falta la zona horaria (por ejemplo, 2026-12-22T00:00:00Z)")
    async with request.app.state.pool.acquire() as conn:
        ahora = await resolve_matrix_as_of(conn)
        inicio = ahora - timedelta(days=DIAS_DEFECTO) if desde is None else desde
        if not ahora - timedelta(days=DIAS_MAX) <= inicio <= ahora:
            raise HTTPException(status_code=422, detail=f"desde: entre hace {DIAS_MAX} días y ahora")
        # la hora entera: si no, el tope de la primera dependeria de por donde se corta
        inicio = datetime.fromtimestamp(int(inicio.timestamp()) // k.HORA * k.HORA, UTC)
        return await leer(conn, selected, inicio, pedidas, ahora)
