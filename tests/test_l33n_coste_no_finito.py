"""L33-N: lo que no es un numero finito cuenta como no dado, y un stop que no mide un riesgo no da veredicto.

Las dos rutas del coste (/api/scalp/execution-cost y /api/hypothesis) contra el mismo libro en Postgres, con la misma
lista de lo que falta; y el evaluador a solas para los bordes.
"""

from __future__ import annotations

import json
import math
from typing import Any

import pytest
from test_l33_coste_ejecucion import PLAN, SIN, UN_PB, bd, coste, patas, pon, veredicto  # noqa: F401
from test_l33r_hipotesis_coste import cliente, hipotesis  # noqa: F401

from app.scalp_logic import execution_assessment

NAN, INF = float("nan"), float("inf")
NO_SON = [NAN, INF, -INF]
FALTA = {"entry": "entrada", "target": "objetivo", "stop": "stop", "fee_bps_per_side": "comision"}
IGUAL, MISMO_LADO = "stop (es igual a la entrada)", "stop (está del mismo lado que el objetivo)"


def evalua(**cambios: Any) -> dict[str, Any]:
    out = execution_assessment(**{**PLAN, "slippage_bps": patas(), **cambios})
    json.dumps(out, allow_nan=False)  # lo que se sirve cabe en un JSON
    return out


@pytest.mark.parametrize("malo", NO_SON)
@pytest.mark.parametrize("campo", list(FALTA))
async def test_un_numero_que_no_lo_es_falta_en_las_dos_rutas(bd, campo, malo) -> None:  # noqa: F811
    await pon(bd, "bybit", *UN_PB)
    una = (await coste(bd, "bybit", **{campo: malo}))["assessment"]
    otra = (await hipotesis(bd, **{campo: malo}))["execution"]
    for a in (una, otra):
        assert (a["status"], a["verdict"], a["missing_inputs"]) == (*SIN, [FALTA[campo]])
        assert a["inputs"][campo] is None
    json.dumps(una, allow_nan=False)


@pytest.mark.parametrize("malo", NO_SON)
async def test_un_funding_que_no_es_un_numero_es_no_declararlo(bd, malo) -> None:  # noqa: F811
    await pon(bd, "bybit", *UN_PB)
    sin = await coste(bd, "bybit")
    assert (await coste(bd, "bybit", funding_bps=malo))["assessment"] == sin["assessment"]
    assert veredicto(sin) == ("EVALUADO", "aceptable") and sin["assessment"]["cost_components_missing"] == ["funding_bps"]


@pytest.mark.parametrize(("stop", "dice"), [(100_000, IGUAL), (100_500, MISMO_LADO), (101_000, MISMO_LADO), (102_000, MISMO_LADO)])
async def test_un_stop_que_no_mide_un_riesgo_se_dice_en_las_dos_rutas(bd, stop, dice) -> None:  # noqa: F811
    await pon(bd, "bybit", *UN_PB)
    for a in ((await coste(bd, "bybit", stop=stop))["assessment"], (await hipotesis(bd, stop=stop))["execution"]):
        assert (a["status"], a["verdict"], a["missing_inputs"]) == (*SIN, [dice])
        assert a["cost_to_risk_band"] is None and a["cost_to_target_band"] == "aceptable"


@pytest.mark.parametrize(("entry", "target", "stop", "dice"), [
    (100.0, 102.0, math.nextafter(100, 0), None), (100.0, 102.0, 100.0, IGUAL), (100.0, 102.0, math.nextafter(100, 200), MISMO_LADO),
    (100.0, 98.0, math.nextafter(100, 200), None), (100.0, 98.0, 100.0, IGUAL), (100.0, 98.0, math.nextafter(100, 0), MISMO_LADO),
])
def test_borde_exacto_del_stop_a_un_lado_y_a_otro(entry, target, stop, dice) -> None:
    out = evalua(entry=entry, target=target, stop=stop)
    assert out["missing_inputs"] == ([dice] if dice else [])
    # pegado del lado bueno hay riesgo, y es tan chico que el coste se lo come entero
    assert (out["status"], out["verdict"]) == (SIN if dice else ("EVALUADO", "prohibitivo"))


@pytest.mark.parametrize("stop", [99.0, math.nextafter(100, 0), math.nextafter(100, 200), 101.0])
def test_un_objetivo_igual_a_la_entrada_no_tiene_lado_y_el_stop_no_carga_con_ello(stop) -> None:
    out = evalua(entry=100.0, target=100.0, stop=stop)
    assert (out["status"], out["verdict"], out["missing_inputs"]) == (*SIN, [])
    assert out["cost_to_target_band"] is None and out["cost_to_risk_band"] is not None  # el riesgo si esta medido


@pytest.mark.parametrize("cero", [0.0, -0.0])
def test_el_cero_con_cualquier_signo_es_un_numero(cero) -> None:
    for campo in ("fee_bps_per_side", "funding_bps"):
        assert (evalua(**{campo: cero})["status"], evalua(**{campo: cero})["missing_inputs"]) == ("EVALUADO", [])
    assert evalua(fee_bps_per_side=cero)["total_cost_bps"] == 2.0
    assert evalua(stop=cero)["risk_bps"] == 10_000 and evalua(stop=cero)["status"] == "EVALUADO"  # a precio cero, todo
    assert evalua(entry=cero)["status"] == "SIN EVALUAR"  # sobre cero no hay distancia en pb


def test_un_numero_finito_que_desborda_la_cuenta_no_da_veredicto_ni_infinito() -> None:
    assert (evalua(fee_bps_per_side=1e308)["status"], evalua(fee_bps_per_side=1e308)["missing_inputs"]) == ("SIN EVALUAR", ["comision"])
    assert evalua(funding_bps=1e308)["verdict"] == "prohibitivo"  # cabe: es un coste enorme, y se dice
    assert evalua(funding_bps=1e308, fee_bps_per_side=8e307)["status"] == "SIN EVALUAR"
    assert evalua(target=1e308)["status"] == "SIN EVALUAR"  # la distancia en pb no cabe: antes, 0 % del objetivo
    assert evalua(entry=99.0, target=98.0, stop=1e308)["status"] == "SIN EVALUAR"  # y sin riesgo no manda el objetivo solo
    assert evalua(entry=1e308, target=1.02e308, stop=0.99e308)["verdict"] == "aceptable"


@pytest.mark.parametrize("texto", ["", "abc", "nan", "inf", "1e400"])
@pytest.mark.parametrize("campo", list(FALTA))
def test_un_texto_que_no_es_un_numero_falta(campo, texto) -> None:
    assert evalua(**{campo: texto})["missing_inputs"] == [FALTA[campo]]


def test_todo_ilegible_da_la_misma_lista_que_no_dar_nada() -> None:
    nada = evalua(**dict.fromkeys([*FALTA, "funding_bps"]))
    assert evalua(**dict.fromkeys([*FALTA, "funding_bps"], NAN)) == nada
    assert nada["missing_inputs"] == ["entrada", "objetivo", "stop", "comision"]


async def test_sin_entrada_vale_la_de_futuros_y_una_entrada_nan_no_se_cambia_por_ella(bd) -> None:  # noqa: F811
    await pon(bd, "bybit", *UN_PB)
    a = (await coste(bd, "bybit", entry=NAN))["assessment"]
    assert a["inputs"]["entry"] is None and a["missing_inputs"] == ["entrada"]


@pytest.mark.parametrize(("objetivo", "stop"), [(102.0, 99.0), (98.0, 101.0), (100.05, 99.0), (102.0, 99.95), (100.5, 99.8)])
def test_control_un_plan_bien_puesto_sale_como_siempre(objetivo, stop) -> None:
    out = evalua(target=objetivo, stop=stop)
    a_objetivo, a_riesgo = 6 / (abs(objetivo - 100) * 100), 6 / (abs(stop - 100) * 100)
    bandas = ["aceptable" if r <= t[0] else "ajustado" if r <= t[1] else "prohibitivo"
              for r, t in ((a_objetivo, (0.10, 0.25)), (a_riesgo, (0.15, 0.35)))]
    assert [out["cost_to_target_band"], out["cost_to_risk_band"]] == bandas and out["status"] == "EVALUADO"
    assert out["verdict"] == max(bandas, key=("aceptable", "ajustado", "prohibitivo").index) and out["missing_inputs"] == []


@pytest.mark.parametrize("campo", list(FALTA))
async def test_por_http_un_nan_se_contesta_y_dice_lo_que_falta(cliente, campo) -> None:  # noqa: F811
    """Por la URL, un nan pasa por float: la respuesta es un 200 con SIN EVALUAR, y el texto suelto sigue siendo un 422."""
    pide = dict(symbol="BTC", sizes="10000", size_usd=10_000, exchange="bybit", entry=100_000, target=101_000, stop=99_000,
                fee_bps_per_side=2)
    for ruta, bloque in (("/api/scalp/execution-cost", "assessment"), ("/api/hypothesis", "execution")):
        for malo in ("nan", "inf"):
            r = await cliente.get(ruta, params={**pide, campo: malo})
            assert r.status_code == 200 and r.json()[bloque]["missing_inputs"] == [FALTA[campo]], (ruta, malo, r.text[:200])
        assert (await cliente.get(ruta, params={**pide, campo: "abc"})).status_code == 422
