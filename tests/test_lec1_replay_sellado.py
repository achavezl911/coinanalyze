"""LEC1-N10 · un marco ya guardado se reproduce igual mientras no cambie la version de la regla.

LEC-1 anadio `session_vwap_coverage` al resumen sin subir SCALP_SIGNAL_LOGIC_VERSION: al reproducir los marcos de v3 guardados antes, que no
la llevan, salia una clave de mas y su huella no era la guardada (K24, ensayo del 2026-12-25: 203 de 203). La clave sale solo si esta en el marco."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from test_signal_replay import _ctx

from app.scalp_logic import compute_scalp_summary
from app.signal_replay import (
    SCALP_SIGNAL_LOGIC_VERSION,
    canonical_json_hash,
    replay_summary_for_logic,
)

# Sacadas con el codigo del release 4caece34, el que guardo los primeros marcos de v3. Si una cambia: o sobra el cambio, o sube la version.
SELLOS = {"scalp-summary-v3": {"entero": "d4cdcf0a20ac3e5e", "sin_libro": "3b5073f17a4a8166",
                               "con_vwap": "a9e56a792026babd", "vende": "c7827f998b84c7f3",
                               "todo": "16c37dfdd6c0bfe9", "pata_caida": "04f1e3546c128ecc"}}
MS = 1_786_300_000_000.0  # el now_ms de _ctx


def _h(s: float) -> str:
    return (datetime.fromtimestamp(MS / 1000, UTC) - timedelta(seconds=s)).isoformat()


# «todo»: las ramas que los otros no pisan (liquidaciones escuchadas, interes abierto y precio a 15 min, vara de absorcion, VWAP cerca)
LIQ = {"liquidation_window_start": _h(300), "long_liq": 9_000.0, "short_liq": 250_000.0,
       **{f"liq_{e}_{k}": v for e in ("binance", "bybit")
          for k, v in (("status", "ok"), ("healthy_since", _h(9_000)), ("updated_at", _h(2)), ("last_loss_at", None))}}
OI = {"oi_window_status": "complete", "oi_start": 1_000.0, "oi_now": 1_010.0, "oi_px_start": 100.0, "oi_px_now": 100.0, "oi_window_samples": 4,
      "first_px_15m": 99.0, "last_px_15m": 100.0, "bars_15m": 15, "price_move_15m_coverage": "complete"}
CASOS = {"entero": {}, "sin_libro": {"book_status": "missing"}, "con_vwap": {"session_vwap": 101.0},
         "vende": {"fut_delta_1m": -600.0, "fut_delta_3m": -1_500.0, "spot_delta_3m": -900.0, "last_px_3m": 99.0},
         "todo": {"session_vwap": 99.9, "fut_delta_3m": 900.0, "fut_buckets_3m": 36, "baseline_3m": {"p50": 0.05, "p75": 0.12, "p90": 0.3, "n": 500}, **LIQ, **OI},
         "pata_caida": {"fut_event_ms": MS - 400_000.0}}


@pytest.mark.parametrize("caso", CASOS)
def test_el_resumen_de_un_marco_guardado_no_cambia_sin_cambiar_de_version(caso):
    resumen = replay_summary_for_logic(SCALP_SIGNAL_LOGIC_VERSION, _ctx(**CASOS[caso]))
    assert canonical_json_hash(resumen)[:16] == SELLOS[SCALP_SIGNAL_LOGIC_VERSION][caso], sorted(resumen)


def test_la_cobertura_sale_si_el_marco_la_trae_y_si_no_no_hay_clave():
    cuenta = {"minutes_found": 10, "minutes_expected": 150, "coverage_status": "parcial"}
    con, sin = compute_scalp_summary(_ctx(session_vwap_coverage=cuenta)), compute_scalp_summary(_ctx())
    assert con.pop("session_vwap_coverage") == cuenta and con == sin
    assert compute_scalp_summary(_ctx(session_vwap_coverage=None))["session_vwap_coverage"] is None
