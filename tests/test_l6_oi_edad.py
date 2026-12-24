"""L6 · el cambio de OI lleva edad y cota (Z3-09).

``_oi_change_pct`` compara la ultima muestra CERRADA de open_interest (Coinalyze etiqueta el
bucket con su inicio: la de ts T se conoce en T+5m) con la que esta exactamente una ventana
antes. Antes bastaba con ``ago <= cur - ventana``: si faltaba la exacta tomaba una mas vieja y
la rotulaba como cambio de <ventana>, y sin proveedor (12-18, 14 h) comparaba las dos ultimas
que hubiera y lo publicaba como cambio de ahora.

- La actual: ts + OI_CADENCE <= corte y corte - ts <= OI_CADENCE + OI_HOLGURA (15 min).
- La de comparacion: en (cur.ts - ventana - OI_CADENCE, cur.ts - ventana]; arriba incluido,
  abajo excluido (seria la barra anterior: ventana + 5 min con la etiqueta de ventana).
- Si falta cualquiera de las dos: None, y delta_matrix, passive_flow y trend_matrix publican
  oi_change_pct = None (el panel lo pinta N/D o «—»), nunca 0 ni la cifra vieja.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app.scalp_logic import (
    OI_CADENCE,
    OI_HOLGURA,
    _oi_change_pct,
    delta_matrix,
    passive_flow,
    trend_matrix,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SIMBOLO = "BTCUSDT_PERP.A"
CORTE = datetime(2026, 9, 1, 16, 0, tzinfo=UTC)
M = timedelta(minutes=1)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    nombre = f"l6_oi_{uuid.uuid4().hex}"
    c = await asyncpg.connect(_dsn())
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.execute(f'SET search_path TO "{nombre}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(SCHEMA_SQL)
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


async def _oi(c: asyncpg.Connection, *filas: tuple[datetime, float]) -> None:
    await c.executemany(
        "INSERT INTO open_interest(ts, symbol, interval, oi_open, oi_high, oi_low, oi_close) "
        "VALUES ($1, $2, '5min', $3, $3, $3, $3)",
        [(ts, SIMBOLO, valor) for ts, valor in filas],
    )
    await c.executemany(  # PAN-2: con el precio de cada barra, siempre el mismo: el % en monedas es el de antes
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
        "VALUES ($1, $2, '5min', 100, 100, 100, 100, 1, 0.5, 1, 0)",
        [(ts, SIMBOLO) for ts, _ in filas],
    )


def _hm(h: int, m: int, s: int = 0, dia: datetime = CORTE) -> datetime:
    return dia.replace(hour=h, minute=m, second=s)


def test_tope_de_edad_es_cadencia_mas_holgura():
    assert OI_CADENCE.total_seconds() == 300
    assert (OI_CADENCE + OI_HOLGURA).total_seconds() == 900


# (b) AUSENTE ---------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_b_sin_la_muestra_exacta_es_none(conn):
    # El caso de Z3-09: a las 16:00, 15:35=100 y 15:55=110. La base publicaba +10 % «en 5 min».
    await _oi(conn, (_hm(15, 35), 100.0), (_hm(15, 55), 110.0))
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE) is None
    # Con la exacta (15:50) si hay cifra, y es la de 5 min, no la de 20.
    await _oi(conn, (_hm(15, 50), 104.0))
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE) == pytest.approx(110 / 104 * 100 - 100)


@pytest.mark.asyncio
async def test_b_los_tres_llamadores_dicen_sin_dato(conn):
    # 14:00, 15:35 y 15:55: la base sacaba 5m y 15m = +4,76 % (contra 15:35) y 1h = +10 % (14:00).
    await _oi(conn, (_hm(14, 0), 100.0), (_hm(15, 35), 105.0), (_hm(15, 55), 110.0))
    ventanas = [("5m", 300), ("15m", 900), ("1h", 3600)]
    filas = await delta_matrix(conn, SIMBOLO, ventanas, as_of=CORTE)
    assert {f["window"]: f["oi_change_pct"] for f in filas} == {"5m": None, "15m": None, "1h": None}
    pf = await passive_flow(conn, SIMBOLO, CORTE)
    assert {h: x["oi_change_pct"] for h, x in pf["horizons"].items()} == {
        "15m": None, "1h": None, "4h": None, "8h": None,
    }
    tm = await trend_matrix(conn, SIMBOLO, CORTE)
    intradia = {h: tm["timeframes"][h]["oi_change_pct"] for h in ("15m", "1h", "4h", "8h")}
    assert intradia == {"15m": None, "1h": None, "4h": None, "8h": None}

    # Control: con las exactas (15:40 y 14:55) los mismos llamadores publican la cifra.
    await _oi(conn, (_hm(15, 40), 100.0), (_hm(14, 55), 88.0))
    filas = await delta_matrix(conn, SIMBOLO, ventanas, as_of=CORTE)
    por_ventana = {f["window"]: f["oi_change_pct"] for f in filas}
    assert por_ventana["5m"] is None  # sigue faltando 15:50
    assert por_ventana["15m"] == pytest.approx(10.0)
    assert por_ventana["1h"] == pytest.approx(110 / 88 * 100 - 100)
    pf = await passive_flow(conn, SIMBOLO, CORTE)
    assert pf["horizons"]["15m"]["oi_change_pct"] == 10.0
    assert pf["horizons"]["1h"]["oi_change_pct"] == round(110 / 88 * 100 - 100, 3)
    assert pf["horizons"]["4h"]["oi_change_pct"] is None
    tm = await trend_matrix(conn, SIMBOLO, CORTE)
    assert tm["timeframes"]["15m"]["oi_change_pct"] == 10.0
    assert tm["timeframes"]["1h"]["oi_change_pct"] == round(110 / 88 * 100 - 100, 2)


# (c) VIEJA -------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_c_caida_del_proveedor_de_14_horas_es_none(conn):
    # El 12-18 el proveedor callo 14 h: las dos ultimas muestras son contiguas pero de las 01:55.
    dia = datetime(2026, 12, 18, tzinfo=UTC)
    await _oi(conn, (_hm(1, 50, dia=dia), 100.0), (_hm(1, 55, dia=dia), 103.0))
    corte = _hm(16, 0, dia=dia)
    assert await _oi_change_pct(conn, SIMBOLO, 300, corte) is None
    filas = await delta_matrix(conn, SIMBOLO, [("5m", 300)], as_of=corte)
    assert filas[0]["oi_change_pct"] is None
    # La misma pareja, a su hora, si da la cifra: lo que la anula es la edad.
    assert await _oi_change_pct(conn, SIMBOLO, 300, _hm(2, 0, dia=dia)) == pytest.approx(3.0)


# (d) TARDIO ------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_d_oi_con_retraso_dentro_de_la_cota_da_la_cifra(conn):
    # A las 16:09 el bucket de las 16:00 (cerrado a las 16:05) aun no esta escrito: la ultima es
    # 15:55, con 14 min de edad (<= 15). Cambio de 5 min = 15:55 contra 15:50.
    await _oi(conn, (_hm(15, 45), 90.0), (_hm(15, 50), 100.0), (_hm(15, 55), 110.0))
    assert await _oi_change_pct(conn, SIMBOLO, 300, _hm(16, 9)) == pytest.approx(10.0)
    assert await _oi_change_pct(conn, SIMBOLO, 600, _hm(16, 9)) == pytest.approx(110 / 90 * 100 - 100)


# (e) BORDES ------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_e_borde_de_la_referencia(conn):
    # Arriba (cur.ts - ventana) incluido; abajo (cur.ts - ventana - 5 min) excluido.
    await _oi(conn, (_hm(15, 45), 100.0), (_hm(15, 55), 110.0))
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE) is None  # solo 15:45 = 15:55-5m-5m
    assert await _oi_change_pct(conn, SIMBOLO, 600, CORTE) == pytest.approx(10.0)  # 15:45 = 15:55-10m
    # Dentro del intervalo, fuera de la rejilla: 15:46 cae en (15:45, 15:50] y vale.
    await _oi(conn, (_hm(15, 46), 105.0))
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE) == pytest.approx(110 / 105 * 100 - 100)


@pytest.mark.asyncio
async def test_e_borde_de_la_edad(conn):
    await _oi(conn, (_hm(15, 40), 100.0), (_hm(15, 45), 120.0))
    # 15:45 con corte 16:00 tiene 15 min justos: incluido.
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE) == pytest.approx(20.0)
    # Un segundo mas: excluido, y NO cae a la pareja anterior (15:40 tambien es vieja).
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE + timedelta(seconds=1)) is None


# (f) MIRADA ADELANTE -------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_f_ninguna_muestra_posterior_al_corte(conn):
    await _oi(
        conn,
        (_hm(15, 50), 100.0),
        (_hm(15, 55), 110.0),
        (_hm(16, 0), 200.0),  # bucket 16:00-16:05: a las 16:02 aun no ha cerrado
        (_hm(16, 5), 300.0),  # posterior al corte
    )
    assert await _oi_change_pct(conn, SIMBOLO, 300, _hm(16, 2)) == pytest.approx(10.0)
    # El bucket 15:55 cierra justo a las 16:00: con corte 16:00 entra; con 15:59:59, no.
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE) == pytest.approx(10.0)
    assert await _oi_change_pct(conn, SIMBOLO, 300, CORTE - timedelta(seconds=1)) is None
    # Y la referencia tampoco se sale: con ventana 5 min y corte 16:05, 16:00 contra 15:55.
    assert await _oi_change_pct(conn, SIMBOLO, 300, _hm(16, 5)) == pytest.approx(200 / 110 * 100 - 100)
