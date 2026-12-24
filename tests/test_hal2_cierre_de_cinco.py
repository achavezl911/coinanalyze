"""HAL-2 · SLB-N1: en los segundos que tarda en llegar el ultimo minuto de una vela de 5 min, `cross_asset` sirve el cierre
anterior y dice su hora, en vez de quedarse sin dato. Contra Postgres, con las velas llegando como en produccion."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sla_base import CORTE, MIN, SEG, mercado

from app.config import WS_SYMBOL_MAP
from app.scalp_logic import cross_asset

BASE = next(s for s in WS_SYMBOL_MAP if s.startswith("BTC"))
OTRO = next(s for s in WS_SYMBOL_MAP if s.startswith("ETH"))
TERCERO = next(s for s in WS_SYMBOL_MAP if s not in (BASE, OTRO))
NOTA = "si a la ventana le falta alguna, su valor es null"


async def _velas(c, desde, hasta, simbolos=tuple(WS_SYMBOL_MAP), sube=0.0) -> None:
    """Velas de 1 min de `desde` (dentro) a `hasta` (fuera): cada activo a su paso."""
    filas, ts = [], desde
    while ts < hasta:
        i = int((ts - CORTE) / MIN)
        filas += [(ts, s, 100.0 + (i * (7 + k) % 13) * 0.1 + (sube if s == OTRO else 0)) for k, s in enumerate(simbolos)]
        ts += MIN
    await c.executemany("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
                        "VALUES($1,$2,'1min',$3,$3,$3,$3,1,1,1,1)", filas)


def _cifras(r: dict) -> dict:
    return {k: r[k] for k in ("correlation", "beta_vs_base", "relative_strength_vs_base_pct")}


@pytest.mark.parametrize("tarda", [{BASE}, {OTRO}, set(WS_SYMBOL_MAP)], ids=["btc", "el propio", "los tres"])
async def test_mientras_llega_el_ultimo_minuto_va_el_cierre_anterior_con_su_hora(tarda):
    async with mercado() as c:
        await _velas(c, CORTE - timedelta(hours=25), CORTE - MIN)
        anterior = await cross_asset(c, OTRO, CORTE - SEG)  # el de las 15:55, visto un segundo antes de cerrar la de las 16:00
        assert None not in anterior["relative_strength_vs_base_pct"].values() and anterior["note"].endswith(NOTA)
        await _velas(c, CORTE - MIN, CORTE, tuple(s for s in WS_SYMBOL_MAP if s not in tarda), sube=9)
        for seg in (0, 1, 6, 59.999):
            r = await cross_asset(c, OTRO, CORTE + timedelta(seconds=seg))
            assert _cifras(r) == _cifras(anterior), seg
            assert r["note"].endswith(". La de 16:00Z esta llegando: cifras al cierre de 15:55Z") and r.keys() == anterior.keys()
        # pasado el minuto no esta llegando: falta, y se dice como siempre
        r = await cross_asset(c, OTRO, CORTE + MIN)
        assert set(r["relative_strength_vs_base_pct"].values()) == {None} and r["note"] == anterior["note"]
        # y en cuanto llega, tarde o no, cuenta
        await _velas(c, CORTE - MIN, CORTE, tuple(s for s in WS_SYMBOL_MAP if s in tarda), sube=9)
        for seg in (6, 60):
            r = await cross_asset(c, OTRO, CORTE + timedelta(seconds=seg))
            assert r["relative_strength_vs_base_pct"]["1h"] > anterior["relative_strength_vs_base_pct"]["1h"] + 5
            assert r["note"] == anterior["note"]


async def test_el_minuto_abierto_no_entra_y_un_hueco_de_antes_sigue_siendo_null():
    async with mercado() as c:
        await _velas(c, CORTE - timedelta(hours=25), CORTE - MIN)
        limpio = await cross_asset(c, OTRO, CORTE + 6 * SEG)
        await _velas(c, CORTE, CORTE + MIN, sube=900)  # la vela que se esta formando
        assert await cross_asset(c, OTRO, CORTE + 6 * SEG) == limpio
        await c.execute("DELETE FROM ohlcv WHERE symbol=$1 AND ts=$2", BASE, CORTE - 6 * MIN)  # y la anterior tampoco cerro
        r = await cross_asset(c, OTRO, CORTE + 6 * SEG)
        assert set(r["relative_strength_vs_base_pct"].values()) == {None}
        await c.execute("DELETE FROM ohlcv WHERE symbol=$1", TERCERO)
        assert (await cross_asset(c, OTRO, CORTE + 6 * SEG))["available"] is False
