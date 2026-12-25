"""Hallazgos 9 a 12, los menores: cada uno con su control."""

from datetime import UTC, datetime

import pytest
from base_ojo4 import DIA, HORA, S, mercado, vela

from app.analysis_prompt import ANALYSIS_PROMPT
from app.config import SPOT_HISTORY_MAP
from app.scalp_logic import basis_quality, metric_quality, spot_perp_flow
from app.zones import range_validate_read


# 9 · el historico contado/futuros: la vela del perpetuo que falta desaparece y la cobertura dice 100 %
async def _historico(sin):
    fin = datetime(2026, 9, 2, tzinfo=UTC)
    async with mercado("ohlcv", "data_gap") as c:
        for i in range(-1, 12):  # y la siguiente, que es la que hace definitiva a la ultima
            ts = fin - (i + 1) * 4 * HORA
            if i not in sin:
                await vela(c, ts, 100, 10, "4hour")
            await vela(c, ts, 100, 1, "4hour", SPOT_HISTORY_MAP[S])
        return await spot_perp_flow(c, S, "4hour", 2, fin - 2 * DIA, fin)


@pytest.mark.asyncio
async def test_9_faltan_tres_velas_del_perpetuo_y_dice_completo():
    r = await _historico({3, 4, 5})
    assert r["status"] != "COMPLETE", {k: r[k] for k in ("status", "coverage_pct", "buckets", "buckets_with_both_legs")}


@pytest.mark.asyncio
async def test_9_control_las_doce():
    r = await _historico(set())
    assert (r["status"], r["buckets"]) == ("COMPLETE", 12)


# 10 · la edad del basis en la calidad por metrica: lee una clave que nadie escribe
def _basis(edad_s):
    b = basis_quality(100.1, 100.0, 1e12 - edad_s * 1000, 1e12 - 1000, 1e12)
    scalp = {"basis_status": b["status"], "basis_bps": b["basis_bps"], "basis_detail": b, "book_status": "ok", "book_lag_seconds": 2.0}
    return {m["metric"]: m for m in metric_quality([], scalp)["metrics"]}


def test_10_la_edad_del_basis_no_es_null():
    m = _basis(3)["Basis perp-spot"]
    assert m["latency_seconds"] == 3, m


def test_10_control_la_del_libro_si_llega():
    assert _basis(3)["Order book"]["latency_seconds"] == 2.0


# 11 · los limites de un rango de SOL, en dolares enteros
def _rango(lo, hi):
    sube = [lo + (hi - lo) * x for x in (0.05, 0.3, 0.6, 0.95, 0.6, 0.3)]
    barras = [{"open": p, "high": p + (hi - lo) * 0.05, "low": p - (hi - lo) * 0.05, "close": p, "ts": i} for i, p in enumerate(sube * 10)]
    return range_validate_read(barras, barras, lo, hi)


def test_11_la_invalidacion_de_sol_dice_sus_bordes():
    r = _rango(118.6, 121.4)
    assert r["verdict"] != "no_es_rango"
    assert "118.6" in r["invalidation"] and "121.4" in r["invalidation"], r["invalidation"][:70]


def test_11_control_btc():
    r = _rango(60_000.0, 64_000.0)
    assert "[60,000, 64,000]" in r["invalidation"]


# 12 · la regla 1 del prompt dice que quality_score no mide cobertura ni frescura
def test_12_quality_score_si_mide_cobertura_y_frescura():
    from app.ai_context import quality_score
    sano = {"snapshot_lag_seconds": 10, "combined_book_lag_seconds": 1, "spot_venues_live": 2, "futures_venues_live": 2,
            "book_venues_live": 2, "collectors_stale": [], "flow_8h_complete": True}
    baja = quality_score(sano | {"flow_8h_complete": False}), quality_score(sano | {"combined_book_lag_seconds": 300})
    assert baja == (80, 90) and quality_score(sano) == 100  # la cobertura de 8 h y la edad del libro restan
    assert "no cobertura ni frescura" not in ANALYSIS_PROMPT, "el prompt: «mide CONECTIVIDAD de colectores, no cobertura ni frescura»"
