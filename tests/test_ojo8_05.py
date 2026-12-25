"""OJO-8 · 05: un tope de 201 huecos para todos los venues esconde los de los demas y no lo dice.

HUE-1 lo curo en /api/orderflow/cobertura (un tope por venue y `huecos_truncados`); el de /api/libro/cobertura es de REV-EXT-1225 (14). Queda
app/orderflow_lectura.py indicadores(): las liquidaciones de binance y bybit con un solo tope, y como van por hora se caen los mas recientes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from ojo8_util import Base

from app import orderflow_lectura as ol


@pytest.mark.parametrize("ruidosos", [150, 260], ids=["control", "un_venue_con_260_huecos"])
async def test_indicadores_el_ultimo_corte_de_las_liquidaciones_se_ve(ruidosos, monkeypatch):
    ahora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    a, simbolo = ahora - timedelta(hours=12), ol.COINALYZE["BTC"]
    async with Base() as base:
        c = base.conn
        for k in range(ruidosos):
            m = a + timedelta(minutes=2 * k)
            await c.execute(
                """INSERT INTO data_gap(feed, feed_class, detection_source, exchange, market, symbol, granularity, start_ts, end_ts, detection_reason, evidence_type, status)
                   VALUES ('liquidations','event_stream','x','binance','futures',$1,'event',$2,$3,'x','disconnect','unresolved')""",
                simbolo, m, m + timedelta(minutes=1))
        corte = ahora - timedelta(hours=2)
        await c.execute(
            """INSERT INTO data_gap(feed, feed_class, detection_source, exchange, market, symbol, granularity, start_ts, end_ts, detection_reason, evidence_type, status)
               VALUES ('liquidations','event_stream','x','bybit','futures',$1,'event',$2,$3,'x','disconnect','unresolved')""",
            simbolo, corte, corte + timedelta(minutes=30))
        r = await ol.indicadores(c, symbol="BTC", desde=ol.iso(a), hasta=ol.iso(ahora), marco="1h")
    s = r["sueltas"]
    assert any(h["exchange"] == "bybit" for h in s["huecos"]) or any("trunc" in k and s[k] for k in s), (
        f"{len(s['huecos'])} huecos servidos, el ultimo de {s['huecos'][-1]['hasta']}; el de bybit ({ol.iso(corte)}, 30 min) no esta y "
        f"truncada={s['truncada']}")
