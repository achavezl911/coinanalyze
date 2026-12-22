"""L76-A (MED-6, K105): sin mid de Binance en T no hay objetivos, y la SOMBRA tiene que decir por que.

El registro es solo-anadir: en produccion quedaron 20 filas SOMBRA sin objetivos y sin su motivo, que app/entradas/foto.py
(y K105 con el) rechaza.
"""

from __future__ import annotations

import copy
from datetime import timedelta

import entradas_banco as B
import pytest

from app.entradas import foto as F
from app.entradas import motor as M

MOTIVO = "sin mid de Binance en T: no hay referencia para medir el plan"


def _gatillo(ins: dict, lado: str = "largo") -> dict:
    [t] = [t for t in B.elige(B.paso(ins)["transiciones"], familia="F1", lado=lado) if t["estado"] in ("DISPARADO", "SOMBRA")]
    return t


def _errores(t: dict) -> list[str]:
    return F.validar_fila({**t, "registered_at": t["vela_cierre"] + timedelta(seconds=30), "retraso_s": 30.0,
                           "foto": copy.deepcopy(t["foto"])})


@pytest.mark.parametrize("lado", ["largo", "corto"])
@pytest.mark.parametrize("faltan", [("binance",), ("binance", "bybit")])
def test_sin_mid_de_binance_la_sombra_dice_por_que_no_hay_objetivos(lado, faltan):
    ins = B.insumos()
    if lado == "corto":
        ins = B.refleja(ins)
    for venue in faltan:
        ins["mids"][venue] = None
    t = _gatillo(ins, lado)
    decision = t["foto"]["decision"]
    assert t["estado"] == "SOMBRA" and t["foto"]["plan"]["objetivos"] == []
    assert decision["ausencias"]["objetivos"] == MOTIVO  # ni un cero ni un silencio
    assert decision["ausencias"]["entrada.referencia"] == decision["ausencias"]["p_equilibrio"] == MOTIVO
    assert _errores(t) == []


def test_con_mid_la_decision_es_la_de_siempre_y_no_nombra_los_objetivos():
    t = _gatillo(B.insumos())
    assert t["estado"] == "DISPARADO" and t["foto"]["plan"]["objetivos"]
    assert "objetivos" not in t["foto"]["decision"]["ausencias"] and _errores(t) == []


def test_una_sombra_sin_objetivos_y_sin_motivo_sigue_siendo_un_error():
    """Lo que K105 condena no se afloja: quitarle el motivo a la misma fila la vuelve a tirar."""
    ins = B.insumos()
    ins["mids"]["binance"] = None
    t = copy.deepcopy(_gatillo(ins))
    t["foto"]["decision"]["ausencias"].pop("objetivos", None)
    assert _errores(t) == ["SOMBRA sin objetivos y sin el motivo de su ausencia"]


def test_la_version_del_codigo_sube_y_la_anterior_se_queda():
    from app.entradas import codigo as C

    registradas = C.registradas()
    assert M.CODIGO_VERSION == "entradas-motor-6" and registradas[M.CODIGO_VERSION] == C.huella_codigo()
    assert registradas["entradas-motor-5"] == "f8800e13eeba439bead81822de05200ad2ad24b01feb1e5ce6e9e33b4efa6e4a"
