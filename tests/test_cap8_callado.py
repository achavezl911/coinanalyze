"""CAP-8 (hallazgo 2 de la refutacion) · el mercado callado que completa la fila combinada: su cero necesita la misma prueba que un minuto
rehecho, el minuto de despues entero (CAP4-N11). Con Postgres de verdad y la pasada de verdad de los dos colectores."""

from __future__ import annotations

from datetime import timedelta

import pytest
from base_l61 import base_propia  # noqa: F401
from test_cap4_minuto import A_TIEMPO, FUT, SPOT, M, fila, fut, lee, oye, pool, spot  # noqa: F401

DE = {"futuros": ("futures_trades_agg", FUT, fut, {"binance": "binance_usdm", "bybit": "bybit_linear"}),
      "contado": ("spot_trades_agg", SPOT, spot, {"binance": "binance_spot", "bybit": "bybit_spot"})}
OTRA = {"binance": "bybit", "bybit": "binance"}
MERCADO = pytest.mark.parametrize("que", list(DE))
MIN = timedelta(minutes=1)
CORTO = pytest.mark.parametrize("corto", ["binance", "bybit"])


async def dice_of(p, venue: str, segundos: int, operaciones: int, *, activo="BTC", t=M, definitivo=True) -> None:
    """La fila de orderflow_cobertura, sin celdas ni cinta."""
    await p.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES($1,$2,$3,$4,$5,$6) "
                    "ON CONFLICT(symbol,ts,venue) DO UPDATE SET segundos=EXCLUDED.segundos,operaciones=EXCLUDED.operaciones,"
                    "definitivo=EXCLUDED.definitivo", t, venue, activo, segundos, operaciones, definitivo)


async def escena(p, que: str, corto: str, sigue, cubre=48, otra=True, ops_sigue=9) -> tuple:
    """`corto` tiene un minuto que orderflow puede rehacer. El otro no tiene fila, y orderflow dice que oyo 60 s y que no opero nadie: BTC,
    porque a ETH, por la misma conexion, si se la oyo (`otra`). `sigue` es su minuto de despues, con `ops_sigue` operaciones."""
    tabla, symbol, tarea, venues = DE[que]
    if cubre is not None:
        await fila(p, corto, cubre, tabla=tabla, symbol=symbol)
    await oye(p, venues[corto], sigue=None)
    await dice_of(p, venues[corto], 60, 9, t=M + MIN)
    callado = venues[OTRA[corto]]
    await oye(p, callado, (), sigue=None)
    if sigue is not None:
        await dice_of(p, callado, sigue[0], ops_sigue, t=M + MIN, definitivo=sigue[1])
    await p.execute("DELETE FROM orderflow_cobertura WHERE symbol = 'ETH' AND venue = $1", callado)
    if otra:
        await dice_of(p, callado, 60, 5, activo="ETH")
    return tabla, tarea()


@CORTO
@MERCADO
@pytest.mark.parametrize("sigue", [(15, True), (59, True), (60, False), None], ids=["15-s", "59-s", "sin-cerrar", "sin-fila"])
async def test_el_callado_con_el_minuto_de_despues_cortado_no_completa_la_combinada(pool, que, corto, sigue):  # noqa: F811
    tabla, tarea = await escena(pool, que, corto, sigue)
    assert await tarea.pasada(pool, None, A_TIEMPO) == 1  # el corto si se rehace: el lo tiene probado
    r = await lee(pool, tabla)
    assert r[corto]["covered_seconds"] == 60 and OTRA[corto] not in r
    assert "combined" not in r, dict(r["combined"])


@CORTO
@MERCADO
@pytest.mark.parametrize("cubre", [48, None], ids=["fila-corta", "sin-fila"])
async def test_con_el_minuto_de_despues_entero_si(pool, que, corto, cubre):  # noqa: F811
    tabla, tarea = await escena(pool, que, corto, (60, True), cubre)
    assert await tarea.pasada(pool, None, A_TIEMPO) == 1
    r = await lee(pool, tabla)
    assert set(r) == {corto, "combined"} and r["combined"]["covered_seconds"] == 60
    assert r["combined"]["buy_vol_usd"] == r[corto]["buy_vol_usd"]


@MERCADO
async def test_cuando_el_de_despues_se_cierra_entero_la_combinada_nace_en_otra_pasada(pool, que):  # noqa: F811
    """Lo que no se probaba se prueba mas tarde: el minuto no se queda para siempre sin su total."""
    tabla, tarea = await escena(pool, que, "binance", None)
    assert await tarea.pasada(pool, None, A_TIEMPO) == 1
    venue = DE[que][3]["bybit"]
    await dice_of(pool, venue, 60, 3, t=M + MIN)
    await tarea.pasada(pool, None, A_TIEMPO + timedelta(minutes=1))
    assert (await lee(pool, tabla))["combined"]["covered_seconds"] == 60


# ------------------------------------------------------------------------------------- el 60 de una conexion muda: Bybit, 2026-12-03 21:22Z
@CORTO
@MERCADO
async def test_un_cero_de_toda_la_bolsa_no_es_silencio(pool, que, corto):  # noqa: F811
    """A las 21:23Z orderflow decia 60 s y cero operaciones de BTC, ETH y SOL en Bybit; habia 65.397 solo de BTC. Si no se oyo a nadie, no se
    sabe si callaban, aunque el minuto de despues venga entero."""
    tabla, tarea = await escena(pool, que, corto, (60, True), otra=False)
    assert await tarea.pasada(pool, None, A_TIEMPO) == 1
    assert "combined" not in await lee(pool, tabla)


@CORTO
@MERCADO
async def test_el_minuto_de_despues_con_cero_operaciones_no_prueba_nada(pool, que, corto):  # noqa: F811
    """A las 21:22Z decia 60 s y tenia 12.214 de 42.384 operaciones. El de despues decia tambien 60 s, y cero: la conexion ya estaba muda."""
    tabla, symbol, tarea, venues = DE[que]
    await fila(pool, corto, 19, tabla=tabla, symbol=symbol)
    await oye(pool, venues[corto], sigue=None)
    await dice_of(pool, venues[corto], 60, 0, t=M + MIN)
    await dice_of(pool, venues[corto], 37, 9, t=M + 2 * MIN)
    antes = await lee(pool, tabla)
    assert await tarea().pasada(pool, None, A_TIEMPO) == 0 and await lee(pool, tabla) == antes


@CORTO
@MERCADO
async def test_la_bolsa_sin_fila_que_si_opero_no_es_un_callado(pool, que, corto):  # noqa: F811
    """orderflow le oyo 9 operaciones y sus celdas no las traen: ese minuto no se puede rehacer. Darla por callada escribiria 60 s sin su volumen."""
    tabla, tarea = await escena(pool, que, corto, (60, True))
    await dice_of(pool, DE[que][3][OTRA[corto]], 60, 9)
    assert await tarea.pasada(pool, None, A_TIEMPO) == 1
    r = await lee(pool, tabla)
    assert set(r) == {corto} and r[corto]["covered_seconds"] == 60
