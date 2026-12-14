"""N4 · Flujo de agresores por rango sobre las horas publicadas por N1."""

from datetime import UTC, datetime, timedelta
from itertools import pairwise
from statistics import mean, pstdev
from typing import Any

import asyncpg

from app.config import get_settings
from app.orderflow import VENUES_CELDA, VENUES_SPOT, carga_config
from app.orderflow_lectura import Peticion, activo_de, instante, iso, ventana

RANGOS = {"15m": 15, "1h": 60, "4h": 240, "24h": 1440}
DIAS_PREVIOS = 30
MINUTO = timedelta(minutes=1)

# Cada tramo se suma una sola vez por venue. N1 desmarca las horas corregidas
# antes de rehacerlas, aunque sus minutos sigan en la tabla.
TRAMOS_SQL = """
SELECT t.inicio, f.*
  FROM unnest($2::timestamptz[], $3::timestamptz[]) AS t(inicio, fin)
 CROSS JOIN LATERAL (
    SELECT m.venue, max(m.ts) AS ultimo, count(*) AS minutos,
           sum(m.compra_usd) AS compra, sum(m.venta_usd) AS venta,
           sum(m.compra_grande_usd) AS compra_grande, sum(m.venta_grande_usd) AS venta_grande,
           min(m.umbral_grande_usd) AS minimo, max(m.umbral_grande_usd) AS maximo
      FROM orderflow_minuto m
      JOIN orderflow_minuto_hecha h ON h.symbol = m.symbol AND h.ts = date_trunc('hour', m.ts, 'UTC')
     WHERE m.symbol = $1 AND m.ts >= $4 AND m.ts < $5
       AND m.ts >= t.inicio AND m.ts < t.fin
     GROUP BY m.venue
 ) f
"""


def _grupo(dias, nombre):
    sufijo = "_grande" if nombre == "grandes" else ""
    netos = {}
    compra = venta = None
    for dia, filas in enumerate(dias):
        if nombre != "grandes":
            filas = [f for f in filas if (f["venue"] in VENUES_SPOT) == (nombre == "spot")]
        if filas:
            c = sum(f["compra" + sufijo] for f in filas)
            v = sum(f["venta" + sufijo] for f in filas)
            netos[dia] = c - v
            if dia == 0:
                compra, venta = float(c), float(v)

    actual = netos.pop(0, None)
    previos = list(netos.values())
    z = motivo = None
    if len(previos) < 5:
        motivo = "menos de 5 rangos previos con dato"
    elif actual is None:
        motivo = "sin dato actual"
    elif sigma := pstdev(previos):
        z = float((actual - mean(previos)) / sigma)
    else:
        motivo = "desviacion nula"
    return {"compra_usd": compra, "venta_usd": venta,
            "neto_usd": float(actual) if actual is not None else None,
            "previo_neto_usd": float(netos[1]) if 1 in netos else None,
            "desvio_z": z, "n_previos": len(previos), "motivo": motivo}


def _rango(dias, inicio, fin, ahora, vigente):
    filas = dias[0]
    ultimo = max((f["ultimo"] for f in filas), default=None)
    cobertura = {"venues_con_dato": len({f["venue"] for f in filas}), "venues": len(VENUES_CELDA),
                 "minutos_venue_con_dato": sum(f["minutos"] for f in filas),
                 "minutos_venue_esperados": (fin - inicio) // MINUTO * len(VENUES_CELDA)}
    grupos = {g: _grupo(dias, g) for g in ("futuros", "spot", "grandes")}
    # Si no hubo grandes, N1 guarda NULL. En ese caso se informa el corte vigente del activo.
    umbrales = {f[k] for f in filas for k in ("minimo", "maximo") if f[k] is not None}
    grandes = grupos["grandes"]
    grandes["umbral_usd"] = float(next(iter(umbrales), vigente)) if len(umbrales) <= 1 else None
    grandes["fuente_umbral"] = "orderflow_minuto.umbral_grande_usd" if umbrales else "config/orderflow.json"
    if len(umbrales) > 1:
        grandes["umbral_min_usd"], grandes["umbral_max_usd"] = float(min(umbrales)), float(max(umbrales))
    return {"desde": iso(inicio), "hasta": iso(fin), "cobertura": cobertura,
            "edad_s": round((ahora - ultimo).total_seconds(), 3) if ultimo else None, **grupos}


async def neto(conn: asyncpg.Connection, *, symbol: str, rango: str | None, desde: str | None) -> dict[str, Any]:
    activo = activo_de(symbol)
    if rango is not None and desde is not None:
        raise Peticion("elige rango o desde")
    nombres = list(RANGOS) if rango is None else [r.strip() for r in rango.split(",")]
    if any(r not in RANGOS for r in nombres):
        raise Peticion(f"rangos admitidos: {', '.join(RANGOS)}")

    ahora = datetime.now(UTC)
    fin = ahora.replace(second=0, microsecond=0)
    cierre = await conn.fetchval(
        "SELECT max(ts) + interval '1 hour' FROM orderflow_minuto_hecha WHERE symbol=$1 AND ts < $2",
        activo, fin)
    if cierre:
        fin = min(fin, cierre)
    retencion = timedelta(days=get_settings().ORDERFLOW_MINUTE_RETENTION_DAYS)
    if desde is not None:
        entrada = instante(desde, "desde")
        if entrada >= fin:
            raise Peticion(f"desde debe ser anterior al cierre disponible ({iso(fin)})")
        # El minuto de una entrada con segundos incluiria operaciones anteriores.
        inicio = entrada.replace(second=0, microsecond=0)
        if inicio < entrada:
            inicio += MINUTO
        ventana(inicio, fin, retencion)
        inicios = {"desde": inicio}
    else:
        inicios = {r: fin - RANGOS[r] * MINUTO for r in nombres}

    # Cortar por todos los extremos evita releer minutos cuando los rangos se
    # solapan, incluso si una entrada abarca varios dias. Se omiten los huecos.
    dias = [timedelta(days=d) for d in range(DIAS_PREVIOS + 1)]
    ventanas = {r: [(a - d, fin - d) for d in dias if a - d >= fin - retencion]
                for r, a in inicios.items()}
    pares = [par for rangos in ventanas.values() for par in rangos]
    cortes = sorted({ts for par in pares for ts in par})
    tramos = {a: b for a, b in pairwise(cortes) if any(i <= a < j for i, j in pares)}
    # Los limites globales permiten excluir particiones al planificar la consulta.
    filas = await conn.fetch(TRAMOS_SQL, activo, list(tramos), list(tramos.values()), cortes[0], fin)

    rangos = {}
    vigente = carga_config()["grandes_usd"][activo]
    for r, periodos in ventanas.items():
        muestras = [[f for f in filas if a <= f["inicio"] < b] for a, b in periodos]
        rangos[r] = _rango(muestras, inicios[r], fin, ahora, vigente)
    return {"symbol": activo, "dias_previos": DIAS_PREVIOS,
            "regla": "Rangos [desde, hasta) hasta la ultima hora publicada por N1. Desvio poblacional "
                     "contra la misma franja UTC de cada dia anterior con datos del grupo.",
            "rangos": rangos}
