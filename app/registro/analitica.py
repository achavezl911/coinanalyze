"""T51 · LO QUE SIRVEN GET /api/registro y /api/registro/analitica: la lista de operaciones con su contexto, y como salieron
partidas por UN campo de ese contexto. Solo lectura y privado del dueno: token y no-store, como todo /api/.

  · Con menos de MINIMO (5) operaciones una celda da su cuenta y nada mas: ni porcentaje ni media. Con menos de CALIBRA (30)
    es SIN CALIBRAR y dice cuantas faltan. De ahi en adelante describe lo que paso; tampoco es una ventaja demostrada.
  · Una operacion cuyo campo no esta «ok», o sin cifra segura, no entra en ninguna celda: se cuenta aparte.
  · El intervalo remuestrea DIAS (app/diario/marcador.py) y pide 10 distintos: varias del mismo dia no son varias pruebas.
  · El control son las mismas horas de la rejilla (app/registro/cierre.py), nunca la media del mercado; la diferencia es
    pareada: cada operacion menos su propia hora.
  · operacion_cierre es solo anadir: si closed-pnl corrigio despues la cifra, manda la ultima de bot_evaluacion.
  · Una operacion cuya apertura no se vio (app/registro/apertura.py) no entra en ninguna celda: se cuenta aparte.
  · Cada contexto se lee por campo: el que su version no trae, o trae con otra forma, es sin_dato. Y las excursiones, por la clase
    de su sigma: medida y prevista no son la misma unidad y nunca van en una media.
"""

from __future__ import annotations

import json
import math
import random
import statistics
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from app.config import MARKET_SYMBOL_CATALOG
from app.diario.marcador import N_DIAS, SEMILLA, B
from app.registro.cierre import ESPERA_VELAS, enteros, lista_en
from app.registro.contexto import ATRAS, MINUTO, iso, lee

MINIMO, CALIBRA = 5, 30
DIFERENCIA_PB = 25
POTENCIA = 2 * (1.96 + 0.84) ** 2  # 80 % de verla con un 5 % a dos lados (T51_potencia.tsv)

REGISTRO_SQL = """
SELECT c.posicion, c.symbol, c.lado, c.abierta, c.apertura_vista, c.apertura_de, c.registrada_en, c.version, c.contexto, r.posicion IS NOT NULL AS con_cierre,
       r.cerrada, r.neto_pb, r.r, r.mae_sigmas, r.mfe_sigmas, r.duracion_min, r.motivo, r.minutos_sin_dato,
       r.registrada_en AS cierre_en, r.version AS cierre_version, r.detalle, k.posicion IS NOT NULL AS corregida, k.pnl_usd
  FROM operacion_contexto c
  LEFT JOIN operacion_cierre r ON r.posicion = c.posicion
  LEFT JOIN LATERAL (SELECT e.posicion, e.pnl_usd FROM bot_evaluacion e
                      WHERE e.tipo = 'cierre' AND e.posicion = c.posicion AND e.detalle ? 'correccion'
                      ORDER BY e.ts DESC LIMIT 1) k ON true
 WHERE ($1::text IS NULL OR c.symbol = $1)
 ORDER BY c.abierta DESC, c.posicion LIMIT $2"""
CUENTA_SQL = "SELECT count(*) FROM operacion_contexto WHERE ($1::text IS NULL OR symbol = $1)"
# Las que el bot evaluo y el registro no apunta por viejas (contexto.ATRAS): se cuentan y nada mas
VIEJAS_SQL = """
SELECT count(DISTINCT e.posicion) FROM bot_evaluacion e
 WHERE e.tipo = 'veredicto' AND e.detalle->>'motivo' LIKE 'posicion nueva%'
   AND CASE WHEN e.posicion ~ '^[A-Z0-9]+:(Buy|Sell):[0-9]{1,14}$'
            THEN to_timestamp(split_part(e.posicion, ':', 3)::bigint / 1000.0) < $1::timestamptz END
   AND ($2::text IS NULL OR split_part(e.posicion, ':', 1) = $2)
   AND NOT EXISTS (SELECT 1 FROM operacion_contexto c WHERE c.posicion = e.posicion)"""
# Las cerradas que esperan su fila. Ningun valor de una operacion va de parametro: la base podria apuntarlo en su registro
CERRADAS_SQL = """
WITH fin AS (
  SELECT DISTINCT ON (e.posicion) e.posicion, e.detalle->'ordenes' AS ordenes
    FROM bot_evaluacion e JOIN operacion_contexto c USING (posicion)
   WHERE e.tipo = 'cierre' AND NOT EXISTS (SELECT 1 FROM operacion_cierre r WHERE r.posicion = e.posicion)
   ORDER BY e.posicion, e.ts DESC)
SELECT f.posicion, max(o.cerrada) AS cerrada, count(o.orden) = count(*) AS enteras
  FROM fin f LEFT JOIN LATERAL jsonb_array_elements_text(f.ordenes) AS x(orden) ON true LEFT JOIN bot_operacion o ON o.orden = x.orden
 GROUP BY f.posicion"""
# Y los minutos que les faltan a las cerradas en las ultimas 24 h (lo que se espera por ellos)
FALTAN_SQL = """
WITH fin AS (
  SELECT DISTINCT ON (e.posicion) e.posicion, e.detalle->'ordenes' AS ordenes
    FROM bot_evaluacion e JOIN operacion_contexto c USING (posicion)
   WHERE e.tipo = 'cierre' AND NOT EXISTS (SELECT 1 FROM operacion_cierre r WHERE r.posicion = e.posicion)
   ORDER BY e.posicion, e.ts DESC),
v AS (SELECT c.posicion, s.symbol, c.abierta, (SELECT max(o.cerrada) FROM bot_operacion o
             WHERE o.orden IN (SELECT jsonb_array_elements_text(f.ordenes))) AS cerrada
        FROM fin f JOIN operacion_contexto c USING (posicion)
        JOIN unnest($1::text[], $2::text[]) AS s(par, symbol) ON s.par = c.symbol
       WHERE c.apertura_de <> 'bolsa')
SELECT v.posicion, m.ts FROM v
 CROSS JOIN LATERAL (SELECT generate_series(date_trunc('minute', v.abierta), v.cerrada, interval '1 minute') AS ts
                     EXCEPT SELECT o.ts FROM ohlcv o WHERE o.symbol = v.symbol AND o.interval = '1min'
                        AND o.ts >= date_trunc('minute', v.abierta) AND o.ts <= v.cerrada) m
 WHERE v.cerrada > $3::timestamptz - interval '24 hours' ORDER BY 1, 2"""
APERTURA = {"lecturas": "el bot vio la apertura",
            "ejecuciones": "el bot no vio la apertura; la hora sale de sus ejecuciones en la bolsa",
            "bolsa": "la bolsa da esta hora; la apertura no se vio"}


def _frente(sentido: Any, lado: int, neutro: str) -> str:
    return neutro if not sentido else "a favor" if sentido == lado else "en contra"


def _funding(v: dict, lado: int) -> str:
    x = v["previsto_pct"] * lado
    return "lo paga" if x > 0 else "lo cobra" if x < 0 else "cero"


# corte -> (campo del contexto, su celda a partir de (valor, lado), como se nombra). Los de contexto.SIN_FUENTE se leeran con
# esta forma cuando la suya entre: tendencia {"sentido": 1 | -1 | 0}, tercil «tranquilo | medio | movido», rango {"dentro"}.
CORTES: dict[str, tuple[str, Callable[[Any, int], str], str]] = {
    "tendencia": ("tendencia_4h", lambda v, lado: _frente(v["sentido"], lado, "sin tendencia"), "Tendencia de 4 horas"),
    "tendencia_1d": ("tendencia_1d", lambda v, lado: _frente(v["sentido"], lado, "sin tendencia"), "Tendencia de 1 día"),
    "volatilidad": ("tercil_volatilidad", lambda v, lado: str(v), "Mercado"),
    "rango": ("rango_vivo", lambda v, lado: "dentro" if v["dentro"] else "fuera", "Rango"),
    "sesion": ("sesion", lambda v, lado: str(v), "Horario"),
    "empuje": ("empuja", lambda v, lado: _frente(v["sentido"], lado, "nadie"), "Quien empuja"),
    "funding": ("funding_bybit", _funding, "Funding de Bybit"),
    "moneda": ("", lambda v, lado: str(v), "Moneda"),
    "lado": ("", lambda v, lado: "largo" if lado > 0 else "corto", "Lado"),
}


def _json(x: Any) -> Any:
    return json.loads(x) if isinstance(x, str) else x


def _coma(x: float, cifras: int = 2) -> str:
    return f"{x:.{cifras}f}".replace(".", ",")


def _cifra(f: Any) -> tuple[float | None, float | None, str | None]:
    """(neto_pb, r, motivo de que no haya neto) de un cierre, con la ultima correccion de closed-pnl si la hubo."""
    detalle = _json(f["detalle"])
    if not f["corregida"]:
        sin = detalle.get("sin") or {}
        return f["neto_pb"], f["r"], sin.get("neto_pb") or sin.get("cierre")
    pnl, nominal, riesgo = f["pnl_usd"], detalle.get("nominal_usd"), detalle.get("perdida_stop_usd")
    if pnl is None or not nominal:
        return None, None, "la bolsa corrigió después la cifra y ya no se sabe"
    return round(pnl / nominal * 1e4, 4), round(pnl / riesgo, 4) if riesgo else None, None


def _excursion(f: Any, detalle: dict) -> str:
    if f["mae_sigmas"] is None:
        sin = detalle.get("sin") or {}
        return "sin dato: " + (sin.get("mae") or sin.get("cierre") or "no se pudo medir")
    cifras = f"{_coma(f['mae_sigmas'])} sigmas en contra y {_coma(f['mfe_sigmas'])} a favor"
    if not f["minutos_sin_dato"]:
        return cifras
    return f"al menos {cifras}: faltan {f['minutos_sin_dato']} de {detalle.get('minutos_enteros', 'los')} minutos"


def _tramos(minutos: list[datetime]) -> list[dict]:
    """Los minutos que faltan, juntando los seguidos: [{desde, hasta, minutos}] con los dos extremos dentro."""
    out: list[list[datetime]] = []
    for m in minutos:
        if out and m - out[-1][1] == MINUTO:
            out[-1][1] = m
        else:
            out.append([m, m])
    return [{"desde": iso(a), "hasta": iso(b), "minutos": round((b - a) / MINUTO) + 1} for a, b in out]


def espera(f: Any, cerrada: Any, faltan: list[datetime], ahora: datetime) -> dict:
    """Por que una operacion no tiene aun su cierre: sigue abierta, espera a su control o espera velas (cuales)."""
    e = {"estado": "abierta", "lista_en": None, "velas": [], "velas_faltan": None}
    if cerrada is None:
        return e | {"texto": "abierta: el bot no la ha dado por cerrada (lo confirma unos 35 minutos después de que cierre)"}
    if not cerrada["enteras"] or cerrada["cerrada"] is None:
        return e | {"estado": "espera_control", "texto": "cerrada: se apunta en la próxima pasada, sin sus filas de la bolsa"}
    conocida = f["apertura_de"] != "bolsa"
    lista = lista_en(f["abierta"], cerrada["cerrada"], conocida)
    if ahora < lista:
        return e | {"estado": "espera_control", "lista_en": iso(lista),
                    "texto": ("cerrada: espera a que acabe su control, listo" if conocida else "cerrada: sin control, que la apertura no se vio; se apunta")
                    + f" a las {lista:%H:%M} UTC del {lista:%d-%m-%Y}"}
    desde, hasta, _ = enteros(f["abierta"], cerrada["cerrada"])
    faltan = [m for m in faltan if desde <= m < hasta]
    tope = cerrada["cerrada"] + ESPERA_VELAS
    if faltan and conocida and ahora < tope:
        tramos = _tramos(faltan)
        cuales = ", ".join(t["desde"][11:16] + (f" a {t['hasta'][11:16]}" if t["minutos"] > 1 else "") for t in tramos[:3])
        return e | {"estado": "espera_velas", "lista_en": iso(tope), "velas": tramos[:50], "velas_faltan": len(faltan),
                    "texto": f"cerrada: espera {len(faltan)} velas de 1 min que faltan ({cuales} UTC{' y más' if len(tramos) > 3 else ''});"
                             f" si no se reponen, se apunta sin ellas a las {tope:%H:%M} UTC del {tope:%d-%m-%Y}"}
    return e | {"estado": "espera_control", "lista_en": iso(lista),
                "texto": "cerrada: " + ("su control ya está listo y " if conocida else "") + "se apunta en la próxima pasada"}


def _operacion(f: Any, cerrada: Any, faltan: list[datetime], ahora: datetime) -> dict:
    out = {"posicion": f["posicion"], "symbol": f["symbol"], "lado": "largo" if f["lado"] > 0 else "corto",
           "abierta": iso(f["abierta"]), "apertura_vista": f["apertura_vista"], "apertura_de": f["apertura_de"],
           "apertura_texto": APERTURA[f["apertura_de"]], "registrada_en": iso(f["registrada_en"]), "version": f["version"],
           "contexto": _json(f["contexto"]), "cierre": None, "cierre_motivo": None, "espera": None}
    if not f["con_cierre"]:
        e = espera(f, cerrada, faltan, ahora)
        return out | {"cierre_motivo": e["texto"], "espera": e}
    neto, r, motivo = _cifra(f)
    detalle = _json(f["detalle"])
    return out | {"cierre": {
        "cerrada": iso(f["cerrada"]), "neto_pb": neto, "r": r, "neto_motivo": motivo, "corregida": f["corregida"],
        "mae_sigmas": f["mae_sigmas"], "mfe_sigmas": f["mfe_sigmas"], "excursion": _excursion(f, detalle),
        "minutos_sin_dato": f["minutos_sin_dato"], "duracion_min": f["duracion_min"], "motivo": f["motivo"],
        "registrada_en": iso(f["cierre_en"]), "version": f["cierre_version"], "detalle": detalle}}


async def _viejas(conn: Any, symbol: str | None, ahora: datetime) -> dict:
    n = await conn.fetchval(VIEJAS_SQL, ahora - ATRAS, symbol)
    return {"n": n, "texto": f"{n} más viejas de {ATRAS // timedelta(days=1)} días no se apuntan: casi nada de su entrada se puede saber ya"}


async def registro(conn: Any, symbol: str | None, limite: int, ahora: datetime) -> dict:
    filas = await conn.fetch(REGISTRO_SQL, symbol, limite)
    cerradas: dict = {}
    faltan: dict[str, list[datetime]] = {}
    if any(not f["con_cierre"] for f in filas):
        cerradas = {f["posicion"]: f for f in await conn.fetch(CERRADAS_SQL)}
        if cerradas:
            pares = [(m.futures_pair, m.symbol) for m in MARKET_SYMBOL_CATALOG]
            for x in await conn.fetch(FALTAN_SQL, [p for p, _ in pares], [s for _, s in pares], ahora):
                faltan.setdefault(x["posicion"], []).append(x["ts"])
    return {"hora": iso(ahora), "fuente": "operacion_contexto y operacion_cierre", "n": len(filas),
            "total": await conn.fetchval(CUENTA_SQL, symbol), "clase": "SIN CALIBRAR",
            "aviso": "Es un registro de lo que pasó, con lo que se sabía al abrir. No dice qué hacer.",
            "sin_apuntar_por_viejas": await _viejas(conn, symbol, ahora),
            "operaciones": [_operacion(f, cerradas.get(f["posicion"]), faltan.get(f["posicion"], []), ahora) for f in filas]}


def _media(xs: list[float]) -> float:
    return math.fsum(xs) / len(xs)


def intervalo(por_dia: dict[Any, list[float]]) -> tuple[float, float] | None:
    """El 95 % de la media remuestreando dias con reemplazo; None con menos de N_DIAS dias distintos."""
    if len(por_dia) < N_DIAS:
        return None
    dias, az = [(math.fsum(x), len(x)) for _, x in sorted(por_dia.items())], random.Random(SEMILLA)
    medias = []
    for _ in range(B):
        m = [az.choice(dias) for _ in dias]
        medias.append(math.fsum(s for s, _ in m) / sum(n for _, n in m))
    medias.sort()
    return round(medias[int(0.025 * B)], 4), round(medias[int(0.975 * B) - 1], 4)


def por_celda(netos: list[float]) -> int | None:
    """Operaciones por celda para ver 25 pb de diferencia con la dispersion de estas (tratadas como independientes)."""
    if len(netos) < MINIMO:
        return None
    return math.ceil(POTENCIA * statistics.variance(netos) / DIFERENCIA_PB ** 2)


def _clase(n: int) -> tuple[str, int, str]:
    if n < CALIBRA:
        return "SIN CALIBRAR", CALIBRA - n, f"SIN CALIBRAR: faltan {CALIBRA - n} para {CALIBRA}."
    return "DESCRIPTIVA", 0, "Describe lo que pasó: no demuestra que vuelva a pasar."


def _control(ops: list[dict]) -> dict:
    """Cada operacion contra la misma operacion simulada en las marcas de su misma hora."""
    con = [(o["neto"], o["control"]) for o in ops if o["control"].get("neto_pb") is not None]
    c = {"operaciones": len(con), "n": sum(x["n"] for _, x in con), "neto_pb": None, "dif_pb": None}
    if len(con) < MINIMO:
        return c | {"motivo": f"con su hora de rejilla hay {len(con)} y hacen falta {MINIMO}"}
    return c | {"neto_pb": round(_media([x["neto_pb"] for _, x in con]), 4),
                "dif_pb": round(_media([neto - x["neto_pb"] for neto, x in con]), 4)}


def _por_sigma(ops: list[dict]) -> list[dict]:
    """Las excursiones, una fila por clase de sigma; con menos de MINIMO, solo cuantas son."""
    clases: dict[str, list[dict]] = {}
    for o in ops:
        if o["mae"] is not None:
            clases.setdefault(o["sigma"], []).append(o)
    out = []
    for clase, v in sorted(clases.items()):
        hay = len(v) >= MINIMO
        out.append({"sigma": clase, "n_excursion": len(v), "al_menos": sum(1 for o in v if o["faltan"]),
                    "mae_sigmas": round(_media([o["mae"] for o in v]), 4) if hay else None,
                    "mfe_sigmas": round(_media([o["mfe"] for o in v]), 4) if hay else None})
    return out


def _de_celda(corte: str, f: Any, datos: dict) -> tuple[str | None, str]:
    """(celda, estado) de una operacion en un corte. Un campo que no viene, o que trae otra forma, no es de ninguna celda."""
    nombre, celda, _ = CORTES[corte]
    c = lee(datos, nombre) if nombre else {"estado": "ok", "valor": f["symbol"]}
    if c["estado"] != "ok":
        return None, c["estado"]
    try:
        return celda(c["valor"], f["lado"]), "ok"
    except (KeyError, TypeError, IndexError, AttributeError):
        return None, "sin_dato"


def _celda(nombre: str, titulo: str, ops: list[dict]) -> dict:
    n, netos = len(ops), [o["neto"] for o in ops]
    ganan, (clase, faltan, frase) = sum(1 for x in netos if x > 0), _clase(n)
    texto = f"{titulo}, {nombre}: {n} {'operación' if n == 1 else 'operaciones'}, {ganan} en positivo. {frase}"
    c = {"celda": nombre, "n": n, "ganan": ganan, "ganan_pct": None, "neto_pb": None, "li": None, "ls": None, "r": None,
         "n_r": None, "mae_sigmas": None, "mfe_sigmas": None, "n_excursion": None, "al_menos": None, "por_sigma": [], "horas": None,
         "clase": clase, "faltan_para_30": faltan, "faltan_para_25_pb": None, "control": _control(ops), "motivo": None}
    if n < MINIMO:
        return c | {"motivo": f"con menos de {MINIMO} operaciones no se da porcentaje ni media", "texto": texto}
    dias: dict[Any, list[float]] = {}
    for o in ops:
        dias.setdefault(o["dia"], []).append(o["neto"])
    ic, hacen_falta = intervalo(dias), por_celda(netos)
    if ic is None:
        c["motivo"] = f"sin intervalo: {len(dias)} días distintos y hacen falta {N_DIAS}"
    else:
        c["li"], c["ls"] = ic
    erres = [o["r"] for o in ops if o["r"] is not None]
    por_sigma = _por_sigma(ops)
    c |= {"ganan_pct": round(100 * ganan / n, 1), "neto_pb": round(_media(netos), 4), "n_r": len(erres), "por_sigma": por_sigma,
          "horas": round(statistics.median(o["horas"] for o in ops), 2),
          "faltan_para_25_pb": max(hacen_falta - n, 0)}
    if len(erres) >= MINIMO:
        c["r"] = round(_media(erres), 4)
    if len(por_sigma) == 1:  # con dos clases de sigma no hay una cifra comun: cada una, en por_sigma
        c |= {k: por_sigma[0][k] for k in ("n_excursion", "al_menos", "mae_sigmas", "mfe_sigmas")}
    return c | {"texto": f"{texto} Para distinguir una diferencia de {DIFERENCIA_PB} pb harían falta unas {hacen_falta} por celda."}


async def analitica(conn: Any, corte: str, ahora: datetime) -> dict:
    titulo = CORTES[corte][2]
    celdas: dict[str, list[dict]] = {}
    fuera: Counter[str] = Counter()
    versiones: Counter[str] = Counter()
    sin_cierre = sin_cifra = tarde = no_vistas = 0
    filas = await conn.fetch(REGISTRO_SQL, None, None)
    for f in filas:
        datos, detalle = _json(f["contexto"]), _json(f["detalle"]) or {}
        if f["apertura_de"] == "bolsa":
            no_vistas += 1
            continue
        celda, estado = _de_celda(corte, f, datos)
        if celda is None:
            fuera[estado] += 1
            continue
        if not f["con_cierre"]:
            sin_cierre += 1
            continue
        neto, r, _ = _cifra(f)
        if neto is None or f["duracion_min"] is None:
            sin_cifra += 1
            continue
        tarde += "registrada_en" in lee(datos, "sesion")
        versiones[f["version"]] += 1
        celdas.setdefault(celda, []).append({
            "sigma": detalle.get("sigma_clase") or f"sin clase ({f['version']})",
            "neto": neto, "r": r, "mae": f["mae_sigmas"], "mfe": f["mfe_sigmas"], "faltan": f["minutos_sin_dato"],
            "horas": f["duracion_min"] / 60, "dia": f["abierta"].date(), "control": detalle.get("control") or {}})
    usadas, sin_dato = [o["neto"] for v in celdas.values() for o in v], sum(fuera.values())
    clase, faltan, frase = _clase(len(usadas))
    hacen_falta = por_celda(usadas)
    return {"corte": corte, "cortes": list(CORTES), "hora": iso(ahora),
            "fuente": "operacion_contexto y operacion_cierre; la cifra corregida, de bot_evaluacion",
            "total": len(filas), "n": len(usadas), "clase": clase, "faltan_para_30": faltan,
            "versiones": dict(versiones), "sin_apuntar_por_viejas": await _viejas(conn, None, ahora),
            "fuera": {"sin_dato": sin_dato, "por_estado": dict(fuera), "apertura_no_vista": no_vistas, "sin_cierre": sin_cierre, "sin_cifra": sin_cifra},
            "contexto_tardio": tarde,
            "celdas": [_celda(k, titulo, v) for k, v in sorted(celdas.items())],
            "control": {"fuente": "ohlcv 1min: la misma operación desde las 12 marcas de 5 min de la misma hora",
                        "regla": "cada operación contra su propia hora, no contra la media del mercado"},
            "por_celda_para_25_pb": hacen_falta,
            "texto": f"{len(usadas)} de {len(filas)} operaciones con este dato y con resultado; {sin_dato} sin dato y"
                     f" {no_vistas} con la apertura sin ver: no cuentan ni a favor ni en contra. {frase}"}
