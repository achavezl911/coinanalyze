"""PAN-3 · donde acaban las ventanas de 15 s, 30 s y 1 min de la matriz de delta: la de /api/scalp/delta-matrix, la del texto para la IA
y las de los perfiles, que la piden todas por `matriz` (CAB-1). Y la de 1 min de la matriz de CVD, por `matriz_cvd` (LEC-1).

Las filas de 5 s llegan cuando su tramo se cierra, y tarde unos segundos. Una ventana que acaba en la hora de la lectura lleva dentro
segundos que aun no estan: la de 15 s sumaba 5 o 10 y salia «Completa». Aqui acaban en el fin del ultimo tramo de 5 s cerrado que tienen
los DOS mercados, y miden lo que dicen. Las largas siguen acabando en la lectura.

No hay claves nuevas: `as_of` sigue siendo la hora de la lectura y los dos `*_end_gap_seconds`, los segundos de ahi al INICIO del ultimo
tramo sumado. El fin de la ventana es as_of - end_gap + 5 s, y asi lo escribe la pagina (static/js/04-flujo-y-libro.js).

Aqui solo se elige el corte. Lo que se suma, y si la ventana esta entera, lo dice app/flujo_ventana.py y nadie mas (CAP-3). Con un fin comun
no hay cola que perdonar: detras de todo tramo de la ventana hay otro de su mercado, y el que falte sin que se pruebe el silencio la deja
parcial y sin cifra."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.config import REALTIME_STALE_SECONDS, WS_SYMBOL_MAP
from app.scalp_logic import _CVD_WINDOWS, baseline_band, cvd_matrix, delta_matrix

TRAMO = timedelta(seconds=5)
CORTA = 60  # segundos: hasta el minuto, unos segundos que faltan al final cambian la cifra
RETRASO = timedelta(seconds=REALTIME_STALE_SECONDS)  # lo que se admite sin datos al final, la misma vara de CAP-3; pasado eso no se ancla
# Lo que la matriz mide en una fila. Sin fin comun no se sirve nada de ello
CIFRAS = ("spot_delta", "fut_delta", "diff", "spot_volume", "fut_volume", "spot_imbalance", "fut_imbalance", "imbalance_diff",
          "spot_net_rate_usd_per_min", "fut_net_rate_usd_per_min", "spot_trades", "fut_trades", "fut_delta_ratio")
SERVIDOS_SQL = """
SELECT 'spot' AS pata, ts FROM spot_trades_realtime
 WHERE symbol = $1 AND exchange = 'combined' AND venue_count = 2 AND ts >= $3 AND ts <= $4
UNION ALL
SELECT 'futures', ts FROM futures_trades_realtime
 WHERE symbol = $2 AND exchange = 'combined' AND venue_count = 2 AND ts >= $3 AND ts <= $4
"""


async def fin_servido(conn: Any, symbol: str, as_of: datetime) -> datetime | None:
    """El corte: el fin del ultimo tramo que tienen los dos mercados; None si no hay o es de hace mas de RETRASO."""
    tramos: dict[str, set[datetime]] = {"spot": set(), "futures": set()}
    for f in await conn.fetch(SERVIDOS_SQL, WS_SYMBOL_MAP[symbol], symbol, as_of - RETRASO - TRAMO, as_of - TRAMO):
        tramos[f["pata"]].add(f["ts"])
    comunes = tramos["spot"] & tramos["futures"]
    # un microsegundo antes: `ts <= corte` de scalp_logic no mete el tramo que empieza justo ahi, que un mercado puede tener ya
    return max(comunes) + TRAMO - timedelta(microseconds=1) if comunes else None


def a_la_lectura(filas: list[dict[str, Any]], segundos: dict[str, int], fin: datetime | None, as_of: datetime) -> list[dict[str, Any]]:
    """Las filas cortas, contadas desde la lectura. Sin fin comun acaban en la lectura, donde a uno de los dos le falta el final: ni enteras ni con cifra."""
    for fila in filas:
        if segundos.get(fila.get("window", ""), CORTA + 1) > CORTA:
            continue
        if fin is None:
            for pata in ("spot", "futures"):
                if fila.get(f"{pata}_coverage_status") == "complete":
                    fila.update({f"{pata}_coverage_status": "partial", f"{pata}_coverage_reason": "span_incomplete", "coverage_status": "partial"})
            fila.update(dict.fromkeys(CIFRAS), fut_delta_context=baseline_band(None, None))
            continue
        fila["as_of"] = as_of.isoformat()
        for hueco in ("spot_end_gap_seconds", "futures_end_gap_seconds"):
            if fila.get(hueco) is not None:
                fila[hueco] = round(fila[hueco] + (as_of - fin).total_seconds(), 1)
    return filas


async def matriz(conn: Any, symbol: str, ventanas: list[tuple[str, int]], as_of: datetime) -> list[dict[str, Any]]:
    """La matriz de delta de esas ventanas, en su orden: las cortas acaban en el ultimo tramo que han servido los dos mercados; las largas, en la lectura."""
    cortas = [v for v in ventanas if v[1] <= CORTA]
    fin = await fin_servido(conn, symbol, as_of) if cortas else None
    if fin is None:
        filas = await delta_matrix(conn, symbol, ventanas, as_of)
    else:
        filas = await delta_matrix(conn, symbol, cortas, fin)
        if largas := [v for v in ventanas if v[1] > CORTA]:
            filas += await delta_matrix(conn, symbol, largas, as_of)
    return a_la_lectura(filas, dict(ventanas), fin, as_of)


async def matriz_cvd(conn: Any, symbol: str, as_of: datetime) -> dict[str, Any]:
    """La matriz de CVD: la de 1 min acaba donde la de la matriz de delta (CAB1-N8); las demas, en la lectura. Como alli, su
    `end_gap_seconds` cuenta desde la lectura, y sin fin comun esa ventana no lleva cifra."""
    fin = await fin_servido(conn, symbol, as_of)
    if fin is None:
        salida = await cvd_matrix(conn, symbol, as_of)
        for w in (salida["windows"][n] for n, s in _CVD_WINDOWS if s <= CORTA):
            _sin_cifra(w)
        return salida
    salida = await cvd_matrix(conn, symbol, as_of, tuple(v for v in _CVD_WINDOWS if v[1] > CORTA))
    cortas = (await cvd_matrix(conn, symbol, fin, tuple(v for v in _CVD_WINDOWS if v[1] <= CORTA)))["windows"]
    for w in cortas.values():
        for estado in (w["spot_status"], w["futures_status"]):
            if estado["end_gap_seconds"] is not None:
                estado["end_gap_seconds"] = round(estado["end_gap_seconds"] + (as_of - fin).total_seconds(), 1)
    salida["windows"] = {n: {**cortas, **salida["windows"]}[n] for n, _ in _CVD_WINDOWS}
    return salida


def _sin_cifra(w: dict[str, Any]) -> None:
    """La ventana de antes, sin nada de lo que mide; la pata que decia estar entera dice que no llega a la lectura."""
    medidas = ("spot", "futures", "diff_spot_futures", "spot_imbalance", "fut_imbalance", "imbalance_diff", "spot_net_rate_usd_per_min",
               "fut_net_rate_usd_per_min")
    for x in (w, *w["by_venue"].values()):
        x.update({k: None for k in medidas if k in x})
    for estado in (w["spot_status"], w["futures_status"]):
        if estado["available"]:
            estado.update(available=False, reason="span_incomplete", end_gap_seconds=None, freshness="unavailable")
