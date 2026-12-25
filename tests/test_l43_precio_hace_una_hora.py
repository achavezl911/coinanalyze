"""L43 (Z2-04): «hace 1 h» es el cierre de la vela que ACABA en el corte - 1 h.

`ts` es el inicio de la vela. Con el corte a las 12:00, `price` es el cierre de la de 11:59 (acaba a las 12:00) y la
referencia tiene que ser el de la de 10:59 (acaba a las 11:00); la de 11:00 cierra a las 11:01, un minuto despues.
Si falta la de 10:59 vale una de hasta 5 minutos antes; fuera de eso no hay referencia (None).
Las «ultimas filas» del OI de la misma consulta ya lo hacian bien (`ts <` corte): se fija con un control.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app.metrics import compute_snapshot

PERP = "BTCUSDT_PERP.A"
T = datetime(2026, 1, 1, 12, tzinfo=UTC)
MINUTO = timedelta(minutes=1)


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn)
    tx = conn.transaction()
    await tx.start()
    try:
        yield conn
    finally:
        await tx.rollback()
        await conn.close()


async def _velas(conn, cierres: dict[int, float]) -> None:
    """cierres: {minutos antes de T en que EMPIEZA la vela: su cierre}."""
    await conn.executemany(
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
        " VALUES ($1, $2, '1min', $3, $3, $3, $3, 1, 1, 1, 1)",
        [(T - i * MINUTO, PERP, cierre) for i, cierre in cierres.items()],
    )


async def _dir(conn, corte: datetime = T) -> object:
    foto = await compute_snapshot(conn, PERP, "BTC", T + timedelta(seconds=40), price_cutoff=corte, metrics_cutoff=T)
    assert foto["price"] == 100.0
    return foto["price_dir_1h"]


async def test_regresion_z2_04_sesenta_y_una_velas(base):
    await _velas(base, {i: {61: 99.0, 60: 101.0}.get(i, 100.0) for i in range(1, 62)})
    # Cierre a las 11:00 = 99 -> sube. La base comparaba con 101, el cierre de las 11:01 -> baja.
    assert await _dir(base) == 1


async def test_corte_con_segundos_la_vela_tiene_que_haber_acabado(base):
    # Corte 12:00:30: «hace 1 h» es 11:00:30. La de 10:59 acabo a las 11:00; la de 11:00 aun no habia acabado.
    await _velas(base, {61: 99.0, 60: 101.0, 1: 100.0})
    assert await _dir(base, T + timedelta(seconds=30)) == 1


@pytest.mark.parametrize("inicio", [62, 63, 64, 65])
async def test_falta_la_vela_de_las_10_59_vale_una_de_hasta_cinco_minutos_antes(base, inicio):
    # La de 60 (101) esta y no vale: con ella saldria -1.
    await _velas(base, {inicio: 99.0, 60: 101.0, 1: 100.0})
    assert await _dir(base) == 1


async def test_de_las_que_caben_en_la_tolerancia_gana_la_ultima(base):
    await _velas(base, {64: 101.0, 62: 99.0, 60: 101.0, 1: 100.0})
    assert await _dir(base) == 1


@pytest.mark.parametrize("cierres", [{}, {66: 99.0}, {60: 99.0}, {66: 99.0, 60: 99.0, 59: 99.0}])
async def test_nada_en_la_tolerancia_no_hay_direccion(base, cierres):
    await _velas(base, {**cierres, 1: 100.0})
    assert await _dir(base) is None


async def test_control_oi_actual_y_de_hace_24_h_ya_son_cubetas_acabadas(base):
    """`ts < corte` deja fuera la cubeta que EMPIEZA en el corte: la de 24 h antes acaba justo en corte - 24 h."""
    dia = timedelta(hours=24)
    for tabla in ("open_interest", "oi_bybit"):
        await base.executemany(
            f"INSERT INTO {tabla}(ts, symbol, interval, oi_open, oi_high, oi_low, oi_close)"
            " VALUES ($1, $2, '5min', $3, $3, $3, $3)",
            [(T - 5 * MINUTO, PERP, 110.0), (T, PERP, 999.0), (T - dia - 5 * MINUTO, PERP, 100.0), (T - dia, PERP, 888.0)],
        )
    await base.executemany(  # PAN-2: con el precio de cada barra, el mismo en las dos
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
        " VALUES ($1, $2, '5min', 100, 100, 100, 100, 1, 0.5, 1, 1)", [(T - 5 * MINUTO, PERP), (T - dia - 5 * MINUTO, PERP)])
    foto = await compute_snapshot(base, PERP, "BTC", T + timedelta(seconds=40), price_cutoff=T, metrics_cutoff=T)
    assert (foto["oi"], foto["oi_bybit"]) == (110.0, 110.0)
    assert foto["oi_chg_24h_pct"] == pytest.approx(10.0)
