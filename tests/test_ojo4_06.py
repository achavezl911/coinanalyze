"""Hallazgo 6: el desvio (z) del flujo neto compara lo medio oido de hoy con dias enteros."""

import pytest
from base_ojo4 import DIA, HORA, MIN, mercado, minuto

from app.flujo_neto import neto
from app.orderflow import VENUES_CELDA, VENUES_SPOT

TABLAS = ("orderflow_minuto", "orderflow_minuto_hecha", "data_gap")
PERP = [v for v in VENUES_CELDA if v not in VENUES_SPOT]


async def _siembra(c, hoy):
    """Doce dias con las nueve bolsas y la misma hora de hoy solo con las de `hoy`. Cada bolsa compra 1.000 USD netos por minuto, siempre
    (y un poco mas o menos segun el dia)."""
    hora = minuto().replace(minute=0) - HORA
    filas = []
    for d in range(13):
        for venue in (hoy if d == 0 else VENUES_CELDA):
            neto_usd = 1000 + (20 if d % 2 else -20) * (d > 0)
            filas += [(hora - d * DIA + m * MIN, venue, 5000 + neto_usd) for m in range(60)]
        await c.execute("INSERT INTO orderflow_minuto_hecha (ts,symbol,filas) VALUES ($1,'BTC',$2)", hora - d * DIA, 540)
    await c.executemany(
        "INSERT INTO orderflow_minuto (ts,venue,symbol,compra_usd,venta_usd,compra_base,venta_base,compras,ventas,compra_grande_usd,"
        "venta_grande_usd,compras_grandes,ventas_grandes) VALUES ($1,$2,'BTC',$3,5000,1,1,1,1,0,0,0,0)", filas)


@pytest.mark.asyncio
async def test_con_tres_de_cinco_bolsas_de_futuros_no_hay_desvio():
    async with mercado(*TABLAS) as c:
        await _siembra(c, PERP[2:])
        r = (await neto(c, symbol="BTC", rango="1h", desde=None))["rangos"]["1h"]
    f = r["futuros"]
    assert r["cobertura"]["minutos_venue_con_dato"] == 180 and r["cobertura"]["minutos_venue_esperados"] == 540
    assert f["desvio_z"] is None, {k: f[k] for k in ("neto_usd", "previo_neto_usd", "desvio_z", "n_previos", "motivo")}


@pytest.mark.asyncio
async def test_control_con_las_nueve_el_desvio_es_normal():
    async with mercado(*TABLAS) as c:
        await _siembra(c, VENUES_CELDA)
        f = (await neto(c, symbol="BTC", rango="1h", desde=None))["rangos"]["1h"]["futuros"]
    assert abs(f["desvio_z"]) < 1.1 and f["n_previos"] == 12


