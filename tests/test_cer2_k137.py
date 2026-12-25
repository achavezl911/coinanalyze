"""CER-2 (VEL1-N4) · K137 y el minuto que es corto en todos los intervalos a la vez.

El caso, construido a mano: el 2026-12-23 a las 09:49, 09:51 y 09:55Z la vela de 1min de las tres monedas traia menos volumen que el que
oyeron orderflow y scalp, iguales entre si, y las de 5min y 4hour sumaban eso mismo. Aqui es ayer: la cuenta mira los ultimos 7 dias."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
import test_vel1_velas as T
from repara_diario_siembra import esquema
from test_vel1_velas import BTC, V, con_check, oyen, verdad, web  # noqa: F401 · web es una fixture

FALTA = {"BTC": (15.9, 6.6, 19.8), "ETH": (12.0, 9.3, 21.5), "SOL": (44.9, 27.1, 36.6)}  # de ETH el informe no da cifra
TRES = [f"{m}USDT_PERP.A" for m in FALTA]


@pytest.fixture(autouse=True)
def _hoy():
    T.HOY = T.datetime.now(T.UTC).date()
    T.DIA = T.HOY - 5 * T.UN_DIA


def _minutos(dias: int = 1) -> dict[int, tuple]:
    t0 = V._seg(T.HOY - dias * T.UN_DIA)
    return {t: verdad(t, 60) or (verdad(t - 60, 60)[3],) * 4 + (0.0, 0.0, 0, 0) for t in range(t0, V._seg(T.HOY), 60)}


async def _siembra(c, minutos: dict[int, tuple], symbols=TRES) -> None:
    a, b = min(minutos), max(minutos) + 60
    for s in symbols:
        for iv in ("1min", "5min", "4hour", "daily"):
            paso = V.SEGUNDOS[iv]
            await T.ohlcv.upsert(c, [(V._hora(t), s, iv, *V.velas(minutos, t, paso)) for t in range(a, b, paso)])
        await oyen(c, minutos, s)


async def _acorta(c, symbol: str, t: int, parte: float) -> None:
    """Le quita esa parte a la vela de 1min de t y, lo mismo, a la de 5min, 4hour y daily que la llevan: como lo dio el proveedor."""
    v, b = await c.fetchrow("SELECT volume, buy_volume FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=$2", symbol, V._hora(t))
    for iv in ("1min", "5min", "4hour", "daily"):
        await c.execute("UPDATE ohlcv SET volume = volume - $4::float8, buy_volume = buy_volume - $5::float8 WHERE symbol=$1 AND interval=$2 "
                        "AND ts=$3", symbol, iv, V._hora(t - t % V.SEGUNDOS[iv]), v * parte, b * parte)


def _con_las_tres(tmp_path) -> None:
    """con_check deja una moneda; aqui van las tres, y la bolsa no publica nada: la tercera cuenta se juzga sola."""
    guion = tmp_path / "K137-velas.py"
    pares = ", ".join(f'"{s}": "{s[:7]}"' for s in TRES)
    guion.write_text(re.sub(r"^PARES = .*$", f"PARES = {{{pares}}}", guion.read_text(), flags=re.M))


async def test_el_caso_del_23_de_diciembre_en_las_tres_monedas(web, tmp_path):  # noqa: F811
    # dos dias: la vela diaria de ayer no se compara hasta las 02:00Z, y sin otra K137 diria ademas que no hay pareja entera
    minutos, dia = _minutos(2), V._seg(T.HOY - T.UN_DIA)
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        _con_las_tres(tmp_path)
        await _siembra(c, minutos)
        rc, dicho = await pasa()
        assert rc == 2 and "ROJO" not in dicho and dicho.count("NO MEDIDO") == 1 and "sin publicar" in dicho, dicho  # sanas
        malos = [dia + (9 * 60 + m) * 60 for m in (49, 51, 55)]
        for moneda, partes in FALTA.items():
            for t, parte in zip(malos, partes, strict=True):
                await _acorta(c, f"{moneda}USDT_PERP.A", t, parte / 100)
        rc, dicho = await pasa()
        assert rc == 1 and "9 velas de 1min cortas en 3 minutos" in dicho, dicho
        for moneda, partes in FALTA.items():
            for t, parte in zip(malos, partes, strict=True):
                assert re.search(rf"{moneda}USDT_PERP\.A 1min {V._dice(t)}: volume=\S+ y oido \S+ \(falta el {parte} %\)", dicho), dicho
        assert "no son lo que suman" not in dicho  # las gruesas suman lo mismo: la primera cuenta no lo ve
        malas = [f"{m}USDT_PERP.A" for m in FALTA]
        usd = sum(minutos[t][4] * minutos[t][3] * p / 100 for ps in FALTA.values() for t, p in zip(malos, ps, strict=True))
        assert f"({round(usd):,} USD en total)" in dicho and all(s in dicho for s in malas), dicho


@pytest.mark.parametrize(("parte", "rojo"), [(.0101, True), (.0099, False)])
async def test_el_borde_del_uno_por_ciento(web, tmp_path, parte, rojo):  # noqa: F811
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        await _siembra(c, _minutos(), [BTC])
        await _acorta(c, BTC, V._seg(T.HOY) - 36_000, parte)
        rc, dicho = await pasa()
        assert (rc == 1) == rojo == ("1 velas de 1min cortas" in dicho), dicho


async def test_solo_se_juzga_donde_las_dos_oyeron_entero_y_lo_mismo(web, tmp_path):  # noqa: F811
    """La vela corta sigue ahi; lo que cambia es quien la puede acusar."""
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        await _siembra(c, _minutos(), [BTC])
        t = V._hora(V._seg(T.HOY) - 36_000)
        await _acorta(c, BTC, V._seg(T.HOY) - 36_000, .3)
        assert (await pasa())[0] == 1
        for tabla, cambia, vuelve in (
                ("futures_trades_agg", "covered_seconds = 59", "covered_seconds = 60"),
                ("futures_trades_agg", "covered_seconds = NULL", "covered_seconds = 60"),
                ("orderflow_cobertura", "segundos = 59", "segundos = 60"),
                ("orderflow_cobertura", "definitivo = false", "definitivo = true"),
                ("futures_trades_agg", "buy_vol_usd = buy_vol_usd * 1.01, sell_vol_usd = sell_vol_usd * 1.01",
                 "buy_vol_usd = buy_vol_usd / 1.01, sell_vol_usd = sell_vol_usd / 1.01")):
            await c.execute(f"UPDATE {tabla} SET {cambia} WHERE ts = $1", t)
            rc, dicho = await pasa()
            assert rc == 2 and "cortas" not in dicho, (cambia, dicho)
            await c.execute(f"UPDATE {tabla} SET {vuelve} WHERE ts = $1", t)
            assert (await pasa())[0] == 1, vuelve


async def test_la_que_falta_la_mas_larga_y_la_de_hace_mas_de_siete_dias(web, tmp_path):  # noqa: F811
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        await _siembra(c, _minutos(), [BTC])
        t = V._seg(T.HOY) - 36_000
        await _acorta(c, BTC, t, -.3)
        assert "cortas" not in (await pasa())[1]
        await c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = $1", V._hora(t))
        assert "cortas" not in (await pasa())[1]
        antes = V._hora(t + 60)
        await _acorta(c, BTC, t + 60, .5)
        for dias, rojo in ((5, True), (7, False)):  # con las dos capturas aun ahi
            for tabla in ("ohlcv", "orderflow_cobertura", "orderflow_minuto", "futures_trades_agg"):
                solo = " AND interval = '1min'" if tabla == "ohlcv" else ""
                await c.execute(f"UPDATE {tabla} SET ts = $2 WHERE ts = $1{solo}", antes, V._hora(t) - timedelta(days=dias))
            antes = V._hora(t) - timedelta(days=dias)
            assert ("1 velas de 1min cortas" in (await pasa())[1]) == rojo, dias


async def test_muchas_cortas_se_cuentan_todas_y_se_dicen_las_ultimas(web, tmp_path):  # noqa: F811
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        await _siembra(c, _minutos(), [BTC])
        fin = V._seg(T.HOY) - 36_000
        for i in range(15):
            await _acorta(c, BTC, fin - 60 * i, .5)
        rc, dicho = await pasa()
        assert rc == 1 and "15 velas de 1min cortas en 15 minutos" in dicho and "... y 3 mas, de antes" in dicho, dicho
        assert dicho.count("(falta el 50.0 %)") == 12 and V._dice(fin) in dicho and V._dice(fin - 60 * 12) not in dicho
