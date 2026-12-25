"""REV-3 (N3) · una cifra de futuros de N minutos sale con sus N velas, o null. Lo vio la revision externa (sus pruebas: test_rev_10.py, test_rev_11.py y test_rev_12.py). Con PostgreSQL."""

from __future__ import annotations

import logging

import pytest
from slc_base import CIERRE as T
from slc_base import MIN, SEG, S, mercado

from app import metrics

VELAS = """INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
    SELECT $1::timestamptz - i * interval '1 minute',$2,'1min',90000,90001,89999,90000,10,6,10,6 FROM generate_series(1,1500) i"""
CONTADO = """INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,mid_buy_usd,
        mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds,venue_count)
    SELECT $1::timestamptz - i * interval '1 minute','BTC','combined','1min',100,40,0,0,0,0,0,0,5,60,2 FROM generate_series(1,1500) i"""
FUTUROS = {"delta_3min": 3, "btr_15m": 15, "btr_1h": 60, "vol_24h": 1440, "cvd_session": 1440, "btr_24h": 1440}


async def foto(c, **k) -> dict:
    return await metrics.compute_snapshot(c, S, "BTC", T + 15 * SEG, price_cutoff=T, metrics_cutoff=T, **k)


@pytest.fixture
async def velas():
    async with mercado("ohlcv", "data_gap", "spot_trades_agg", "metrics_snapshot") as c:
        await c.execute(VELAS, T, S)
        await c.execute(CONTADO, T)
        yield c


@pytest.mark.parametrize("falta", [1, 2, 3, 4, 15, 16, 60, 61, 1440, 1441])
async def test_cada_ventana_de_futuros_pide_sus_minutos_uno_a_uno(velas, caplog, falta) -> None:
    """Falta la vela numero `falta` contando desde el corte: caen las ventanas que la piden y ninguna mas, y el registro dice cuales."""
    entera = await foto(velas)
    assert all(entera[k] is not None for k in FUTUROS) and entera["delta_3min"] == 540000
    await velas.execute("DELETE FROM ohlcv WHERE ts = $1", T - falta * MIN)
    with caplog.at_level(logging.WARNING, logger="app.metrics"):
        f = await foto(velas)
    assert {k for k in FUTUROS if f[k] is None} == {k for k, n in FUTUROS.items() if falta <= n}
    for k in FUTUROS:
        assert f[k] is None or f[k] == entera[k]
    avisos = [r.getMessage() for r in caplog.records if "snapshot_ventana_incompleta" in r.getMessage()]
    assert (avisos == []) if falta > 1440 else ("fut_24h=1439/1440" in avisos[0] and ("fut_3m=2/3" in avisos[0]) == (falta <= 3))


async def test_la_sesion_pide_los_minutos_que_lleva(velas) -> None:
    """La sesion de Nueva York empezo a las 13:30Z: 150 minutos a las 16:00Z. El de justo antes de abrir no es suyo."""
    inicio = metrics.current_nyse_start(T + 15 * SEG)
    assert T - inicio == 150 * MIN
    entera = (await foto(velas))["cvd_nyse_session"]
    await velas.execute("DELETE FROM ohlcv WHERE ts = $1", inicio - MIN)
    assert (await foto(velas))["cvd_nyse_session"] == entera == 150 * 180000
    await velas.execute("DELETE FROM ohlcv WHERE ts = $1", inicio)
    assert (await foto(velas))["cvd_nyse_session"] is None


async def test_la_vela_tarde_no_da_un_regimen_con_lo_que_queda_y_al_llegar_vuelve_todo(velas) -> None:
    antes = await foto(velas)
    fila = await velas.fetchrow("DELETE FROM ohlcv WHERE ts = $1 RETURNING ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx", T - MIN)
    f = await foto(velas)
    assert f["price"] == antes["price"] and f["price_cutoff_at"] == T - 2 * MIN  # el precio lleva su hora y sigue
    assert (f["cvd_diff_24h"], f["cvd_fut_imbalance_24h"], f["oi_vol_24h_ratio"]) == (None,) * 3
    assert f["price_dir_1h"] == antes["price_dir_1h"] == 0  # no es una suma: son dos cierres, cada uno con su suelo de edad (L43)
    assert (f["regime_score"], f["regime_label"]) == (None, "Sin datos suficientes")
    assert f["cvd_spot_24h"] == antes["cvd_spot_24h"] is not None  # el contado esta entero
    await velas.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                        " VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)", *fila)
    assert await foto(velas) == antes


@pytest.mark.parametrize(("faltan", "hay"), [(28, True), (29, False)])
async def test_el_contado_sigue_con_su_98_por_ciento(velas, faltan, hay) -> None:
    """V-12: el contado se mide en segundos oidos, y 28 minutos de 1.440 se perdonan. Esa regla no cambia."""
    await velas.execute("DELETE FROM spot_trades_agg WHERE ts = ANY($1::timestamptz[])", [T - (40 * n + 2) * MIN for n in range(faltan)])
    f = await foto(velas)
    assert all((f[k] is not None) is hay for k in ("cvd_spot_24h", "spot_vol_24h"))


async def test_la_nota_de_la_foto_dice_por_que_van_nulas(velas) -> None:
    entera = metrics.corte_de_las_liquidaciones(await foto(velas))
    assert entera.startswith(". Las liquidaciones de 24 h")
    await velas.execute("DELETE FROM ohlcv WHERE ts = $1", T - 20 * MIN)
    nota = metrics.corte_de_las_liquidaciones(await foto(velas))
    assert nota.endswith(entera)
    assert "btr_1h, btr_24h, vol_24h, cvd_session, cvd_nyse_session van sin dato (null, no cero)" in nota
