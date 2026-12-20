"""Frescura de las patas realtime (futuros y spot combinados): una sola puerta de edad.

basis_quality y sus dos constantes salen sin cambios de app/scalp_logic.py (K132 congela su
tamano), que las reexporta; realtime_leg_fresh aplica la misma puerta a una sola pata.
"""

from __future__ import annotations

from typing import Any

CLOCK_TOLERANCE_SECONDS = 0.5
"""Margen para desajustes menores de reloj entre el exchange y este host.

Medido: la edad de ambas patas ronda 5-9 s POSITIVOS, asi que un margen estrecho no
produce falsos positivos. No se acepta
como "muy fresco": una edad negativa nunca es una lectura valida.
"""

REALTIME_STALE_SECONDS = 30.0
"""Edad maxima de un evento realtime antes de considerarlo no utilizable.

Medido el 2026-08-06 sobre 2 h y los 6 feeds (fut/spot x BTC/ETH/SOL): el hueco entre
buckets de 5 s tiene p99 de 5-10 s y maximo 20 s, y la edad del ultimo evento ronda 8-9 s.
Nada en operacion normal pasa de 30 s, asi que cruzarlo es caida del collector, no calma.
"""


def realtime_leg_fresh(event_ms: float | None, now_ms: float | None) -> bool:
    """¿La ultima operacion de una pata realtime es utilizable? El criterio de basis_quality.

    Edad entre -CLOCK_TOLERANCE_SECONDS y REALTIME_STALE_SECONDS; sin evento o sin reloj, no.
    """
    if event_ms is None or now_ms is None:
        return False
    age = (now_ms - event_ms) / 1000.0
    return -CLOCK_TOLERANCE_SECONDS <= age <= REALTIME_STALE_SECONDS


def basis_quality(
    fut_px: float | None,
    spot_px: float | None,
    fut_event_ms: float | None,
    spot_event_ms: float | None,
    now_ms: float,
) -> dict[str, Any]:
    """Basis perp-spot con puerta de frescura: devuelve None cuando no se sostiene.

    El basis se calculaba con el ultimo precio negociado de cada pata y SIN mirar el
    reloj: si el feed de spot se caia, el dashboard seguia publicando un numero que en
    realidad era la deriva del perp contra un precio congelado.

    La puerta es la EDAD de cada pata, no el desfase entre ellas. Medido sobre 2 h de
    buckets emparejados, el skew fut-spot esta acotado por la propia rejilla de 5 s
    (p50 0.4-0.8 s, p99 3.4-4.3 s, maximo 4.8 s, ninguno por encima de 5 s): usarlo de
    umbral marcaria como sospechoso el 6-19 % de las muestras sanas sin distinguir nada.
    Lo que si rompe el basis es que una pata deje de actualizarse, y eso es edad.

    El skew se reporta porque es gratis, pero no invalida.
    """
    fut_age = (now_ms - fut_event_ms) / 1000.0 if fut_event_ms else None
    spot_age = (now_ms - spot_event_ms) / 1000.0 if spot_event_ms else None
    out: dict[str, Any] = {
        "basis_bps": None,
        "fut_price": fut_px,
        "spot_price": spot_px,
        "fut_age_seconds": round(fut_age, 2) if fut_age is not None else None,
        "spot_age_seconds": round(spot_age, 2) if spot_age is not None else None,
        "skew_ms": (
            round(abs(fut_event_ms - spot_event_ms))
            if fut_event_ms and spot_event_ms
            else None
        ),
        "stale_after_seconds": REALTIME_STALE_SECONDS,
    }
    if not fut_px or not spot_px or fut_age is None or spot_age is None:
        out["status"] = "UNAVAILABLE"
        out["reason"] = "falta una de las dos patas"
        return out
    # Una edad negativa es un evento con marca de tiempo en el futuro: reloj desincronizado
    # o timestamp corrupto. No es "muy fresco", es un dato que no se puede situar.
    if min(fut_age, spot_age) < -CLOCK_TOLERANCE_SECONDS:
        out["status"] = "ERROR"
        out["reason"] = (
            f"timestamp futuro: fut {fut_age:.1f}s / spot {spot_age:.1f}s "
            f"(tolerancia de reloj {CLOCK_TOLERANCE_SECONDS:.0f}s)"
        )
        return out
    if max(fut_age, spot_age) > REALTIME_STALE_SECONDS:
        out["status"] = "STALE"
        out["reason"] = (
            f"pata desfasada: fut {fut_age:.1f}s / spot {spot_age:.1f}s "
            f"(limite {REALTIME_STALE_SECONDS:.0f}s)"
        )
        return out
    out["basis_bps"] = (fut_px - spot_px) / spot_px * 10000
    out["status"] = "VALID"
    return out
