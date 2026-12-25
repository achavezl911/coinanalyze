from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.scalp_logic import _oi_change_pct, spot_flow_windows

ROOT = Path(__file__).resolve().parents[1]
CUTOFF = datetime(2026, 8, 11, 12, 0, tzinfo=UTC)


class FlowConnection:
    def __init__(self):
        self.query = ""

    async def fetch(self, query, *_args):
        if "AS que" in query:  # CAP3: el juicio de la cola que aun no tiene total; aqui cada minuto de la ultima hora cuadra
            corte = _args[2]
            return [("b", corte, None, None, None, None, None, corte - timedelta(hours=1), corte - timedelta(seconds=5),
                     [corte - timedelta(minutes=k) for k in range(1, 61)])]
        if "AS hasta" in query:  # VEN1: donde empiezan las filas de 5 s de cada serie y su ultimo total, para lo que no alcanzan
            return [{"exchange": e, "lo": _args[2] - timedelta(hours=1), "hasta": _args[2] - timedelta(minutes=1)} for e in _args[1]]
        if "WITH requested" not in query:  # data_gap, y lo que el juicio pregunta de mas cuando algo no cuadra
            return []
        self.query = query
        return [
            {
                "horizon": "4h",
                "seconds": 14400,
                "exchange": "combined",
                "delta": 100.0,
                "volume": 1_000.0,
                "trades": 10,
                "source_rows": 200,
                "source": "agg_1min+realtime",
                "complete": True,
                "end_gap_seconds": 8.0,
                "precision_seconds": 60,
            },
            {
                "horizon": "8h",
                "seconds": 28800,
                "exchange": "combined",
                "delta": 240.0,
                "volume": 2_400.0,
                "trades": 24,
                "source_rows": 400,
                "source": "agg_1min+realtime",
                "complete": True,
                "end_gap_seconds": 8.0,
                "precision_seconds": 60,
            },
        ]


@pytest.mark.asyncio
async def test_long_spot_windows_stitch_history_and_live_tail_without_overlap():
    conn = FlowConnection()
    result = await spot_flow_windows(
        conn, "BTC", [("4h", 14400), ("8h", 28800)], CUTOFF
    )

    assert result["4h"]["combined"]["delta"] == 100.0
    assert result["8h"]["combined"]["delta"] == 240.0
    assert result["8h"]["combined"]["coverage_status"] == "complete"
    assert "spot_trades_agg" in conn.query
    assert "c.agg_hi+interval '1 minute'" in conn.query
    assert "NOT c.realtime_complete" in conn.query


@pytest.mark.asyncio
@pytest.mark.parametrize("cubierta", [True, False])
async def test_la_ventana_se_cuenta_y_el_silencio_de_data_gap_no_la_completa(cubierta):
    """M-01: la ventana se decide CONTANDO covered_seconds en el agg, no preguntandole a data_gap, que del spot no
    tiene filas en 140. Desde L26-V si se le pregunta por perdidas declaradas, y solo RESTA: sin ninguna, la ventana
    es lo que diga la cuenta, entera o no."""
    class RecordingFlowConnection(FlowConnection):
        def __init__(self):
            super().__init__()
            self.queries = []

        async def fetch(self, query, *_args):
            self.queries.append(query)
            filas = await super().fetch(query, *_args)
            return [{**fila, "complete": cubierta} for fila in filas] if "WITH requested" in query else filas

    conn = RecordingFlowConnection()
    result = await spot_flow_windows(conn, "BTC", [("4h", 14400), ("8h", 28800)], CUTOFF)

    cuenta = next(i for i, q in enumerate(conn.queries) if "WITH requested" in q)
    assert [i for i, q in enumerate(conn.queries) if "data_gap" in q] == [len(conn.queries) - 1]  # una vez y la ultima
    assert cuenta < len(conn.queries) - 1  # primero se cuenta, y la cuenta no la mira
    assert "LEAST(COALESCE(t.covered_seconds, 0), 60)" in conn.query
    assert result["4h"]["combined"]["complete"] is cubierta
    assert result["4h"]["combined"]["coverage_reason"] != "data_gap"


@pytest.mark.asyncio
async def test_oi_change_is_unavailable_below_five_minute_source_resolution():
    class NoQueryConnection:
        async def fetchval(self, *_args):
            raise AssertionError("sub-5m OI must not be queried")

    assert await _oi_change_pct(NoQueryConnection(), "BTCUSDT_PERP.A", 60) is None


@pytest.mark.asyncio
async def test_oi_change_is_anchored_to_latest_sample_instead_of_wall_clock():
    class OIConnection:
        query = ""

        async def fetchval(self, query, *_args):
            self.query = query
            return 1.25

    conn = OIConnection()
    assert await _oi_change_pct(conn, "BTCUSDT_PERP.A", 300, CUTOFF) == 1.25
    assert "cur.ts-" in conn.query
    assert "now()-" not in conn.query


def test_cvd_divergence_uses_only_common_closed_buckets():
    # «la api»: app/api.py y app/rutas/*.py (la ruta vive en app/rutas/series.py desde la fase 2, PR 25)
    source = "\n".join(p.read_text(encoding="utf-8")
                       for p in [ROOT / "app" / "api.py", *sorted((ROOT / "app" / "rutas").glob("*.py"))])
    start = source.index("async def cvd_divergence")
    end = source.index("async def oi", start)
    endpoint = source[start:end]

    assert "complete_until" in endpoint
    # L34-C: ya no hay un JOIN de las dos patas agregadas enteras; el fin comun es el menor de sus dos ultimos minutos y el
    # principio, el primer cubo que tienen las dos (lo que sirve, en tests/test_l34_series.py y tests/test_l34c_series.py)
    assert "LEAST(fut, spot)+interval '1 minute' AS complete_until" in endpoint
    assert "bool_and(bucket IS NOT NULL) THEN max(bucket) END AS primero FROM comun" in endpoint
    assert "FULL OUTER JOIN" not in endpoint
