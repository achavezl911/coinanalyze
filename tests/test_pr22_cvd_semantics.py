from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app import ai_context, api, scalp_logic
from app.ai_context import DAILY_HISTORY_QUERY, daily_data, daily_history
from app.metrics import (
    REGIME_LOGIC_VERSION,
    SNAPSHOT_QUERY,
    compute_regime,
    insert_snapshot,
    normalized_cvd_imbalance,
    regime_cvd_component,
)
from app.rutas import contexto as rutas_contexto
from app.rutas import estructura as rutas_estructura
from app.rutas import scalp as rutas_scalp
from app.signal_ledger import SIGNAL_EVIDENCE_VERSION


def _regime_score(spot: float, futures: float, raw_diff: float) -> float:
    score, _ = compute_regime(
        {
            "cvd_spot_imbalance_24h": spot,
            "cvd_fut_imbalance_24h": futures,
            "cvd_diff_24h": raw_diff,
            "whale_intensity": 0.0,
            "whale_label": "Neutro",
        }
    )
    assert score is not None
    return score


def test_pr22_regime_uses_normalized_same_window_imbalances() -> None:
    snap = {
        "cvd_spot_imbalance_24h": 0.2,
        "cvd_fut_imbalance_24h": 0.4,
    }
    assert regime_cvd_component(snap) == pytest.approx(0.3)
    assert "SUM(buy_vol_usd + sell_vol_usd)" in SNAPSHOT_QUERY
    assert "exchange = 'combined' AND venue_count = 2" in SNAPSHOT_QUERY


def test_pr22_both_markets_buy_cannot_be_bearish_due_to_raw_notional_scale() -> None:
    spot_net = 10_047.0
    futures_net = 8_152_135.0
    spot = normalized_cvd_imbalance(spot_net, 100_470.0)
    futures = normalized_cvd_imbalance(futures_net, 81_521_350.0)
    assert spot is not None and futures is not None
    assert spot_net - futures_net < 0
    assert regime_cvd_component(
        {
            "cvd_spot_imbalance_24h": spot,
            "cvd_fut_imbalance_24h": futures,
        }
    ) > 0
    assert _regime_score(spot, futures, spot_net - futures_net) > 0


def test_pr22_both_markets_sell_produces_negative_cvd_component() -> None:
    assert regime_cvd_component(
        {
            "cvd_spot_imbalance_24h": -0.25,
            "cvd_fut_imbalance_24h": -0.5,
        }
    ) == pytest.approx(-0.375)
    assert _regime_score(-0.25, -0.5, 9_000_000.0) < 0


def test_pr22_conflicting_normalized_legs_are_combined_without_raw_notional_dominance() -> None:
    assert regime_cvd_component(
        {
            "cvd_spot_imbalance_24h": 0.8,
            "cvd_fut_imbalance_24h": -0.2,
        }
    ) == pytest.approx(0.3)
    assert _regime_score(0.8, -0.2, -1_000_000_000.0) > 0


def test_pr22_missing_spot_gross_makes_cvd_component_unavailable() -> None:
    assert normalized_cvd_imbalance(10.0, None) is None
    assert regime_cvd_component(
        {"cvd_spot_imbalance_24h": None, "cvd_fut_imbalance_24h": 0.1}
    ) is None


def test_pr22_missing_futures_gross_makes_cvd_component_unavailable() -> None:
    assert normalized_cvd_imbalance(10.0, None) is None
    assert regime_cvd_component(
        {"cvd_spot_imbalance_24h": 0.1, "cvd_fut_imbalance_24h": None}
    ) is None


def test_pr22_zero_gross_does_not_become_neutral_evidence() -> None:
    assert normalized_cvd_imbalance(0.0, 0.0) is None


def test_pr22_raw_cvd_diff_remains_backward_compatible_but_does_not_drive_regime() -> None:
    positive_raw = _regime_score(0.2, 0.4, 1_000_000_000.0)
    negative_raw = _regime_score(0.2, 0.4, -1_000_000_000.0)
    assert positive_raw == negative_raw
    assert "cvd_diff_24h" in SNAPSHOT_QUERY or "cvd_24h" in SNAPSHOT_QUERY


@pytest.mark.asyncio
async def test_pr22_new_metrics_snapshot_has_regime_logic_version_2() -> None:
    class Connection:
        query = ""
        args: tuple[Any, ...] = ()

        async def execute(self, query: str, *args: Any) -> str:
            self.query = query
            self.args = args
            return "INSERT 0 1"

    snap = {
        key: None
        for key in (
            "price",
            "oi",
            "oi_chg_24h_pct",
            "oi_vol_24h_ratio",
            "vol_24h",
            "delta_3min",
            "cvd_session",
            "cvd_nyse_session",
            "cvd_spot_24h",
            "cvd_spot_session",
            "oi_bybit",
            "liq_ratio_24h",
            "cvd_diff_24h",
            "cvd_diff_ses",
            "fr_avg",
            "pfr_avg",
            "long_liq_24h",
            "short_liq_24h",
            "whale_intensity",
            "regime_score",
            "price_dir_1h",
            "btr_15m",
            "btr_1h",
            "btr_24h",
            "pfr_fr_div",
            "price_cutoff_at",
            "metrics_cutoff_at",
            "spot_vol_24h",
            "cvd_spot_imbalance_24h",
            "cvd_fut_imbalance_24h",
        )
    }
    snap.update(
        symbol="BTCUSDT_PERP.A",
        whale_label="Sin datos",
        regime_label="Sin datos suficientes",
        regime_logic_version=REGIME_LOGIC_VERSION,
    )
    conn = Connection()
    await insert_snapshot(conn, snap)  # type: ignore[arg-type]
    assert "regime_logic_version" in conn.query
    # K62/K64: la regla cambio el 2026-08-27T04:43:05Z y desde el 2026-08-30 la
    # etiqueta que se ESCRIBE es la 3, con la evidencia 7 y las tres parejas de
    # CHECK. Ver el docstring de REGIME_LOGIC_VERSION en app/metrics.py.
    assert conn.args[-1] == 3


def test_pr24_new_signal_observation_has_evidence_version_5() -> None:
    # K64 advanced the live writer to evidence_version=7 (prospective: ninguna
    # fila existente se reinterpreta). El nombre de esta funcion lleva desde la
    # v5 sin actualizarse y se deja igual a proposito: renombrarla ahora romperia
    # la unica pista de cuando nacio.
    assert SIGNAL_EVIDENCE_VERSION == 7


class _NoopConnection:
    """Conexion que no hace nada. Desde el 2026-09-07 `/api/desk/state` calcula tambien los
    niveles de referencia dentro de su `async with`, asi que el doble tiene que saber contestar
    a lo que `reference_levels` pregunta. Devolver None y cero velas es lo correcto aqui: este
    test mide el ANCLA COMPARTIDA, no los precios."""

    async def fetchrow(self, *_a, **_k):
        return {"h": None, "l": None, "n": 0}

    async def fetchval(self, *_a, **_k):
        return None

    async def fetch(self, *_a, **_k):  # PAN-3: la matriz de delta mira antes hasta donde han llegado los dos mercados
        return []


async def _delta_rows(
    monkeypatch: pytest.MonkeyPatch,
    *,
    spot_volume: float | None = 6_000.0,
    futures_volume: float | None = 12_000.0,
    futures_complete: bool = True,
    spliced_futures: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], datetime, list[datetime]]:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []
    windows = [("30s", 30), ("1m", 60)]

    async def fake_spot(_conn, _symbol, requested, as_of=None):
        seen.append(as_of)
        return {
            label: {
                "combined": {
                    "delta": 600.0 * (seconds / 60),
                    "volume": (
                        spot_volume * (seconds / 60)
                        if spot_volume is not None
                        else None
                    ),
                    "trades": 10,
                    "source_rows": 10,
                    "source": "agg_1min+realtime",
                    "complete": True,
                    "coverage_status": "complete",
                    "end_gap_seconds": 5.0,
                }
            }
            for label, seconds in requested
        }

    async def fake_futures(_conn, _table, _symbol, seconds, as_of=None):
        seen.append(as_of)
        return {
            "delta": 1_200.0 * (seconds / 60),
            "volume": (
                futures_volume * (seconds / 60)
                if futures_volume is not None
                else None
            ),
            "trades": 20,
            "source_rows": 20,
            "complete": futures_complete,
            "coverage_status": "complete" if futures_complete else "unavailable",
            "end_gap_seconds": 5.0,
            "max_gap_seconds": 5.0,
        }

    async def fake_oi(_conn, _symbol, _seconds, as_of=None):
        seen.append(as_of)
        return None

    async def fake_baselines(_conn, _symbol, as_of=None):
        seen.append(as_of)  # Z3-04: el umbral se lee con el mismo corte que las ventanas
        return {}

    async def fake_futures_windows(_conn, _symbol, requested, as_of=None):
        seen.append(as_of)
        return spliced_futures or {}

    monkeypatch.setattr(scalp_logic, "spot_flow_windows", fake_spot)
    async def sin_hueco_interno(_conn, _table, _symbol, _exchange, _seconds, as_of=None):
        # (peor hueco, p99, muestras). Sin hueco no hay guarda que disparar, asi que
        # estas pruebas siguen midiendo lo que median.
        return None, None, 0

    # Desde el 2026-09-28 la pata spot de LAS DOS matrices pasa por `spot_con_guarda`, que
    # pregunta por esta misma puerta: un solo doble sirve para las dos rutas.
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", sin_hueco_interno)
    monkeypatch.setattr(scalp_logic, "futures_flow_windows", fake_futures_windows)
    monkeypatch.setattr(scalp_logic, "_realtime_flow", fake_futures)
    monkeypatch.setattr(scalp_logic, "_oi_change_pct", fake_oi)
    monkeypatch.setattr(scalp_logic, "load_baselines", fake_baselines)
    rows = await scalp_logic.delta_matrix(
        _NoopConnection(), "BTCUSDT_PERP.A", windows, cutoff  # type: ignore[arg-type]
    )
    return rows, cutoff, seen


@pytest.mark.asyncio
async def test_pr22_delta_matrix_uses_one_as_of_for_all_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, cutoff, seen = await _delta_rows(monkeypatch)
    assert seen and set(seen) == {cutoff}
    assert {row["as_of"] for row in rows} == {cutoff.isoformat()}


@pytest.mark.asyncio
async def test_pr22_constant_flow_has_equal_net_rate_across_nested_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch)
    assert {row["spot_net_rate_usd_per_min"] for row in rows} == {600.0}
    assert {row["fut_net_rate_usd_per_min"] for row in rows} == {1_200.0}


@pytest.mark.asyncio
async def test_pr22_constant_flow_does_not_publish_acceleration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch)
    assert all(row["acceleration_measured"] is False for row in rows)
    assert all("acceleration" not in row for row in rows)


@pytest.mark.asyncio
async def test_pr22_normalized_imbalance_is_window_comparable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch)
    assert {row["spot_imbalance"] for row in rows} == {0.1}
    assert {row["fut_imbalance"] for row in rows} == {0.1}


@pytest.mark.asyncio
async def test_pr22_zero_gross_keeps_imbalance_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch, spot_volume=0.0)
    assert all(row["spot_imbalance"] is None for row in rows)


@pytest.mark.asyncio
async def test_pr22_missing_source_keeps_normalized_fields_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch, futures_complete=False)
    assert all(row["fut_delta"] is None for row in rows)
    assert all(row["fut_imbalance"] is None for row in rows)
    assert all(row["fut_net_rate_usd_per_min"] is None for row in rows)


@pytest.mark.asyncio
async def test_pr22_raw_fields_keep_original_semantics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch)
    one_minute = next(row for row in rows if row["window"] == "1m")
    assert one_minute["spot_delta"] == 600.0
    assert one_minute["fut_delta"] == 1_200.0
    assert one_minute["diff"] == -600.0


@pytest.mark.asyncio
async def test_pr22_nested_window_metadata_marks_non_independence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _, _ = await _delta_rows(monkeypatch)
    assert all(row["window_type"] == "rolling" for row in rows)
    assert all(row["windows_are_nested"] is True for row in rows)
    assert all(row["independent_confirmations"] is False for row in rows)


@pytest.mark.asyncio
async def test_pr22_cvd_matrix_uses_one_as_of_for_all_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []

    async def fake_cvd(_conn, _table, _symbol, _is_agg, as_of=None):
        seen.append(as_of)
        values = {
            exchange: {
                label: {"delta": seconds * 2.0, "volume": seconds * 10.0, "n": 1}
                for label, seconds in scalp_logic._CVD_WINDOWS
            }
            for exchange in ("combined", "binance", "bybit")
        }
        return values, cutoff - timedelta(days=8), cutoff - timedelta(seconds=5)

    async def fake_spot(_conn, _symbol, windows, as_of=None):
        seen.append(as_of)
        return {
            label: {
                exchange: {
                    "delta": seconds,
                    "volume": seconds * 10.0,
                    "source_rows": 1,
                    "complete": True,
                    "source": "realtime",
                    "end_gap_seconds": 5.0,
                    "precision_seconds": 1,
                }
                for exchange in ("combined", "binance", "bybit")
            }
            for label, seconds in windows
        }

    async def no_gaps(_conn, requirements):
        assert {requirement.end for requirement in requirements} == {cutoff}
        return set()

    async def fake_futures_windows(_conn, _symbol, windows, as_of=None):
        seen.append(as_of)
        return {}

    monkeypatch.setattr(scalp_logic, "_cvd_src", fake_cvd)
    monkeypatch.setattr(scalp_logic, "spot_flow_windows", fake_spot)
    async def sin_hueco_interno(_conn, _table, _symbol, _exchange, _seconds, as_of=None):
        # (peor hueco, p99, muestras). Sin hueco no hay guarda que disparar, asi que
        # estas pruebas siguen midiendo lo que median.
        return None, None, 0

    # Desde el 2026-09-28 la pata spot de LAS DOS matrices pasa por `spot_con_guarda`, que
    # pregunta por esta misma puerta: un solo doble sirve para las dos rutas.
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", sin_hueco_interno)
    monkeypatch.setattr(scalp_logic, "futures_flow_windows", fake_futures_windows)
    monkeypatch.setattr(scalp_logic, "blocking_requirement_keys", no_gaps)
    result = await scalp_logic.cvd_matrix(
        _NoopConnection(), "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )
    assert seen and set(seen) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()
    assert result["window_meta"]["as_of"] == cutoff.isoformat()
    assert result["window_meta"]["acceleration_measured"] is False
    one_minute = result["windows"]["1m"]
    assert one_minute["spot_imbalance"] == pytest.approx(0.1)
    assert one_minute["fut_imbalance"] == pytest.approx(0.2)
    assert one_minute["spot_net_rate_usd_per_min"] == pytest.approx(60.0)
    assert one_minute["fut_net_rate_usd_per_min"] == pytest.approx(120.0)


class _RealtimeQueryConnection:
    def __init__(self) -> None:
        self.query = ""
        self.args: tuple[Any, ...] = ()

    async def fetchrow(self, query: str, *args: Any) -> dict[str, Any]:
        self.query = query
        self.args = args
        return {
            "delta": 10.0,
            "volume": 100.0,
            "trades": 1,
            "source_rows": 1,
            "lo": args[2] - timedelta(seconds=args[1]),
            "hi": args[2] - timedelta(seconds=1),
            "span_ok": True,
            "end_gap_seconds": 1.0,
        }


@pytest.mark.asyncio
async def test_pr22_trade_after_as_of_is_excluded_from_every_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    conn = _RealtimeQueryConnection()

    async def no_gaps(_conn, _requirements):
        return set()

    async def no_internal_gap(*_args, **_kwargs):
        return 1.0

    monkeypatch.setattr(scalp_logic, "blocking_requirement_keys", no_gaps)
    async def no_internal_gap_par(*_args, **_kwargs):
        return None, None, 0

    monkeypatch.setattr(scalp_logic, "max_internal_gap", no_internal_gap)
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", no_internal_gap_par)
    await scalp_logic._realtime_flow(
        conn, "futures_trades_realtime", "BTCUSDT_PERP.A", 60, cutoff  # type: ignore[arg-type]
    )
    assert "ts <= $3::timestamptz" in conn.query
    assert conn.args[2] == cutoff


@pytest.mark.asyncio
async def test_pr22_trade_before_as_of_is_consistent_across_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, cutoff, _ = await _delta_rows(monkeypatch)
    assert len(rows) == 2
    assert all(row["as_of"] == cutoff.isoformat() for row in rows)
    assert rows[0]["spot_net_rate_usd_per_min"] == rows[1]["spot_net_rate_usd_per_min"]


@pytest.mark.asyncio
async def test_pr22_gap_requirements_use_same_as_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    conn = _RealtimeQueryConnection()
    captured = []
    gap_cutoffs = []

    async def capture_gaps(_conn, requirements):
        captured.extend(requirements)
        return set()

    async def capture_internal_gap(_conn, _table, _symbol, _exchange, _seconds, as_of=None):
        gap_cutoffs.append(as_of)
        return 1.0

    monkeypatch.setattr(scalp_logic, "blocking_requirement_keys", capture_gaps)
    async def capture_gap_par(_conn, _table, _symbol, _exchange, _seconds, as_of=None):
        await capture_internal_gap(_conn, _table, _symbol, _exchange, _seconds, as_of)
        return None, None, 0

    monkeypatch.setattr(scalp_logic, "max_internal_gap", capture_internal_gap)
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", capture_gap_par)
    await scalp_logic._realtime_flow(
        conn, "futures_trades_realtime", "BTCUSDT_PERP.A", 60, cutoff  # type: ignore[arg-type]
    )
    assert {requirement.end for requirement in captured} == {cutoff}
    assert gap_cutoffs == [cutoff]


@pytest.mark.asyncio
async def test_pr22_api_exposes_effective_matrix_as_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)

    class Pool:
        def acquire(self):
            class Context:
                async def __aenter__(self):
                    return _NoopConnection()

                async def __aexit__(self, *_args):
                    return False

            return Context()

    async def fixed_as_of(_conn, as_of=None):
        return cutoff

    async def fake_delta(_conn, _symbol, windows, as_of=None):
        assert as_of == cutoff
        return [{"window": windows[0][0], "as_of": as_of.isoformat()}]

    monkeypatch.setattr(api.app.state, "pool", Pool(), raising=False)
    monkeypatch.setattr(rutas_scalp, "resolve_matrix_as_of", fixed_as_of)
    monkeypatch.setattr(rutas_scalp, "delta_matrix", fake_delta)
    result = await rutas_scalp.scalp_delta_matrix(SimpleNamespace(app=api.app), "BTCUSDT_PERP.A")
    assert result[0]["as_of"] == cutoff.isoformat()


class _MultiHorizonConnection:
    def __init__(self) -> None:
        self.seen_query_cutoffs: list[datetime] = []

    def _capture(self, args: tuple[Any, ...]) -> None:
        self.seen_query_cutoffs.extend(arg for arg in args if isinstance(arg, datetime))

    async def fetchval(self, _query: str, *args: Any) -> float:
        self._capture(args)
        return 100.0

    async def fetch(self, _query: str, *args: Any) -> list[dict[str, Any]]:
        self._capture(args)
        return []

    async def fetchrow(self, _query: str, *args: Any) -> dict[str, Any]:
        self._capture(args)
        return {"long_liq": None, "short_liq": None}


def _patch_multi_horizon_helpers(
    monkeypatch: pytest.MonkeyPatch,
    seen: list[datetime],
) -> None:
    async def fake_volume_profile(_conn, _symbol, as_of=None):
        seen.append(as_of)
        return {"session": None}

    async def fake_spot(_conn, _symbol, windows, as_of=None):
        seen.append(as_of)
        return {
            label: {
                "combined": {
                    "delta": 10.0,
                    "volume": 100.0,
                    "complete": True,
                    "source": "realtime",
                }
            }
            for label, _seconds in windows
        }

    async def fake_realtime(_conn, _table, _symbol, _seconds, as_of=None):
        seen.append(as_of)
        return {"delta": 10.0, "volume": 100.0, "complete": True}

    async def fake_oi(_conn, _symbol, _seconds, as_of=None):
        seen.append(as_of)
        return None

    async def fake_resample(
        _conn, _symbol, _seconds, _limit, _source_interval="1min", as_of=None
    ):
        seen.append(as_of)
        return []

    monkeypatch.setattr(scalp_logic, "volume_profile", fake_volume_profile)
    monkeypatch.setattr(scalp_logic, "spot_flow_windows", fake_spot)
    monkeypatch.setattr(scalp_logic, "_realtime_flow", fake_realtime)
    monkeypatch.setattr(scalp_logic, "_oi_change_pct", fake_oi)
    monkeypatch.setattr(scalp_logic, "_resample_highs_lows", fake_resample)


@pytest.mark.asyncio
async def test_pr22_passive_flow_uses_one_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []
    conn = _MultiHorizonConnection()
    _patch_multi_horizon_helpers(monkeypatch, seen)
    result = await scalp_logic.passive_flow(
        conn, "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )
    assert seen and set(seen) == {cutoff}
    assert conn.seen_query_cutoffs and set(conn.seen_query_cutoffs) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_trend_matrix_uses_one_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []
    conn = _MultiHorizonConnection()
    _patch_multi_horizon_helpers(monkeypatch, seen)
    result = await scalp_logic.trend_matrix(
        conn, "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )
    assert seen and set(seen) == {cutoff}
    assert conn.seen_query_cutoffs and set(conn.seen_query_cutoffs) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_market_structure_uses_one_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []
    conn = _MultiHorizonConnection()

    async def fake_cvd(_conn, _symbol, _seconds, as_of=None):
        seen.append(as_of)
        return None

    monkeypatch.setattr(scalp_logic, "_cvd_fut_window", fake_cvd)
    result = await scalp_logic.market_structure(
        conn, "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )
    assert seen and set(seen) == {cutoff}
    assert conn.seen_query_cutoffs and set(conn.seen_query_cutoffs) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_market_impact_uses_one_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)

    class Connection:
        seen: list[datetime] = []

        async def fetchrow(self, _query, *args):
            self.seen.extend(arg for arg in args if isinstance(arg, datetime))
            return {
                "px_open": 100.0,
                "px_close": 101.0,
                "delta": 1_000.0,
                "volume": 2_000.0,
                "mins": 1,
                "span_minutes": 0.0,
            }

    async def no_baselines(*_args, **_kwargs):
        return {}

    conn = Connection()
    monkeypatch.setattr(scalp_logic, "load_baselines", no_baselines)
    result = await scalp_logic.market_impact(
        conn, "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )
    assert len(conn.seen) == len(scalp_logic.IMPACT_WINDOWS)
    assert set(conn.seen) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_absorption_matrix_uses_one_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)

    class Connection:
        seen: list[datetime] = []

        async def fetchrow(self, _query, *args):
            self.seen.extend(arg for arg in args if isinstance(arg, datetime))
            return {
                "delta": 10.0,
                "volume": 100.0,
                "buckets": 12,
                "span_seconds": 55.0,
                "first_px": 100.0,
                "last_px": 101.0,
            }

    conn = Connection()

    class Pool:
        def acquire(self):
            class Context:
                async def __aenter__(self):
                    return conn

                async def __aexit__(self, *_args):
                    return False

            return Context()

    async def fixed_as_of(_conn, as_of=None):
        assert as_of is None
        return cutoff

    async def no_baselines(*_args, **_kwargs):
        return {}

    # Los dos parches van a scalp_logic y no a api: el calculo se movio alli el 2026-08-26
    # y el endpoint solo delega. La afirmacion que se prueba es la misma -las cuatro
    # ventanas comparten UN as_of- y se sigue entrando por el endpoint.
    monkeypatch.setattr(api.app.state, "pool", Pool(), raising=False)
    monkeypatch.setattr(scalp_logic, "resolve_matrix_as_of", fixed_as_of)
    monkeypatch.setattr(scalp_logic, "load_baselines", no_baselines)
    rows = await rutas_scalp.scalp_absorption(SimpleNamespace(app=api.app), "BTCUSDT_PERP.A")
    assert len(conn.seen) == 4
    assert set(conn.seen) == {cutoff}
    assert {row["as_of"] for row in rows} == {cutoff.isoformat()}


class _BundlePool:
    def acquire(self):
        class Context:
            async def __aenter__(self):
                return _NoopConnection()

            async def __aexit__(self, *_args):
                return False

        return Context()


def _patch_api_bundle(
    monkeypatch: pytest.MonkeyPatch,
    cutoff: datetime,
    seen: list[datetime],
    modulo: Any = api,  # donde vive la ruta: app.api, o app.rutas.contexto para /api/desk/state (PR 26b2)
) -> None:
    """`modulo`: donde vive la ruta (PR 26b1: /api/profile y /api/hypothesis, en app/rutas/estructura.py)."""
    async def fixed_as_of(_conn, as_of=None):
        assert as_of is None
        return cutoff

    async def fake_trend(_conn, _symbol, as_of=None):
        seen.append(as_of)
        return {"timeframes": {}, "medium_term_alignment": "mixto"}

    async def fake_delta(_conn, _symbol, _windows, as_of=None):
        seen.append(as_of)
        return []

    async def empty_dict(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(api.app.state, "pool", _BundlePool(), raising=False)
    monkeypatch.setattr(modulo, "resolve_matrix_as_of", fixed_as_of)
    monkeypatch.setattr(modulo, "trend_matrix", fake_trend)
    monkeypatch.setattr(modulo, "delta_matrix", fake_delta)
    for name in (
        "scalp_context",
        "price_barriers",
        "structure_detail",
        "setup_confirmation_bundle",
    ):
        monkeypatch.setattr(modulo, name, empty_dict)
    # data_quality (solo /api/desk/state la lee): la planta la prueba de desk/state en app.rutas.contexto
    monkeypatch.setattr(
        modulo,
        "profile_view",
        lambda *_args, **_kwargs: {"missing_data": [], "coverage_pct": 0.0},
    )
    monkeypatch.setattr(
        modulo,
        "compute_scalp_summary",
        lambda _ctx: {"missing_components": [], "evidence_coverage_pct": 0.0},
    )
    monkeypatch.setattr(modulo, "build_setup_context", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        modulo,
        "hypothesis_evidence",
        lambda *_args, **_kwargs: {"setup": "ninguno"},
    )


@pytest.mark.asyncio
async def test_pr22_profile_bundle_shares_trend_delta_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []
    _patch_api_bundle(monkeypatch, cutoff, seen, rutas_estructura)
    result = await rutas_estructura.trading_profile(SimpleNamespace(app=api.app), "BTCUSDT_PERP.A")
    assert len(seen) == 2
    assert set(seen) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_hypothesis_bundle_shares_trend_delta_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []

    async def sin_libros(*_args, **_kwargs):  # L33-R: la ruta recorre tambien el libro; aqui no hay base
        return {"venues": []}

    monkeypatch.setattr(rutas_estructura, "execution_cost", sin_libros)
    _patch_api_bundle(monkeypatch, cutoff, seen, rutas_estructura)
    result = await rutas_estructura.hypothesis(SimpleNamespace(app=api.app), "BTCUSDT_PERP.A")
    assert len(seen) == 2
    assert set(seen) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_desk_bundle_shares_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []
    _patch_api_bundle(monkeypatch, cutoff, seen, rutas_contexto)

    async def fake_quality(*_args, **_kwargs):
        return {"collectors": {}, "event_recency": {}}

    monkeypatch.setattr(rutas_contexto, "data_quality", fake_quality)
    result = await rutas_contexto.desk_state(SimpleNamespace(app=api.app), "BTCUSDT_PERP.A")
    assert len(seen) == 2
    assert set(seen) == {cutoff}
    assert result["as_of"] == cutoff.isoformat()


@pytest.mark.asyncio
async def test_pr22_ai_bundle_shares_cvd_flow_as_of(monkeypatch) -> None:
    cutoff = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)
    seen: list[datetime] = []

    async def fixed_as_of(_conn, as_of=None):
        assert as_of is None
        return cutoff

    async def fake_delta(_conn, _symbol, _windows, as_of=None):
        seen.append(as_of)
        return []

    async def fake_surface(_conn, _symbol, as_of=None):
        seen.append(as_of)
        return {}

    async def empty_dict(*_args, **_kwargs):
        return {}

    async def empty_list(*_args, **_kwargs):
        return []

    async def fake_lista(_conn, _symbol, as_of=None):
        seen.append(as_of)
        return []

    async def fake_calidad(_conn, _symbol, as_of=None, **_kwargs):
        seen.append(as_of)
        return {}

    monkeypatch.setattr(ai_context, "resolve_matrix_as_of", fixed_as_of)
    monkeypatch.setattr(ai_context, "delta_matrix", fake_delta)
    for name in (
        "cvd_matrix",
        "market_structure",
        "_passive_flow",
        "_trend_matrix",
        "volume_profile",
    ):
        monkeypatch.setattr(ai_context, name, fake_surface)
    monkeypatch.setattr(ai_context, "latest_snapshot", empty_dict)
    monkeypatch.setattr(ai_context, "daily_data", empty_list)
    monkeypatch.setattr(ai_context, "recent_signals", empty_list)
    for name in (
        "scalp_context",
        "data_confidence_row",
        "external_macro_context",
        "latest_orderbook",
        "horizon_structure",
        "structure_detail",
        "oi_context",
        "volatility_context",
        "reference_levels",
        "cross_asset",
        "funding_context",
        "liquidation_map",
        "price_barriers",
        "market_memory",
        "context_metadata",
        "data_quality",
        "macro_context",
        "divergence_scan",
        "liquidation_burst",
        "liquidation_levels",
        # K43 · secciones de estado ambiente que entraron en la foto el 2026-08-26
        "market_impact",
        "positioning_context",
        "wyckoff_context",
        # basis y liquidaciones no reciben corte: sus ventanas son now()-N, como el libro.
        "scalp_basis",
        "scalp_liquidations",
    ):
        monkeypatch.setattr(ai_context, name, empty_dict)
    # La absorcion SI recibe el corte compartido desde que entro en la foto, igual que
    # delta_matrix: sus cuatro ventanas tienen que colgar del mismo instante que el resto.
    monkeypatch.setattr(ai_context, "scalp_absorption", fake_lista)
    # La vista de calidad tambien cuelga del corte compartido: juzga ventanas de matriz.
    monkeypatch.setattr(ai_context, "feed_quality_view", fake_calidad)
    monkeypatch.setattr(ai_context, "compute_scalp_summary", lambda _ctx: {})
    monkeypatch.setattr(ai_context, "build_operator_read", lambda *_args: {})
    monkeypatch.setattr(ai_context, "local_alerts", lambda *_args: [])
    monkeypatch.setattr(ai_context, "cvd_swing_read", lambda _rows: {})
    monkeypatch.setattr(ai_context, "_compute_swing_score", lambda _payload: {})
    monkeypatch.setattr(
        ai_context, "align_with_internal", lambda external, _swing: external
    )
    monkeypatch.setattr(
        ai_context,
        "get_settings",
        lambda: SimpleNamespace(COINGLASS_API_KEY=""),
    )
    await ai_context.build_ai_symbol_context(
        _NoopConnection(), "BTCUSDT_PERP.A", profile="lite"  # type: ignore[arg-type]
    )
    assert len(seen) == 8
    assert seen and set(seen) == {cutoff}


class _DailyConnection:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.query = ""

    async def fetch(self, query: str, *_args: Any) -> list[dict[str, Any]]:
        if "data_gap" in query:  # LR7: daily_history pregunta por los huecos; aqui no hay ninguno
            return []
        self.query = query
        return self.rows


def _daily_row(
    day: int,
    *,
    spot: float | None,
    futures: float | None,
    price_change: float | None,
    cum_spot: float | None,
    flow_direction: str,
) -> dict[str, Any]:
    return {
        "session_date": date(2026, 8, day),
        "price_open": 100.0 if price_change is not None else None,
        "price_close": (100.0 + price_change) if price_change is not None else None,
        "price_chg_pct": price_change,
        "cvd_spot_usd": spot,
        "cvd_fut_usd": futures,
        "cvd_diff_usd": (
            spot - futures if spot is not None and futures is not None else None
        ),
        "cvd_fut_2v_usd": None,
        "cvd_diff_2v_usd": None,
        "oi_close": None,
        "oi_chg_usd": None,
        "fr_avg": None,
        "volume_usd": None,
        "long_liq_usd": None,
        "short_liq_usd": None,
        "cum_spot": cum_spot,
        "cum_fut": None,
        "cum_diff": None,
        "pct_spot": None,
        "pct_diff": None,
        "pct_ret": None,
        "flow_direction": flow_direction,
    }


@pytest.mark.asyncio
async def test_pr22_ai_daily_cumulative_breaks_on_null_gap() -> None:
    conn = _DailyConnection([])
    await daily_data(conn, "BTCUSDT_PERP.A", 30)
    assert "PARTITION BY diff_gap_group" in conn.query
    assert "PARTITION BY spot_gap_group" in conn.query
    assert "CASE WHEN cvd_spot_usd IS NULL THEN NULL" in conn.query


@pytest.mark.asyncio
async def test_pr22_ai_daily_missing_cvd_is_not_zero() -> None:
    rows = [
        _daily_row(1, spot=10.0, futures=20.0, price_change=1.0, cum_spot=10.0, flow_direction="opuestos"),
        _daily_row(2, spot=None, futures=5.0, price_change=1.0, cum_spot=None, flow_direction="sin_dato"),
    ]
    result = await daily_history(_DailyConnection(rows), "BTCUSDT_PERP.A", 2)
    assert result["totals"]["cvd_spot_usd"] is None
    assert result["series"][1]["cvd_spot_usd"] is None


@pytest.mark.asyncio
async def test_pr22_ai_daily_missing_spot_is_not_selling() -> None:
    rows = [
        _daily_row(1, spot=10.0, futures=20.0, price_change=1.0, cum_spot=10.0, flow_direction="opuestos"),
        _daily_row(2, spot=None, futures=5.0, price_change=-1.0, cum_spot=None, flow_direction="sin_dato"),
    ]
    totals = (await daily_history(_DailyConnection(rows), "BTCUSDT_PERP.A", 2))["totals"]
    assert totals["sessions_spot_selling"] == 0
    assert totals["sessions_spot_measured"] == 1
    assert totals["sessions_spot_unmeasured"] == 1


@pytest.mark.asyncio
async def test_pr22_ai_daily_real_zero_is_neutral() -> None:
    rows = [
        _daily_row(1, spot=0.0, futures=0.0, price_change=0.0, cum_spot=0.0, flow_direction="neutral")
    ]
    result = await daily_history(_DailyConnection(rows), "BTCUSDT_PERP.A", 1)
    totals = result["totals"]
    assert totals["sessions_spot_neutral"] == 1
    assert totals["sessions_spot_selling"] == 0
    assert totals["sessions_price_neutral"] == 1
    assert result["series"][0]["flow_direction"] == "neutral"
    assert "THEN 'neutral'" in DAILY_HISTORY_QUERY


def test_pr22_ai_daily_flow_direction_requires_both_legs() -> None:
    null_guard = "WHEN s.cvd_spot_usd IS NULL OR s.cvd_fut_usd IS NULL THEN 'sin_dato'"
    assert null_guard in DAILY_HISTORY_QUERY
    assert DAILY_HISTORY_QUERY.index(null_guard) < DAILY_HISTORY_QUERY.index("'ambos_compran'")


@pytest.mark.asyncio
async def test_pr22_ai_daily_window_total_fails_closed_on_missing_session() -> None:
    rows = [
        _daily_row(1, spot=10.0, futures=20.0, price_change=1.0, cum_spot=10.0, flow_direction="opuestos"),
        _daily_row(2, spot=5.0, futures=None, price_change=None, cum_spot=15.0, flow_direction="sin_dato"),
    ]
    totals = (await daily_history(_DailyConnection(rows), "BTCUSDT_PERP.A", 2))["totals"]
    assert totals["cvd_fut_usd"] is None
    assert totals["cvd_diff_usd"] is None
    assert totals["price_change_pct"] is None


# ---------------------------------------------------------------------------
# K83 · LA VENTANA QUE EL REALTIME NO ALCANZA SE SIRVE DEL EMPALME CON EL AGREGADO.
# Antes de esto la pata de futuros se servia SOLO del realtime, asi que toda ventana por
# encima de su retencion salia nula teniendo el minuto en futures_trades_agg. Medido en 140
# el 2026-09-01: cvd_matrix 24h de ETH publicaba spot -5 753 605 y futures null mientras el
# agregado tenia +188 775 113 -- la unica pata visible decia VENDE y la suprimida COMPRABA.
# ---------------------------------------------------------------------------
def _spliced(source: str = "agg_1min+realtime", complete: bool = True) -> dict[str, Any]:
    return {
        label: {
            "combined": {
                "delta": 4_444.0,
                "volume": 9_000.0,
                "trades": 40,
                "source_rows": 40,
                "source": source,
                "complete": complete,
                "coverage_status": "complete" if complete else "partial",
                "end_gap_seconds": 12.0,
            }
        }
        for label in ("30s", "1m")
    }


@pytest.mark.asyncio
async def test_k83_delta_matrix_rellena_la_ventana_larga_desde_el_agregado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows, _cutoff, _seen = await _delta_rows(
        monkeypatch, futures_complete=False, spliced_futures=_spliced()
    )
    for row in rows:
        assert row["fut_delta"] == pytest.approx(4_444.0)
        assert row["fut_volume"] == pytest.approx(9_000.0)
        assert row["futures_source"] == "agg_1min+realtime"
        assert row["futures_coverage_status"] == "complete"
        # Se midio sobre el realtime, que no es quien sirve esta ventana: publicarlo seria
        # atribuirle a la fuente buena un hueco que no es suyo.
        assert row["futures_max_gap_seconds"] is None


@pytest.mark.asyncio
async def test_k83_delta_matrix_no_se_salta_la_guarda_del_hueco_interno(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El empalme SOLO vale cuando de verdad viene del agregado.

    Cuando resuelve 'realtime' la ventana ya la servia el realtime y su null tiene otra
    causa -- el hueco interno por encima de REALTIME_STALE_SECONDS, que es lo que le pasa a
    SOL en 4h y 8h --. Taparlo aqui seria saltarse esa guarda por la puerta de atras.
    """
    rows, _cutoff, _seen = await _delta_rows(
        monkeypatch,
        futures_complete=False,
        spliced_futures=_spliced(source="realtime"),
    )
    for row in rows:
        assert row["fut_delta"] is None
        assert row["fut_imbalance"] is None


@pytest.mark.asyncio
async def test_k83_cvd_matrix_publica_futuros_cuando_solo_el_empalme_cubre(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cutoff = datetime(2026, 9, 1, 3, 0, tzinfo=UTC)
    # El realtime llega a 12 h y el agregado a 168 h: la 8h la sirve el realtime, la 24h solo
    # el empalme, y la 3d no la puede servir nadie -este test la fija con arcos propios, no
    # con la retencion real-.
    realtime_arc = timedelta(hours=12)
    agg_arc = timedelta(hours=36)

    async def fake_cvd(_conn, _table, _symbol, _is_agg, as_of=None):
        values = {
            exchange: {
                label: {"delta": seconds * 2.0, "volume": seconds * 10.0, "n": 1}
                for label, seconds in scalp_logic._CVD_WINDOWS
            }
            for exchange in ("combined", "binance", "bybit")
        }
        return values, cutoff - realtime_arc, cutoff - timedelta(seconds=5)

    async def fake_spot(_conn, _symbol, windows, as_of=None):
        return {
            label: {
                exchange: {
                    "delta": float(seconds),
                    "volume": seconds * 10.0,
                    "source_rows": 1,
                    "complete": True,
                    "source": "agg_1min+realtime",
                    "end_gap_seconds": 5.0,
                    "precision_seconds": 60,
                }
                for exchange in ("combined", "binance", "bybit")
            }
            for label, seconds in windows
        }

    async def fake_futures_windows(_conn, _symbol, windows, as_of=None):
        out: dict[str, Any] = {}
        for label, seconds in windows:
            cubre = timedelta(seconds=seconds) <= agg_arc
            out[label] = {
                exchange: {
                    "delta": -7_000.0,
                    "volume": 21_000.0,
                    "trades": 70,
                    "source_rows": 70 if cubre else 0,
                    "source": "agg_1min+realtime" if cubre else "agg_1min_partial",
                    "complete": cubre,
                    "coverage_status": "complete" if cubre else "partial",
                    "end_gap_seconds": 12.0,
                }
                for exchange in ("combined", "binance", "bybit")
            }
        return out

    async def no_gaps(_conn, _requirements):
        return set()

    monkeypatch.setattr(scalp_logic, "_cvd_src", fake_cvd)
    monkeypatch.setattr(scalp_logic, "spot_flow_windows", fake_spot)
    async def sin_hueco_interno(_conn, _table, _symbol, _exchange, _seconds, as_of=None):
        # (peor hueco, p99, muestras). Sin hueco no hay guarda que disparar, asi que
        # estas pruebas siguen midiendo lo que median.
        return None, None, 0

    # Desde el 2026-09-28 la pata spot de LAS DOS matrices pasa por `spot_con_guarda`, que
    # pregunta por esta misma puerta: un solo doble sirve para las dos rutas.
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", sin_hueco_interno)
    monkeypatch.setattr(scalp_logic, "futures_flow_windows", fake_futures_windows)
    monkeypatch.setattr(scalp_logic, "blocking_requirement_keys", no_gaps)
    result = await scalp_logic.cvd_matrix(
        _NoopConnection(), "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )

    # 8h: la sirve el realtime y NO cambia de fuente ni de cifra.
    ocho = result["windows"]["8h"]
    assert ocho["futures"] == pytest.approx(28_800 * 2.0)
    assert ocho["futures_status"]["source"] == "realtime"

    # 24h: el realtime no llega y el empalme si. Esta es la celda que estaba en null.
    dia = result["windows"]["24h"]
    assert dia["futures"] == pytest.approx(-7_000.0)
    assert dia["futures_status"]["available"] is True
    assert dia["futures_status"]["source"] == "agg_1min+realtime"
    assert dia["futures_status"]["reason"] is None
    assert dia["diff_spot_futures"] == pytest.approx(86_400.0 + 7_000.0)
    assert dia["by_venue"]["binance"]["futures"] == pytest.approx(-7_000.0)

    # 3d: no la cubre ninguna de las dos fuentes y tiene que SEGUIR nula, con su razon.
    tres = result["windows"]["3d"]
    assert tres["futures"] is None
    assert tres["futures_status"]["reason"] == "insufficient_retention"


# ---------------------------------------------------------------------------
# K84 · UN HUECO ENTRE BUCKETS NO ES DATO PERDIDO, Y LAS DOS RUTAS TIENEN QUE JUZGARLO IGUAL.
# El colector no escribe buckets vacios -medido en 140 el 2026-09-01: 4804 filas de SOL
# combined en 8 h, CERO con trade_count=0, cadencia media 5.99 s-, asi que un hueco significa
# que no se opero. Con el umbral fijo de 30 s, plantado en la cola natural de las SEIS series
# medidas (p99 15-20 s, peor hueco 30-35 s), cual ventana se apagaba era cara o cruz -- y
# cvd_matrix ni siquiera aplicaba la guarda, asi que publicaba la cifra que delta_matrix
# blanqueaba, las dos dentro del mismo /api/ai/context.
# ---------------------------------------------------------------------------
def test_k84_el_umbral_sale_de_la_cadencia_medida_y_declara_su_origen() -> None:
    # Serie fina como el SOL de la medida: p99 20 s -> 60 s de tolerancia.
    umbral, origen = scalp_logic._gap_threshold_seconds(20.0, 500)
    assert umbral == pytest.approx(60.0)
    assert origen == "p99_medido_x3"
    # Serie densa: p99 15 s -> 45 s. Tambien por encima de su peor hueco natural (35 s).
    assert scalp_logic._gap_threshold_seconds(15.0, 500)[0] == pytest.approx(45.0)


def test_k84_sin_muestras_suficientes_manda_la_constante() -> None:
    # En una ventana de 15 s hay tres buckets: su p99 no significa nada.
    umbral, origen = scalp_logic._gap_threshold_seconds(2.0, 3)
    assert umbral == pytest.approx(scalp_logic.REALTIME_STALE_SECONDS)
    assert origen == "constante_stale_30s"
    assert scalp_logic._gap_threshold_seconds(None, 900)[1] == "constante_stale_30s"


def test_k84_el_hueco_natural_ya_no_blanquea_pero_la_caida_si() -> None:
    # El caso medido: SOL 8h, hueco de 35 s sobre una serie cuyo p99 es 20 s.
    assert scalp_logic._gap_too_large(35.0, 20.0, 500) is False
    # Y el caso que esta guarda existe para cazar: una caida de verdad.
    assert scalp_logic._gap_too_large(9840.0, 20.0, 500) is True
    assert scalp_logic._gap_too_large(120.0, 15.0, 500) is True
    # Sin baremo se conserva exactamente la conducta anterior.
    assert scalp_logic._gap_too_large(35.0) is True
    assert scalp_logic._gap_too_large(None, 20.0, 500) is False


@pytest.mark.asyncio
async def test_k84_cvd_matrix_aplica_la_guarda_de_hueco_interno(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """cvd_matrix no aplicaba NINGUNA guarda de hueco a la pata de futuros.

    Con una caida de verdad dentro de la ventana tiene que callar y DECIR POR QUE, igual que
    hace delta_matrix; si no, la IA recibe un numero y un nulo para la misma cifra.
    """
    cutoff = datetime(2026, 9, 1, 3, 0, tzinfo=UTC)

    async def fake_cvd(_conn, _table, _symbol, _is_agg, as_of=None):
        values = {
            exchange: {
                label: {"delta": seconds * 2.0, "volume": seconds * 10.0, "n": 1}
                for label, seconds in scalp_logic._CVD_WINDOWS
            }
            for exchange in ("combined", "binance", "bybit")
        }
        return values, cutoff - timedelta(days=8), cutoff - timedelta(seconds=5)

    async def fake_spot(_conn, _symbol, windows, as_of=None):
        return {
            label: {
                exchange: {
                    "delta": float(seconds), "volume": seconds * 10.0, "source_rows": 1,
                    "complete": True, "source": "realtime", "end_gap_seconds": 5.0,
                    "precision_seconds": 1,
                }
                for exchange in ("combined", "binance", "bybit")
            }
            for label, seconds in windows
        }

    async def sin_empalme(_conn, _symbol, _windows, as_of=None):
        return {}

    async def hueco_solo_en_8h(_conn, _table, _symbol, _exchange, seconds, as_of=None):
        # Una caida de 20 min: natural en ninguna serie, y solo cabe en la ventana de 8 h.
        return (1200.0, 20.0, 500) if seconds == 28800 else (25.0, 20.0, 500)

    async def no_gaps(_conn, _requirements):
        return set()

    monkeypatch.setattr(scalp_logic, "_cvd_src", fake_cvd)
    monkeypatch.setattr(scalp_logic, "spot_flow_windows", fake_spot)
    monkeypatch.setattr(scalp_logic, "futures_flow_windows", sin_empalme)
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", hueco_solo_en_8h)
    monkeypatch.setattr(scalp_logic, "blocking_requirement_keys", no_gaps)
    result = await scalp_logic.cvd_matrix(
        _NoopConnection(), "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )

    ocho = result["windows"]["8h"]
    assert ocho["futures"] is None
    assert ocho["futures_status"]["reason"] == "internal_gap"
    assert ocho["futures_status"]["max_gap_seconds"] == pytest.approx(1200.0)
    assert ocho["futures_status"]["gap_threshold_seconds"] == pytest.approx(60.0)
    assert ocho["futures_status"]["gap_threshold_source"] == "p99_medido_x3"

    # El hueco natural de 25 s NO puede apagar las demas.
    cuatro = result["windows"]["4h"]
    assert cuatro["futures"] is not None
    assert cuatro["futures_status"]["reason"] is None
    assert "internal_gap" in result["window_meta"]["null_reasons"]


@pytest.mark.anyio
async def test_c2_las_dos_matrices_callan_la_misma_pata_spot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La guarda de hueco interno del SPOT tiene que decidir igual en las dos rutas.

    Hasta el 2026-09-28 solo la aplicaba delta_matrix: con 90 s de spot ausentes, aquella
    publicaba null y cvd_matrix una cifra, para la MISMA cantidad y el MISMO as_of. Aqui las
    dos miran las MISMAS filas -el mismo doble- y tienen que decir lo mismo.
    """
    cutoff = datetime(2026, 9, 28, 17, 0, tzinfo=UTC)
    ventanas = [("30m", 1800), ("1h", 3600)]

    async def fake_spot(_conn, _symbol, windows, as_of=None):
        return {
            label: {
                exchange: {
                    "delta": float(seconds), "volume": seconds * 10.0, "source_rows": 5,
                    "complete": True, "source": "realtime", "end_gap_seconds": 5.0,
                    "precision_seconds": 1,
                }
                for exchange in ("combined", "binance", "bybit")
            }
            for label, seconds in windows
        }

    async def hueco_de_90s(_conn, table, _symbol, _exchange, _seconds, as_of=None):
        # 90 s sobre una cadencia cuyo p99 es 10 s: 6 veces el peor hueco real medido en 140
        # el 2026-09-28 (15.0 s), o sea muy por encima del umbral max(30, 3xp99) = 30 s.
        # Solo en el SPOT: el hueco de la pata de futuros ya lo cubre otro test.
        if table == "spot_trades_realtime":
            return 90.0, 10.0, 500
        return None, None, 0

    async def sin_empalme(_conn, _symbol, _windows, as_of=None):
        return {}

    async def fake_cvd(_conn, _table, _symbol, _is_agg, as_of=None):
        values = {
            exchange: {
                label: {"delta": seconds * 2.0, "volume": seconds * 10.0, "n": 1}
                for label, seconds in scalp_logic._CVD_WINDOWS
            }
            for exchange in ("combined", "binance", "bybit")
        }
        return values, cutoff - timedelta(days=8), cutoff - timedelta(seconds=5)

    async def no_gaps(_conn, _requirements):
        return set()

    monkeypatch.setattr(scalp_logic, "spot_flow_windows", fake_spot)
    monkeypatch.setattr(scalp_logic, "_gap_and_baseline", hueco_de_90s)
    monkeypatch.setattr(scalp_logic, "futures_flow_windows", sin_empalme)
    monkeypatch.setattr(scalp_logic, "_cvd_src", fake_cvd)
    monkeypatch.setattr(scalp_logic, "blocking_requirement_keys", no_gaps)

    async def sin_realtime_de_futuros(_conn, _table, _symbol, _seconds, as_of=None):
        return {"complete": False, "source_rows": 0, "source": "unavailable"}

    async def sin_baselines(_conn, _symbol, _metric="delta_ratio", as_of=None):
        return {}

    async def sin_oi(_conn, _symbol, _seconds, as_of=None):
        return None

    monkeypatch.setattr(scalp_logic, "_realtime_flow", sin_realtime_de_futuros)
    monkeypatch.setattr(scalp_logic, "load_baselines", sin_baselines)
    monkeypatch.setattr(scalp_logic, "_oi_change_pct", sin_oi)

    cvd = await scalp_logic.cvd_matrix(
        _NoopConnection(), "BTCUSDT_PERP.A", cutoff  # type: ignore[arg-type]
    )
    delta = await scalp_logic.delta_matrix(
        _NoopConnection(), "BTCUSDT_PERP.A", ventanas, cutoff  # type: ignore[arg-type]
    )
    por_ventana = {fila["window"]: fila for fila in delta}

    for label, _ in ventanas:
        c = cvd["windows"][label]
        d = por_ventana[label]
        assert c["spot"] is None, f"cvd publica spot en {label} con 90 s de hueco"
        assert d["spot_delta"] is None, f"delta publica spot en {label} con 90 s de hueco"
        assert c["spot_status"]["reason"] == "internal_gap"
        assert d["spot_coverage_status"] == "partial"
        # Y la vara, en las dos, para que el null se pueda leer.
        assert c["spot_status"]["max_gap_seconds"] == pytest.approx(90.0)
        assert d["spot_max_gap_seconds"] == pytest.approx(90.0)
        assert c["spot_status"]["gap_threshold_seconds"] == pytest.approx(30.0)
        assert d["spot_gap_threshold_seconds"] == pytest.approx(30.0)
