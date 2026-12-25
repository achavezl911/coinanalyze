"""OJO6-01 · el informe de atribucion mide un voto de `fut_delta` que la señal no emitio.

La señal: sin la ventana de 3 min entera no hay voto de `fut_delta` (scalp_logic.compute_scalp_summary, `flow`). El extractor de
app/signal_attribution.py, que promete «the exact signed component vote», pone 0 en la pata de 3 min y cuenta el voto. Aqui escribe el
escritor de verdad (persist_signal_observations) lo que leyo el lector de verdad (scalp_context)."""

from datetime import timedelta

import pytest
from sla_base import FUTUROS, MIN, S, cubos, mercado, minutos

from app import scalp_logic as SL
from app.signal_attribution import (
    DENSE_PERIODIC,
    AttributionOptions,
    build_signal_attribution_report,
)
from app.signal_ledger import SIGNAL_EVIDENCE_VERSION, persist_signal_observations

LEDGER = ("metrics_snapshot", "orderbook_depth", "signal_observation", "signal_replay_frame", "signal_execution_snapshot",
          "signal_outcome")


async def _informe(oidos: int):
    """Futuros vendiendo tres a uno; del minuto que empezo hace dos se oyeron `oidos` segundos. Devuelve (resumen, fila del informe)."""
    async with mercado() as c:
        for t in LEDGER:
            await c.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        ahora = await c.fetchval("SELECT clock_timestamp()")
        m = ahora.replace(second=0, microsecond=0)
        await cubos(c, m - 8 * MIN, ahora - timedelta(seconds=5), 100, 300, FUTUROS)
        await minutos(c, m - 8 * MIN, m, 1200, 3600, FUTUROS)
        await c.execute("UPDATE futures_trades_agg SET trade_count=24,covered_seconds=CASE WHEN ts=$1 THEN $2 ELSE 60 END",
                        m - 2 * MIN, oidos)
        await c.execute("INSERT INTO orderbook_snapshot(ts,symbol,exchange,venue_count,imbalance_l5,spread_bps) VALUES ($1,$2,'combined',2,0.5,1)",
                        ahora - timedelta(seconds=2), S)
        ctx = await SL.scalp_context(c, S)
        resumen = SL.compute_scalp_summary(ctx)
        assert await persist_signal_observations(c, S, ctx, resumen, collector_generation=None, collector_shard_index=0,
                                                 collector_shard_count=1) == 1
        # Dos dias despues, con su resultado a 15 min: el mercado subio un 1 %.
        await c.execute("UPDATE signal_observation SET observed_at=observed_at-interval '2 days',"
                        "observed_minute=observed_minute-interval '2 days',reference_price_at=reference_price_at-interval '2 days'")
        await c.execute("""UPDATE signal_outcome SET window_start=window_start-interval '2 days',
            window_end=window_end-interval '2 days',due_at=due_at-interval '2 days',bars_found=bars_expected,outcome_version=1,
            status='evaluated',attempts=1,last_attempt_at=now(),finalized_at=now(),entry_reference_price=100,end_price=101,
            max_high=102,min_low=99,market_return_pct=1,up_excursion_pct=2,down_excursion_pct=-1""")
        informe = await build_signal_attribution_report(c, AttributionOptions(
            components=("fut_delta",), horizons=(15,), evidence_version=SIGNAL_EVIDENCE_VERSION,
            sampling_modes=(DENSE_PERIODIC,), outcome_version=1))
        return resumen, informe["views"][DENSE_PERIODIC]["overall_by_component_horizon"][0]


@pytest.mark.asyncio
async def test_control_con_los_tres_minutos_el_informe_mide_el_voto_que_hubo():
    resumen, fila = await _informe(60)
    assert "fut_delta" not in resumen["missing_components"]
    assert (fila["component_measured_evaluated_n"], fila["bearish_component_n"], fila["standalone_directional_n"]) == (1, 1, 1)


@pytest.mark.asyncio
async def test_un_voto_que_la_señal_no_emitio_no_se_mide():
    resumen, fila = await _informe(40)
    assert resumen["fut_delta_1m"] is not None and resumen["fut_delta_3m"] is None
    assert "fut_delta" in resumen["missing_components"]  # la señal dijo que ese componente no voto
    assert (fila["component_measured_evaluated_n"], fila["standalone_directional_n"]) == (0, 0), (
        f"la señal no voto y el informe cuenta {fila['component_measured_evaluated_n']} voto medido, "
        f"{fila['bearish_component_n']} bajista, con esperanza {fila['standalone_directional_expectancy_pct']} %")
