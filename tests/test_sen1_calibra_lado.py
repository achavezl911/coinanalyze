"""SEN-1 (OJO6-13) · en la calibracion solo tienen lado los estados que lo tienen, y es el de la señal."""

from datetime import UTC, datetime, timedelta

import pytest
from test_l2_scalp_sin_dato import _ctx_puro

from app.scalp_logic import compute_scalp_summary, scalp_bias_label
from scripts.calibrate_signals import signal_side, summarize

T = datetime(2026, 12, 20, tzinfo=UTC)


def test_todos_los_estados_que_el_nucleo_sabe_escribir():
    estados = {}
    for decimas in range(0, 1001):  # de 0 a 100 de diez en diez centesimas: todas las franjas y sus bordes
        largo = decimas / 10
        estado, _ = scalp_bias_label(largo, 100 - largo)
        lado = signal_side({"state": estado, "long_score": largo, "short_score": 100 - largo})
        estados.setdefault(estado, set()).add(lado)
    assert estados.pop("No Trade") == {"neutral"}
    assert estados and all(lados == {"long" if "Long" in e else "short"} for e, lados in estados.items()), estados


@pytest.mark.parametrize("cambio", [{"fut_event_ms": 0}, {"fut_delta_1m": None, "spot_volume_3m": None, "imbalance_l5": None,
                                                        "first_px_3m": None}])
def test_sin_datos_suficientes_no_tiene_lado_diga_lo_que_diga_su_puntuacion(cambio):
    s = compute_scalp_summary(_ctx_puro(**cambio))
    assert s["state"] == "Sin datos suficientes" and s["long_score"] != s["short_score"]
    assert signal_side(s) == signal_side({**s, "long_score": None, "short_score": None}) == "neutral"


def test_las_filas_sin_datos_no_tocan_los_grupos_con_lado():
    buenas = [{"ts": T + timedelta(minutes=i), "symbol": "S", "state": e, "confidence": "baja", "long_score": a, "short_score": 100 - a,
               "entry_px": 100.0, "px_1h": 101.0} for i, (e, a) in enumerate([("Long Scalp", 70), ("Short Scalp", 30), ("No Trade", 52)])]
    mudas = [{**f, "state": "Sin datos suficientes"} for f in buenas]
    solo = summarize(buenas)
    for orden in (buenas + mudas, mudas + buenas, mudas + buenas + mudas):
        todo = summarize(orden)
        extra = set(todo) - set(solo)
        assert {k: todo[k] for k in solo} == solo and extra == {"S|Sin datos suficientes|baja|neutral"}
    assert [g["forward"]["1h"]["hit_rate"] for g in solo.values() if g["side"] == "short"] == [0.0]  # al corto se le da la vuelta
