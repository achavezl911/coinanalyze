"""L15-T · la nota de cobertura de /api/daily dice, pata por pata, lo que hace compute_session.

La nota decia que toda pata pide el 95 % de sus muestras; desde L15 el flujo de dos mercados se cuenta en segundos
escuchados. Aqui cada trozo de la nota va atado al borde medido de su pata, en su unidad.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_l15_cierre_firme_postgres import H24, MIN, SYMBOL, WS, _fut2v, _spot, _velas, conn  # noqa: F401

from app import daily_agg as d
from app.rutas import comun


async def _nota() -> str:
    async def sin_filas(*_a):
        return []

    return (await comun.daily_data(SimpleNamespace(fetch=sin_filas), SYMBOL, 60))["coverage_note"]


async def _fila(c) -> dict:
    await d.compute_session(c, SYMBOL, WS, H24)
    return dict(await c.fetchrow("SELECT * FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", SYMBOL, H24))


async def _cinco_min(c, tabla: str, desde: int, n: int) -> None:
    await c.execute(
        f"INSERT INTO {tabla} SELECT $1::timestamptz + i * interval '5 minutes',$2,'5min',1,1,1,1"  # noqa: S608
        " FROM generate_series($3::int,$4::int) i", d.session_bounds(H24)[0], SYMBOL, desde, desde + n - 1)


async def _velas_justas(c, falta: int) -> None:
    inicio = d.session_bounds(H24)[0]
    await _velas(c, inicio, inicio + (1368 - falta) * MIN, 100)


async def _segundos(c, siembra, falta: int) -> None:
    # las 1440 filas estan siempre: lo unico que cambia es un segundo escuchado
    inicio = d.session_bounds(H24)[0]
    await siembra(c, inicio, 0, 1439, 57)
    await siembra(c, inicio, 1439, 1, 57 - falta)


PATAS = {
    "precio, volumen y cvd_fut_usd: el 95 % de las velas de 1 min": (
        _velas_justas, ("price_close", "volume_usd", "cvd_fut_usd")),
    "cvd_spot_usd e inst_delta_usd: el 95 % de los segundos de la sesion escuchados": (
        lambda c, falta: _segundos(c, _spot, falta), ("cvd_spot_usd", "inst_delta_usd")),
    "cvd_fut_2v_usd: igual, en segundos": (lambda c, falta: _segundos(c, _fut2v, falta), ("cvd_fut_2v_usd",)),
    "OI: el 95 % de sus muestras de 5 min": (
        lambda c, falta: _cinco_min(c, "open_interest", 0, 274 - falta), ("oi_open", "oi_close")),
    "funding: el 95 % de sus muestras de 5 min": (
        lambda c, falta: _cinco_min(c, "funding_rate", 0, 274 - falta), ("fr_avg",)),
}


@pytest.mark.parametrize("trozo", PATAS)
@pytest.mark.parametrize("falta", [0, 1])
async def test_cada_trozo_de_la_nota_es_el_borde_de_su_pata(conn, trozo, falta):  # noqa: F811
    assert trozo in await _nota()
    siembra, columnas = PATAS[trozo]
    await siembra(conn, falta)
    # sin nada mas sembrado, con un punto de menos no hay cifra (274 de 288 es el primer entero >= 95 %)
    if columnas[0].startswith(("cvd_spot", "cvd_fut_2v")):
        n = await conn.fetchval("SELECT (SELECT count(*) FROM spot_trades_agg) + (SELECT count(*) FROM futures_trades_agg)")
        assert n == 1440
    fila = await _fila(conn)
    assert [fila[c] is None for c in columnas] == [bool(falta)] * len(columnas), fila


async def test_las_liquidaciones_no_van_por_porcentaje(conn):  # noqa: F811
    nota = await _nota()
    assert "liquidaciones: no van por porcentaje" in nota
    await _velas_justas(conn, 0)
    await conn.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) SELECT $1::timestamptz +"
                       " i * interval '5 minutes',$2,'5min',1,1 FROM generate_series(0,287) i",
                       d.session_bounds(H24)[0], SYMBOL)
    fila = await _fila(conn)  # las 288 muestras estan y ningun barrido certifica la ventana
    assert (fila["long_liq_usd"], fila["liquidation_coverage_version"]) == (None, None)


async def test_la_nota_ya_no_dice_que_toda_pata_cuenta_muestras():
    nota = await _nota()
    assert "cada pata densa se publica solo con >=95% de sus muestras" not in nota
    assert nota.startswith("session_coverage_version=NULL significa legacy/unverified.")
    assert "NULL no significa cero" in nota


async def test_la_nota_dice_que_es_cada_version_del_certificado_de_liquidaciones():
    nota = await _nota()
    assert "liquidation_coverage_version=2: suma reconstruida despues con nuestra serie de 5 min, sin ese certificado" in nota
    assert "liquidation_coverage_version=1: el historico publicado cubre la sesion entera" in nota
    assert "liquidation_coverage_version=NULL significa que una suma" in nota and "NULL no significa cero" in nota
