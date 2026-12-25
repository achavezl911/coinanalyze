"""CRUZ3-N1 · una vela corta que la ingesta corrige sola no pone en rojo a K24.

El marco guarda el precio que se vio al decidir; la correccion (app/vela_contraste.py) llega de 6 a 16 minutos despues y cambia la vela, no el
marco. K24 compara el marco con la vela de HOY, y mira siempre una hora de las ultimas cinco: la fila de antes la guarda la marca."""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import ROOT, SQL_DE_VERDAD, arnes, corre
from repara_diario_siembra import dsn_de
from test_vel3_contraste import _hoy, m  # noqa: F401 · fixtures
from test_vel3_ingesta import _sin_red, bolsa  # noqa: F401 · fixtures
from vel3_bolsa import ETH, MIN

from app.scalp_logic import _closed_5m_oi_bounds, compute_scalp_summary
from app.signal_ledger import persist_signal_observations

K24 = "K24-replay-del-contexto.sh"
API = f"""#!{sys.executable}
import asyncio, json, os, sys, types
from urllib.parse import parse_qsl, urlsplit
sys.path.insert(0, {str(ROOT)!r})
import asyncpg
from fastapi.encoders import jsonable_encoder
from app.rutas import senales
async def va():
    u = urlsplit(sys.argv[1]); q = dict(parse_qsl(u.query))
    pool = await asyncpg.create_pool(os.environ["BANCO_DSN"], min_size=1, max_size=1, server_settings={{"timezone": "UTC"}})
    r = types.SimpleNamespace(query_params=q, app=types.SimpleNamespace(state=types.SimpleNamespace(pool=pool)))
    f = {{"replay": senales.signals_replay, "ledger": senales.signals_ledger}}[u.path.rsplit("/", 1)[1]]
    print(json.dumps(jsonable_encoder(await f(r, q["symbol"], q["since"], q["until"], int(q["limit"])))))
asyncio.run(va())
"""


class _Reloj:
    """La conexion, con la hora de la observacion en la del marco: el reloj de verdad es el de la base."""

    def __init__(self, c, ahora: datetime) -> None:
        self.c, self.ahora = c, ahora

    def __getattr__(self, n):
        return getattr(self.c, n)

    async def fetchval(self, q, *a, **k):
        return self.ahora if q == "SELECT clock_timestamp()" else await self.c.fetchval(q, *a, **k)


async def _marcos(c, hora: datetime) -> int:
    """Un marco por minuto de esa hora, con lo que dicen las velas guardadas en ese momento."""
    n = 0
    for i in range(20, 50):
        ahora = hora + i * MIN + timedelta(seconds=30)
        _, a, b = _closed_5m_oi_bounds(ahora)
        p = await c.fetchrow("SELECT close, ts + interval '1 minute' AS cerro FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts <= $2::timestamptz - interval '1 minute' ORDER BY ts DESC LIMIT 1", ETH, ahora)
        q = await c.fetchrow("SELECT (array_agg(open ORDER BY ts))[1] AS o, (array_agg(close ORDER BY ts DESC))[1] AS c, count(*)::int AS n FROM ohlcv "
                             "WHERE symbol=$1 AND interval='1min' AND ts >= $2 AND ts < $3", ETH, a, b)
        ms = ahora.timestamp() * 1000
        ctx = {"now_ms": ms, "price": 100.0, "ohlcv_price": p["close"], "ohlcv_price_at": p["cerro"].isoformat(), "fut_price": 100.0, "spot_price": 99.9,
               "fut_event_ms": ms - 1_000, "spot_event_ms": ms - 1_200, "fut_delta_1m": 100.0, "fut_volume_1m": 1_000.0, "fut_delta_3m": 150.0,
               "fut_volume_3m": 3_000.0, "spot_delta_3m": 50.0, "spot_volume_3m": 2_000.0, "imbalance_l1": 0.05, "imbalance_l5": 0.10,
               "imbalance_l10": 0.08, "spread_bps": 1.5, "book_status": "ok", "book_lag_seconds": 1.0, "first_px_3m": 99.8, "last_px_3m": 100.0,
               "first_px_15m": q["o"], "last_px_15m": q["c"], "bars_15m": q["n"], "price_move_15m_coverage": "complete" if q["n"] == 15 else "partial",
               "oi_window_start": a.isoformat(), "oi_window_end": b.isoformat(), "oi_window_status": "unavailable", "optional": None}
        n += await persist_signal_observations(_Reloj(c, ahora), ETH, ctx, compute_scalp_summary(ctx), collector_generation=1, collector_shard_index=0, collector_shard_count=1)
    return n


async def _mundo(m, tmp_path, n: int = 40):  # noqa: F811
    hora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    t = hora + 27 * MIN
    verdad, corta = await m.tramo(t=t, alrededor=25, n=n)
    assert verdad[3] != corta[3] or verdad[0] != corta[0], (verdad, corta)
    assert await _marcos(m.c, hora) == 30
    arnes(tmp_path, prodsql=SQL_DE_VERDAD, api=API)
    return t, (await dsn_de(m.c)).replace("search_path=", "options=-csearch_path%3D")  # psql no entiende el otro


async def test_k24_da_por_buena_la_vela_de_antes_que_guarda_la_marca(m, tmp_path):  # noqa: F811
    t, dsn = await _mundo(m, tmp_path)
    rc, sale = corre(tmp_path, K24, dsn=dsn)
    assert rc == 0 and "corrigio despues" not in sale, sale
    assert (await m.v.pasada()).corregidas == 1
    rc, sale = corre(tmp_path, K24, dsn=dsn)
    assert rc == 0 and "marcos vieron una vela corta que la ingesta corrigio despues" in sale, sale


@pytest.mark.parametrize("planta", [
    "UPDATE ohlcv SET close = CASE WHEN close = high THEN low ELSE high END WHERE symbol=$1 AND interval='1min' AND ts = $2::timestamptz + interval '3 minutes'",
    "UPDATE data_gap SET recovery_metadata = jsonb_set(recovery_metadata, '{repone,antes,1min,close}', '1') WHERE symbol=$1 AND start_ts=$2",
    "UPDATE data_gap SET detected_at = detected_at - interval '3 hours' WHERE symbol=$1 AND start_ts=$2",
    "UPDATE data_gap SET recovery_metadata = recovery_metadata #- '{repone,quien}' WHERE symbol=$1 AND start_ts=$2",
], ids=["otra_vela_cambia_sin_marca", "la_de_antes_no_es_la_del_marco", "corregida_antes_del_marco", "la_marca_no_es_de_la_ingesta"])
async def test_k24_cualquier_otra_diferencia_sigue_roja(m, tmp_path, planta):  # noqa: F811
    t, dsn = await _mundo(m, tmp_path)
    assert (await m.v.pasada()).corregidas == 1
    assert await m.c.execute(planta, ETH, t) == "UPDATE 1"
    rc, sale = corre(tmp_path, K24, dsn=dsn)
    assert rc == 1 and "ohlcv_price congelado" in sale, sale
