"""CAB-1 · /api/barriers y el texto para la IA: de que lado son los rechazos que se vigilan (PAN1-N4) y de que hora es el precio (OJO9 N21)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.interpretation import price_barrier_read
from app.scalp_logic import price_barriers
from tests.test_tab1_tablero import DIA, HORA, MIN, S, mercado

VIVO = {"volume_multiple_15m": 1.0, "price_move_15m_pct": 0.0, "imbalance_l5": 0.5, "book_status": "ok"}


def _filas(extremo: str, nivel: float, giros: int = 3) -> list[dict]:
    """24 sesiones en torno a 100 y `giros` pivotes en `nivel`, todos por el mismo lado."""
    r = []
    for i in range(24):
        fila = {"session_date": f"s{i:03d}", "price_high": 100.5, "price_low": 99.5, "price_close": 100.0, "volume_usd": 2000.0, "cvd_spot_usd": 1.0}
        if i in (6, 12, 18)[:giros]:
            fila[extremo] = nivel
        r.append(fila)
    return r


@pytest.mark.parametrize(("extremo", "nivel", "precio", "delta", "dice"), [
    # el nivel del que se habla es siempre el mismo: tres maximos en 110, y se mira desde arriba y desde abajo
    ("price_high", 110.0, 110.9, 0.05, "VIGILAR LONG por rechazo (como soporte, 0 de 3 rechazos)"),
    ("price_high", 110.0, 109.1, -0.05, "VIGILAR SHORT por rechazo (como resistencia, 3 de 3 rechazos)"),
    ("price_low", 90.0, 90.7, 0.05, "VIGILAR LONG por rechazo (como soporte, 3 de 3 rechazos)"),
    ("price_low", 90.0, 89.3, -0.05, "VIGILAR SHORT por rechazo (como resistencia, 0 de 3 rechazos)"),
])
def test_la_decision_dice_de_que_lado_son_los_rechazos(extremo, nivel, precio, delta, dice) -> None:
    r = price_barrier_read(_filas(extremo, nivel), [], precio, {**VIVO, "delta_ratio_15m": delta})
    zona = r["nearest_support"] if "LONG" in dice else r["nearest_resistance"]
    assert zona["distance_pct"] <= 1 and zona["score"] >= 50
    assert r["decision"] == dice
    assert r["decision"].startswith("VIGILAR " + ("LONG" if delta > 0 else "SHORT") + " por rechazo")  # y sigue siendo la misma


def test_lo_que_no_es_un_rechazo_no_lleva_cuenta() -> None:
    r = price_barrier_read(_filas("price_high", 110.0), [], 109.1, {**VIVO, "delta_ratio_15m": 0.0})
    assert r["decision"] == "ESPERAR frente a resistencia"
    assert price_barrier_read(_filas("price_high", 110.0), [], 104.0, VIVO)["decision"] == "ESPERAR: precio entre barreras"


async def test_la_ruta_dice_de_que_vela_es_el_precio() -> None:
    async with mercado("ohlcv", "liquidations_realtime", "market_feed_health", "data_gap", "daily_session_agg", "spot_trades_agg",
                       "futures_trades_agg", "orderbook_snapshot") as c:
        ahora = await c.fetchval("SELECT now()")
        hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
        await c.executemany(
            "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,$3,100,$4,$5,100,10,5,1,1)",
            [(hoy - i * paso, S, iv, 101.0 + i % 7, 99.0 - i % 7) for iv, paso in (("daily", DIA), ("4hour", 4 * HORA)) for i in range(1, 150)])
        for hace in (1, 2):
            await c.execute("INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                            " VALUES (date_trunc('minute',$1::timestamptz),$2,'1min',100,100,100,100,1,1,1,1)", ahora - hace * MIN, S)
        r = await price_barriers(c, S)
    assert r["available"] and r["current_price"] == 100
    assert r["warning"].endswith(f"Precio: cierre de la vela de 1 min de las {ahora - timedelta(minutes=1):%H:%M} UTC.")


def test_control_sin_hora_no_se_inventa_ninguna() -> None:
    assert price_barrier_read(_filas("price_high", 110.0), [], 104.0, VIVO)["warning"].endswith("no basta una mecha.")
