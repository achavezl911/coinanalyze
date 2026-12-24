"""PAN-4: textos con cifras a mano y lados que no sobresalen (16, 21), sesiones que faltan (14) y los dos manuales (19)."""

from __future__ import annotations

import os
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import rango
from app.interpretation import cvd_swing_read, evaluate_setups
from app.rango import _pruebas, _ventana, _veredicto

RAIZ = Path(__file__).resolve().parents[1]
M1 = timedelta(minutes=1)
T0 = datetime(2026, 9, 1, 15, tzinfo=UTC)


def _v(**mas):
    return {
        "precio_pct": -1, "velas_1min": 60, "cvd_spot_usd": 100_000, "minutos_spot": 60, "oi_pct": 0.2, "muestras_oi": 12,
        "liq_largos_usd": 2e6, "liq_cortos_usd": 1e6, "muestras_liq": 12, "funding_medio_pct_8h": 0.01,
        "muestras_funding": 12, **mas}


def _p(v, cual):
    return next(p for p in _pruebas(v, {}) if p["prueba"] == cual)


# ------------------------------------------------------------------------------------------------------ 21 · el lado
@pytest.mark.parametrize(("largos", "cortos", "vota"), [
    (15.6e6, 15.7e6, None),                 # el caso de SOL: votaba alcista por un 0,6 %
    (10_999_999, 10_000_000, None), (11_000_000, 10_000_000, "si"), (11_000_001, 10_000_000, "si"),
    (10_000_000, 10_999_999, None), (10_000_000, 11_000_000, "si"),
    (0, 1, "si"),                           # frente a cero, cualquier cifra sobresale
])
def test_un_lado_se_declara_solo_si_sobresale(largos, cortos, vota):
    p = _p(_v(liq_largos_usd=largos, liq_cortos_usd=cortos), "liquidaciones")
    assert (p["vota"] is not None) is (vota == "si"), p
    if vota is None:
        assert p["dice"] == "se liquida parecido en largos y en cortos"
        assert "menos de un 10 %" in p["no_vota_porque"]


def test_el_lado_que_no_sobresale_no_cuenta_en_el_veredicto():
    con, sin = (_veredicto(_pruebas(_v(liq_largos_usd=15.6e6, liq_cortos_usd=c), {})) for c in (30e6, 15.7e6))
    assert con["pruebas_que_votan"] - sin["pruebas_que_votan"] == 1


# --------------------------------------------------------------------------------------------------- 16 · la ballena
def test_la_ballena_cuenta_y_no_lleva_cifras_a_mano():
    assert not re.search(r"\d", rango.BALLENA_NO_VOTA) and "nunca" not in rango.BALLENA_NO_VOTA
    v = rango.Ventana(_v(ballena_spot_usd=14.2e6))
    v.minutos_ballena = 2
    p = _p(v, "ballena_spot")
    assert p["dice"] == "hubo operaciones de spot por encima del umbral" and p["vota"] is None
    assert p["cifra"].startswith("14.2 M en 2 minutos con alguna, de ")
    v.minutos_ballena = 1
    assert _p(v, "ballena_spot")["cifra"].startswith("14.2 M en 1 minuto con alguna, de ")
    v["ballena_spot_usd"] = None
    assert _p(v, "ballena_spot")["cifra"] == "N/D"


@pytest.mark.parametrize(("minutos", "cola"), [
    (20160, "20160 de 20160 minutos de las dos bolsas"), (20159, ", faltan 1"), (19506, "19506 de 20160 minutos de las dos bolsas, faltan 654")])
def test_los_minutos_dicen_que_son_de_dos_bolsas_y_cuantos_faltan(minutos, cola):
    v = _v(desde="2026-12-17T17:00:00Z", hasta="2026-12-24T17:00:00Z", minutos_spot=minutos)
    assert _p(v, "cvd_spot")["cifra"].endswith(cola)


async def test_los_minutos_con_ballena_los_cuenta_la_base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    c = await asyncpg.connect(dsn)
    tx = c.transaction()
    await tx.start()
    try:
        for i, (compra, vende) in enumerate([(0, 0), (6e6, 0), (5e6, 5e6), (0, 0)]):
            for bolsa in ("binance", "combined"):  # combined repite: no cuenta dos veces
                await c.execute(
                    "INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,"
                    "mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count)"
                    " VALUES($1,'BTC',$2,'1min',$3,$4,$3,$4,0,0,0,0,1)", T0 + i * M1, bolsa, compra, vende)
        v = await _ventana(c, "BTCUSDT_PERP.A", "BTC", T0, T0 + 4 * M1)
        # dos minutos: en el tercero compra y venta se anulan y el delta es cero, pero hubo operaciones
        assert v.minutos_ballena == 2 and not any("minutos_ballena" in k for k in v)
    finally:
        await tx.rollback()
        await c.close()


# ----------------------------------------------------------------------------------------- 14 · que falta y hasta cuando
HOY = date(2026, 12, 24)


def _dias(n=120, sin=()):
    return [{"session_date": HOY - timedelta(days=n - 1 - i), "price_close": 100 + (i % 7) / 10, "cvd_spot_usd":
             None if n - 1 - i in sin else 1e6 * (1 if i % 3 else -1), "cvd_fut_usd": 1e6, "oi_close": 1e9} for i in range(n)]


@pytest.mark.parametrize("atras", [0, 1, 2, 3])
def test_la_lectura_dice_cuando_vuelve_y_ese_dia_vuelve(atras):
    filas = _dias(sin={atras})
    r = cvd_swing_read(filas)
    assert r["available"] is False
    vuelve = date.fromisoformat(re.search(r"Vuelve con la sesión (\d{4}-\d\d-\d\d)", r["reason"]).group(1))
    assert vuelve == HOY - timedelta(days=atras) + timedelta(days=4)
    # y es verdad: con las que faltan enteras vuelve ese dia, y el de antes todavia no
    for hasta, hay in ((vuelve - timedelta(days=1), False), (vuelve, True)):
        nuevas = [{**filas[0], "session_date": HOY + timedelta(days=k + 1)} for k in range((hasta - HOY).days)]
        assert cvd_swing_read(filas + nuevas)["available"] is hay


def test_una_sola_sesion_corta_no_apaga_la_lectura_hasta_marzo():
    """El hallazgo decia «hasta marzo»: con una, a las cuatro sesiones ya no esta entre las que se miran."""
    assert cvd_swing_read(_dias(sin={4}))["available"] is True


def _fuente(filas):
    suma = 0.0
    for f in filas:  # como la ruta: la sesion sin CVD spot corta la suma y la siguiente empieza de cero
        suma = 0.0 if f["cvd_spot_usd"] is None else suma + f["cvd_spot_usd"]
        f["cumulative_spot"] = None if f["cvd_spot_usd"] is None else suma
    return evaluate_setups({}, filas)["daily_flow_source"]


def test_la_pendiente_corta_dice_sobre_cuantas_sesiones_sale():
    entera = "cvd_spot_usd (Binance+Bybit)"
    assert _fuente(_dias(30)) == entera
    assert _fuente(_dias(30, sin={5})) == entera  # cinco despues del corte: el borde justo
    assert "pendiente sobre 4 sesiones y no 5" in _fuente(_dias(30, sin={4}))
    corta = _fuente(_dias(30, sin={2}))
    assert "pendiente sobre 2 sesiones y no 5: el acumulado vuelve a empezar en la 2026-12-23, porque la 2026-12-22" in corta
    assert _fuente(_dias(3)) == entera  # hay tres filas y se usan las tres: no se corto nada


# -------------------------------------------------------------------------------------------------- 19 · los manuales
MANUALES = [(RAIZ / f).read_text(encoding="utf-8") for f in ("static/manual.html", "docs/MANUAL_INTERPRETACION.md")]


@pytest.mark.parametrize("texto", MANUALES, ids=["html", "md"])
def test_el_manual_no_repite_lo_que_era_falso(texto):
    llano = re.sub(r"<[^>]+>|\*\*|\s+", " ", texto)
    llano = re.sub(r"\s+", " ", llano)
    for falso in ("está vacía en la práctica", "histórico multi-exchange de Coinalyze", "mismo signo de Diff",
                  "nuevo dinero entrando", "15s → 4h", "15s–15m", "nunca quedan en cero"):
        assert falso not in llano, falso


def test_la_matriz_del_manual_llega_hasta_donde_llega_la_ruta():
    fuente = (RAIZ / "app" / "rutas" / "scalp.py").read_text(encoding="utf-8")
    assert "1d" in re.findall(r'"(\d+[smhd])"', fuente)
    assert "15s → 1d" in MANUALES[0] and "15s–1d" in MANUALES[1]
