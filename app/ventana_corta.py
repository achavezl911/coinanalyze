"""PAN-3 · donde acaban las ventanas de 15 s, 30 s y 1 min de la matriz de delta (/api/scalp/delta-matrix).

Las filas de 5 s llegan cuando su tramo se cierra, y tarde unos segundos. Una ventana que acaba en la hora de la lectura lleva dentro
segundos que aun no estan: la de 15 s sumaba 5 o 10 y salia «Completa». Aqui acaban en el fin del ultimo tramo de 5 s cerrado que tienen
los DOS mercados, y miden lo que dicen. Las largas siguen acabando en la lectura.

No hay claves nuevas: `as_of` sigue siendo la hora de la lectura y los dos `*_end_gap_seconds`, los segundos de ahi al INICIO del ultimo
tramo sumado. El fin de la ventana es as_of - end_gap + 5 s, y asi lo escribe la pagina (static/js/04-flujo-y-libro.js).

Las sumas y su cobertura son las de scalp_logic: aqui solo se elige el corte."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, NamedTuple

from app.config import WS_SYMBOL_MAP

TRAMO = timedelta(seconds=5)
CORTA = 60  # segundos: hasta el minuto, unos segundos que faltan al final cambian la cifra
RETRASO = timedelta(seconds=30)  # lo que scalp_logic admite sin datos al final (REALTIME_STALE_SECONDS); pasado eso no se ancla
SERVIDOS_SQL = """
SELECT 'spot' AS pata, ts FROM spot_trades_realtime
 WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND ts > $3 AND ts <= $4
UNION ALL
SELECT 'futures', ts FROM futures_trades_realtime
 WHERE symbol = $2 AND exchange = 'combined' AND venue_count = 2 AND ts > $3 AND ts <= $4
"""


class Fin(NamedTuple):
    corte: datetime  # hasta donde se suma
    tramos: dict[str, set[datetime]]  # los inicios de los tramos de 5 s que hay, por mercado


async def fin_servido(conn: Any, symbol: str, as_of: datetime) -> Fin | None:
    """El fin del ultimo tramo que tienen los dos mercados; None si no hay o es de hace mas de RETRASO."""
    tramos: dict[str, set[datetime]] = {"spot": set(), "futures": set()}
    desde = as_of - RETRASO - TRAMO - timedelta(seconds=CORTA)
    for f in await conn.fetch(SERVIDOS_SQL, WS_SYMBOL_MAP[symbol], symbol, desde, as_of - TRAMO):
        tramos[f["pata"]].add(f["ts"])
    comunes = tramos["spot"] & tramos["futures"]
    if not comunes or as_of - max(comunes) > RETRASO + TRAMO:
        return None
    # un microsegundo antes: `ts <= corte` de scalp_logic no mete el tramo que empieza justo ahi, que un mercado puede tener ya
    return Fin(max(comunes) + TRAMO - timedelta(microseconds=1), tramos)


def a_la_lectura(filas: list[dict[str, Any]], segundos: dict[str, int], fin: Fin | None, as_of: datetime) -> list[dict[str, Any]]:
    """Las filas cortas, contadas desde la lectura; «completa» solo la que tiene oidos todos sus segundos."""
    for fila in filas:
        s = segundos.get(fila.get("window", ""), CORTA + 1)
        if s > CORTA:
            continue
        if fin is not None:
            fila["as_of"] = as_of.isoformat()
        for pata in ("spot", "futures"):
            hueco = f"{pata}_end_gap_seconds"
            if fin is not None and fila.get(hueco) is not None:
                fila[hueco] = round(fila[hueco] + (as_of - fin.corte).total_seconds(), 1)
            if fila.get(f"{pata}_coverage_status") != "complete":
                continue
            if fin is None:  # acaba en la lectura, y no hay tramo reciente de los dos: le falta el final
                motivo = "span_incomplete"
            # Hasta que entre CAP-3: la regla de hoy da por entera una ventana de 15 s a la que le falta un tramo (admite 30 s de hueco).
            # CAP-3 lo decide con los segundos oidos y quita esta clave de la fila; entonces esta rama no corre y se borra.
            elif "futures_gap_threshold_seconds" in fila and sum(
                    fin.corte - timedelta(seconds=s) <= t < fin.corte for t in fin.tramos[pata]) * TRAMO.seconds < s:
                motivo = "internal_gap"
            else:
                continue
            fila[f"{pata}_coverage_status"] = fila["coverage_status"] = "partial"
            fila[f"{pata}_coverage_reason"] = motivo
    return filas
