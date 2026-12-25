"""CAP-10 · b: un dia cuya cinta se reparo dice que su histograma de tamanos esta corto, y cuanto. Con PostgreSQL de verdad."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from test_cap10_umbral import _dia, _siembra, c  # noqa: F401

from app import orderflow_lectura as ol


async def _fuente(c, monkeypatch, dias: int = 7) -> str:  # noqa: F811
    monkeypatch.setattr(ol, "_ahora", lambda: datetime(2026, 12, 21, 3, tzinfo=UTC))
    r = await ol.tamanos(c, symbol="BTC", dias=dias)
    assert set(r) == {"que", "definicion", "regla", "fuente", "symbol", "dias", "desde", "hasta", "dias_sumados", "dias_sin_dato", "ultimo_dia",
                      "edad_s", "estado", "umbrales", "volumen_usd", "matriz"}
    return r["fuente"].removeprefix(ol.FUENTE_TAMANO)


async def test_b_el_dia_reparado_dice_que_esta_corto(c, monkeypatch):  # noqa: F811
    """El 12-13 de 140: la cinta no tiene lo que se repuso y la marca dice perdida = false."""
    await _siembra(c, [16, 18])
    await _dia(c, date(2026, 12, 17), minuto={"perp": 1_024_000, "spot": 1_006_000})
    assert await _fuente(c, monkeypatch) == (
        ". Dias cortos: al 2026-12-17 le falta el 2,3 % de perp y el 0,6 % de spot de los USD de orderflow_minuto: lo que se repuso de un "
        "hueco esta en los minutos y no en la cinta")
    assert await _fuente(c, monkeypatch, 3) == ""  # el 12-17 no esta en los tres ultimos


@pytest.mark.parametrize(("minuto", "corto"), [(1_005_025, False), (1_005_026, True), (1_000_000, False), (900_000, False)])
async def test_b_el_borde_de_medio_por_ciento_y_la_cinta_que_pasa_de_los_minutos(c, monkeypatch, minuto, corto):  # noqa: F811
    await _siembra(c, [16], minuto={"perp": minuto})  # 1.000.000 / 0,995 = 1.005.025,13
    assert bool(await _fuente(c, monkeypatch)) is corto


async def test_b_un_dia_perdido_o_sin_minutos_no_se_dice_corto(c, monkeypatch):  # noqa: F811
    """El perdido ya sale en dias_sin_dato; sin minutos no hay con que contrastar."""
    await _siembra(c, [16], [17])
    await _dia(c, date(2026, 12, 18))
    await c.execute("DELETE FROM orderflow_minuto WHERE ts >= '2026-12-18Z' AND ts < '2026-12-19Z'")
    assert await _fuente(c, monkeypatch) == ""
