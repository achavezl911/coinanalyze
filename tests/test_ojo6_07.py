"""OJO6-07 · la racha de «sesiones» del setup diario cruza las fechas que faltan, y la foto inmutable la guarda.

`evaluate_setups` cuenta filas de daily_session_agg, y a la sesion sin fila no la ve. Escribe el escritor de verdad (persist_verdicts)."""

from datetime import timedelta

import pytest
from slc_base import S, mercado

from app import daily_agg
from app.metrics import REGIME_LOGIC_VERSION

TABLAS = ("daily_session_agg", "metrics_snapshot", "daily_verdict_snapshot", "daily_verdict", "ohlcv")


async def _foto(dias_atras):
    """Una sesion vendedora en contado (-1 M) por cada dia de `dias_atras`; 0 es la que acaba de cerrar. Lo que queda en la foto."""
    async with mercado(*TABLAS) as c:
        hoy = daily_agg.latest_closed_session_date()
        for k in dias_atras:
            await c.execute("INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,price_close,session_coverage_version,session_expected_minutes,"
                            "futures_ohlcv_minutes,spot_2v_minutes,cvd_fut_2v_minutes,session_expected_5m_samples,oi_5m_samples,funding_5m_samples)"
                            " VALUES($1,$2,-1e6,100,1,1440,1440,1440,1440,288,288,288)", hoy - timedelta(days=k), S)
        await c.execute("INSERT INTO metrics_snapshot(ts,symbol,regime_label,regime_logic_version,whale_label,price_dir_1h,cvd_spot_24h,"
                        "oi_chg_24h_pct,fr_avg) VALUES(now(),$1,'Lateral',$2,'Sin datos',1,-1e6,-0.1,0.005)", S, REGIME_LOGIC_VERSION)
        assert await daily_agg.persist_verdicts(c, (S,)) == 1
        return await c.fetchrow("SELECT setup_id,setup_state,setup_confidence,daily_streak FROM daily_verdict_snapshot")


@pytest.mark.asyncio
async def test_control_dos_sesiones_seguidas_son_dos():
    foto = await _foto([0, 1])
    assert (foto["daily_streak"], foto["setup_confidence"]) == (-2, 65)


@pytest.mark.asyncio
async def test_la_racha_se_corta_en_la_sesion_que_no_esta():
    foto = await _foto([0, 1, 5, 9])  # del 2 al 4 y del 6 al 8 no hay sesion: nadie sabe que hizo el contado
    assert foto["daily_streak"] == -2, (
        f"con dos sesiones seguidas y siete dias sin sesion la foto guarda racha {foto['daily_streak']}, "
        f"setup {foto['setup_id']} «{foto['setup_state']}» con {foto['setup_confidence']} (sin el salto: 65, vigilancia)")
