"""CAP-5 · el minuto en que entra la version nueva: sus filas de 5 s llevan ejecuciones sueltas y luego operaciones juntas, y su total solo las de un
proceso. app/flujo_ventana.py (CAP-3) decide entre las filas y el total comparando esas cuentas: ninguna ventana puede salir entera sin estarlo, ni
quedarse sin dato cuando orderflow si oyo el minuto. En los dos sentidos: la version nueva que entra y la que se vuelve atras."""

from __future__ import annotations

import random
from datetime import timedelta

import pytest
from base_l61 import base_propia  # noqa: F401
from test_cap4_minuto import FUT, TABLAS, M, fut, oye, pool  # noqa: F401

from app import scalp_collector as sc
from app import scalp_logic as sl

MINUTOS, CORTE = 12, 6  # el despliegue cae en el minuto 6


async def _escribe(p, tabla: str, filas: list, tiempo_real: bool, cubre: dict | None = None) -> None:
    async with p.acquire() as c:
        for t, bolsa, compra, venta, n in filas:
            if tiempo_real:
                b = sc.TradeBucket()
                b.buy_vol_usd, b.sell_vol_usd, b.trade_count, b.last_px, b.last_event_ms = compra, venta, n, 1.0, int((t.timestamp() + 4) * 1000)
                await sc._write_trade_rows(c, tabla, [((FUT, bolsa, int(t.timestamp())), b)], realtime=True)
            else:
                await c.execute("INSERT INTO futures_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,"
                                "large_sell_usd,trade_count,covered_seconds) VALUES($1,$2,$3,1,'1min',$4,$5,0,0,$6,$7)", t, FUT, bolsa, compra, venta, n, cubre[bolsa, t])
        claves = [((FUT, "binance", int(t.timestamp())), None) for t in {f[0] for f in filas}]
        await (sc._write_combined_realtime if tiempo_real else sc._write_combined_minute)(c, claves)


async def _mira(p, semilla: int, orderflow_entero: bool, sueltas: str) -> dict:
    """{(corte, segundos): lo que dice la ventana}. `sueltas`: quien cuenta ejecuciones, «antes», «despues» o «nadie»."""
    await p.execute(f"TRUNCATE {TABLAS}")
    az = random.Random(semilla)
    para = CORTE * 60 + az.uniform(4, 40)
    vuelve = para + az.uniform(6, 19)  # lo que tarda el proceso nuevo en oir la primera
    ops = [(az.uniform(0, MINUTOS * 60), bolsa, float(az.randrange(100, 90_000)), az.random() < .5, az.randrange(2, 7) if bolsa == "binance" else 1)
           for bolsa in ("binance", "bybit") for _ in range(MINUTOS * 60 * 2)]
    oidas = [o for o in ops if not para < o[0] < vuelve]

    def suma(quienes, paso):
        out: dict = {}
        for t, bolsa, usd, compra, partes in quienes:
            f = out.setdefault((t > para, int(t // paso) * paso, bolsa), [0.0, 0.0, 0])
            f[0 if compra else 1] += usd
            f[2] += partes if sueltas == ("antes" if t < para else "despues") else 1
        return [(M + timedelta(seconds=k), bolsa, *f) for (_, k, bolsa), f in sorted(out.items())]

    # si los dos procesos tocaron la misma ventana de 5 s, decide la regla del conflicto del colector
    await _escribe(p, "futures_trades_realtime", suma(oidas, 5), True)
    cubre = {(b, M + timedelta(minutes=i)): 60 for b in ("binance", "bybit") for i in range(MINUTOS)}
    cubre |= {(b, M + timedelta(minutes=CORTE)): max(0, int((CORTE + 1) * 60 - vuelve)) for b in ("binance", "bybit")}
    # el minuto en curso al parar no lo escribe quien se va (drenar_minutos): su total es solo del que entra
    await _escribe(p, "futures_trades_agg", suma([o for o in oidas if not CORTE * 60 <= o[0] <= para], 60), False, cubre)
    if orderflow_entero:
        for venue, bolsa in (("binance_usdm", "binance"), ("bybit_linear", "bybit")):
            de = [(o[3], o[2]) for o in ops if o[1] == bolsa and CORTE * 60 <= o[0] < CORTE * 60 + 60]
            await oye(p, venue, de, t=M + timedelta(minutes=CORTE))
        assert await fut().pasada(p, None, M + timedelta(minutes=CORTE, seconds=190)) == 2
    out, enteras = {}, 0
    async with p.acquire() as c:
        for corte in range((CORTE - 1) * 60, MINUTOS * 60, 5):
            for segundos in (60, 180, 300):
                f = await sl._realtime_flow(c, "futures_trades_realtime", FUT, segundos, M + timedelta(seconds=corte))
                verdad = sum(o[2] for o in ops if corte - segundos <= o[0] < corte)
                out[corte, segundos] = (f["complete"], f["volume"], f["delta"], f["coverage_reason"])
                # antes de que haya total es CAP3-N1, y no es de las cuentas; y con agg_minutes_short dice que perdona segundos (V-12)
                if corte >= (CORTE + 1) * 60 and f["complete"] and f["coverage_reason"] is None:
                    enteras += corte - segundos <= para  # lleva dentro el hueco
                    assert f["volume"] == pytest.approx(verdad, rel=1e-9), (corte, segundos, f)
    assert bool(enteras) == orderflow_entero
    return out


@pytest.mark.parametrize("orderflow_entero", [True, False])
@pytest.mark.parametrize("semilla", range(3))
async def test_ninguna_ventana_cambia_porque_el_despliegue_cambie_la_cuenta(pool, semilla, orderflow_entero):  # noqa: F811
    nadie = await _mira(pool, semilla, orderflow_entero, "nadie")
    assert {x[0] for x in nadie.values()} == {True, False}
    for sueltas in ("antes", "despues"):
        assert await _mira(pool, semilla, orderflow_entero, sueltas) == nadie
