"""FIN1-N2 · /api/cvd/divergence mide cada pata hasta AHORA: con una parada, la ventana no esta completa y el sobre dice cual y desde cuando.

Las filas no cambian (acaban donde acaba la pata que antes se para): las horas de la que sigue viva se declaran, no se sirven."""
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from unittest import mock

import asyncpg
import pytest
from ojo11_base import RAIZ, base, dsn  # noqa: F401 (las fixtures)
from test_ojo11_02 import peticion

from app.rutas import series

# ruff: noqa: F811 - las fixtures se piden por su nombre
PERP, MIN = "BTCUSDT_PERP.A", timedelta(minutes=1)
AHORA = datetime(2026, 12, 25, 12, tzinfo=UTC)
TOPE = {"fut": 120, "spot": 300}
FEED = {"fut": ("ohlcv_1min", ["binance"], "perpetual", PERP), "spot": ("spot_trades", ["binance", "bybit", "combined"], "spot", "BTC")}


async def siembra(conn, fut, spot, horas=60):
    """Minutos seguidos de cada pata desde hace `horas` hasta `fut` / `spot` minutos antes de AHORA (None: la pata no existe)."""
    await conn.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    ini = AHORA - timedelta(hours=horas)
    if fut is not None:
        await conn.execute(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
            "SELECT t,$1,'1min',100,101,99,100,10,6,1,1 FROM generate_series($2::timestamptz,$3,'1 min') t", PERP, ini, AHORA - (fut + 1) * MIN)
    if spot is not None:
        await conn.execute(
            "INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,"
            "retail_buy_usd,retail_sell_usd,trade_count,venue_count,covered_seconds) "
            "SELECT t,'BTC','combined','1min',50,40,0,0,0,0,50,40,9,2,60 FROM generate_series($1::timestamptz,$2,'1 min') t", ini, AHORA - (spot + 1) * MIN)


@pytest.fixture
async def conn(dsn):
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        yield c
    finally:
        await c.close()


async def pide(conn, interval="5min", limit=576, ahora=AHORA):
    with mock.patch.object(series, "_reloj", lambda: ahora):
        r = await series.cvd_divergence(peticion(conn), PERP, interval, limit)
    return r, {b["leg"]: b for b in r["data_gaps"]["legs"]}


async def test_con_las_dos_vivas_no_dice_nada_nuevo(conn):
    await siembra(conn, 0, 0)
    r, patas = await pide(conn)
    assert r["coverage"]["served_window"]["complete"] is True and len(r["rows"]) == 576
    assert {k: v for k, v in r["data_gaps"].items() if k != "legs"} == {
        "status": "clean", "as_of": AHORA.isoformat(), "age_seconds": 0,
        "requested_window": {"window_start": (AHORA - 48 * 60 * MIN).isoformat(), "window_end": AHORA.isoformat(), "limit": 576}}
    for pata, (feed, casas, mercado, simbolo) in FEED.items():
        assert patas[pata] == {
            "leg": pata, "feed": feed, "exchanges": casas, "market": mercado, "symbol": simbolo, "status": "clean", "max_age_seconds": TOPE[pata],
            "as_of": AHORA.isoformat(), "age_seconds": 0,
            "requested_window": {"window_start": (AHORA - 48 * 60 * MIN).isoformat(), "window_end": AHORA.isoformat(), "limit": 576,
                                 "declared": [], "undeclared_buckets": 0}}


@pytest.mark.parametrize("minutos", [1, 60, 360, 4320], ids=["1min", "1h", "6h", "3dias"])
@pytest.mark.parametrize("paradas", [("fut",), ("spot",), ("fut", "spot")], ids=["futuros", "contado", "las_dos"])
async def test_una_pata_parada(conn, paradas, minutos):
    await siembra(conn, *(minutos if p in paradas else 0 for p in ("fut", "spot")), horas=24 * 6)
    r, patas = await pide(conn)
    hasta = AHORA - minutos * MIN
    assert r["rows"][-1]["bucket"] + 5 * MIN == hasta - timedelta(minutes=hasta.minute % 5), "las filas acaban donde acababan"
    assert r["coverage"]["served_window"]["complete"] is (minutos == 1)  # un minuto es el retraso normal de los dos
    for p, b in patas.items():
        esta = p in paradas
        assert (b["as_of"], b["age_seconds"]) == ((hasta if esta else AHORA).isoformat(), minutos * 60 * esta)
        assert (b["age_seconds"] > b["max_age_seconds"]) is (esta and minutos > 1)
        # los cubos cerrados de lo pedido sin un solo minuto; la viva, ninguno aunque sus horas no vayan en las filas
        assert b["requested_window"]["undeclared_buckets"] == (min(minutos // 5, 576) if esta else 0)
        assert b["status"] == ("undeclared" if esta and minutos > 1 else "clean")
    assert r["data_gaps"]["as_of"] == hasta.isoformat() and r["data_gaps"]["age_seconds"] == minutos * 60
    assert r["data_gaps"]["status"] == ("clean" if minutos == 1 else "undeclared")


@pytest.mark.parametrize(("pata", "segundos", "parada"), [("fut", 120, False), ("fut", 121, True), ("spot", 300, False), ("spot", 301, True)])
@pytest.mark.parametrize("interval", ["1min", "5min", "4hour"])
async def test_el_borde_del_retraso_normal(conn, interval, pata, segundos, parada):
    """Un segundo a cada lado del limite de su feed, a cualquier escala: a 4 h ningun cubo cerrado falta todavia y se dice igual."""
    otra = {"fut": 0, "spot": 0} | {pata: 6}
    await siembra(conn, otra["fut"], otra["spot"], horas=24 * 2)
    ahora = AHORA - 6 * MIN + timedelta(seconds=segundos)
    r, patas = await pide(conn, interval, 10, ahora)
    assert patas[pata]["age_seconds"] == segundos
    assert r["coverage"]["served_window"]["complete"] is not parada
    assert (patas[pata]["status"] != "clean") is parada


async def test_una_pata_que_no_existe(conn):
    await siembra(conn, None, 0)
    r, patas = await pide(conn)
    assert r["rows"] == [] and r["coverage"] == {"served_window": None, "status": "no_data"}
    assert (patas["fut"]["as_of"], patas["fut"]["age_seconds"], patas["fut"]["status"]) == (None, None, "no_data")
    assert patas["fut"]["requested_window"]["undeclared_buckets"] == 576
    assert patas["spot"]["status"] == "clean" and patas["spot"]["requested_window"]["undeclared_buckets"] == 0
    assert (r["data_gaps"]["as_of"], r["data_gaps"]["age_seconds"], r["data_gaps"]["status"]) == (None, None, "no_data")


async def test_la_que_se_paro_antes_de_toda_la_ventana_pedida(conn):
    """Con limit=10 la ventana pedida son 50 minutos y la pata murio hace tres dias: las filas son de hace tres dias y el sobre lo dice."""
    await siembra(conn, 4322, 0, horas=24 * 5)
    r, patas = await pide(conn, limit=10)
    assert r["rows"][-1]["bucket"] < AHORA - timedelta(days=3) and r["coverage"]["served_window"]["complete"] is False
    assert patas["fut"]["as_of"] == (AHORA - 4322 * MIN).isoformat()
    assert patas["fut"]["requested_window"]["undeclared_buckets"] == 10 and patas["spot"]["requested_window"]["undeclared_buckets"] == 0


async def test_un_paro_apuntado_en_data_gap_sale_declarado_y_tampoco_completo(conn):
    await siembra(conn, 60, 0)
    await conn.execute(
        "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,evidence_type,detection_reason,"
        "detection_source) VALUES('ohlcv_1min','cadence','binance','perpetual',$1,'1min',$2,$3,interval '1 minute','missing_interval','x','x')",
        PERP, AHORA - 60 * MIN, AHORA)
    r, patas = await pide(conn)
    assert patas["fut"]["status"] == r["data_gaps"]["status"] == "declared" and patas["fut"]["requested_window"]["undeclared_buckets"] == 0
    assert r["coverage"]["served_window"]["complete"] is False


async def test_vuelve_y_deja_de_decirlo_aunque_lo_repuesto_llegue_desordenado(conn):
    await siembra(conn, 60, 0)
    assert (await pide(conn))[0]["coverage"]["served_window"]["complete"] is False
    minutos = [AHORA - n * MIN for n in (7, 1, 60, 3, 2)] + [AHORA - n * MIN for n in range(60, 0, -1)]
    await conn.executemany("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',100,101,99,100,10,6,1,1) "
                           "ON CONFLICT DO NOTHING", [(m, PERP) for m in minutos])
    r, _ = await pide(conn)
    assert r["coverage"]["served_window"]["complete"] is True and r["data_gaps"]["status"] == "clean" and len(r["rows"]) == 576


async def test_la_historia_que_no_llega_a_lo_pedido_no_es_una_ventana_entera(conn):
    """Como en /api/ohlcv: con dos horas guardadas y 48 pedidas, lo servido no es lo pedido."""
    await siembra(conn, 0, 0, horas=2)
    r, patas = await pide(conn)
    assert len(r["rows"]) == 24 and r["coverage"]["served_window"]["complete"] is False
    assert {b["requested_window"]["undeclared_buckets"] for b in patas.values()} == {552}


async def test_a_la_pata_con_mas_historia_no_le_falta_lo_que_si_tiene(conn):
    """El contado empieza dos horas despues: las filas tambien, y de lo pedido solo le faltan cubos a el."""
    await siembra(conn, 0, None, horas=4)
    await siembra(conn, None, 0, horas=2)
    r, patas = await pide(conn, limit=48)
    assert len(r["rows"]) == 24 and r["coverage"]["served_window"]["complete"] is False
    assert {p: (b["status"], b["requested_window"]["undeclared_buckets"]) for p, b in patas.items()} == {"fut": ("clean", 0), "spot": ("undeclared", 24)}


def test_el_pie_de_la_grafica_dice_cual_y_desde_cuando():
    entorno = {k: v for k, v in os.environ.items() if k != "NODE_TEST_CONTEXT"} | {"VENV_PY": sys.executable}
    r = subprocess.run(["node", "--test", "--test-reporter=tap", "tests/js/fin1_cvd_parada.test.js"], cwd=RAIZ, env=entorno, capture_output=True,
                       text=True, timeout=300, check=False)
    assert r.returncode == 0 and "# pass 7" in r.stdout, r.stdout[-4000:] + r.stderr[-1000:]
