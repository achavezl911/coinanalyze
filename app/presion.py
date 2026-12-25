"""El esfuerzo de 15 minutos de las barreras (TAB-1, F1): cuanto se opero, hacia donde y cuanto se movio el precio, en UN MISMO tramo.

EL TRAMO. El colector guarda el minuto M cuando ya no puede llegar ninguna operacion suya: 185 s despues de que empieza (60 de minuto y 125
de espera, LATE_TRADE_GRACE_SECONDS de app/scalp_collector.py), en el volcado siguiente. Sumar «los ultimos 15 minutos» hasta ahora sumaba
11 o 12, siempre, y los dividia entre medianas de 15: un mercado que operaba lo de siempre salia a 0,8x. Aqui son los ultimos 15 minutos
que YA SE HAN PODIDO ESCRIBIR; acaban hace algo mas de tres minutos, y la respuesta dice de cuando a cuando van.

Se piden enteros y oidos con la regla de todos (COBERTURA_MINIMA, V-12). Si no lo estan no hay volumen, ni multiplo, ni reparto, y se dice
por que: lo que se oyo a medias no es poco volumen. El precio va del cierre con el que empieza el tramo al cierre con el que acaba.

La vara -la mediana de los tramos de 15 minutos de las ultimas 36 horas- es la de siempre."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import asyncpg

from app.metrics import (
    COBERTURA_MINIMA,
    cobertura_suficiente,
    optional_finite,
    segundos_cubiertos_sql,
)

# El minuto que empieza en M esta en la tabla en M + ESCRITO: 60 s + LATE_TRADE_GRACE_SECONDS + el volcado mas lento que admite
# SCALP_FLUSH_SECONDS (10 s). Copiado: importar el colector lo meteria en la web y en el bot. Lo ata una prueba.
ESCRITO = timedelta(seconds=60 + 125 + 10)
TRAMO_MIN = 15
TRAMO_S = TRAMO_MIN * 60


async def presion_viva(conn: asyncpg.Connection, symbol: str) -> dict[str, Any]:
    f = await conn.fetchrow(
        f"""
        WITH tramo AS (  -- [ini, fin): fin es el del ultimo minuto que ya se ha podido escribir
          SELECT u.m - interval '{TRAMO_MIN - 1} minutes' AS ini, u.m + interval '1 minute' AS fin
          FROM (SELECT date_bin('1 minute'::interval, now()-$2::interval, '1970-01-01'::timestamptz) AS m) u
        ), buckets AS (
          SELECT date_bin('15 minutes'::interval,ts,'1970-01-01'::timestamptz) AS bucket,
                 SUM(buy_vol_usd+sell_vol_usd) AS volume
          FROM futures_trades_agg
          WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min'
            AND ts >= now()-interval '36 hours'
          GROUP BY 1
        ), baseline AS (
          SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY volume) AS normal_volume,
                 COUNT(*)::int AS buckets
          FROM buckets
          WHERE bucket < date_bin('15 minutes'::interval,now(),'1970-01-01'::timestamptz)
        ), recent AS (
          SELECT SUM(a.buy_vol_usd+a.sell_vol_usd) AS volume,
                 SUM(a.buy_vol_usd-a.sell_vol_usd) AS delta,
                 COUNT(*)::int AS minutos, {segundos_cubiertos_sql('a.covered_seconds')}::float8 AS oidos
          FROM futures_trades_agg a
          WHERE a.symbol=$1 AND a.exchange='combined' AND a.venue_count=2 AND a.interval='1min'
            AND a.ts >= (SELECT ini FROM tramo) AND a.ts < (SELECT fin FROM tramo)
        ), price AS (  -- al empezar: el cierre de la vela que acaba en ini o, si falta, la apertura de la que empieza ahi
          SELECT COALESCE((SELECT close FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=(SELECT ini FROM tramo)-interval '1 minute'),
                          (SELECT open FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=(SELECT ini FROM tramo))) AS first_px,
                 (SELECT close FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=(SELECT fin FROM tramo)-interval '1 minute') AS last_px
        ), book AS (
          SELECT imbalance_l5,
                 CASE WHEN COALESCE(oldest_source_ts,ts) >= now()-interval '10 seconds' THEN 'ok' ELSE 'stale' END AS status
          FROM orderbook_snapshot
          WHERE symbol=$1 AND exchange='combined' AND venue_count=2 ORDER BY ts DESC LIMIT 1
        )
        SELECT tramo.ini,tramo.fin,recent.volume,recent.delta,recent.minutos,recent.oidos,baseline.normal_volume,baseline.buckets,
               price.first_px,price.last_px,book.imbalance_l5,COALESCE(book.status,'missing') AS book_status
        FROM tramo CROSS JOIN recent CROSS JOIN baseline CROSS JOIN price LEFT JOIN book ON true
        """,
        symbol, ESCRITO,
    )
    if f is None:  # la consulta siempre trae una fila; sin ella no hay nada que decir, como antes de TAB-1
        return {}
    normal = optional_finite(f["normal_volume"])
    entero = cobertura_suficiente(f["oidos"], TRAMO_S)
    volume, delta = (optional_finite(f[k]) if entero else None for k in ("volume", "delta"))
    first_px, last_px = optional_finite(f["first_px"]), optional_finite(f["last_px"])
    reason = None
    if not entero:
        faltan = TRAMO_MIN - int(f["minutos"])
        cual = f"solo se oyeron {f['oidos']:.0f} de {TRAMO_S} s (hace falta el {COBERTURA_MINIMA:.0%})"
        if faltan > 0:
            cual = "falta 1 minuto" if faltan == 1 else f"faltan {faltan} minutos"
        reason = f"sin dato: de los 15 minutos de {f['ini']:%H:%M} a {f['fin']:%H:%M} UTC {cual}"
    elif not normal:
        reason = "sin referencia: no hay tramos de 15 minutos de las ultimas 36 horas con que comparar"
    return {
        "window_start": f["ini"].isoformat(),
        "window_end": f["fin"].isoformat(),
        "reason": reason,
        "volume_15m_usd": round(volume, 2) if volume is not None else None,
        "normal_volume_15m_usd": round(normal, 2) if normal is not None else None,
        "volume_multiple_15m": volume / normal if volume is not None and normal else None,
        "delta_ratio_15m": delta / volume if delta is not None and volume else None,
        "price_move_15m_pct": (last_px / first_px - 1) * 100 if first_px and last_px else None,
        "imbalance_l5": optional_finite(f["imbalance_l5"]),
        "book_status": str(f["book_status"]),
        "baseline_buckets": int(f["buckets"] or 0),
    }
