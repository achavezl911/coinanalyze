"""Z3-04: un umbral guardado (metric_baseline) sirve en un corte T solo si en T ya estaba calculado y el ultimo intervalo
de su muestra ya habia acabado; y todo lector pasa su corte. La tabla guarda UNA version: si solo queda una posterior, en
T no hay referencia y la respuesta lo dice."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path

import pytest
from slc_base import CORTES, DIA, HORA, MIN, SEG, S, mercado, vela

from app.scalp_logic import delta_matrix, load_baselines, market_impact, scalp_absorption

APP = Path(__file__).resolve().parents[1] / "app"
FLUJO = ("ohlcv", "futures_trades_realtime", "spot_trades_realtime", "futures_trades_agg", "spot_trades_agg", "open_interest",
         "data_gap", "metric_baseline")


async def umbral(c, fin, calculado, ventana="1h", segundos=3600, p75=0.2, metrica="delta_ratio") -> None:
    """La escritura de app/daily_agg.py: una fila por ventana, que se pisa."""
    await c.execute(
        "INSERT INTO metric_baseline (symbol, metric, window_label, window_seconds, source_interval, sample_count, p50, p75,"
        " p90, p95, mad, sample_start, sample_end, updated_at) VALUES ($1,$2,$3,$4,'1min',100,0.1,$5,0.3,0.4,0.05,$6,$7,$8)"
        " ON CONFLICT (symbol, metric, window_label) DO UPDATE SET p75 = EXCLUDED.p75, sample_end = EXCLUDED.sample_end,"
        " updated_at = EXCLUDED.updated_at", S, metrica, ventana, segundos, p75, fin - 5 * DIA, fin, calculado)


@pytest.mark.parametrize("t", CORTES)
@pytest.mark.parametrize(("fin", "calculado", "vale"), [
    pytest.param(-HORA, 0 * SEG, True, id="borde_justo"),  # el intervalo acaba en T y la fila se escribio en T
    pytest.param(-HORA - SEG, -SEG, True, id="1s_antes"),
    pytest.param(-HORA + SEG, 0 * SEG, False, id="intervalo_acaba_1s_despues"),
    pytest.param(-HORA, SEG, False, id="calculada_1s_despues"),
    pytest.param(HORA, 2 * HORA, False, id="solo_queda_una_posterior"),
])
def test_solo_vale_lo_calculado_y_cerrado_en_el_corte(t, fin, calculado, vale):
    async def caso():
        async with mercado("metric_baseline") as c:
            assert await load_baselines(c, S, as_of=t) == {}  # ausente
            await umbral(c, t + fin, t + calculado)
            uno = await load_baselines(c, S, as_of=t)
            await umbral(c, t + fin, t + calculado)  # repetida: la misma fila otra vez
            assert await load_baselines(c, S, as_of=t) == uno
            assert set(await load_baselines(c, S)) == {"1h"}  # sin corte, la vigente, como siempre
            return uno

    uno = asyncio.run(caso())
    assert set(uno) == ({"1h"} if vale else set())
    assert not vale or float(uno["1h"]["p75"]) == 0.2


def test_un_recalculo_atrasado_no_reescribe_el_pasado():
    """Fuera de orden: despues de T se vuelve a escribir la fila con una muestra VIEJA. Lo que valia en T ya no se sabe."""
    t = CORTES[0].values[0]

    async def caso():
        async with mercado("metric_baseline") as c:
            await umbral(c, t - 2 * HORA, t - HORA, p75=0.2)
            antes = await load_baselines(c, S, as_of=t)
            await umbral(c, t - 9 * HORA, t + HORA, p75=0.9)
            return antes, await load_baselines(c, S, as_of=t), await load_baselines(c, S, as_of=t + HORA)

    antes, despues, luego = asyncio.run(caso())
    assert float(antes["1h"]["p75"]) == 0.2 and despues == {} and float(luego["1h"]["p75"]) == 0.9


def test_los_lectores_dicen_que_no_hay_referencia():
    """Una version posterior a T se lee como si no la hubiera: el mismo cuerpo, que dice que falta."""
    t = CORTES[0].values[0]

    async def lee(c):
        return (await delta_matrix(c, S, [("1m", 60), ("3m", 180)], t), await scalp_absorption(c, S, t),
                await market_impact(c, S, t))

    async def caso():
        async with mercado(*FLUJO) as c:
            for k in range(1, 260):
                await vela(c, t - k * MIN, 100 + k % 3, compra=7)
            await c.execute(
                "INSERT INTO futures_trades_realtime (ts, symbol, exchange, buy_vol_usd, sell_vol_usd, large_buy_usd,"
                " large_sell_usd, trade_count, last_px, last_event_ms, venue_count) SELECT g, $1, 'combined', 90, 30, 0, 0, 3,"
                " 100, (extract(epoch FROM g) * 1000)::bigint + 4000, 2 FROM generate_series($2::timestamptz - interval"
                " '20 minutes', $2::timestamptz - interval '5 seconds', interval '5 seconds') g", S, t)
            sin = await lee(c)
            for v, s in (("1m", 60), ("3m", 180), ("5m", 300), ("15m", 900), ("1h", 3600), ("4h", 14400)):
                for m in ("delta_ratio", "impact_bps_per_musd"):
                    await umbral(c, t - DIA, t + SEG, v, s, metrica=m)
            tarde = await lee(c)
            await c.execute("UPDATE metric_baseline SET updated_at = $1", t)
            return sin, tarde, await lee(c)

    sin, tarde, con = asyncio.run(caso())
    assert tarde == sin
    assert {f["fut_delta_context"]["status"] for f in sin[0]} == {"sin_baseline"}
    assert {f["threshold_source"] for f in sin[1]} == {"fallback_constante"}
    assert {f["fut_delta_context"]["status"] for f in con[0]} == {"ok"}
    assert {f["threshold_source"] for f in con[1]} == {"baseline_p75_medido"}
    assert con[2] != sin[2]


def test_todo_lector_pasa_su_corte():
    """Quien arma una respuesta con corte lo pasa. /api/baselines no tiene corte: sirve la distribucion vigente."""
    sin_corte = []
    for f in sorted(APP.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "load_baselines"
                    and len(n.args) < 4 and "as_of" not in {k.arg for k in n.keywords}):
                sin_corte.append(f.relative_to(APP).as_posix())
    assert sin_corte == ["rutas/contexto.py"]
