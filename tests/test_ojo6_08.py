"""OJO6-08 · en el setup diario lo que no se midio cuenta como condicion que no se cumple: la foto guarda un setup con confianza 0.

`evaluate_setups` pasa cada NULL de metrics_snapshot por NaN y lo pone en `missing` con las condiciones medidas y falsas. Escribe
persist_verdicts, el escritor de verdad de la foto inmutable."""

import pytest
from slc_base import S, mercado

from app import daily_agg
from app.interpretation import evaluate_setups
from app.metrics import REGIME_LOGIC_VERSION

TABLAS = ("daily_session_agg", "metrics_snapshot", "daily_verdict_snapshot", "daily_verdict", "ohlcv")


async def _foto(**medido):
    async with mercado(*TABLAS) as c:
        await c.execute("INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,price_close,session_coverage_version,session_expected_minutes,"
                            "futures_ohlcv_minutes,spot_2v_minutes,cvd_fut_2v_minutes,session_expected_5m_samples,oi_5m_samples,funding_5m_samples)"
                        " VALUES($1,$2,$3,100,1,1440,1440,1440,1440,288,288,288)", daily_agg.latest_closed_session_date(), S, medido.pop("sesion", None))
        cols = "".join("," + k for k in medido)
        await c.execute(f"INSERT INTO metrics_snapshot(ts,symbol,regime_label,regime_logic_version,whale_label{cols}) VALUES(now(),$1,'Sin datos',$2,"
                        f"'Sin datos'{''.join(f',${k + 3}' for k in range(len(medido)))})", S, REGIME_LOGIC_VERSION, *medido.values())
        assert await daily_agg.persist_verdicts(c, (S,)) == 1
        foto = await c.fetchrow("SELECT setup_id,setup_name,setup_state,setup_confidence FROM daily_verdict_snapshot")
        cruda = dict(await c.fetchrow("SELECT * FROM metrics_snapshot"))
        return foto, evaluate_setups(cruda, [])


@pytest.mark.asyncio
async def test_control_medido_y_falso_si_es_que_no_se_cumple():
    _, todos = await _foto(sesion=1e6, price_dir_1h=0, cvd_spot_24h=1e6, fr_avg=0.02, oi_chg_24h_pct=0.5, oi_vol_24h_ratio=0.1, liq_ratio_24h=1.5)
    c = next(s for s in todos["setups"] if s["id"] == "C")
    assert "Funding negativo" in c["missing"]


@pytest.mark.asyncio
async def test_sin_nada_medido_no_hay_setup_con_confianza():
    foto, todos = await _foto()
    assert foto["setup_confidence"] is None, (
        f"sin una sola medida la foto guarda «{foto['setup_name']}», {foto['setup_state']}, confianza {foto['setup_confidence']}; y "
        f"«{todos['setups'][2]['missing'][0]}» sale como no cumplida")
