"""LEC-1 · REV2-N4: el flujo de cinco sesiones se lee contra el retorno de BTC en esas mismas sesiones, de cierre a cierre de la bolsa. PostgreSQL
de verdad."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from slc_base import mercado, vela

from app import external_macro as em

TABLAS = ("external_macro_observation", "macro_event", "daily_session_agg", "ohlcv")
SIN_MEDIR = "el precio de BTC en cinco sesiones no está medido"
CLAVES = ("btc_return_same_sessions_pct", "btc_return_same_sessions_from", "btc_return_same_sessions_to")


def _sesiones(n: int) -> list[date]:
    """Las n ultimas sesiones de bolsa anteriores a hoy, la mas vieja primero."""
    dia, dias = datetime.now(UTC).date() - timedelta(days=1), []
    while len(dias) < n:
        if em.es_sesion_de_bolsa(dia):
            dias.append(dia)
        dia -= timedelta(days=1)
    return dias[::-1]


def _cierre(dia: date) -> datetime:
    """A mano y sin la funcion que se prueba: las 16:00 de Nueva York; las 13:00, el 24 de diciembre."""
    hora = 13 if (dia.month, dia.day) in ((12, 24), (7, 3)) or (dia.month == 11 and dia.weekday() == 4 and 23 <= dia.day <= 29) else 16
    return datetime(dia.year, dia.month, dia.day, hora, tzinfo=em.EASTERN).astimezone(UTC)


async def _lee(flujo: float, precios: dict[datetime, float], diario=100.0, n=5, repite=False) -> dict:
    """`precios`: el cierre de la vela de 5 min que acaba en cada instante. `diario`: BTC sube o baja eso en las filas de daily_session_agg."""
    async with mercado(*TABLAS) as c:
        dias = _sesiones(n)
        for d in (dias[::-1] if repite else dias):
            await c.execute("INSERT INTO external_macro_observation(series,observed_on,value,source) VALUES('btc_etf_flow_usd',$1,$2,'x')", d, flujo)
        hoy = datetime.now(UTC).date()
        await c.executemany("INSERT INTO daily_session_agg (symbol,session_date,price_close) VALUES ('BTCUSDT_PERP.A',$1,$2)",
                            [(hoy - timedelta(days=i), 100.0 if i else diario) for i in range(8)])
        for _ in range(1 + repite):
            for t, x in precios.items():
                await vela(c, t - timedelta(minutes=5), x, intervalo="5min")
        return (await em.external_macro_context(c, etf_configured=True))["institutional_flows"]


def _tramo() -> tuple[datetime, datetime]:
    seis = _sesiones(6)
    return _cierre(seis[0]), _cierre(seis[-1])


@pytest.mark.parametrize(("flujo", "despues", "diario", "texto"), [
    (150e6, 99, 101, "Entradas ETF sin avance de BTC"), (150e6, 101, 99, "Entradas ETF y precio respondiendo"),
    (-150e6, 101, 99, "Salidas ETF sin caída de BTC"), (-150e6, 99, 101, "Salidas ETF y precio débil"),
    (150e6, 100, 101, "Entradas ETF sin avance de BTC"), (-150e6, 100, 99, "Salidas ETF sin caída de BTC")])
async def test_la_frase_sale_de_las_mismas_sesiones(flujo, despues, diario, texto):
    """El retorno de los cinco dias naturales dice lo contrario en todos: ya no decide la frase, y se sigue sirviendo."""
    antes, hasta = _tramo()
    f = await _lee(flujo, {antes: 100, hasta: despues}, diario)
    assert f["interpretation"].startswith(texto)
    assert f["btc_return_5d_pct"] == pytest.approx(diario - 100)
    assert f[CLAVES[0]] == pytest.approx(despues - 100) and [f[k] for k in CLAVES[1:]] == [antes.isoformat(), hasta.isoformat()]


@pytest.mark.parametrize("falta", [0, 1])
async def test_sin_uno_de_los_dos_cierres_no_se_dice(falta):
    tramo = _tramo()
    precios = {tramo[1 - falta]: 100}
    for lado in (-5, 5):  # las velas de al lado no hacen de cierre
        precios[tramo[falta] + timedelta(minutes=lado)] = 120
    f = await _lee(150e6, precios)
    assert f["interpretation"] == f"Entradas ETF materiales en cinco sesiones; {SIN_MEDIR}."
    assert f.get(CLAVES[0], "sin clave") is None and f["btc_return_5d_pct"] is not None and f["flow_5d_usd"] == 750e6


async def test_repetido_y_fuera_de_orden_da_lo_mismo():
    antes, hasta = _tramo()
    a = await _lee(150e6, {antes: 100, hasta: 101})
    assert a == await _lee(150e6, {hasta: 101, antes: 100}, repite=True)


async def test_sin_flujo_no_hay_tramo():
    f = await _lee(150e6, {}, n=0)
    assert [f.get(k, "sin clave") for k in CLAVES] == [None] * 3


@pytest.mark.parametrize(("ultima", "desde", "hasta"), [
    (date(2026, 12, 24), datetime(2026, 12, 17, 21, tzinfo=UTC), datetime(2026, 12, 24, 18, tzinfo=UTC)),
    (date(2026, 12, 23), datetime(2026, 12, 16, 21, tzinfo=UTC), datetime(2026, 12, 23, 21, tzinfo=UTC)),
    (date(2026, 12, 28), datetime(2026, 12, 18, 21, tzinfo=UTC), datetime(2026, 12, 28, 21, tzinfo=UTC)),  # el 25 no hubo bolsa
    (date(2026, 11, 27), datetime(2026, 11, 19, 21, tzinfo=UTC), datetime(2026, 11, 27, 18, tzinfo=UTC)),  # el dia despues de Accion de Gracias
    (date(2026, 11, 4), datetime(2026, 10, 28, 20, tzinfo=UTC), datetime(2026, 11, 4, 21, tzinfo=UTC)),  # el cambio de hora, por medio
    (date(2025, 7, 3), datetime(2025, 6, 26, 20, tzinfo=UTC), datetime(2025, 7, 3, 17, tzinfo=UTC))])
def test_de_cierre_a_cierre(ultima, desde, hasta):
    assert em.tramo_del_flujo(ultima) == (desde, hasta)
