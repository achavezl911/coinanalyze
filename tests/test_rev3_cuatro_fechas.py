"""REV-3 (N4) · la defensa que confirma la compra se busca cuatro sesiones atras por fecha, no por fila. Lo vio la revision externa (sus pruebas: test_rev_10.py, test_rev_11.py y test_rev_12.py). """

from __future__ import annotations

from datetime import date, timedelta

import pytest
from test_rev3_diario import diario, pool, siembra  # noqa: F401

from app.interpretation import daily_flow_read

DIA = timedelta(days=1)
D0 = date(2026, 7, 1)


@pytest.mark.parametrize(("dias", "estado"), [((0, 3), "confirmando"), ((0, 4), "demanda"), ((0, 2, 3), "confirmando"), ((0, 2, 4), "demanda"),
                                              ((0, 1, 2, 3), "confirmando"), ((0, 1, 2, 3, 4), "demanda")])
async def test_la_defensa_vale_hasta_tres_fechas_atras(pool, dias, estado) -> None:  # noqa: F811
    """La primera sesion es la defensa y la ultima la compra. Lo que hay entre las dos no cambia nada: ni una fila mas ni una menos."""
    await siembra(pool, [(n, -5000.0 if n == 0 else 6000.0 if n == dias[-1] else 100.0, -10000.0 if n == 0 else 10000.0) for n in dias])
    assert (await diario(pool))["quick_read"]["state"] == estado


def test_la_lectura_no_depende_del_orden_de_las_filas_y_una_fecha_repetida_no_alarga_la_ventana() -> None:
    def fila(n: int, spot: float, **k) -> dict:
        return {"session_date": D0 + n * DIA, "cvd_spot_usd": spot, "cvd_fut_usd": spot, "price_chg_pct": 1.0, "cvd_spot_percentile": 90, **k}

    defensa = fila(0, -5.0, price_response="venta_sin_caida", cvd_spot_percentile=10)
    assert daily_flow_read([fila(3, 5.0), defensa, fila(1, 1.0)])["state"] == "confirmando"
    assert daily_flow_read([fila(4, 5.0), defensa, fila(1, 1.0)])["state"] == "demanda"


@pytest.mark.parametrize(("rango", "estado"), [(25.0, "confirmando"), (25.4, "demanda")])
def test_la_defensa_tambien_se_decide_con_el_rango_sin_redondear(rango, estado) -> None:
    """25,4 se sirve como 25 y no esta en el cuartil vendedor."""
    defensa = {"session_date": D0, "cvd_spot_usd": -5.0, "cvd_fut_usd": -5.0, "price_chg_pct": 1.0, "price_response": "venta_sin_caida",
               "cvd_spot_percentile": 25.0, "cvd_spot_rank": rango}
    compra = {"session_date": D0 + DIA, "cvd_spot_usd": 5.0, "cvd_fut_usd": 5.0, "price_chg_pct": 1.0, "cvd_spot_percentile": 90.0, "cvd_spot_rank": 90.0}
    assert daily_flow_read([defensa, compra])["state"] == estado
