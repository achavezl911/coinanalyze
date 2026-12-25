"""OJO3-03 · Un corte declarado de dos minutos tapa el canal mudo de la hora entera: ni se declara el resto ni se reconecta."""
from __future__ import annotations

from datetime import timedelta

import pytest
from test_f2_pr1_liquidaciones import (
    SIMBOLOS,
    _agregado,
    _certifica,
    _eventos,
    _hora_actual,
    _huecos,
)
from test_lr3_liquidaciones import conn, esquema  # noqa: F401

import app.liq_canal_mudo as mudo
from app import liq_escucha
from app.data_gaps import record_event_stream_loss

MIN = timedelta(minutes=1)


@pytest.mark.parametrize("corte", [2, 0], ids=["corte_de_2_min", "sin_corte"])
async def test_la_hora_muda_se_declara_aunque_tenga_dentro_un_corte_corto(conn, corte) -> None:  # noqa: F811
    """Bybit cae a y 1, vuelve a y 3 (hueco declarado de 2 min) y el canal ya no trae nada. El proveedor: 1 MUSD en la hora."""
    hora = _hora_actual() - timedelta(hours=1)
    await _eventos(conn, hora - timedelta(hours=1), "bybit", 9)
    await _eventos(conn, hora, "binance", 9)
    await _agregado(conn, hora, 1_000_000)
    await _certifica(conn, _hora_actual())
    await conn.execute("INSERT INTO market_feed_health(feed,exchange,status,healthy_since,updated_at) SELECT 'liquidations', v, 'ok',"
                       " $1::timestamptz - interval '9 days', $1::timestamptz FROM unnest(ARRAY['binance','bybit']) v", _hora_actual())
    if corte:
        for s in SIMBOLOS:
            await record_event_stream_loss(
                conn, feed="liquidations", exchange="bybit", market="perpetual", symbol=s, start=hora + MIN, end=hora + (1 + corte) * MIN,
                evidence_type="collector_outage", detection_reason="no healthy liquidation heartbeat for more than 90s",
                detection_source="scalp_collector.reconnect")
    reconecta = await mudo.vuelta(conn, ahora=_hora_actual() + 10 * MIN, symbols=SIMBOLOS)
    sordo = sum(((f["end_ts"] - f["start_ts"]) / MIN for f in await _huecos(conn)
                 if f["exchange"] == "bybit" and f["symbol"] == SIMBOLOS[0] and f["detection_source"] == mudo.FUENTE), 0.0)
    oidos = [t for t in await liq_escucha._silencios(conn, SIMBOLOS[0], hora, _hora_actual()) if t[0] == "bybit"]
    assert reconecta == {"bybit"} and sordo == 60, (
        f"reconecta={reconecta or 'nadie'}; de los 60 min mudos se declaran {sum(((t[2] - t[1]) / MIN for t in oidos), 0.0):.0f}: de los demas la "
        "rafaga y la mediana dicen que bybit se escucho y no liquido nada, con 1.000.000 USD en el agregado")
