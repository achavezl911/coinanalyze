"""N4 · Flujo de agresores por rango sobre las horas publicadas por N1."""

from datetime import UTC, datetime, timedelta
from statistics import mean, pstdev
from typing import Any

import asyncpg

from app.config import get_settings
from app.orderflow import AJENOS, VENUES_CELDA, VENUES_SPOT, carga_config
from app.orderflow_lectura import Peticion, activo_de, instante, iso, ventana

RANGOS = {"15m": 15, "1h": 60, "4h": 240, "24h": 1440}
DIAS_PREVIOS = 30
MINUTO = timedelta(minutes=1)

# Cada tramo se suma una sola vez por venue. N1 desmarca las horas corregidas
# antes de rehacerlas, aunque sus minutos sigan en la tabla.
TRAMOS_SQL = """
SELECT width_bucket(m.ts, $2::timestamptz[]) AS tramo, m.venue,
       max(m.ts) AS ultimo, count(*) AS minutos,
       sum(m.compra_usd) AS compra, sum(m.venta_usd) AS venta,
       sum(m.compra_grande_usd) AS compra_grande, sum(m.venta_grande_usd) AS venta_grande,
       min(m.umbral_grande_usd) AS minimo, max(m.umbral_grande_usd) AS maximo
  FROM orderflow_minuto m
  JOIN orderflow_minuto_hecha h ON h.symbol = m.symbol AND h.ts = date_bin('1 hour', m.ts, timestamptz '2000-01-01 00:00:00+00')
 WHERE m.symbol = $1 AND m.ts >= $3 AND m.ts < $4
 GROUP BY tramo, m.venue
"""

# LR8-B: los minutos repuestos cuya cuenta no es la del vivo (app.orderflow.AJENOS). Su compra y su venta valen; de las grandes solo
# estan las que se oyeron. `sin_oir` son los que nadie oyo: en grandes no son un minuto medido. Primero cuales son, que sale de data_gap
# y casi siempre es ninguno; solo si los hay se vuelve a orderflow_minuto, y a esos minutos.
HAY_AJENOS_SQL = f"SELECT array_agg(DISTINCT a.ts) FROM ({AJENOS.format(symbol='$1', desde='$2', hasta='$3')}) a"
AJENOS_SQL = f"""
SELECT width_bucket(m.ts, $2::timestamptz[]) AS tramo, m.venue, count(*) AS ajenos, count(*) FILTER (WHERE a.operaciones = 0) AS sin_oir
  FROM orderflow_minuto m
  JOIN orderflow_minuto_hecha h ON h.symbol = m.symbol AND h.ts = date_bin('1 hour', m.ts, timestamptz '2000-01-01 00:00:00+00')
  JOIN ({AJENOS.format(symbol="$1", desde="$3", hasta="$4")}) a ON a.venue = m.venue AND a.ts = m.ts
 WHERE m.symbol = $1 AND m.ts >= $3 AND m.ts < $4 AND m.ts = ANY($5::timestamptz[])
 GROUP BY tramo, m.venue
"""


def _grupo(dias, nombre, validos, minutos):
    sufijo = "_grande" if nombre == "grandes" else ""
    netos = {}
    compra = venta = None
    oidos = 0  # del rango de hoy, los minutos-venue de este grupo
    for dia, filas in enumerate(dias):
        if nombre != "grandes":
            filas = [f for f in filas if (f["venue"] in VENUES_SPOT) == (nombre == "spot")]
        else:
            filas = [f for f in filas if f["minutos"] > f["sin_oir"]]
        if filas:
            c = sum(f["compra" + sufijo] for f in filas)
            v = sum(f["venta" + sufijo] for f in filas)
            netos[dia] = c - v
            if dia == 0:
                compra, venta = float(c), float(v)
                oidos = sum(f["minutos"] - (f["sin_oir"] if sufijo else 0) for f in filas)

    actual = netos.pop(0, None)
    previos = [neto for dia, neto in netos.items() if dia in validos]
    bolsas = {"futuros": len(VENUES_CELDA) - len(VENUES_SPOT), "spot": len(VENUES_SPOT)}.get(nombre, len(VENUES_CELDA))
    z = motivo = None
    if len(previos) < 5:
        motivo = "menos de 5 rangos previos con cobertura de al menos 90 %"
    elif actual is None:
        motivo = "sin dato actual"
    elif oidos * 10 < minutos * bolsas * 9:  # TAB-1, F8: lo que se les pide a los dias de atras; medio dia de hoy no es poco flujo
        motivo = f"el rango actual cubre {oidos} de {minutos * bolsas} minutos-venue de este grupo: menos del 90 % que se pide a los previos"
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
    # El corte afecta al desvio, no al neto de ayer ni a los importes actuales.
    esperados = cobertura["minutos_venue_esperados"]
    validos = {dia for dia, muestra in enumerate(dias[1:], 1)
               if sum(f["minutos"] for f in muestra) * 10 >= esperados * 9}
    con_grandes = {dia for dia in validos if sum(f["minutos"] - f["sin_oir"] for f in dias[dia]) * 10 >= esperados * 9}
    grupos = {g: _grupo(dias, g, con_grandes if g == "grandes" else validos, (fin - inicio) // MINUTO) for g in ("futuros", "spot", "grandes")}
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

    # Cada extremo abre un tramo, incluso cuando se solapan varios dias.
    # width_bucket los numera desde 1 y los huecos quedan fuera de las muestras.
    dias = [timedelta(days=d) for d in range(DIAS_PREVIOS + 1)]
    ventanas = {r: [(a - d, fin - d) for d in dias if a - d >= fin - retencion]
                for r, a in inicios.items()}
    cortes = sorted({ts for periodos in ventanas.values() for par in periodos for ts in par})
    # Los limites globales permiten excluir particiones al planificar la consulta.
    tx = conn.transaction(readonly=True)
    await tx.start()
    try:
        await conn.execute("SET LOCAL jit = off")
        filas = await conn.fetch(TRAMOS_SQL, activo, cortes, cortes[0], fin)
        cuales = await conn.fetchval(HAY_AJENOS_SQL, activo, cortes[0], fin)
        marcas = {(f["tramo"], f["venue"]): f for f in await conn.fetch(AJENOS_SQL, activo, cortes, cortes[0], fin, cuales)} if cuales else {}
    finally:
        # Al descubrir el tipo timestamptz[] el controlador puede fijar jit a nivel
        # de sesion. Revertir esta lectura restaura tambien ese ajuste en el pool.
        await tx.rollback()

    filas = [{"sin_oir": 0, "ajenos": 0, **f, **marcas.get((f["tramo"], f["venue"]), {})} for f in filas]
    ajenos = {r: sum(f["ajenos"] for f in filas if inicios[r] <= cortes[f["tramo"] - 1] < fin) for r in inicios}
    dicho = "" if not any(ajenos.values()) else (
        " Minutos-venue de OKX repuestos desde su historico, que no dice que ejecuciones son de una misma orden: " +
        ", ".join(f"{n} en {r}" for r, n in ajenos.items() if n) + "; en ellos la compra y la venta estan enteras y de las grandes solo estan "
        "las que se oyeron en vivo.")

    rangos = {}
    vigente = carga_config()["grandes_usd"][activo]
    for r, periodos in ventanas.items():
        muestras = [[f for f in filas if a <= cortes[f["tramo"] - 1] < b] for a, b in periodos]
        rangos[r] = _rango(muestras, inicios[r], fin, ahora, vigente)
        rangos[r]["fin_ts"] = iso(fin) if cierre else None
    return {"symbol": activo, "dias_previos": DIAS_PREVIOS,
            "regla": "Rangos [desde, hasta) hasta la ultima hora publicada por N1. Desvio poblacional "
                     "contra la misma franja UTC de dias con al menos el 90 % de los minutos-venue esperados; "
                     "sin desvio si el grupo no llega hoy a ese 90 %." + dicho,
            "rangos": rangos}
