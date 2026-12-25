"""Una ventana de /api/market-impact: cuanto se movio el precio por cada millon de USD de flujo neto, y cuando ese cociente dice algo (CAB-1).

LA VENTANA. Acaba en la ultima vela de 1 min guardada, si la hay de los ultimos 180 s (lo que se le da a una vela para llegar), y tiene los
minutos que dice. Contada desde la hora de la lectura, que casi nunca cae en el minuto exacto, a la de 5 le tocaban 4, o 3 si la ultima
vela aun venia de camino, y ninguna de las cuatro estaba nunca entera.

CUANDO SE LEE. Hacen falta las dos cosas:
  - la ventana entera, con la regla de todos (COBERTURA_MINIMA, V-12): con menos minutos hay menos flujo y el cociente sale mas alto;
  - un neto de al menos SUELO_NETO de lo negociado. Por debajo compras y ventas empatan, el precio se mueve lo mismo que siempre y el
    cociente solo dice que se ha dividido entre casi nada.

EL SUELO, medido con las velas de la muestra (7 al 14 de diciembre de 2026, unas 10.000 ventanas por moneda y tamaño). Con el neto por
debajo del 2 % del volumen, en 5 minutos el cociente cae en la banda «alto» o por encima el 72, 75 y 77 % de las veces (BTC, ETH, SOL) y no
el 10 % que le toca a esa banda; entre el 2 y el 3 % ya son menos de la mitad (38, 41 y 49 %). El precio no lo nota: por debajo del suelo
se mueve 7 bps de mediana en BTC, y entre el 5 y el 7,5 %, tambien 7 u 8. Se callan del 6 al 8 % de las ventanas de 5 minutos y una de cada
cinco de las de 1 hora, donde el neto es siempre menor parte del volumen.

La cifra cruda se sirve igual, con su neto al lado: lo que no hay es banda ni lectura, y `context.status` dice por que."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import asyncpg

from app.metrics import cobertura_suficiente, optional_finite

SUELO_NETO = 0.02  # del volumen de la ventana
LLEGA = timedelta(minutes=2)  # scalp_logic.PRECIO_HOLGURA, copiada: importarla seria un ciclo. Las ata una prueba
INCOMPLETA, SIN_NETO = "ventana_incompleta", "neto_bajo_suelo"
LECTURAS = {
    "bajo": "el mercado absorbe: mucho flujo movio poco precio",
    "normal": "impacto en su rango habitual",
    "elevado": "el libro empieza a ceder mas de lo normal",
    "alto": "libro fino: el precio se mueve facil con poco flujo",
    "extremo": "libro muy fino o movimiento no explicado por el flujo agresivo",
}
LIMITACIONES = [
    "Es impacto agregado del mercado, no el slippage de una orden concreta.",
    "Correlacion, no causalidad: el precio tambien se mueve por flujo pasivo y noticias.",
    "El delta sale del perp de Binance (ohlcv .A), no de los dos venues.",
    "Cada ventana acaba en la ultima vela de 1 min guardada, hasta 3 minutos antes de as_of.",
    f"Sin banda ni lectura si a la ventana le falta mas del 2 % de sus minutos ({INCOMPLETA}) o si el neto es menos del "
    f"{SUELO_NETO:.0%} de lo negociado ({SIN_NETO}): ahi el cociente es una division entre casi nada.",
]


async def ventana(conn: asyncpg.Connection, symbol: str, label: str, seconds: int, cutoff: datetime) -> tuple[dict[str, Any], float | None, str | None]:
    """La fila de la respuesta sin `context` ni `reading`, el cociente que se puede comparar con su referencia y, si no hay, por que."""
    row = await conn.fetchrow(
        """
        SELECT (array_agg(open ORDER BY ts))[1] AS px_open,
               (array_agg(close ORDER BY ts DESC))[1] AS px_close,
               SUM(delta) AS delta, SUM(volume) AS volume, COUNT(*)::int AS mins,
               (EXTRACT(EPOCH FROM max(ts)-min(ts))/60.0)::float8 AS span_minutes
        FROM ohlcv, (SELECT COALESCE(max(ts), $3::timestamptz-interval '1 minute') AS ultima FROM ohlcv
                     WHERE symbol=$1 AND interval='1min' AND ts <= $3::timestamptz-interval '1 minute'
                       AND ts >= $3::timestamptz-interval '1 minute'-$4::interval) u
        WHERE symbol=$1 AND interval='1min' AND ts > u.ultima-($2::int*interval '1 second') AND ts <= u.ultima
        """,
        symbol, seconds, cutoff, LLEGA,
    )
    mins = int(row["mins"] or 0) if row else 0
    span, px_open, px_close, delta, volume = (
        optional_finite(row[k]) if row else None for k in ("span_minutes", "px_open", "px_close", "delta", "volume"))
    expected = seconds // 60
    impact = neto = movido = None
    if px_open and px_close:
        movido = abs(px_close - px_open) / px_open * 10000
        if delta is not None:
            neto = abs(delta) * px_close / 1e6
            if neto > 0.01:  # el mismo tope que la referencia (BASELINE_METRICS)
                impact = movido / neto
    motivo = None
    if not cobertura_suficiente(mins * 60, seconds):
        motivo = INCOMPLETA
    elif delta is None or not volume or abs(delta) < SUELO_NETO * volume or impact is None:
        motivo = SIN_NETO
    return {
        "window": label,
        "impact_bps_per_musd": round(impact, 3) if impact is not None else None,
        "net_delta_musd": round(neto, 3) if neto is not None else None,
        "price_move_bps": round(movido, 2) if movido is not None else None,
        "coverage": f"{mins}/{expected}",
        # Completa = tantas velas como minutos Y contiguas (span = n-1 minutos).
        "coverage_complete": mins >= expected and span is not None and abs(span - (mins - 1)) < 0.5,
        "internal_gap_minutes": round(span - (mins - 1), 1) if span is not None and mins > 1 else None,
    }, impact if motivo is None else None, motivo
