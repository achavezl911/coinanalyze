"""AUS1-N1 · la deduccion que Bybit no da de un tramo alto no es 0: sin ella no hay precio de liquidacion."""

from __future__ import annotations

import pytest

from app.bot import calc

TRAMOS = [{"riskLimitValue": "300000", "maintenanceMargin": "0.0033", "mmDeduction": ""},
          {"riskLimitValue": "2000000", "maintenanceMargin": "0.005", "mmDeduction": "510"}]


def _sin(n: int, valor: str | None = "") -> list[dict]:
    t = [dict(x) for x in TRAMOS]
    if valor is None:
        del t[n]["mmDeduction"]
    else:
        t[n]["mmDeduction"] = valor
    return t


@pytest.mark.parametrize("valor", [None, ""], ids=["sin_la_clave", "vacia"])
def test_sin_la_deduccion_de_un_tramo_alto_no_hay_precio_de_liquidacion(valor):
    # 10 a 60.000 son 600.000 USD: el segundo tramo. Con 0 la liquidacion salia 51 USD corrida y sin decirlo
    assert calc.liquidacion(60_000.0, 10.0, 10.0, 1, TRAMOS)[0] == pytest.approx(54_249.0)
    for tramos in (_sin(1, valor), _sin(1, valor)[::-1]):  # el primero es el de menos valor, no el que llega antes
        with pytest.raises(ValueError, match="mmDeduction.*2e\\+06.*sabe el precio de liquidacion"):
            calc.liquidacion(60_000.0, 10.0, 10.0, 1, tramos)


def test_en_el_primer_tramo_la_deduccion_vacia_es_cero_y_el_borde_es_del_primero():
    """Bybit la deja vacia porque no hay nada que descontar: 0 es verdad. En 300.000 justos aun es el primer tramo."""
    for tramos in (TRAMOS, _sin(0, None), _sin(0, "0"), _sin(1, None), TRAMOS[::-1]):
        assert calc.liquidacion(60_000.0, 5.0, 10.0, 1, tramos) == (pytest.approx(54_198.0), 0.0033)
    with pytest.raises(ValueError, match="mmDeduction"):  # un paso mas alla ya es el segundo
        calc.liquidacion(60_000.0, 5.001, 10.0, 1, _sin(1))
    assert calc.liquidacion(60_000.0, 10.0, 10.0, 1, _sin(1, "0"))[0] == pytest.approx(54_300.0), "un 0 que dice Bybit es un 0"
