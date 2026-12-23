"""Z3-16 y Z4-07: cada visita a una zona se clasifica con lo que habia CERRADO al final de su ultima vela de 4 h: sus
sesiones, la mediana de flujo, la de volumen por vela, la escala de esfuerzo y la muestra de funding. Lo posterior, sea
lo que sea, no la cambia."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import DIA, HORA, SEG, S, de_la_definicion_de_hoy, mercado, vela

from app.scalp_logic import zone_analysis

TABLAS = ("ohlcv", "daily_session_agg", "spot_trades_agg", "futures_trades_agg", "liquidations", "open_interest", "funding_rate")
VELA = 4 * HORA


async def sesion(c, dia, cvd: float, funding: float | None = 0.01, oi: float = 1e9) -> None:
    await c.execute(
        "INSERT INTO daily_session_agg (session_date, symbol, cvd_spot_usd, fr_avg, oi_close) VALUES ($1,$2,$3,$4,$5)"
        " ON CONFLICT (symbol, session_date) DO UPDATE SET cvd_spot_usd = EXCLUDED.cvd_spot_usd, fr_avg = EXCLUDED.fr_avg,"
        " oi_close = EXCLUDED.oi_close", dia, S, cvd, funding, oi)
    await de_la_definicion_de_hoy(c)


async def zona(c, hasta):
    return (await zone_analysis(c, S, 99, 101, hasta=hasta))["visits"]


async def _visita(c, desde: datetime, velas: int, volumen: float = 50) -> datetime:
    for i in range(velas):
        await vela(c, desde + i * VELA, 100, volumen + 2 * (i % 2), "4hour", compra=volumen * 0.6)
    # la vela en curso, fuera de la zona: sin ella la ultima seria la guardada por una pasada de antes de su cierre (L39-P)
    await vela(c, desde + velas * VELA, 200, 1, "4hour")
    return desde + velas * VELA


# (primera vela, velas): acaba a las 12:00Z, antes de las 09:30 de Nueva York, o a las 16:00Z, despues
@pytest.mark.parametrize("dia", [pytest.param(datetime(2026, 1, 12, tzinfo=UTC), id="invierno"),
                                 pytest.param(datetime(2026, 7, 13, tzinfo=UTC), id="verano")])
def test_la_sesion_del_ultimo_dia_cuenta_solo_si_habia_cerrado(dia):
    ultimo = dia + 2 * DIA

    async def caso(fin_h: int):
        async with mercado(*TABLAS) as c:
            fin = await _visita(c, dia, 12 + fin_h // 4)
            assert fin == ultimo + fin_h * HORA
            for d in range(-40, 2):
                await sesion(c, (dia + d * DIA).date(), 100 + d % 5, 0.01 + 0.001 * (d % 4))
            sin = await zona(c, ultimo + 30 * DIA)
            await sesion(c, ultimo.date(), -900_000, 0.9, 5e9)
            return sin, await zona(c, ultimo + 30 * DIA), await zona(c, fin), await zona(c, fin + SEG), await zona(c, fin - SEG)

    sin, con, justo, un_s, menos = asyncio.run(caso(12))
    assert con == sin == justo == un_s  # a las 12:00Z la sesion de ese dia sigue abierta
    assert menos != justo  # 1 s antes del cierre, la ultima vela de 4 h no esta
    sin, con, justo, un_s, _ = asyncio.run(caso(16))
    assert con != sin  # a las 16:00Z ya habia cerrado: es de la visita
    assert con == justo == un_s


def test_lo_posterior_no_mueve_ninguna_visita_pasada():
    """Tres visitas con semanas de por medio: cada una dice lo mismo preguntada al acabar que meses despues, llegue lo
    posterior en orden, repetido o al reves."""
    inicio = datetime(2026, 5, 4, tzinfo=UTC)
    comienzos = [inicio + k * 30 * DIA for k in range(3)]

    async def caso(orden: int):
        async with mercado(*TABLAS) as c:
            async def tramo(k: int) -> datetime:
                fin = await _visita(c, comienzos[k], 12 + 3 * k, 50 * 7 ** k)
                dias = [comienzos[k].date() + timedelta(days=d) for d in range(-26 if k else -60, 1 + (12 + 3 * k) // 6)]
                for d in dias[::orden]:
                    for _ in range(2):
                        await sesion(c, d, (-5) ** k * 1000.0 * (1 + d.day % 3), 0.01 * 4 ** k * (1 + d.day % 5), 1e9 * (k + 1))
                return fin

            al_acabar = []
            for k in range(3):
                fin = await tramo(k)
                al_acabar.append((await zona(c, fin))[-1])
            return al_acabar, await zona(c, inicio + 200 * DIA)

    al_acabar, luego = asyncio.run(caso(1))
    assert len(luego) == 3 and al_acabar == luego
    assert asyncio.run(caso(-1)) == (al_acabar, luego)
    assert len({v["score"] for v in luego}) > 1


def test_sin_sesiones_cerradas_no_hay_flujo_ni_funding():
    """Ausente: con todas sus sesiones posteriores al fin, la visita dice que no tiene dato; no un 0 ni una direccion."""
    dia = datetime(2026, 7, 13, tzinfo=UTC)

    async def caso():
        async with mercado(*TABLAS) as c:
            fin = await _visita(c, dia, 15)  # acaba el 15 a las 12:00Z
            vacia = await zona(c, fin)
            for d in range(2, 42):
                await sesion(c, (dia + d * DIA).date(), -1e9, 0.5)
            return vacia, await zona(c, dia + 60 * DIA)

    vacia, luego = asyncio.run(caso())
    assert luego == vacia
    m = vacia[0]["measurements"]
    assert m["cvd_spot_usd"] is None and m["funding_medio"] is None and m["funding_percentil"] is None
