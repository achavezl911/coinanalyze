"""L62-N3 · K04 dice aparte las filas nulas que esperan al proveedor, y todo lo demas de mas de 24 h sigue siendo ROJO:
tambien el hueco que ya tiene su dato y nadie cerro (HAL1-S)."""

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
PLANES = {f"{f['clave'][0]}-{f['exchange'] or 'binance'}": f for f in rh._fuentes() if f["clave"][1] == "5min"}
TABLAS = ("ohlcv", "long_short_ratio", "open_interest", "oi_bybit", "funding_rate", "predicted_funding_rate")


@pytest.fixture(autouse=True)
async def _sin_datos(esquema):  # noqa: F811
    """`esquema` vacia los huecos y las velas, no las metricas."""
    await esquema[1].execute("TRUNCATE " + ", ".join(TABLAS))


async def _nula(c, hace: timedelta, dura: timedelta = P5, feed: str = "long_short_ratio", origen: str = "a", inter: str = "5min",
                symbol: str = BTC, clase: str = "cadence", prueba: str = "missing_interval", exchange: str = "binance"):
    ini = datetime.now(UTC).replace(second=0, microsecond=0) - hace
    await record_data_gap(c, feed=feed, feed_class=clase, exchange=exchange, market="perpetual", symbol=symbol, granularity=inter,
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
    {"hace": 30 * H, "feed": "otro_5min"}, {"hace": 30 * H, "feed": "funding_rate", "exchange": "bybit"}],
    ids=["una caida", "vela de 1 min", "otro feed", "una bolsa que no se pide"])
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


async def _guarda(c, plan, symbol: str, *cubos: datetime) -> None:
    """Con el escritor de verdad de ese plan, desde una respuesta como la del proveedor."""
    largos = plan.endpoint == "long-short-ratio-history"
    filas = [{"t": int(t.timestamp()), **({"l": 60, "s": 40, "r": 1.5} if largos else
              {"o": 1, "h": 1, "l": 1, "c": 1, "v": 1, "bv": 1, "tx": 1, "btx": 1})} for t in cubos]
    ini, fin = int(min(cubos).timestamp()), int(max(cubos).timestamp()) + 300
    assert await plan.store(c, {symbol: filas}, {symbol: symbol}, ini, fin, {}) == len(cubos)


async def _hueco(c, f: dict, dura: timedelta = P5) -> tuple[dict, datetime]:
    """Un hueco abierto de ese plan que empezo hace 30 h, en un cubo de verdad."""
    ahora = datetime.now(UTC).replace(second=0, microsecond=0)
    hace = 30 * H + timedelta(minutes=ahora.minute % 5)
    ident = {"feed": f["clave"][0], "exchange": f["exchange"] or "binance", "symbol": BTC}
    await _nula(c, hace, dura, ident["feed"], exchange=ident["exchange"])
    return ident, await c.fetchval("SELECT max(start_ts) FROM data_gap")


@pytest.mark.parametrize("cual", PLANES)
async def test_con_su_dato_en_la_tabla_y_sin_cerrar_es_rojo_y_sin_el_espera(esquema, k04, cual):  # noqa: F811
    """El criterio es el de scripts/recupera_huecos.py: lo que `almacenado` de su plan da por guardado."""
    _, c = esquema
    f = PLANES[cual]
    plan = f["plan"]
    ident, t = await _hueco(c, f)
    await _guarda(c, plan, BTC, t - P5, t + P5)  # los de al lado, el mismo de otra moneda y los de las otras tablas no son el suyo
    await _guarda(c, plan, ETH, t)
    for otro in (rh.PLANS["ohlcv_1min", "1min"], *(x["plan"] for k, x in PLANES.items() if k != cual)):
        await _guarda(c, otro, BTC, t)
    assert await plan.almacenado(c, ident, t, t + P5) == set()
    rc, sale = k04()
    assert rc == 0 and (f"aparte: 1 fila(s) de 5 min que el proveedor dio nulas y aun puede dar ({ident['feed']} {ident['exchange']} "
                        f"{BTC}: 1 cubo(s), el mas viejo de 30 h)") in sale, sale
    await _guarda(c, plan, BTC, t)
    assert await plan.almacenado(c, ident, t, t + P5) == {t}
    rc, sale = k04()
    assert rc == 1 and ": 1 sin resolver de mas de 24 h" in sale and "aparte" not in sale and "nulas" not in sale, sale


async def test_de_un_hueco_a_medias_se_dicen_solo_los_cubos_que_faltan(esquema, k04):  # noqa: F811
    """La reparacion no cierra una fila hasta tener todos sus cubos: con uno que falte, se sigue esperando ese."""
    _, c = esquema
    f = PLANES["long_short_ratio-binance"]
    _, t = await _hueco(c, f, H)
    await _guarda(c, f["plan"], BTC, *(t + i * P5 for i in range(12) if i not in (10, 11)))
    rc, sale = k04()
    assert rc == 0 and f"aparte: 1 fila(s) de 5 min que el proveedor dio nulas y aun puede dar (long_short_ratio binance {BTC}: 2 cubo(s), el mas viejo de 29 h)" in sale, sale
    await _guarda(c, f["plan"], BTC, t + 10 * P5, t + 11 * P5)
    rc, sale = k04()
    assert rc == 1 and ": 1 sin resolver de mas de 24 h" in sale and "aparte" not in sale, sale


async def test_si_la_consulta_no_contesta_es_no_medido(esquema, k04, tmp_path):  # noqa: F811
    _, c = esquema
    await _nula(c, 26 * H)
    prodsql: Path = tmp_path / "bin/prodsql"
    prodsql.write_text(prodsql.read_text().replace("exec psql", 'case "$1" in *long_short_ratio*) exit 3 ;; esac\nexec psql'))
    rc, sale = k04()
    assert rc == 2 and "NO MEDIDO: la consulta 'viejos'" in sale, sale
