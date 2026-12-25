from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

# El panel puede ser N modulos: la fuente se descubre, no se supone. Ver
# tests/panel_fuentes.py — con UN fichero, FUENTE es byte a byte static/app.js.
from panel_fuentes import FUENTE as PANEL_FUENTE
from slc_base import S, mercado, vela
from test_partitioning_postgres import migracion_en_linea

import app.daily_agg as daily_agg
import app.metrics as metrics
import app.scalp_logic as scalp_logic
from app.daily_agg import (
    SESSION_MIN_COVERAGE_RATIO,
    _coverage_complete,
    _expected_session_samples,
    refresh_baselines,
)
from app.interpretation import evaluate_setups
from app.metrics import session_bounds
from app.scalp_logic import _resample_highs_lows

ROOT = Path(__file__).resolve().parents[1]


def test_pr20_session_coverage_uses_real_dst_duration() -> None:
    spring_start, spring_end = session_bounds(date(2026, 3, 8))
    fall_start, fall_end = session_bounds(date(2026, 11, 1))
    assert _expected_session_samples(spring_start, spring_end, 60) == 1380
    assert _expected_session_samples(fall_start, fall_end, 60) == 1500
    assert _expected_session_samples(spring_start, spring_end, 300) == 276
    assert _expected_session_samples(fall_start, fall_end, 300) == 300
    assert pytest.approx(0.95) == SESSION_MIN_COVERAGE_RATIO
    assert _coverage_complete(1311, 1380)
    assert not _coverage_complete(1310, 1380)
    assert _coverage_complete(1425, 1500)
    assert not _coverage_complete(1424, 1500)


def test_pr20_spot_absence_is_never_coalesced_to_zero() -> None:
    query = daily_agg.SESSION_QUERY
    assert "SUM(compra - venta ORDER BY ts) AS cvd_spot" in query              # CAP-6: minuto a minuto, de las dos capturas
    assert "SUM(inst_buy_usd - inst_sell_usd) AS inst_delta" in query
    assert "spot.minutes AS spot_2v_minutes" in query
    assert "COALESCE(SUM(compra - venta" not in query
    assert "COALESCE(SUM(inst_buy_usd - inst_sell_usd),0)" not in query


class _SessionConn:
    def __init__(self, row: dict) -> None:
        self.row = row
        self.executed: list[tuple[str, tuple]] = []

    async def fetchrow(self, _query, *_args):
        return self.row

    async def fetch(self, _query, *_args):
        return []

    async def execute(self, query, *args):
        self.executed.append((query, args))
        return "INSERT 0 1"


def _row(minutes: int = 1440) -> dict:
    samples5 = minutes // 5
    return {
        "samples": minutes, "spot_2v_minutes": minutes, "fut_2v_minutes": minutes,
        "spot_2v_seconds": minutes * 60, "fut_2v_seconds": minutes * 60,
        "fut_2v_de_orderflow": 0,  # CAP-6: los minutos que puso orderflow_minuto
        "inst_minutes": minutes, "inst_seconds": minutes * 60,                    # CAP-6: inst_delta, solo de nuestras filas
        "inst_podado": False,                                                     # REV4-N1: la retencion no ha llegado a la sesion
        "oi_5m_samples": samples5, "funding_5m_samples": samples5,
        "cvd_fut": -5.0, "price_open": 100.0, "price_close": 101.0,
        "price_high": 102.0, "price_low": 99.0, "volume_usd": 1_000.0, "tx_count": 100,
        "cvd_fut_2v": -7.0, "cvd_spot": 10.0, "inst_delta": 2.0,
        "oi_open": 200.0, "oi_close": 210.0, "oi_high": 215.0, "oi_low": 195.0,
        "long_liq": None, "short_liq": None, "fr_avg": 0.01,
    }


@pytest.mark.asyncio
async def test_pr20_partial_spot_keeps_other_complete_legs_but_spot_is_null() -> None:
    row = _row()
    row["spot_2v_minutes"] = 1000
    row["spot_2v_seconds"] = 1000 * 60
    row["inst_minutes"], row["inst_seconds"] = 1000, 1000 * 60
    conn = _SessionConn(row)
    assert await daily_agg.compute_session(conn, "BTCUSDT_PERP.A", "BTC", date(2026, 8, 10))
    args = conn.executed[0][1]
    assert args[2] is None  # cvd_spot_usd
    assert args[4] is None  # inst_delta_usd
    assert args[3] == -5.0  # futures leg remains measured
    assert args[6] == 101.0
    assert args[23] == 1000  # observed spot minutes remain explicit provenance


@pytest.mark.asyncio
async def test_pr20_partial_futures_does_not_fabricate_price_or_futures_cvd() -> None:
    row = _row()
    row["samples"] = 1000
    conn = _SessionConn(row)
    assert await daily_agg.compute_session(conn, "BTCUSDT_PERP.A", "BTC", date(2026, 8, 10))
    args = conn.executed[0][1]
    assert args[3] is None
    assert args[5] is None and args[6] is None
    assert args[2] == 10.0
    assert args[22] == 1000


class _MissingPriceConn:
    async def fetchrow(self, _query, *_args):
        return {
            "price": None, "price_ts": None, "price_1h": None,
            **dict.fromkeys(("velas_3m", "velas_15m", "velas_1h", "velas_24h", "velas_session"), 0),  # REV-3: sin sumas
            "oi_now": None, "oi_ts": None, "oi_old": None,
        }

    async def fetch(self, _query, *_args):
        return []


@pytest.mark.asyncio
async def test_pr20_missing_price_direction_is_null() -> None:
    snapshot = await metrics.compute_snapshot(
        _MissingPriceConn(), "BTCUSDT_PERP.A", "BTC",
        datetime(2026, 8, 11, 12, 5, tzinfo=UTC),
    )
    assert snapshot["price_dir_1h"] is None


def test_pr20_missing_price_does_not_match_lateral_setup_predicates() -> None:
    daily = [{"cvd_spot_usd": 10.0, "cumulative_spot": float(i)} for i in range(1, 5)]
    base = {"cvd_spot_24h": 10.0, "price_dir_1h": None, "fr_avg": 0.0, "oi_chg_24h_pct": 0.0}
    missing = {item["id"]: item for item in evaluate_setups(base, daily)["setups"]}
    measured = {item["id"]: item for item in evaluate_setups({**base, "price_dir_1h": 0}, daily)["setups"]}
    assert "Precio lateral o débil" not in missing["B"]["matched"]
    assert "Precio lateral o débil" in measured["B"]["matched"]
    assert measured["B"]["confidence"] == missing["B"]["confidence"] + 20


def test_pr20_frontend_renders_missing_price_direction_as_nd() -> None:
    source = PANEL_FUENTE
    assert "function priceDirection1h(value)" in source
    assert "return '1 h N/D'" in source
    assert "priceDirection1h(s.price_dir_1h)" in source


class _ResampleConn:
    def __init__(self) -> None:
        self.query = ""
        self.args = ()

    async def fetch(self, query, *args):
        self.query = query
        self.args = args
        return []


@pytest.mark.asyncio
async def test_pr20_resample_filters_closed_target_before_limit() -> None:
    conn = _ResampleConn()
    cutoff = datetime(2026, 8, 11, 14, 18, tzinfo=UTC)
    await _resample_highs_lows(conn, "BTCUSDT_PERP.A", 14400, 30, "4hour", cutoff)
    # El corte es el ULTIMO argumento y acota las dos puntas. Desde el 2026-09-28 la consulta
    # lleva un parametro mas -los segundos de la vela de origen, para saber si la barra tiene
    # su ultima vela-, asi que el corte es $6 y no $5.
    assert "bucket + make_interval(secs => $2::int) <= $6" in conn.query
    assert "ORDER BY bucket DESC LIMIT $3" in conn.query
    assert conn.args[-1] == cutoff


class _BaselineConn:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def fetch(self, query, *_args):
        self.queries.append(query)
        return []


@pytest.mark.asyncio
async def test_pr20_baselines_exclude_open_source_and_target_buckets() -> None:
    conn = _BaselineConn()
    assert await refresh_baselines(conn, ("BTCUSDT_PERP.A",)) == 0
    assert conn.queries
    assert all("ts + CASE WHEN $3='4hour' THEN interval '4 hours' ELSE interval '1 minute' END <= $5" in q for q in conn.queries)
    assert all("bucket + make_interval(secs => $2::int) <= $5" in q for q in conn.queries)



CORTE_4H = datetime(2026, 9, 2, 16, 0, tzinfo=UTC)  # cierra la vela de 4 h de las 12:00Z y abre la de las 16:00Z
VELA_4H = timedelta(hours=4)
# Quien lee velas de 4 h crudas en scalp_logic. Lo que mira cada uno, y una vela que lo mueve si ha cerrado (precio, volumen,
# compra): el volumen y el esfuerzo son las referencias de una visita, y la vela que los mueve va dentro de la zona.
LECTORES_4H = {
    "zone_analysis: visitas": ("bars", (100, 10, 5)),
    "zone_analysis: volumen": ("median_bar_volume_usd", (100, 9e6, 4.5e6)),
    "zone_analysis: esfuerzo": ("effort_scale", (100, 10, 10)),
    "level_breakout": (None, (106, 9000, 9000)),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("lector", LECTORES_4H)
async def test_pr20_known_raw_htf_consumers_have_close_gates(monkeypatch, lector) -> None:
    """Por comportamiento, no contando textos: una vela de 4 h sin cerrar, plantada, no cambia la respuesta; en el instante
    en que cierra, si. Cada lector con el reloj (o el `hasta`) a un microsegundo de cada lado del cierre."""
    mira, planta = LECTORES_4H[lector]
    recibido: list = []
    lee = scalp_logic.zone_character_read
    monkeypatch.setattr(scalp_logic, "zone_character_read", lambda v, b: recibido.append({**v, **b}) or lee(v, b))

    async def pregunta(c, corte: datetime):
        class Reloj(datetime):
            @classmethod
            def now(cls, tz=None):
                return corte

        recibido.clear()
        with monkeypatch.context() as m:
            m.setattr(scalp_logic, "datetime", Reloj)
            if mira is None:
                return await scalp_logic.level_breakout(c, S, 104.0, True)
            respuesta = await scalp_logic.zone_analysis(c, S, 98.5, 101.5)  # sin `hasta`: el corte es el reloj
        [visita] = recibido
        return visita[mira], respuesta

    async with mercado("ohlcv", "daily_session_agg") as c:
        for k in range(-160, 0):
            if mira is None:  # la tasa base sale de los tres activos: intentos sobre el nivel, y el ultimo en curso
                for s in scalp_logic.WS_SYMBOL_MAP:
                    await vela(c, CORTE_4H + k * VELA_4H, 106 if k >= -2 else 100 + 3 * math.sin(k / 5), 10, "4hour", simbolo=s)
            else:  # 40 velas en la zona y 120 fuera; ningun volumen ni esfuerzo repetido, para que una mas mueva la mediana
                v = 10 + (k * 37 % 160) / 16
                await vela(c, CORTE_4H + k * VELA_4H, 100 if k >= -40 else 110, v, "4hour", compra=v * (0.5 + (k * 53 % 160) / 400))
        cerrada = CORTE_4H + VELA_4H
        # L39-P: la siguiente, en curso, como la deja la pasada de daily: sin ella la ultima guardada no es definitiva
        for s in scalp_logic.WS_SYMBOL_MAP:
            await vela(c, cerrada, 110, 10, "4hour", simbolo=s)
        momentos = (CORTE_4H, CORTE_4H + timedelta(hours=1), cerrada - timedelta(microseconds=1))
        antes = [await pregunta(c, t) for t in (*momentos, cerrada, cerrada + timedelta(microseconds=1))]
        await vela(c, CORTE_4H, planta[0], planta[1], "4hour", compra=planta[2])
        despues = [await pregunta(c, t) for t in (*momentos, cerrada, cerrada + timedelta(microseconds=1))]
    assert despues[:3] == antes[:3]
    for a, d in zip(antes[3:], despues[3:], strict=True):  # la misma vela, ya cerrada, si cuenta: la prueba distingue
        assert d != a and (mira is None or d[0] != a[0])


def test_pr20_known_raw_htf_consumers_keep_their_daily_and_mixed_gates() -> None:
    scalp = (ROOT / "app" / "scalp_logic.py").read_text(encoding="utf-8")
    assert scalp.count("ts + interval '1 day' <=") >= 4
    assert "CASE WHEN $3='4hour' THEN interval '4 hours' ELSE interval '1 day' END <= $5" in scalp
    delta = (ROOT / "app" / "delta_profile.py").read_text(encoding="utf-8")
    assert "WHEN $2='4hour' THEN interval '4 hours'" in delta
    daily = (ROOT / "app" / "daily_agg.py").read_text(encoding="utf-8")
    assert "bucket + make_interval(secs => $2::int) <= $5" in daily
    # Collector behavior stays intentionally unchanged: the mutable edge is still refreshed.
    assert 'interval="4hour"' in daily
    assert 'interval="daily"' in daily


def test_pr20_schema_marks_old_coverage_as_unknown_and_allows_partial_values() -> None:
    schema = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
    assert "ALTER COLUMN cvd_spot_usd DROP NOT NULL" in schema
    assert "ALTER COLUMN price_close DROP NOT NULL" in schema
    assert "NULL=legacy/unverified" in schema
    assert "session_expected_5m_samples * 5 = session_expected_minutes" in schema


def test_pr20_schema_preserves_inline_partition_migration_as_exact_prior_transaction() -> None:
    schema = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
    partition = migracion_en_linea(
        (ROOT / "sql" / "migrations" / "20260809_temporal_partitioning.sql").read_text(encoding="utf-8")
    ).strip()
    assert partition in schema
    partition_start = schema.index(partition)
    partition_end = partition_start + len(partition)
    pr20_start = schema.index("-- PR20_F3_F4_F7_BEGIN")
    assert partition_end < pr20_start
    assert schema[partition_end:pr20_start].strip() == "BEGIN;"
    assert schema.count("-- PR20_F3_F4_F7_BEGIN") == 1
    assert schema.count("-- PR20_F3_F4_F7_END") == 1


def test_pr22_advances_live_evidence_without_changing_pr11_kernel() -> None:
    ledger = (ROOT / "app" / "signal_ledger.py").read_text(encoding="utf-8")
    walk = (ROOT / "app" / "signal_walk_forward.py").read_text(encoding="utf-8")
    assert "SIGNAL_EVIDENCE_VERSION = 7" in ledger
    assert 'DEFAULT_MANIFEST_NAME = "pr11-fixed-kernel-v1"' in walk
def test_pr20_f4_schema_accepts_unmeasurable_price_direction() -> None:
    schema = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
    up = (
        ROOT / "sql" / "migrations" / "20260811_pr20_semantics.sql"
    ).read_text(encoding="utf-8")
    down = (
        ROOT / "sql" / "migrations" / "20260811_pr20_semantics_down.sql"
    ).read_text(encoding="utf-8")

    nullable = "ALTER TABLE metrics_snapshot ALTER COLUMN price_dir_1h DROP NOT NULL;"
    restore = "ALTER TABLE metrics_snapshot ALTER COLUMN price_dir_1h SET NOT NULL;"

    # en schema.sql va por esquema_ddl() (V-03): solo se ejecuta si la columna aun es NOT NULL
    assert f"SELECT esquema_ddl($ddl${nullable.removesuffix(';')}$ddl$);" in schema
    assert nullable in up
    assert "SELECT 1 FROM metrics_snapshot WHERE price_dir_1h IS NULL" in down
    assert restore in down

    # F4's application contract is deliberately nullable:
    # None = not measurable, 0 = measured lateral.
    metrics_source = (ROOT / "app" / "metrics.py").read_text(encoding="utf-8")
    assert "price_dir: int | None = None" in metrics_source
    assert 'snap["price_dir_1h"]' in metrics_source
