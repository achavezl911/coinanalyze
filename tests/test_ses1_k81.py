"""SES-1 · K81, corrido tal cual contra Postgres: dos definiciones en una columna, o una cifra que no sale de lo que guardamos."""
from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest
import ses1_mercado as m
from banco_checks import arnes, corre, esquema
from ses1_mercado import BTC, UN_DIA

from app.metrics import ULTIMA_SESION_DIA_UTC, session_bounds

K81 = "K81-el-bloque-oscuro-de-la-sesion.sh"
DIA = date(2026, 9, 10)
MIN = timedelta(minutes=1)


async def _caso(tmp_path, *, quita: int = 0, cuenta: int = 1440, sesiones=((DIA, 2),), viejas=(), parte: float = 1.0, **cifras) -> tuple[int, str]:
    async with esquema("daily_session_agg", "ohlcv", "open_interest", "funding_rate", "liquidations") as (c, dsn):
        ini, fin = session_bounds(DIA)
        await m.en_ohlcv(c, BTC, ini + quita * MIN, fin, parte)
        await c.execute("INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close) SELECT t,$1,'5min',.01,.01,.001,"
                        "0.0036589375 FROM generate_series($2::timestamptz,$3::timestamptz - interval '1 s',interval '5 min') t", BTC, ini, fin)
        for dia, version in sesiones:
            await m.nueva(c, BTC, dia, version, **({"futures_ohlcv_minutes": cuenta} if version else {}), **cifras)
        for dia in viejas:
            await m.vieja(c, BTC, dia)
        arnes(tmp_path)
        return await asyncio.to_thread(corre, tmp_path, K81, dsn=dsn)


def test_dos_definiciones_en_la_misma_columna_es_rojo(tmp_path):
    rc, dice = asyncio.run(_caso(tmp_path, viejas=(ULTIMA_SESION_DIA_UTC, ULTIMA_SESION_DIA_UTC - UN_DIA)))
    assert rc == 1 and "junta DOS definiciones: 2 filas del dia UTC -hasta la sesion 2026-06-28" in dice and "no salen" not in dice


@pytest.mark.parametrize("otra", [(ULTIMA_SESION_DIA_UTC + UN_DIA, None), (ULTIMA_SESION_DIA_UTC, 1)], ids=["la_primera_de_ny", "la_rehecha"])
def test_borde_ni_la_primera_de_nueva_york_ni_la_rehecha_son_de_otra_definicion(tmp_path, otra):
    """rc 2: quedan los brazos de liquidaciones, que aqui no tienen con que medir."""
    rc, dice = asyncio.run(_caso(tmp_path, sesiones=(otra, (DIA, 2))))
    assert rc == 2 and "DOS definiciones" not in dice and "tabla cruda liquidations" in dice


@pytest.mark.parametrize(("campo", "valor"), [
    ("price_open", 1.0), ("price_close", 1.0), ("price_high", 1.0), ("price_low", 1.0), ("volume_usd", 1.0), ("cvd_fut_usd", 1e9),
    ("oi_open", 1.0), ("oi_close", 1.0), ("fr_avg", 0.0037)])
def test_una_cifra_que_no_sale_de_lo_guardado_es_roja_y_dice_cual(tmp_path, campo, valor):
    rc, dice = asyncio.run(_caso(tmp_path, **{campo: valor}))
    assert rc == 1 and "1 sesiones con cifras que no salen" in dice
    assert dice.split("las primeras:")[1].split(" · ")[0].strip() == f"2026-09-10/BTC:{campo}"


@pytest.mark.parametrize(("quita", "cuenta", "rojo"), [(10, 1430, True), (10, 1431, False), (72, 1300, True), (73, 1300, False)])
def test_borde_solo_se_juzga_donde_quedan_las_filas_que_la_sesion_conto(tmp_path, quita, cuenta, rojo):
    """Lo que la poda ya se comio no se juzga: con 1430 minutos guardados, una sesion que conto 1431 no se mira; ni con menos del 95 %."""
    rc, dice = asyncio.run(_caso(tmp_path, quita=quita, cuenta=cuenta, volume_usd=1.0))
    assert ("volume_usd" in dice) is rojo and rc == (1 if rojo else 2)


def test_la_sesion_buena_con_las_velas_aun_cortas_sale_hasta_que_se_reparan(tmp_path):
    rc, dice = asyncio.run(_caso(tmp_path, parte=0.95))
    assert rc == 1 and "volume_usd" in dice
