"""OJO-8 · 03: derivados en vivo guarda y sirve como de ahora un OI de hace media hora.

app/derivados.py promete «nunca un OI viejo junto a una marca nueva» y que VIEJO_S/HUECO_S cuentan un dato que deja de llegar; pero la hora
propia del OI (openInterest.time) se tira: binance() se queda con la mas reciente de las dos y nadie mira la otra."""

from __future__ import annotations

import time
from decimal import Decimal

import httpx
import pytest
from ojo8_util import Base
from test_derivados_vivo import GRABADO

from app import derivados as d
from app import derivados_lectura as dl

RETRASO_S = 1800


@pytest.mark.parametrize("parado", [False, True], ids=["control", "el_oi_se_para_hace_media_hora"])
async def test_un_oi_de_hace_media_hora_no_es_una_muestra_nueva(parado):
    t0 = float(int(time.time()) // 5 * 5 - RETRASO_S - 60)
    reloj = {"t": t0}

    def servidor(req: httpx.Request) -> httpx.Response:
        par, k = req.url.params["symbol"], int(reloj["t"] - t0)
        prima = GRABADO["binance"][par.removesuffix("USDT")]["premiumIndex"]
        if req.url.path.endswith("openInterest"):  # la forma real; con `parado`, el motor deja de actualizar su dato y sigue contestando
            v = 0 if parado else k
            return httpx.Response(200, json={"symbol": par, "openInterest": str(80000 + v), "time": int((t0 + v) * 1000) - 5000})
        return httpx.Response(200, json={**prima, "markPrice": str(Decimal(prima["markPrice"]) + k), "time": int(reloj["t"] * 1000)})

    async with Base() as base, httpx.AsyncClient(transport=httpx.MockTransport(servidor)) as cliente:
        col = d.Colector(cliente, t0)
        for s in range(0, RETRASO_S + 1, 10):
            reloj["t"] = t0 + s
            await col.sondea("binance_usdm", reloj=lambda: reloj["t"])
            for a in d.ACTIVOS:  # Bybit aqui no cuenta
                col.series.pop(("bybit_linear", a), None)
            col.corte(reloj["t"] + 0.5)
        pool = await base.pool()
        await d.escribe(pool, None, col)
        huecos = await base.conn.fetchval("SELECT count(*) FROM data_gap")
        filas = await base.conn.fetch("SELECT ts, oi_base FROM derivados_vivo WHERE symbol = 'BTC' ORDER BY ts")
        ultima = dl.venue((await base.conn.fetch(dl.ULTIMO_SQL.replace("now()", "to_timestamp($3)"), "BTC", ["binance_usdm"],
                                                 reloj["t"] + 1))[0])
        await pool.close()
    edad_oi = reloj["t"] - (t0 + (0 if parado else RETRASO_S) - 5)
    assert edad_oi <= 60 or huecos or ultima["estado"] != "ok", (
        f"el OI tiene {edad_oi:.0f} s; la ruta dice estado={ultima['estado']} edad_s={ultima['edad_s']} oi={ultima['oi_base']}; filas nuevas con "
        f"el mismo OI: {len(filas)}; huecos declarados: {huecos}; latido {col.estados(reloj['t'])[('binance_usdm', 'BTC')]}")
