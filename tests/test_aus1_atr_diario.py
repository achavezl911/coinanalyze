"""AUS1-N7 · sin ATR diario las barreras se juntan con la tolerancia minima, y lo dicen."""

from __future__ import annotations

import pytest
from barreras_reales import DIARIAS

from app.interpretation import price_barrier_read


def _de_4h() -> list[dict]:
    """60 velas que suben y bajan entre 100 y 106: con pivotes arriba y abajo."""
    forma = [0, 2, 4, 6, 4, 2]
    return [{"bucket": f"2026-12-{1 + k // 6:02d}T{k % 6 * 4:02d}", "close": 100.0 + forma[k % 6], "high": 100.5 + forma[k % 6],
             "low": 99.5 + forma[k % 6], "volume_usd": 1e6, "cvd_spot_usd": None} for k in range(60)]


@pytest.mark.parametrize("sesiones", [0, 1, 5])
def test_sin_atr_diario_la_tolerancia_es_la_minima_y_se_dice(sesiones) -> None:
    r = price_barrier_read(DIARIAS[:sesiones], _de_4h(), 103.0)
    assert r["available"] is True and r["method"]["zone_tolerance_pct"] == 0.35
    assert [a for a in r["warnings"] if a.startswith(f"Sin ATR diario ({sesiones} sesiones con las que medirlo)")], r["warnings"]


def test_con_atr_diario_no_se_avisa() -> None:
    r = price_barrier_read(DIARIAS, _de_4h(), 103.0)
    assert r["available"] is True and not any("ATR diario" in a for a in r["warnings"])
