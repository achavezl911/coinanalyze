"""T52-A · GET /api/cambios: los cambios de estado de una moneda (tabla `cambio`, app/cambios_pasada.py), con lo que se midio de cada
clase. Solo lee; la tabla lo guarda todo y el tope de tres por hora es de lo que se ENSEÑA: lo que no cabe va en `mas`. Un corte de
captura no gasta sitio, y lo que paso despues con el (volvio, se repuso) se lee de la cobertura al servirlo."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import APIRouter, HTTPException, Request

from app import cambios as k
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


def sin_mirar(estado: Any, clases: list[str], ahora: datetime) -> list[dict[str, Any]]:
    """Las clases que no se pudieron mirar, desde cuando y por que; con `hasta`, las que ya volvieron hace menos de un dia. Si la pasada
    falla o no corre, ninguna se esta mirando desde el primer fallo, o desde la ultima vuelta buena."""
    if estado is None:
        return [{"clase": c, "desde": None, "hasta": None, "motivo": "la pasada que mira los cambios no ha corrido nunca en esta base"} for c in clases]
    lista = k.json.loads(estado["sin_mirar"])
    desde, por = estado["fallo_desde"], "la pasada que mira los cambios está fallando"
    if desde is None and ahora - estado["mirado_en"] > PARADA:
        desde, por = estado["mirado_en"], "la pasada que mira los cambios está parada"
    if desde is not None:
        ya = {x["clase"] for x in lista if x["hasta"] is None}
        lista += [{"clase": c, "desde": int(desde.timestamp()), "hasta": None, "motivo": por} for c in k.CLASES if c not in ya]
    return [{"clase": x["clase"], "desde": None if x["desde"] is None else k.iso(x["desde"]), "hasta": None if x["hasta"] is None else k.iso(x["hasta"]),
             "motivo": x["motivo"]} for x in k.junta_silencios(lista, ahora=int(ahora.timestamp())) if x["clase"] in clases]


async def despues(conn: asyncpg.Connection, symbol: str, cortes: list[dict[str, Any]], ahora: datetime) -> dict[int, tuple[str, dict[str, Any]]]:
    """id -> lo que dice hoy la cobertura de cada corte escrito. Lo que queda sin datos entre un corte y el siguiente es del primero."""
    if not cortes:
        return {}
    t = int(ahora.timestamp()) // 60 * 60
    nuevas = {f["id"]: [b for b in f["caso"]["bolsas"] if b not in f["caso"].get("ya_callaban", ())] for f in cortes}
    inicio = {f["id"]: k.epoch(f["caso"]["inicio"]) for f in cortes}
    pide = [(i, b, inicio[i], min([t, inicio[i] + SIGUE, *(inicio[j] for j in inicio if inicio[j] > inicio[i] and b in nuevas[j])]))
            for i in inicio for b in nuevas[i]]
    filas = await conn.fetch(COBERTURA_SQL, WS_SYMBOL_MAP[symbol], [x[0] for x in pide], [x[1] for x in pide],
                             [datetime.fromtimestamp(x[2], UTC) for x in pide], [datetime.fromtimestamp(x[3], UTC) for x in pide])
    huecos: dict[int, dict[str, tuple[int, int] | None]] = {}
    for f in filas:
        huecos.setdefault(f["id"], {})[f["venue"]] = None if f["desde"] is None else (f["desde"], f["hasta"])
    poda = await conn.fetchval(PODA_SQL, WS_SYMBOL_MAP[symbol])
    return {i: k.que_paso_despues(nuevas[i], inicio[i], huecos[i], t) if poda is None or inicio[i] >= int(poda.timestamp()) else
            ("La cobertura de esas horas ya no se guarda: no se puede decir qué pasó después.", None) for i in inicio}


async def leer(conn: asyncpg.Connection, symbol: str, desde: datetime, clases: list[str], ahora: datetime) -> dict[str, Any]:
    activo = WS_SYMBOL_MAP[symbol]
    # una hora antes: el primero de la lista puede contradecir a uno que ya no sale
    crudas = await conn.fetch(FILAS_SQL, symbol, desde - timedelta(seconds=k.CONTRA_S), ahora)
    filas = [{**dict(f), "e": int(f["conocido_en"].timestamp()), "caso": k.json.loads(f["caso"])} for f in crudas]
    valen = [f for f in filas if f["de"] != f["a"]]
    contra, horas = k.contradicciones(valen), {f["id"]: f["e"] for f in valen}
    dentro = [f for f in filas if f["conocido_en"] >= desde and f["clase"] in clases]
    caben, mas = k.reparte([f for f in dentro if f["de"] != f["a"]])
    cobertura = await despues(conn, symbol, [f for f in caben if f["clase"] == "hueco"], ahora)
    cambios = []
    for f in caben:
        caso, medido, otros = f["caso"], k.medido(f["clase"], f["a"]), contra.get(f["id"], [])
        sigue, hoy = cobertura.get(f["id"], ("", None))
        cambios.append({
            "id": f["id"], "hora": _hora(f["conocido_en"]), "escrito_en": _hora(f["escrito_en"]), "symbol": symbol, "clase": f["clase"],
            "de": f["de"], "a": f["a"], "lado": f["lado"], "fuente": f["fuente"], "n": f["n"], "version": f["version"],
            "clase_medida": medido["clase_medida"], "medido": medido, "caso": caso,
            "texto": f"{k.texto(activo, f['clase'], f['de'], f['a'], caso)} {sigue}".strip(), "cobertura_ahora": hoy, "contradice": otros,
            "aviso_en_contra": k.en_contra([horas[i] for i in otros]),
        })
    estado = await conn.fetchrow(ESTADO_SQL, symbol)
    return {
        "symbol": symbol, "ahora": _hora(ahora), "desde": _hora(desde), "clases": clases, "tope_por_hora": k.TOPE_HORA, "cambios": cambios,
        "mas": mas,
        "retirados": [{"id": f["id"], "hora": _hora(f["conocido_en"]), "clase": f["clase"], "escrito_en": _hora(f["escrito_en"]),
                       "motivo": "con los datos corregidos después, ese cambio ya no sale"} for f in dentro if f["de"] == f["a"]],
        "sin_mirar": sin_mirar(estado, clases, ahora),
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
