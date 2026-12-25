"""Hallazgo 3: funding parado dos dias se publica como «current», sin hora, y la calidad del feed dice OK."""

import json

import pytest
from base_ojo4 import DIA, MIN, S, mercado, minuto

from app.scalp_logic import FEED_DEFINITIONS, feed_quality, funding_context, metric_quality

TABLAS = ("funding_rate", "predicted_funding_rate", "pipeline_heartbeat", "market_feed_health", "data_gap",
          *sorted({d["table"] for d in FEED_DEFINITIONS} - {"funding_rate"}))


async def _siembra(c, hasta):
    ts = hasta.replace(minute=hasta.minute // 5 * 5) - DIA
    while ts <= hasta:
        for t, p in (("funding_rate", "fr"), ("predicted_funding_rate", "pfr")):
            await c.execute(f"INSERT INTO {t} (ts,symbol,interval,{p}_open,{p}_high,{p}_low,{p}_close)"
                            " VALUES ($1,$2,'5min',0.09,0.09,0.09,0.09)", ts, S)
        ts += 5 * MIN
    await c.execute("INSERT INTO pipeline_heartbeat (service,status,updated_at) VALUES ('ingest','ok',now())")


def _funding(calidad):
    return next(f for f in calidad["feeds"] if f["feed"] == "funding_rate")


@pytest.mark.asyncio
async def test_funding_de_hace_dos_dias_no_se_llama_actual():
    async with mercado(*TABLAS) as c:
        await _siembra(c, minuto() - 2 * DIA)
        f = await funding_context(c, S)
    dicho = json.dumps(f).lower()
    assert f["history_avg_pct"]["24h"] is None  # en 24 h no hay una sola muestra
    assert f["current_pct"] is None or "age_seconds" in dicho or '"ts"' in dicho or "stale" in dicho, {
        k: f[k] for k in ("current_pct", "annualized_pct", "regime", "history_avg_pct")}


@pytest.mark.asyncio
async def test_calidad_del_feed_de_funding_vacio_no_es_ok():
    async with mercado(*TABLAS) as c:
        # la ultima, siempre antes de la que ya tendria que estar (11 min, app/llegada.py): a 15 min justos caia en ella un minuto de cada cinco
        await _siembra(c, minuto() - 20 * MIN)
        q = await feed_quality(c, S)
    fila = _funding(q)
    m = next(m for m in metric_quality([], {}, q)["metrics"] if m["metric"] == "Funding")
    assert fila["samples_observed"] == 0 and fila["last_ts"] is None
    assert (fila["status"], m["status"]) != ("OK", "OK"), {k: fila[k] for k in ("status", "last_ts", "samples_observed")}


@pytest.mark.asyncio
async def test_control_funding_al_dia():
    async with mercado(*TABLAS) as c:
        await _siembra(c, minuto() - 5 * MIN)
        f, fila = await funding_context(c, S), _funding(await feed_quality(c, S))
    assert f["current_pct"] == f["history_avg_pct"]["8h"] == 0.09 and fila["status"] == "OK" and fila["samples_observed"] >= 2


@pytest.mark.asyncio
async def test_control_el_oi_vacio_si_se_dice():
    async with mercado(*TABLAS) as c:
        await _siembra(c, minuto() - 15 * MIN)
        q = await feed_quality(c, S)
    assert next(f for f in q["feeds"] if f["feed"] == "open_interest_5min")["status"] == "STALE"


