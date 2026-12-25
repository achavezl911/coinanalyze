"""Precio contra CVD spot en las ventanas de 9 minutos a 16 horas (REV-1). Sale de app/scalp_logic.py, que no puede crecer (K132).

LA CUENTA. La ventana va del CIERRE de la vela ancla al cierre de la ultima vela que tiene las dos series, y el ancla es la vela que
empieza justo `secs` antes, no la primera que haya. El flujo es el de los minutos DE DESPUES del ancla: el suyo movio el precio hasta su
cierre, que es de donde se parte. Sin la vela ancla no hay ventana: antes diez minutos seguidos daban un «cambio de 16 horas».

EL FLUJO SE CUENTA EN SEGUNDOS OIDOS A LAS DOS BOLSAS (V-12, el operador el 2026-12-24): `covered_seconds` de la fila «combined» es lo que se
oyo a la que menos. Por debajo de COBERTURA_MINIMA (app/metrics.py) no hay cifra; por encima, la cifra va con los segundos oidos y los pedidos.

UN MINUTO QUE FALTA NO ACERCA A SUS VECINOS: las pendientes van contra la hora de cada punto, y el ruido sale solo de pares de minutos seguidos.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import asyncpg

from app.metrics import COBERTURA_MINIMA, cobertura_suficiente, optional_finite

INTRADAY_WINDOWS = (
    ("9m", 540),
    ("15m", 900),
    ("1h", 3600),
    ("2h", 7200),
    ("4h", 14400),
    ("8h", 28800),
    ("16h", 57600),
)
# Por debajo de esto no hay puntos suficientes para una regresion. Vale para sesiones y para minutos.
MIN_SLOPE_SESSIONS = 5
# Un movimiento de precio dentro del ruido propio de la ventana no es una divergencia.
# Se compara contra el recorrido esperado de un paseo aleatorio con la volatilidad
# observada en esa misma ventana (sigma_1min * sqrt(n)), asi la barrera se auto-escala:
# lo que es ruido en 9m no lo es en 16h, y no hace falta un umbral fijo por horizonte.
INTRADAY_NOISE_FACTOR = 0.5
MINUTO = timedelta(minutes=1)


def slope_pct(values: Sequence[float | None], xs: Sequence[float] | None = None) -> float | None:
    """Pendiente por minimos cuadrados, normalizada por la escala de la serie. `xs` es la hora de cada valor, en la unidad que se
    quiera; sin ella, su posicion. Un valor que falta no corre a los de detras."""
    clean = [(x, v) for x, v in zip(xs or range(len(values)), values, strict=True) if v is not None]
    n = len(clean)
    if n < MIN_SLOPE_SESSIONS:
        return None
    mean_x = sum(x for x, _ in clean) / n
    mean_y = sum(y for _, y in clean) / n
    denom = sum((x - mean_x) ** 2 for x, _ in clean)
    if denom <= 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in clean) / denom
    scale = max(abs(max(y for _, y in clean)), abs(min(y for _, y in clean)), 1e-9)
    return slope / scale * 100.0


def return_stdev_pct(closes: Sequence[float], minutos: Sequence[int]) -> float | None:
    """La desviacion tipica de los retornos de UN minuto: solo pares de velas seguidas. None con menos de tres."""
    rets = [(b / a - 1) * 100.0 for a, b, m, k in zip(closes, closes[1:], minutos, minutos[1:], strict=False) if k - m == 1]
    if len(rets) < 3:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return var**0.5


def _ventana(
    secs: int, fin: datetime, precios: dict[datetime, float], flujo: dict[datetime, tuple[float, float]], lag: float
) -> dict[str, Any]:
    """Una ventana. Sin las dos patas enteras va sin cifras y con `reason`: missing_anchor_bar (no esta la vela de hace `secs`),
    agg_minutes_short (contado de menos) o missing_price_bars (no hay velas para medir pendiente o ruido)."""
    ancla, minutos = fin - timedelta(seconds=secs), secs // 60
    # El lag es fijo (~4 min); en 9m se come media ventana y en 16h es irrelevante.
    share = lag / secs
    velas = [(k, precios[t]) for k in range(minutos + 1) if (t := ancla + k * MINUTO) in precios]
    oidos = [(k, *flujo[t]) for k in range(1, minutos + 1) if (t := ancla + k * MINUTO) in flujo]
    heard = sum(s for _, _, s in oidos)
    ventana: dict[str, Any] = {
        "available": False,
        "bars": len(velas),
        "window_seconds": secs,
        "price_change_pct": None,
        "cvd_spot_change_usd": None,
        "seconds_heard": int(heard),
        "seconds_expected": secs,
        "price_slope": None,
        "cvd_slope": None,
        "noise_threshold_pct": None,
        "above_noise": None,
        "divergence": None,
        "reading": None,
        "lag_seconds": round(lag, 1),
        "freshness": "fresh" if share <= 0.1 else ("degraded" if share <= 0.35 else "stale"),
    }
    if ancla not in precios:
        return ventana | {"required": minutos + 1, "reason": "missing_anchor_bar"}
    if not cobertura_suficiente(heard, secs):
        return ventana | {"required": minutos + 1, "reason": "agg_minutes_short"}
    cierres = [c for _, c in velas]
    acumulado, running = [(0, 0.0)], 0.0  # en el cierre del ancla no ha pasado nada
    for k, delta, _ in oidos:
        running += delta
        acumulado.append((k, running))
    px_slope = slope_pct(cierres, [k for k, _ in velas])
    cvd_slope = slope_pct([v for _, v in acumulado], [k for k, _ in acumulado])
    sigma = return_stdev_pct(cierres, [k for k, _ in velas])
    if px_slope is None or cvd_slope is None or sigma is None or fin not in precios:
        return ventana | {"required": minutos + 1, "reason": "missing_price_bars"}
    px_change = (cierres[-1] / cierres[0] - 1) * 100.0
    noise = sigma * math.sqrt(minutos)
    significant = abs(px_change) >= INTRADAY_NOISE_FACTOR * noise
    state, reading = "sin_divergencia", None
    if significant and px_slope > 0 and cvd_slope < 0:
        state = "bajista"
        reading = "el precio sube mientras el CVD spot acumulado cae: la subida no la sostiene compra spot"
    elif significant and px_slope < 0 and cvd_slope > 0:
        state = "alcista"
        reading = "el precio baja mientras el CVD spot acumulado sube: hay compra spot absorbiendo la caida"
    return ventana | {
        "available": True,
        "price_change_pct": round(px_change, 3),
        "cvd_spot_change_usd": round(running, 2),
        "price_slope": round(px_slope, 3),
        "cvd_slope": round(cvd_slope, 3),
        "noise_threshold_pct": round(INTRADAY_NOISE_FACTOR * noise, 3),
        "above_noise": significant,
        "divergence": state,
        "reading": reading,
    }


async def intraday_divergences(conn: asyncpg.Connection, symbol: str, ws_symbol: str) -> dict[str, Any]:
    """Mismo contraste que en sesiones, pero sobre velas de 1 minuto.

    Precio desde ohlcv (lag ~60 s) y CVD spot desde spot_trades_agg (lag ~240 s: el colector espera la ventana de trades
    tardios). Se ancla al ultimo minuto que tiene AMBAS series -un minuto que este en las dos, no el menor de los dos finales:
    si vuelven a destiempo ese minuto puede no existir- en vez de a now(), porque si no la parte final de cada ventana seria un
    hueco disfrazado de flujo cero.
    """
    rows = await conn.fetch(
        """
        WITH bound AS (
          SELECT p.ts AS complete_until FROM ohlcv p JOIN spot_trades_agg s ON s.ts=p.ts
          WHERE p.symbol=$1 AND p.interval='1min' AND p.ts >= now()-interval '17 hours'
            AND s.symbol=$2 AND s.exchange='combined' AND s.venue_count=2 AND s.interval='1min' AND s.ts >= now()-interval '17 hours'
          ORDER BY p.ts DESC LIMIT 1  -- desde el final: con MAX cruzaba los 1.020 minutos, dos tercios de la consulta
        ), desde AS (  -- con el ultimo minuto viejo, la ventana de 16 h empieza antes de las 17 h de siempre
          SELECT LEAST(now()-interval '17 hours', complete_until-interval '16 hours') AS ts FROM bound
        ), px AS (
          SELECT ts, close FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts >= (SELECT ts FROM desde)
        ), sp AS (
          SELECT ts, buy_vol_usd-sell_vol_usd AS delta, covered_seconds FROM spot_trades_agg
          WHERE symbol=$2 AND exchange='combined' AND venue_count=2 AND interval='1min' AND ts >= (SELECT ts FROM desde)
        )
        SELECT ts, px.close, sp.delta, sp.covered_seconds,
               EXTRACT(EPOCH FROM now()-bound.complete_until)::float8 AS lag_seconds
        FROM px FULL JOIN sp USING(ts), bound
        WHERE ts <= bound.complete_until
        ORDER BY ts
        """,
        symbol,
        ws_symbol,
    )
    if not rows:
        return {"available": False, "windows": {}}
    lag, anchor = float(rows[-1]["lag_seconds"]), rows[-1]["ts"]
    precios = {r["ts"]: c for r in rows if (c := optional_finite(r["close"])) is not None and c > 0}
    # un minuto sin medir cuanto se oyo es un minuto que falta: ni suma flujo ni segundos
    flujo = {r["ts"]: (d, min(s, 60.0)) for r in rows
             if (d := optional_finite(r["delta"])) is not None and (s := optional_finite(r["covered_seconds"])) is not None}
    windows = {label: _ventana(secs, anchor, precios, flujo, lag) for label, secs in INTRADAY_WINDOWS}
    leidas = [lab for lab, w in windows.items() if w["available"] and w["freshness"] != "stale"]
    active = [lab for lab in leidas if windows[lab]["divergence"] in ("alcista", "bajista")]
    biases = {windows[lab]["divergence"] for lab in active}
    summary = "sin_divergencia" if leidas else None  # sin una sola ventana leida no se sabe si la hay
    if len(biases) == 1:
        summary = f"{biases.pop()}_en_{len(active)}_ventanas"
    elif active:
        summary = "mixta"
    return {
        "available": True,
        "bars": len(precios.keys() & flujo.keys()),
        "anchored_at": anchor.isoformat(),
        "lag_seconds": round(lag, 1),
        "windows": windows,
        "summary": summary,
        "windows_confirming": len(active),
        "note": "velas de 1 min; precio de ohlcv (Binance) y CVD spot de "
        "spot_trades_agg (Binance+Bybit). Anclado al ultimo minuto con ambas series, "
        "no a now(). Cada ventana va del cierre de la vela que esta justo a esa distancia al de la ultima, "
        "y su flujo es el de los minutos de despues de aquella. seconds_heard son los segundos en que se oyo a "
        f"las dos bolsas, de seconds_expected: por debajo del {COBERTURA_MINIMA:.0%} la ventana va sin cifra y con su reason. "
        "freshness compara el lag contra el tamano de la ventana: en 9m "
        "cuatro minutos de retraso pesan, en 16h no. Para flujo mas fresco que esto "
        "usa la matriz delta (15s-8h, desde las tablas realtime).",
        # 'divergence' TAMBIEN DICE 'alcista'/'bajista' PARA UN MARCO, igual que los tres
        # sesgos del sobre, y no es lo mismo: aqui alcista significa que el precio baja
        # mientras el CVD sube, o sea una CONTRADICCION entre dos series.
        "divergence_method": (
            "signo de la contradiccion entre la pendiente del precio y la del CVD spot "
            "acumulado en la ventana. 'alcista' = el precio baja mientras el CVD sube"
        ),
        "distinct_from": (
            "NO es un sesgo de tendencia: structure_horizons.<h>.bias, "
            "trend_matrix.timeframes.<h>.bias y market_structure.layers[].bias miden "
            "tendencia y pueden apuntar al lado contrario sin que ninguno este mal. "
            "Glosario en field_disambiguation"
        ),
    }
