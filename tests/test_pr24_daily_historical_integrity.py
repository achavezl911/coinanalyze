from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

import app.api as api
from app.ai_context import verdict_history
from app.daily_agg import (
    DAILY_VERDICT_LOGIC_VERSION,
    DAILY_VERDICT_OUTCOME_HORIZONS,
    DAILY_VERDICT_OUTCOME_VERSION,
    LIQUIDATION_COVERAGE_VERSION,
    SESSION_COVERAGE_VERSION,
    materialize_daily_verdict_outcomes,
)
from app.metrics import REGIME_LOGIC_VERSION
from app.rutas import comun
from app.rutas import estructura as rutas_estructura
from app.signal_execution import EXECUTION_SNAPSHOT_VERSION
from app.signal_ledger import (
    SIGNAL_EVIDENCE_VERSION,
    SIGNAL_SAMPLING_VERSION,
    select_reference_price,
)
from app.signal_outcomes import OUTCOME_VERSION
from app.signal_replay import REPLAY_CONTEXT_VERSION, SCALP_SIGNAL_LOGIC_VERSION

SYMBOL = "BTCUSDT_PERP.A"


class CaptureConnection:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or []
        self.query = ""
        self.args: tuple[object, ...] = ()

    async def fetch(self, query: str, *args: object) -> list[dict[str, Any]]:
        self.query = query
        self.args = args
        return self.rows

    async def fetchval(self, query: str, *args: object) -> int:
        self.query = query
        self.args = args
        return 0


class PoolContext:
    def __init__(self, conn: CaptureConnection) -> None:
        self.conn = conn

    def acquire(self) -> PoolContext:
        return self

    async def __aenter__(self) -> CaptureConnection:
        return self.conn

    async def __aexit__(self, *_args: object) -> None:
        return None


@pytest.mark.asyncio
async def test_daily_is_current_mutable_projection_with_optional_date_limit() -> None:
    conn = CaptureConnection()
    cutoff = date(2026, 8, 11)
    result = await comun.daily_data(conn, SYMBOL, 60, cutoff)
    assert conn.query.count("FROM daily_session_agg") == 3
    assert "daily_session_snapshot" not in conn.query
    assert conn.args == (SYMBOL, 60, cutoff, [], [])  # REV-3: y las sesiones calladas por un hueco, aqui ninguna
    assert result["through_session_date"] == cutoff.isoformat()
    assert result["temporal_semantics"] == "mutable_current_projection"
    assert result["knowledge_time_replay"] is False


@pytest.mark.asyncio
async def test_daily_as_of_fails_explicitly_instead_of_claiming_pit() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await rutas_estructura.daily(SimpleNamespace(app=api.app), SYMBOL, 60, None, date(2026, 8, 11))
    assert exc_info.value.status_code == 400
    assert "PIT replay is not supported" in str(exc_info.value.detail)
    assert "through_session_date" in str(exc_info.value.detail)


def test_daily_zero_classification_precedes_price_missing_and_direction() -> None:
    text = Path(comun.__file__).read_text(encoding="utf-8")  # PR 26a: daily_data vive en app/rutas/comun.py
    start = text.index("async def daily_data")
    body = text[start : text.index("\ndef ventana_pedida(", start)]
    null_guard = "WHEN s.cvd_spot_usd IS NULL OR s.cvd_fut_usd IS NULL THEN 'sin_dato'"
    zero_guard = "WHEN s.cvd_spot_usd = 0 OR s.cvd_fut_usd = 0 THEN 'neutral'"
    assert body.index(null_guard) < body.index(zero_guard) < body.index("'ambos_compran'")
    price_case = body.index("END AS price_response")
    price_start = body.rfind("CASE", 0, price_case)
    price_body = body[price_start:price_case]
    assert price_body.index(null_guard) < price_body.index(zero_guard)
    assert price_body.index(zero_guard) < price_body.index("s.price_chg_pct IS NULL")


@pytest.mark.asyncio
async def test_verdict_api_defaults_to_current_logic_cohort(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = CaptureConnection()
    monkeypatch.setattr(api.app.state, "pool", PoolContext(conn), raising=False)
    result = await rutas_estructura.verdicts(SimpleNamespace(app=api.app), SYMBOL, 25)
    # L26-V: sin parametro, la version en vigor y, mientras no llegue a lo pedido, las anteriores (PAN-1: v5 y v4).
    assert "logic_version=ANY($2::text[])" in conn.query
    assert "ORDER BY array_position($2::text[],logic_version),session_date DESC LIMIT $3" in conn.query
    assert "daily_verdict_outcome" in conn.query
    assert "daily_session_agg" not in conn.query
    assert "OFFSET" not in conn.query
    assert conn.args == (SYMBOL, [DAILY_VERDICT_LOGIC_VERSION, "daily-verdict-v5", "daily-verdict-v4"], 25, 1)
    assert result["logic_version"] == "daily-verdict-v6"


@pytest.mark.asyncio
async def test_verdict_api_explicit_version_is_exactly_one_cohort(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = CaptureConnection()
    monkeypatch.setattr(api.app.state, "pool", PoolContext(conn), raising=False)
    result = await rutas_estructura.verdicts(SimpleNamespace(app=api.app), SYMBOL, 25, "daily-verdict-v2")
    assert conn.args == (SYMBOL, ["daily-verdict-v2"], 25, 1)
    assert result["logic_version"] == "daily-verdict-v2"


@pytest.mark.asyncio
async def test_ai_verdict_history_uses_current_then_previous_cohort_and_outcomes() -> None:
    conn = CaptureConnection()
    result = await verdict_history(conn, SYMBOL, 90)
    assert conn.args == (SYMBOL, 90, [DAILY_VERDICT_LOGIC_VERSION, "daily-verdict-v5", "daily-verdict-v4"], 1)
    assert "logic_version=ANY($3::text[])" in conn.query
    assert "daily_verdict_outcome" in conn.query
    assert "daily_session_agg" not in conn.query
    assert result["logic_version"] == "daily-verdict-v6"


@pytest.mark.asyncio
async def test_outcome_materializer_uses_exact_calendar_targets_and_v2_projection() -> None:
    conn = CaptureConnection()
    assert await materialize_daily_verdict_outcomes(conn) == 0
    assert "verdict.session_date+horizon.horizon_sessions" in conn.query
    assert "verdict.logic_version=ANY($1::text[])" in conn.query
    assert "target.session_coverage_version=2" in conn.query
    assert "target.updated_at IS NOT NULL" in conn.query
    assert "OFFSET" not in conn.query
    # L26-V y PAN-1: v4, v5 y v6. Los resultados que faltaban al subir de version siguen venciendo.
    assert conn.args == (["daily-verdict-v4", "daily-verdict-v5", "daily-verdict-v6"], 1, [7, 14])


def test_daily_cycle_attempts_outcomes_after_projection_refresh() -> None:
    source = Path("app/daily_agg.py").read_text(encoding="utf-8")
    cycle = source[source.index("async def cycle(") : source.index("async def run()")]
    assert cycle.index("await backfill(") < cycle.index("materialize_daily_verdict_outcomes(")


def test_ohlcv_reference_fails_closed_without_exact_close_timestamp() -> None:
    summary = {
        "fut_price": None,
        "basis_detail": {"fut_age_seconds": None, "stale_after_seconds": 30.0},
    }
    assert select_reference_price({"ohlcv_price": 100.0}, summary) == (None, None, None)
    closed_at = datetime(2026, 8, 11, 12, 1, tzinfo=UTC)
    future_context = {
        "ohlcv_price": 100.0,
        "ohlcv_price_at": closed_at,
        "now_ms": datetime(2026, 8, 11, 12, 0, tzinfo=UTC).timestamp() * 1000,
    }
    assert select_reference_price(future_context, summary) == (None, None, None)


def test_pr24_version_boundaries_and_regime_guards() -> None:
    schema = Path("sql/schema.sql").read_text(encoding="utf-8")
    assert SESSION_COVERAGE_VERSION == 2
    assert LIQUIDATION_COVERAGE_VERSION == 1
    # L26-V: v5 es OTRA regla. Subirla mueve la lista Y la pareja con el regimen 3 del CHECK de la base.
    # PAN-1: v6 cambia de donde salen dos votos. CAB-1 (PAN1-N1): ya esta en el CHECK, en la lista y solo en la pareja del regimen 3.
    assert DAILY_VERDICT_LOGIC_VERSION == "daily-verdict-v6"
    assert DAILY_VERDICT_OUTCOME_VERSION == 1
    assert DAILY_VERDICT_OUTCOME_HORIZONS == (7, 14)
    # K64 advanced the live writer to evidence_version=7; the historical
    # PR24 constraint text below remains verbatim in schema.sql (superseded
    # by the PR25 block appended after it, never rewritten in place).
    # EL LITERAL SE QUEDA COMO LITERAL a proposito: comparar contra la propia
    # constante seria compararla consigo misma y dejaria de avisar. Este assert
    # es un cable trampa -- que salte es lo que obliga a mirar los tres CHECK.
    assert SIGNAL_EVIDENCE_VERSION == 7
    assert "evidence_version NOT IN (3,4,5)" in schema
    assert "'daily-verdict-v2','daily-verdict-v3','daily-verdict-v4','daily-verdict-v5','daily-verdict-v6')" in schema
    assert "(logic_version <> 'daily-verdict-v6' AND regime_logic_version IS NOT DISTINCT FROM 2)" in schema
    assert "logic_version IN ('daily-verdict-v4','daily-verdict-v5','daily-verdict-v6') AND regime_logic_version" in schema
    assert SCALP_SIGNAL_LOGIC_VERSION == "scalp-summary-v3"
    assert SIGNAL_SAMPLING_VERSION == 1
    assert REPLAY_CONTEXT_VERSION == 1
    # K62/K64, 2026-08-30: el escritor cambio de regla el 2026-08-27T04:43:05Z
    # (K59) y esta constante subio a 3 CON la evidencia 7 y con las tres parejas
    # de CHECK, no sola. Subirla sola es lo que rompio produccion 302 s el 08-27.
    # Si vuelve a moverse, se mueve igual: evidencia nueva + los tres CHECK.
    assert REGIME_LOGIC_VERSION == 3
    assert OUTCOME_VERSION == 2  # L56-R: parte del punto medio de Binance
    assert EXECUTION_SNAPSHOT_VERSION == 1
