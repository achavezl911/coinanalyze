"""L62-N3 · K04 dice aparte las filas nulas que esperan al proveedor, y todo lo demas de mas de 24 h sigue siendo ROJO."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from l76a_base import esquema, k04, nombre  # noqa: F401 -- las fixtures

import scripts.recupera_huecos as rh
from app.data_gaps import record_data_gap

BTC, ETH, H, P5 = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A", timedelta(hours=1), timedelta(minutes=5)
SERIES = ("ohlcv_5min", "open_interest_5min", "funding_rate", "predicted_funding_rate", "long_short_ratio")
TOPE = {f: (rh.HORIZONTE.get((f, "5min"), rh.HORIZONTE_METRICAS) + rh.PASADA_CADA) // H for f in SERIES}


async def _nula(c, hace: timedelta, dura: timedelta = P5, feed: str = "long_short_ratio", origen: str = "a", inter: str = "5min",
                symbol: str = BTC, clase: str = "cadence", prueba: str = "missing_interval"):
    ini = datetime.now(UTC).replace(second=0, microsecond=0) - hace
    await record_data_gap(c, feed=feed, feed_class=clase, exchange="binance", market="perpetual", symbol=symbol, granularity=inter,
                          start=ini, end=ini + dura, evidence_type=prueba, detection_reason="r", detection_source=origen,
                          expected_cadence=(P5 if inter == "5min" else timedelta(minutes=1)) if clase == "cadence" else None)


async def test_las_que_esperan_van_aparte_con_la_cuenta_y_la_edad_de_cada_serie(esquema, k04):  # noqa: F811
    _, c = esquema
    for i in range(48):  # justo el 2 % de la serie; dos detectores sobre el mismo cubo no cuentan dos veces
        for origen in ("a", "b"):
            await _nula(c, 26 * H + 4 * i * H, origen=origen)
    await _nula(c, 30 * H, feed="funding_rate", symbol=ETH, dura=H)
    rc, sale = k04()
    assert rc == 0 and sale.startswith("VERDE") and (
        "aparte: 97 fila(s) de 5 min que el proveedor dio nulas y aun puede dar (long_short_ratio binance BTCUSDT_PERP.A: 48 cubo(s), "
        "el mas viejo de 214 h; funding_rate binance ETHUSDT_PERP.A: 12 cubo(s), el mas viejo de 30 h)") in sale, sale


async def test_tambien_se_dicen_cuando_hay_rojo_y_sin_ninguna_no_se_dice_nada(esquema, k04):  # noqa: F811
    _, c = esquema
    rc, sale = k04()
    assert rc in (0, 2) and "aparte" not in sale, sale
    await _nula(c, 26 * H)
    await _nula(c, 40 * H, feed="liquidations", clase="event_stream", inter="event", prueba="collector_outage")
    rc, sale = k04()
    assert rc == 1 and ": 1 sin resolver de mas de 24 h" in sale and "aparte: 1 fila(s)" in sale, sale


@pytest.mark.parametrize("que", [
    {"hace": 30 * H, "dura": H + P5}, {"hace": 30 * H, "feed": "ohlcv_1min", "inter": "1min"},
    {"hace": 30 * H, "feed": "otro_5min"}], ids=["una caida", "vela de 1 min", "otro feed"])
async def test_lo_que_no_es_una_fila_nula_que_espera_sigue_rojo(esquema, k04, que):  # noqa: F811
    _, c = esquema
    await _nula(c, 26 * H)
    await _nula(c, **que)
    rc, sale = k04()
    assert rc == 1 and ": 1 sin resolver de mas de 24 h" in sale and "aparte: 1 fila(s)" in sale, sale


@pytest.mark.parametrize("feed", SERIES)
async def test_el_tope_es_el_horizonte_de_su_serie_y_una_pasada(esquema, k04, feed):  # noqa: F811
    """Sale de scripts/recupera_huecos.py: si alli cambia el horizonte o la pasada, esto falla."""
    _, c = esquema
    await _nula(c, TOPE[feed] * H, feed=feed)  # acaba 5 min dentro
    rc, sale = k04()
    assert rc == 0 and f"{feed} binance {BTC}: 1 cubo(s), el mas viejo de {TOPE[feed]} h" in sale, sale
    await _nula(c, TOPE[feed] * H + 2 * P5, feed=feed)  # y esta, 5 fuera
    rc, sale = k04()
    assert rc == 1 and ": 1 sin resolver de mas de 24 h" in sale and "aparte: 1 fila(s)" in sale, sale


async def test_una_serie_con_mas_de_48_cubos_vuelve_entera_al_rojo(esquema, k04):  # noqa: F811
    _, c = esquema
    for i in range(49):
        await _nula(c, 26 * H + 3 * i * H)
    await _nula(c, 26 * H, symbol=ETH)
    rc, sale = k04()
    assert rc == 1 and ": 49 sin resolver de mas de 24 h" in sale and f"aparte: 1 fila(s) de 5 min que el proveedor dio nulas y aun puede dar (long_short_ratio binance {ETH}: 1 " in sale, sale


async def test_si_la_consulta_no_contesta_es_no_medido(esquema, k04, tmp_path):  # noqa: F811
    _, c = esquema
    await _nula(c, 26 * H)
    prodsql: Path = tmp_path / "bin/prodsql"
    prodsql.write_text(prodsql.read_text().replace("exec psql", 'case "$1" in *long_short_ratio*) exit 3 ;; esac\nexec psql'))
    rc, sale = k04()
    assert rc == 2 and "NO MEDIDO: la consulta 'viejos'" in sale, sale
