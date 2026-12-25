from __future__ import annotations

import asyncio
import getpass
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from uuid import uuid4

import asyncpg
import pytest

import app.scalp_collector as scalp
from app.config import Settings
from app.data_gaps import (
    NO_CADENCE_ADAPTER_REASON,
    GapRequirement,
    RecoveryObservation,
    RecoveryValidationError,
    archive_beyond_source_horizon,
    archive_source_response_absence,
    blocking_requirement_keys,
    declared_gap_windows,
    reconcile_cadence_coverage,
    record_data_gap,
    record_event_stream_loss,
    recover_gap,
)
from app.db import ServiceOwnershipLost, acquire_service_lock
from app.metrics import compute_snapshot
from app.rutas.comun import mask_gapped_series_rows
from app.scalp_collector import (
    persist_liquidation_event_loss,
    persist_liquidation_health_snapshot,
    safe_liq_put,
)

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = (ROOT / "sql/migrations/20260809_data_gap_integrity.sql").read_text(
    encoding="utf-8"
)
ROLLBACK = (ROOT / "sql/migrations/20260809_data_gap_integrity.down.sql").read_text(
    encoding="utf-8"
)


async def _connect() -> asyncpg.Connection:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn)
    await conn.execute(MIGRATION)
    return conn


async def _cadence_gap(
    conn: asyncpg.Connection,
    *,
    start: datetime,
    end: datetime,
    symbol: str = "BTCUSDT_PERP.A",
    exchange: str = "binance",
) -> int:
    return await record_data_gap(
        conn,
        feed="ohlcv_1min",
        feed_class="cadence",
        exchange=exchange,
        market="perpetual",
        symbol=symbol,
        granularity="1min",
        start=start,
        end=end,
        expected_cadence=timedelta(minutes=1),
        evidence_type="missing_interval",
        detection_reason="configured cadence bucket absent",
        detection_source="test cadence detector",
    )


def _test_settings(dsn: str) -> Settings:
    parsed = urlparse(dsn)
    query = parse_qs(parsed.query)
    return Settings(
        # El directorio del socket viaja en la QUERY (?host=/var/run/postgresql),
        # no en el authority, asi que parsed.hostname es None y sin esta linea se
        # perdia el parametro y se conectaba por TCP a 127.0.0.1.
        PG_HOST=query.get("host", [""])[0] or parsed.hostname or "127.0.0.1",
        PG_PORT=parsed.port or 5432,
        PG_DB=parsed.path.lstrip("/"),
        # Sin usuario en el DSN NO se inventa "postgres": con auth peer el usuario
        # correcto es el del proceso, y "postgres" daba InvalidPasswordError.
        PG_USER=unquote(parsed.username or "") or getpass.getuser(),
        PG_PASSWORD=unquote(parsed.password or ""),
        PG_SSLMODE=query.get("sslmode", ["disable"])[0],
    )


def _chart_rows(start: datetime) -> list[dict[str, object]]:
    return [
        {"bucket": start, "delta": 1.0, "cvd": 1.0},
        {"bucket": start + timedelta(minutes=2), "delta": 2.0, "cvd": 3.0},
    ]


async def _mask_chart(conn: asyncpg.Connection, rows: list[dict[str, object]]) -> None:
    await mask_gapped_series_rows(
        conn,
        rows,
        bucket=timedelta(minutes=1),
        feed="ohlcv_1min",
        exchanges=("binance",),
        market="perpetual",
        symbol="BTCUSDT_PERP.A",
        value_keys=("delta",),
        cumulative_keys=("cvd",),
    )


@pytest.mark.asyncio
async def test_postgres_phase_a_migration_is_idempotent_and_rollback_preserves_market_data() -> None:
    conn = await _connect()
    try:
        await conn.execute("DROP SCHEMA IF EXISTS phase_a_migration_test CASCADE")
        await conn.execute("CREATE SCHEMA phase_a_migration_test")
        await conn.execute("SET search_path TO phase_a_migration_test,public")
        await conn.execute("CREATE TABLE market_probe(id integer PRIMARY KEY)")
        await conn.execute("INSERT INTO market_probe VALUES(1)")
        await conn.execute(MIGRATION)
        await conn.execute(MIGRATION)
        assert await conn.fetchval(
            "SELECT to_regclass('phase_a_migration_test.data_gap') IS NOT NULL"
        ) is True
        await conn.execute(ROLLBACK)
        assert await conn.fetchval(
            "SELECT to_regclass('phase_a_migration_test.data_gap') IS NULL"
        ) is True
        assert await conn.fetchval("SELECT count(*) FROM market_probe") == 1
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute("DROP SCHEMA IF EXISTS phase_a_migration_test CASCADE")
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_gap_creation_overlap_boundaries_and_source_isolation() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        start = datetime(2026, 8, 9, 12, tzinfo=UTC)
        end = start + timedelta(minutes=1)
        gap_id = await _cadence_gap(conn, start=start, end=end)
        same_id = await _cadence_gap(conn, start=start, end=end)
        assert same_id == gap_id
        blocked = await blocking_requirement_keys(
            conn,
            [
                GapRequirement(
                    "ends_at_gap", "ohlcv_1min", "binance", "perpetual",
                    "BTCUSDT_PERP.A", start - timedelta(minutes=1), start,
                ),
                GapRequirement(
                    "starts_at_end", "ohlcv_1min", "binance", "perpetual",
                    "BTCUSDT_PERP.A", end, end + timedelta(minutes=1),
                ),
                GapRequirement(
                    "inside", "ohlcv_1min", "binance", "perpetual",
                    "BTCUSDT_PERP.A", start, end,
                ),
                GapRequirement(
                    "other_exchange", "ohlcv_1min", "bybit", "perpetual",
                    "BTCUSDT_PERP.A", start, end,
                ),
                GapRequirement(
                    "other_symbol", "ohlcv_1min", "binance", "perpetual",
                    "ETHUSDT_PERP.A", start, end,
                ),
            ],
        )
        assert blocked == {"inside"}

        await conn.execute(
            "UPDATE data_gap SET status='recovered',resolved_at=now(),recovered_at=now() "
            "WHERE id=$1",
            gap_id,
        )
        assert not await blocking_requirement_keys(
            conn,
            [
                GapRequirement(
                    "inside", "ohlcv_1min", "binance", "perpetual",
                    "BTCUSDT_PERP.A", start, end,
                )
            ],
        )
        await conn.execute(
            "UPDATE data_gap SET status='unrecoverable',resolved_at=now(),recovered_at=NULL "
            "WHERE id=$1",
            gap_id,
        )
        assert await blocking_requirement_keys(
            conn,
            [
                GapRequirement(
                    "inside", "ohlcv_1min", "binance", "perpetual",
                    "BTCUSDT_PERP.A", start, end,
                )
            ],
        ) == {"inside"}
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_missing_bucket_breaks_later_cvd_continuity() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        start = datetime(2026, 8, 9, 12, tzinfo=UTC)
        await _cadence_gap(
            conn,
            start=start + timedelta(minutes=1),
            end=start + timedelta(minutes=2),
        )
        rows = _chart_rows(start)

        await _mask_chart(conn, rows)

        assert rows == [
            {"bucket": start, "delta": 1.0, "cvd": 1.0},
            {
                "bucket": start + timedelta(minutes=2),
                "delta": 2.0,
                "cvd": None,
            },
        ]
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_chart_ignores_outside_unrelated_and_recovered_gaps() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        start = datetime(2026, 8, 9, 12, tzinfo=UTC)
        missing_start = start + timedelta(minutes=1)
        missing_end = start + timedelta(minutes=2)
        await _cadence_gap(
            conn,
            start=start - timedelta(minutes=1),
            end=start,
        )
        for feed, exchange, market, symbol in (
            ("ohlcv_1min", "bybit", "perpetual", "BTCUSDT_PERP.A"),
            ("spot_trades", "binance", "perpetual", "BTCUSDT_PERP.A"),
            ("ohlcv_1min", "binance", "spot", "BTCUSDT_PERP.A"),
            ("ohlcv_1min", "binance", "perpetual", "ETHUSDT_PERP.A"),
        ):
            await record_data_gap(
                conn,
                feed=feed,
                feed_class="cadence",
                exchange=exchange,
                market=market,
                symbol=symbol,
                granularity="1min",
                start=missing_start,
                end=missing_end,
                expected_cadence=timedelta(minutes=1),
                evidence_type="missing_interval",
                detection_reason="unrelated test source",
                detection_source="test chart isolation",
            )
        recovered_id = await _cadence_gap(
            conn,
            start=missing_start,
            end=missing_end,
        )
        await conn.execute(
            """
            UPDATE data_gap
            SET status='recovered',resolved_at=now(),recovered_at=now()
            WHERE id=$1
            """,
            recovered_id,
        )
        rows = _chart_rows(start)

        await _mask_chart(conn, rows)

        assert rows == _chart_rows(start)
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_unrecoverable_missing_bucket_remains_non_evaluable() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        start = datetime(2026, 8, 9, 12, tzinfo=UTC)
        gap_id = await _cadence_gap(
            conn,
            start=start + timedelta(minutes=1),
            end=start + timedelta(minutes=2),
        )
        await conn.execute(
            """
            UPDATE data_gap
            SET status='unrecoverable',resolved_at=now(),recovered_at=NULL
            WHERE id=$1
            """,
            gap_id,
        )
        rows = _chart_rows(start)

        await _mask_chart(conn, rows)

        assert rows[0]["cvd"] == 1.0
        assert rows[1]["delta"] == 2.0
        assert rows[1]["cvd"] is None
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_metric_cvd_fails_closed_only_for_related_blocking_gap() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        now = datetime(2026, 8, 9, 12, 5, 15, tzinfo=UTC)
        candle = datetime(2026, 8, 9, 12, 4, tzinfo=UTC)
        await conn.execute(
            """
            INSERT INTO ohlcv(
              ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx
            ) SELECT g,'BTCUSDT_PERP.A','1min',100,101,99,100,10,7,10,7
              FROM generate_series($1::timestamptz - interval '1439 minutes',$1,interval '1 minute') g
            ON CONFLICT(symbol,interval,ts) DO UPDATE SET buy_volume=EXCLUDED.buy_volume
            """,
            candle,  # REV-3: las 24 h enteras; con una vela sola la sesion ya no se publica
        )
        healthy = await compute_snapshot(conn, "BTCUSDT_PERP.A", "BTC", now)
        assert healthy["cvd_session"] is not None

        unrelated_id = await _cadence_gap(
            conn,
            start=candle,
            end=candle + timedelta(minutes=1),
            symbol="ETHUSDT_PERP.A",
        )
        unrelated = await compute_snapshot(conn, "BTCUSDT_PERP.A", "BTC", now)
        assert unrelated["cvd_session"] == healthy["cvd_session"]
        await conn.execute("DELETE FROM data_gap WHERE id=$1", unrelated_id)

        gap_id = await _cadence_gap(
            conn,
            start=candle,
            end=candle + timedelta(minutes=1),
        )
        blocked = await compute_snapshot(conn, "BTCUSDT_PERP.A", "BTC", now)
        assert blocked["cvd_session"] is None
        assert blocked["cvd_diff_24h"] is None
        assert blocked["regime_score"] is None

        await conn.execute(
            "UPDATE data_gap SET status='recovered',resolved_at=now(),recovered_at=now() "
            "WHERE id=$1",
            gap_id,
        )
        recovered = await compute_snapshot(conn, "BTCUSDT_PERP.A", "BTC", now)
        assert recovered["cvd_session"] == healthy["cvd_session"]

        await conn.execute(
            "UPDATE data_gap SET status='unrecoverable',resolved_at=now(),recovered_at=NULL "
            "WHERE id=$1",
            gap_id,
        )
        unrecoverable = await compute_snapshot(conn, "BTCUSDT_PERP.A", "BTC", now)
        assert unrecoverable["cvd_session"] is None
    finally:
        await tx.rollback()
        await conn.close()


class _ExactAdapter:
    name = "exact-test-source"
    feed = "ohlcv_1min"
    exchange = "binance"
    market = "perpetual"
    granularity = "1min"

    def __init__(self, *, complete: bool = True, persistable: bool = True) -> None:
        self.complete = complete
        self.persistable = persistable
        self.fetch_count = 0

    async def fetch(self, gap):
        self.fetch_count += 1
        timestamps = [gap.start]
        if self.complete:
            timestamps.append(gap.start + timedelta(minutes=1))
        return [
            RecoveryObservation(
                timestamp,
                timestamp.isoformat(),
                gap.feed,
                gap.exchange,
                gap.market,
                gap.symbol,
                gap.granularity,
                {"value": index + 1},
            )
            for index, timestamp in enumerate(timestamps)
        ]

    async def persist(self, conn, observations):
        if not self.persistable:
            raise RecoveryValidationError("provider rows failed market-data validation")
        await conn.executemany(
            "INSERT INTO recovery_probe(source_key,value) VALUES($1,$2) "
            "ON CONFLICT(source_key) DO UPDATE SET value=EXCLUDED.value",
            [(item.key, item.payload["value"]) for item in observations],
        )


@pytest.mark.asyncio
async def test_postgres_exact_recovery_validates_coverage_and_is_idempotent() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute(
            "CREATE TEMP TABLE recovery_probe(source_key text PRIMARY KEY,value integer NOT NULL)"
        )
        start = datetime(2026, 8, 9, 12, tzinfo=UTC)
        gap_id = await _cadence_gap(
            conn,
            start=start,
            end=start + timedelta(minutes=2),
        )
        adapter = _ExactAdapter()
        assert await recover_gap(conn, gap_id, adapter) == "recovered"
        assert await conn.fetchval("SELECT count(*) FROM recovery_probe") == 2
        assert await recover_gap(conn, gap_id, adapter) == "recovered"
        assert adapter.fetch_count == 1
        assert await conn.fetchval("SELECT count(*) FROM recovery_probe") == 2
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_incomplete_recovery_stays_unresolved_and_unavailable_is_explicit() -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute(
            "CREATE TEMP TABLE recovery_probe(source_key text PRIMARY KEY,value integer NOT NULL)"
        )
        start = datetime(2026, 8, 9, 12, tzinfo=UTC)
        incomplete_id = await _cadence_gap(
            conn,
            start=start,
            end=start + timedelta(minutes=2),
        )
        assert await recover_gap(conn, incomplete_id, _ExactAdapter(complete=False)) == "unresolved"
        assert await conn.fetchval("SELECT count(*) FROM recovery_probe") == 0
        assert await conn.fetchval(
            "SELECT status FROM data_gap WHERE id=$1", incomplete_id
        ) == "unresolved"

        invalid_payload_id = await _cadence_gap(
            conn,
            start=start + timedelta(minutes=10),
            end=start + timedelta(minutes=12),
        )
        assert await recover_gap(
            conn,
            invalid_payload_id,
            _ExactAdapter(persistable=False),
        ) == "unresolved"
        assert await conn.fetchval("SELECT count(*) FROM recovery_probe") == 0
        assert await conn.fetchval(
            "SELECT status FROM data_gap WHERE id=$1", invalid_payload_id
        ) == "unresolved"

        unavailable_id = await _cadence_gap(
            conn,
            start=start + timedelta(hours=1),
            end=start + timedelta(hours=1, minutes=1),
        )
        # H-02 (recupera-r2): una serie de CADENCIA sin adaptador no se archiva; se niega,
        # la fila queda 'unresolved' y el motivo lo dice. Con main salia 'unrecoverable'.
        assert await recover_gap(conn, unavailable_id, None) == "unresolved"
        fila = await conn.fetchrow(
            "SELECT status,resolution_reason,recovery_attempts FROM data_gap WHERE id=$1",
            unavailable_id,
        )
        assert fila["status"] == "unresolved"
        assert fila["resolution_reason"] == NO_CADENCE_ADAPTER_REASON
        assert fila["recovery_attempts"] == 1

        # El control: un flujo de sucesos sin fuente historica se sigue archivando.
        flujo_id = await record_event_stream_loss(
            conn,
            feed="liquidations",
            exchange="binance",
            market="perpetual",
            symbol="BTCUSDT_PERP.A",
            start=start + timedelta(hours=2),
            end=start + timedelta(hours=2, minutes=1),
            evidence_type="queue_full",
            detection_reason="test queue overflow",
            detection_source="test event stream",
        )
        assert await recover_gap(conn, flujo_id, None) == "unrecoverable"
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_liquidation_silence_creates_no_gap_but_queue_loss_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        async def no_health_write(*_args, **_kwargs):
            return None

        monkeypatch.setattr(scalp, "mark_feed_shard_connected", no_health_write)
        monkeypatch.setattr(scalp, "mark_feed_shard_degraded", no_health_write)
        monkeypatch.setattr(scalp, "LIQ_FEED_CONNECTED", {"binance": True})
        monkeypatch.setattr(scalp, "LIQ_HEARTBEAT_BROKEN", {"binance": False})
        monkeypatch.setattr(scalp, "LIQ_LOSS_PENDING", {})
        monkeypatch.setattr(scalp, "LIQ_GAP_PENDING", set())
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        monkeypatch.setattr(scalp, "LIQ_QUEUE", queue)

        # ACOTADO POR IDENTIDAD, no global. Las dos consultas de este test miraban
        # data_gap ENTERA -- count(*) sin WHERE y fetchrow sin WHERE --, asi que solo
        # pasaban sobre una base recien nacida. En CI eso se cumple y en el espejo, que
        # es una copia de produccion con 33 filas, daba un ROJO que no era un fallo. Un
        # rojo falso repetido ensena a ignorar el que si lo es, y ademas dejaba el
        # fetchrow eligiendo una fila cualquiera: el dia que fallase de verdad, el
        # diccionario comparado podia ser de otro hueco.
        SUYO = "feed='liquidations' AND exchange='binance' AND symbol='BTCUSDT_PERP.A'"

        # A connected event stream can be silent; no timer or empty queue creates a gap.
        await persist_liquidation_health_snapshot(conn)
        assert await conn.fetchval(f"SELECT count(*) FROM data_gap WHERE {SUYO}") == 0

        event_at = datetime(2026, 8, 9, 12, tzinfo=UTC)
        item = (
            event_at,
            "BTCUSDT_PERP.A",
            "binance",
            "long",
            100.0,
            100.0,
            1.0,
            "event",
        )
        await safe_liq_put(item)
        await safe_liq_put(item)
        await persist_liquidation_health_snapshot(conn)
        row = await conn.fetchrow(
            "SELECT feed,exchange,symbol,evidence_type,status,start_ts,end_ts "
            f"FROM data_gap WHERE {SUYO}"
        )
        assert dict(row) == {
            "feed": "liquidations",
            "exchange": "binance",
            "symbol": "BTCUSDT_PERP.A",
            "evidence_type": "queue_full",
            "status": "unresolved",
            "start_ts": event_at,
            "end_ts": event_at + timedelta(microseconds=1),
        }
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_takeover_fences_event_loss_gap_in_the_insert_transaction() -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    settings = _test_settings(dsn)
    service = f"gap-fence-{uuid4().hex}"
    owner_a = owner_b = None
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    event_at = datetime(2026, 8, 9, 12, tzinfo=UTC)
    try:
        owner_a = await acquire_service_lock(settings, service)
        generation_a = owner_a.generation
        await owner_a.close()
        owner_b = await acquire_service_lock(settings, service)
        assert owner_b.generation == generation_a + 1

        with pytest.raises(ServiceOwnershipLost, match="generation"):
            await persist_liquidation_event_loss(
                conn,
                "BTCUSDT_PERP.A",
                "binance",
                event_at,
                ownership=owner_a,
            )
        assert await conn.fetchval(
            """
            SELECT count(*) FROM data_gap
            WHERE feed='liquidations' AND exchange='binance'
              AND market='perpetual' AND symbol='BTCUSDT_PERP.A'
              AND start_ts=$1
            """,
            event_at,
        ) == 0

        await persist_liquidation_event_loss(
            conn,
            "BTCUSDT_PERP.A",
            "binance",
            event_at,
            ownership=owner_b,
        )
        assert await conn.fetchval(
            """
            SELECT count(*) FROM data_gap
            WHERE feed='liquidations' AND exchange='binance'
              AND market='perpetual' AND symbol='BTCUSDT_PERP.A'
              AND start_ts=$1 AND status='unresolved'
            """,
            event_at,
        ) == 1
    finally:
        await tx.rollback()
        if owner_b is not None and not owner_b.is_closed():
            await owner_b.close()
        cleanup = await asyncpg.connect(dsn)
        await cleanup.execute("DELETE FROM service_ownership WHERE service=$1", service)
        await cleanup.close()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_source_absence_is_archived_against_the_real_constraint() -> None:
    """El SQL de verdad: la maquina de estados de data_gap tiene que aceptar el archivado.

    Los tests de tests/test_cobertura_proveedor.py fijan la REGLA con una conexion falsa.
    Este fija que la escritura pasa por data_gap_check2 y deja el motivo y la prueba
    guardados, que es lo que no se puede comprobar sin Postgres.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 9, 12, tzinfo=UTC)
        fin = inicio + timedelta(minutes=30)
        cadencia = timedelta(minutes=5)
        rejilla = [inicio + cadencia * i for i in range(6)]
        saltado = inicio + timedelta(minutes=10)
        devueltos = [t for t in rejilla if t != saltado]

        cobertura = await reconcile_cadence_coverage(
            conn,
            observations=devueltos,
            feed="long_short_ratio",
            exchange="binance",
            market="perpetual",
            symbol="SOLUSDT_PERP.A",
            granularity="5min",
            start=inicio,
            end=fin,
            cadence=cadencia,
            detection_source="historical_ingest_response_cadence_v2",
            source_response_buckets=devueltos,
        )
        assert cobertura.missing_buckets == 1

        fila = await conn.fetchrow(
            """
            SELECT status,resolved_at,recovered_at,resolution_reason,recovery_metadata
            FROM data_gap
            WHERE feed='long_short_ratio' AND symbol='SOLUSDT_PERP.A' AND start_ts=$1
            """,
            saltado,
        )
        assert fila["status"] == "unrecoverable"
        assert fila["resolved_at"] is not None
        assert fila["recovered_at"] is None
        assert "source does not publish this bucket" in fila["resolution_reason"]
        assert '"method": "source_response_absence"' in fila["recovery_metadata"]

        # Segunda pasada: lo ya archivado no se reescribe ni se vuelve a contar.
        antes = fila["resolved_at"]
        await reconcile_cadence_coverage(
            conn,
            observations=devueltos,
            feed="long_short_ratio",
            exchange="binance",
            market="perpetual",
            symbol="SOLUSDT_PERP.A",
            granularity="5min",
            start=inicio,
            end=fin,
            cadence=cadencia,
            detection_source="historical_ingest_response_cadence_v2",
            source_response_buckets=devueltos,
        )
        despues = await conn.fetchval(
            "SELECT resolved_at FROM data_gap WHERE start_ts=$1 AND symbol='SOLUSDT_PERP.A'",
            saltado,
        )
        assert despues == antes, "una clasificacion no se reescribe en la pasada siguiente"
    finally:
        await tx.rollback()
        await conn.close()


# El predicado de harness/checks/K04-huecos.sh, copiado a proposito. Es duplicacion y
# se sabe: si el check cambia y esto no, el test deja de decir la verdad. Se acepta
# porque lo que fija es lo unico que no se puede fijar de otra forma -que QUIEN ESCRIBE
# la prueba y QUIEN LA VERIFICA sigan de acuerdo-, y un desacuerdo ahi es justo el
# fallo que nadie ve: el check se pondria VERDE sobre filas que no prueban nada.
K04_PRUEBA_SE_SOSTIENE = """
    coalesce(
      CASE recovery_metadata->>'method'
        WHEN 'source_response_absence' THEN
              recovery_metadata->>'response_first_bucket' IS NOT NULL
          AND recovery_metadata->>'response_last_bucket'  IS NOT NULL
          AND (recovery_metadata->>'response_first_bucket')::timestamptz <  start_ts
          AND (recovery_metadata->>'response_last_bucket')::timestamptz  >= end_ts
          AND (
                resolved_at < coalesce(
                  (SELECT min(resolved_at) FROM data_gap
                    WHERE recovery_metadata ? 'response_returned_rows'),
                  'infinity'::timestamptz)
             OR (    recovery_metadata->>'window_returned_rows'   IS NOT NULL
                 AND recovery_metadata->>'response_returned_rows' IS NOT NULL
                 AND (recovery_metadata->>'window_returned_rows')::int   = 0
                 AND (recovery_metadata->>'response_returned_rows')::int > 0)
              )
        WHEN 'provider_horizon_exhausted' THEN
              recovery_metadata->>'window_returned_rows'  IS NOT NULL
          AND recovery_metadata->>'control_returned_rows' IS NOT NULL
          AND (recovery_metadata->>'window_returned_rows')::int  =  0
          AND (recovery_metadata->>'control_returned_rows')::int >  0
        ELSE false
      END, false)
"""


@pytest.mark.asyncio
async def test_postgres_lo_que_archiva_la_app_pasa_la_re_derivacion_de_K04() -> None:
    """Escritor y verificador tienen que estar de acuerdo, y eso solo se ve en Postgres."""
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 14, 3, tzinfo=UTC)
        gap_id = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=2))
        huerfano = await _cadence_gap(
            conn, start=inicio + timedelta(hours=1), end=inicio + timedelta(hours=1, minutes=2)
        )

        # El camino honrado: ventana vacia MAS control reciente que si devuelve serie.
        tocadas = await archive_beyond_source_horizon(
            conn,
            feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=datetime(2026, 8, 14, tzinfo=UTC),
            window_end=datetime(2026, 8, 15, tzinfo=UTC),
            control_start=datetime(2026, 8, 25, 12, tzinfo=UTC),
            control_end=datetime(2026, 8, 25, 18, tzinfo=UTC),
            control_returned_rows=71,
        )
        assert tocadas == 2

        # El camino que K04 tiene que seguir cazando: archivado sin prueba ninguna.
        await conn.execute(
            "UPDATE data_gap SET recovery_metadata='{}'::jsonb WHERE id=$1", huerfano
        )

        sin_prueba = await conn.fetch(
            f"SELECT id FROM data_gap WHERE status='unrecoverable' AND NOT {K04_PRUEBA_SE_SOSTIENE}"
        )
        assert [r["id"] for r in sin_prueba] == [huerfano], (
            "K04 tiene que aceptar lo que escribe la app y rechazar el archivado mudo"
        )

        fila = await conn.fetchrow(
            "SELECT resolution_reason,recovery_metadata FROM data_gap WHERE id=$1", gap_id
        )
        assert "no longer serves this window" in fila["resolution_reason"]
        assert '"control_returned_rows": 71' in fila["recovery_metadata"]
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_una_fuente_callada_no_archiva_nada() -> None:
    """Si el proveedor esta caido, el control sale a 0 y no se puede barrer el atraso."""
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 14, 3, tzinfo=UTC)
        gap_id = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=2))
        with pytest.raises(ValueError, match="control"):
            await archive_beyond_source_horizon(
                conn,
                feed="ohlcv_1min", exchange="binance", market="perpetual",
                symbol="BTCUSDT_PERP.A", granularity="1min",
                window_start=datetime(2026, 8, 14, tzinfo=UTC),
                window_end=datetime(2026, 8, 15, tzinfo=UTC),
                control_start=datetime(2026, 8, 25, 12, tzinfo=UTC),
                control_end=datetime(2026, 8, 25, 18, tzinfo=UTC),
                control_returned_rows=0,
            )
        assert await conn.fetchval(
            "SELECT status FROM data_gap WHERE id=$1", gap_id
        ) == "unresolved"
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_las_filas_anidadas_se_funden_en_una_ventana() -> None:
    """El hueco NO esta guardado como una ventana, y declararlo tal cual seria ilegible.

    Medido en 140 el 2026-08-25: el hueco del 2026-08-14 en ohlcv_1min de BTC son 86
    filas anidadas (16:47->18:13, 16:48->18:13, ...), una por cada minuto que el barrido
    volvio a echar en falta, mas las que anade un SEGUNDO detector sobre la misma
    ventana. Declararlas una a una sugeriria decenas de incidentes donde hubo uno. Se
    funden por identidad y estado, y se conserva cuantas filas lo sostienen.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 14, 16, 47, tzinfo=UTC)
        fin = datetime(2026, 8, 14, 18, 13, tzinfo=UTC)
        for minuto in range(86):
            await _cadence_gap(conn, start=inicio + timedelta(minutes=minuto), end=fin)
        # El segundo detector apuntando la MISMA ventana: no es otro hueco.
        await record_data_gap(
            conn,
            feed="ohlcv_1min",
            feed_class="cadence",
            exchange="binance",
            market="perpetual",
            symbol="BTCUSDT_PERP.A",
            granularity="1min",
            start=inicio + timedelta(minutes=13),
            end=inicio + timedelta(minutes=40),
            expected_cadence=timedelta(minutes=1),
            evidence_type="missing_interval",
            detection_reason="configured cadence bucket absent",
            detection_source="otro detector",
        )
        # Un hueco de OTRO exchange y otro que ya se recupero no pueden colarse.
        await _cadence_gap(conn, start=inicio, end=fin, exchange="bybit")

        ventanas = await declared_gap_windows(
            conn,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol="BTCUSDT_PERP.A",
            start=datetime(2026, 8, 14, tzinfo=UTC),
            end=datetime(2026, 8, 15, tzinfo=UTC),
        )
        assert len(ventanas) == 1
        assert ventanas[0]["start"] == inicio.isoformat()
        assert ventanas[0]["end"] == fin.isoformat()
        assert ventanas[0]["declarations"] == 87
        assert ventanas[0]["detection_sources"] == ["otro detector", "test cadence detector"]
        assert ventanas[0]["status"] == "unresolved"

        # Fuera de la ventana pedida no se declara nada, y la identidad manda.
        assert await declared_gap_windows(
            conn,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol="BTCUSDT_PERP.A",
            start=datetime(2026, 8, 13, tzinfo=UTC),
            end=datetime(2026, 8, 14, tzinfo=UTC),
        ) == []
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_dos_tramos_separados_no_se_funden_en_uno() -> None:
    """Fundir es juntar lo que se toca, no barrer lo que hay en medio."""
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 14, 10, tzinfo=UTC)
        await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))
        await _cadence_gap(
            conn, start=inicio + timedelta(minutes=30), end=inicio + timedelta(minutes=35)
        )
        ventanas = await declared_gap_windows(
            conn,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol="BTCUSDT_PERP.A",
            start=inicio,
            end=inicio + timedelta(hours=1),
        )
        assert [(v["start"], v["end"]) for v in ventanas] == [
            (inicio.isoformat(), (inicio + timedelta(minutes=5)).isoformat()),
            (
                (inicio + timedelta(minutes=30)).isoformat(),
                (inicio + timedelta(minutes=35)).isoformat(),
            ),
        ]
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_la_ausencia_de_la_fuente_tambien_pasa_la_re_derivacion_de_K04() -> None:
    """K71 · la OTRA prueba, y por que hacen falta las dos.

    Los dos casos vuelven vacios DENTRO del hueco. Lo que los separa es la ventana ANCHA:
    si la respuesta rodea el tramo, la fuente lo cubre y lo que falta falta EN LA FUENTE.
    Medido en 140 el 2026-08-30, 4 de las 99 filas sin resolver caen aqui; archivarlas
    como 'horizonte agotado' habria pasado K04 igual -- K04 re-deriva lo ESCRITO -- y
    habria sido falso, porque el proveedor sirve ese tramo hoy mismo.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 24, 10, 10, tzinfo=UTC)
        gap_id = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))

        tocadas = await archive_source_response_absence(
            conn,
            feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=inicio, window_end=inicio + timedelta(minutes=5),
            response_first_bucket=inicio - timedelta(hours=2),
            response_last_bucket=inicio + timedelta(hours=2),
            window_returned_rows=0,
            response_returned_rows=47,
            proof_source="test wide window",
        )
        assert tocadas == 1

        sostiene = await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", gap_id
        )
        assert sostiene is True, "K04 tiene que aceptar la prueba de ausencia que escribe la app"
        fila = await conn.fetchrow(
            "SELECT status,resolution_reason,recovery_metadata FROM data_gap WHERE id=$1",
            gap_id,
        )
        assert fila["status"] == "unrecoverable"
        assert "does not publish this bucket" in fila["resolution_reason"]
        assert '"method": "source_response_absence"' in fila["recovery_metadata"]
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_una_respuesta_que_no_rodea_el_hueco_no_prueba_ausencia() -> None:
    """El straddle se exige AQUI y no se acepta por parametro. Si el llamante pudiera
    afirmar que la respuesta rodeaba el hueco, la prueba re-derivable seria lo que alguien
    tecleo. Es el caso del hueco pegado a la frontera del proveedor: hay respuesta, pero
    empieza DENTRO del tramo que dice cubrir."""
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 17, 4, 35, tzinfo=UTC)
        gap_id = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))
        with pytest.raises(ValueError, match="does not cover the window"):
            await archive_source_response_absence(
                conn,
                feed="ohlcv_1min", exchange="binance", market="perpetual",
                symbol="BTCUSDT_PERP.A", granularity="1min",
                window_start=inicio, window_end=inicio + timedelta(minutes=5),
                response_first_bucket=inicio + timedelta(minutes=1),
                response_last_bucket=inicio + timedelta(hours=2),
                window_returned_rows=0,
                response_returned_rows=47,
                proof_source="test wide window",
            )
        assert await conn.fetchval(
            "SELECT status FROM data_gap WHERE id=$1", gap_id
        ) == "unresolved"
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_se_repara_el_archivado_mudo_y_NO_se_pisa_uno_con_prueba() -> None:
    """K71 · la capacidad peligrosa, acotada.

    Para reparar las 10 filas que el 2026-08-29 quedaron 'unrecoverable' con
    recovery_metadata='{}' hay que poder escribir sobre una fila ya archivada. Mal
    acotado, eso permite tapar una prueba buena con otra. La guarda es la AUSENCIA de
    method, no 'la prueba no se sostiene': una fila con method escrito NO se toca aunque
    su prueba sea mala. Reescribir en silencio lo que no entiendes es como se fabrica una
    prueba con buena letra.

    LOS DOS BRAZOS SON EL MISMO ARCHIVADO SOBRE LA MISMA VENTANA: lo unico que cambia es
    lo que la fila tenia escrito antes. Sin la guarda, el segundo brazo tambien pasaria a
    1 y la funcion podria pisar cualquier archivado anterior.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 17, 2, 40, tzinfo=UTC)
        mudo = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))
        con_prueba = await _cadence_gap(
            conn,
            start=inicio + timedelta(hours=1),
            end=inicio + timedelta(hours=1, minutes=5),
        )
        # El estado exacto en que quedaron las 10: archivadas y sin una sola prueba.
        await conn.execute(
            "UPDATE data_gap SET status='unrecoverable',resolved_at=now(),"
            "recovery_metadata='{}'::jsonb WHERE id=$1", mudo
        )
        # Y una vecina archivada CON method, que es lo que no se puede pisar.
        await conn.execute(
            "UPDATE data_gap SET status='unrecoverable',resolved_at=now(),"
            "recovery_metadata=jsonb_build_object('method','source_response_absence',"
            "'response_first_bucket',$2::timestamptz,'response_last_bucket',$3::timestamptz)"
            " WHERE id=$1",
            con_prueba, inicio, inicio + timedelta(days=1),
        )

        ventana_ini = inicio - timedelta(minutes=1)
        ventana_fin = inicio + timedelta(hours=2)
        tocadas = await archive_beyond_source_horizon(
            conn,
            feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=ventana_ini, window_end=ventana_fin,
            control_start=datetime(2026, 8, 30, 12, tzinfo=UTC),
            control_end=datetime(2026, 8, 30, 14, tzinfo=UTC),
            control_returned_rows=24,
        )
        assert tocadas == 1, "solo la fila SIN method entra: la otra esta protegida"

        assert await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", mudo
        ) is True
        intacta = await conn.fetchval(
            "SELECT recovery_metadata->>'method' FROM data_gap WHERE id=$1", con_prueba
        )
        assert intacta == "source_response_absence", (
            "una fila con prueba escrita no se reescribe por esta via"
        )
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_la_ausencia_declara_CERO_dentro_y_K04_lo_exige() -> None:
    """La rama de ausencia no re-derivaba su afirmacion central, y era un fallo mio.

    El straddle prueba la mitad IZQUIERDA de la frase -- que la fuente cubrio el tramo --
    y jamas la derecha, que es lo que la frase de verdad afirma: que DENTRO no vino nada.
    Auditado el 2026-08-30, el predicado aceptaba una fila que DECLARABA 12 buckets
    dentro del hueco. El brazo que muerde es el segundo: la misma fila, con el conteo
    cambiado a 12, tiene que dejar de pasar.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 24, 10, 10, tzinfo=UTC)
        gap_id = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))
        await archive_source_response_absence(
            conn,
            feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=inicio, window_end=inicio + timedelta(minutes=5),
            response_first_bucket=inicio - timedelta(hours=2),
            response_last_bucket=inicio + timedelta(hours=2),
            window_returned_rows=0, response_returned_rows=47,
            proof_source="test wide window",
        )
        meta = await conn.fetchval(
            "SELECT recovery_metadata FROM data_gap WHERE id=$1", gap_id
        )
        assert '"window_returned_rows": 0' in meta
        assert '"response_returned_rows": 47' in meta
        assert await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", gap_id
        ) is True

        # EL BRAZO QUE MUERDE: la misma fila diciendo que dentro SI vinieron filas.
        await conn.execute(
            "UPDATE data_gap SET recovery_metadata=jsonb_set(recovery_metadata,"
            "'{window_returned_rows}','12'::jsonb) WHERE id=$1", gap_id
        )
        assert await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", gap_id
        ) is False, "una fila que declara buckets DENTRO del hueco no prueba una ausencia"
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_el_legado_se_dispensa_por_TIEMPO_y_no_por_nulidad() -> None:
    """Las 484 filas viejas del motor vivo no llevan los conteos porque cuando se
    escribieron no existian. Exigirselos pondria K04 ROJO sobre filas SANAS, y un rojo
    falso repetido ensena a ignorar el que si lo es.

    El corte es min(resolved_at) de las filas que YA traen la clave: lo anterior queda
    dispensado y lo posterior tiene que traerla. Discriminar por NULIDAD en vez de por
    tiempo daria el mismo resultado para la fila vieja y ninguno para la nueva sin
    conteos, que es justo la que hay que cazar: por eso el tercer brazo.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 20, 3, tzinfo=UTC)
        legado = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))
        nueva = await _cadence_gap(
            conn, start=inicio + timedelta(days=1), end=inicio + timedelta(days=1, minutes=5)
        )
        # La fila que FIJA el corte: la primera que trae la clave.
        conconteos = await _cadence_gap(
            conn, start=inicio + timedelta(days=2), end=inicio + timedelta(days=2, minutes=5)
        )
        await archive_source_response_absence(
            conn,
            feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min",
            window_start=inicio + timedelta(days=2),
            window_end=inicio + timedelta(days=2, minutes=5),
            response_first_bucket=inicio + timedelta(days=2) - timedelta(hours=2),
            response_last_bucket=inicio + timedelta(days=2) + timedelta(hours=2),
            window_returned_rows=0, response_returned_rows=44,
            proof_source="test wide window",
        )
        corte = await conn.fetchval(
            "SELECT resolved_at FROM data_gap WHERE id=$1", conconteos
        )

        # Un archivado sin conteos ANTERIOR al corte: dispensado.
        await conn.execute(
            "UPDATE data_gap SET status='unrecoverable',resolved_at=$2,"
            "recovery_metadata=jsonb_build_object('method','source_response_absence',"
            "'response_first_bucket',$3::timestamptz,'response_last_bucket',$4::timestamptz)"
            " WHERE id=$1",
            legado, corte - timedelta(hours=1),
            inicio - timedelta(hours=1), inicio + timedelta(hours=1),
        )
        # Y otro IDENTICO pero POSTERIOR al corte: ese ya no se dispensa.
        await conn.execute(
            "UPDATE data_gap SET status='unrecoverable',resolved_at=$2,"
            "recovery_metadata=jsonb_build_object('method','source_response_absence',"
            "'response_first_bucket',$3::timestamptz,'response_last_bucket',$4::timestamptz)"
            " WHERE id=$1",
            nueva, corte + timedelta(hours=1),
            inicio + timedelta(days=1) - timedelta(hours=1),
            inicio + timedelta(days=1) + timedelta(hours=1),
        )

        assert await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", legado
        ) is True, "al legado anterior al corte no se le exigen conteos que no existian"
        assert await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", nueva
        ) is False, "despues del corte, un archivado sin conteos es un archivado sin prueba"
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_no_se_archiva_una_ausencia_con_filas_dentro_ni_con_ancha_vacia() -> None:
    """Las dos negativas de los conteos, en el escritor y no solo en el verificador.

    Si vinieron filas DENTRO, el dato existe: archivarlo miente y ademas lo tira. Si la
    ancha vuelve vacia, no hay cobertura que probar: eso es horizonte agotado como mucho,
    y silencio como poco. Sin estas dos, el unico sitio donde se cazan las dos formas es
    K04, o sea DESPUES de haber escrito la mentira en la tabla.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 24, 10, 10, tzinfo=UTC)
        gap_id = await _cadence_gap(conn, start=inicio, end=inicio + timedelta(minutes=5))
        comunes = {
            "feed": "ohlcv_1min", "exchange": "binance", "market": "perpetual",
            "symbol": "BTCUSDT_PERP.A", "granularity": "1min",
            "window_start": inicio, "window_end": inicio + timedelta(minutes=5),
            "response_first_bucket": inicio - timedelta(hours=2),
            "response_last_bucket": inicio + timedelta(hours=2),
            "proof_source": "test wide window",
        }
        with pytest.raises(ValueError, match="not an absence"):
            await archive_source_response_absence(
                conn, **comunes, window_returned_rows=3, response_returned_rows=47
            )
        with pytest.raises(ValueError, match="not proof of coverage"):
            await archive_source_response_absence(
                conn, **comunes, window_returned_rows=0, response_returned_rows=0
            )
        assert await conn.fetchval(
            "SELECT status FROM data_gap WHERE id=$1", gap_id
        ) == "unresolved"
    finally:
        await tx.rollback()
        await conn.close()


@pytest.mark.asyncio
async def test_postgres_el_motor_vivo_tambien_deja_escritos_los_dos_conteos() -> None:
    """EL CABO SUELTO QUE HABRIA ROTO K04 EN LA PRIMERA HORA.

    reconcile_cadence_coverage escribe source_response_absence por su propia via, y
    escribia las dos marcas y NINGUN conteo. Como el corte del legado es min(resolved_at)
    de las filas que traen la clave, en cuanto la herramienta escribiera la primera, cada
    fila NUEVA del motor vivo -- que corre cada ciclo -- habria empezado a caer como
    'archivado sin prueba' siendo SANA. Un rojo que no es un fallo, creciendo solo.

    _source_skipped ya comprobaba las dos mitades; lo que faltaba era dejarlas escritas.
    """
    conn = await _connect()
    tx = conn.transaction()
    await tx.start()
    try:
        inicio = datetime(2026, 8, 21, 4, tzinfo=UTC)
        cadencia = timedelta(minutes=1)
        # La fuente contesta 10 buckets y se salta el sexto: hueco de UNO, rodeado.
        todos = [inicio + cadencia * i for i in range(10)]
        saltado = todos[5]
        devueltos = {b for b in todos if b != saltado}
        gap_id = await _cadence_gap(conn, start=saltado, end=saltado + cadencia)

        await reconcile_cadence_coverage(
            conn,
            observations=devueltos,
            feed="ohlcv_1min", exchange="binance", market="perpetual",
            symbol="BTCUSDT_PERP.A", granularity="1min",
            start=inicio, end=inicio + cadencia * 10, cadence=cadencia,
            detection_source="test motor vivo",
            source_response_buckets=devueltos,
        )

        fila = await conn.fetchrow(
            "SELECT status,recovery_metadata FROM data_gap WHERE id=$1", gap_id
        )
        assert fila["status"] == "unrecoverable"
        assert '"method": "source_response_absence"' in fila["recovery_metadata"]
        assert '"window_returned_rows": 0' in fila["recovery_metadata"]
        assert '"response_returned_rows": 9' in fila["recovery_metadata"]
        assert await conn.fetchval(
            f"SELECT {K04_PRUEBA_SE_SOSTIENE} FROM data_gap WHERE id=$1", gap_id
        ) is True, "lo que escribe el motor vivo tiene que pasar la re-derivacion de K04"
    finally:
        await tx.rollback()
        await conn.close()
