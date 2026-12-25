"""SEN-1 (OJO6-12) · la fase E de Wyckoff pide dos cierres diarios fuera del rango con UN dia entre ellos."""

from datetime import timedelta

import pytest
from test_wyckoff import _range_bars, _sessions

from app.wyckoff import _phase, wyckoff_auto_read

RANGO = {"low": 90.0, "high": 110.0}


def _lee(cierre: float, separa: int, como=lambda ts: ts) -> dict:
    """El rango de siempre y dos cierres mas en `cierre`; el ultimo, `separa` dias despues del otro."""
    barras = _range_bars()
    fin = barras[-1]["ts"]
    for dias in (1, 1 + separa):
        barras.append({**barras[-1], "ts": fin + timedelta(days=dias), "open": cierre, "high": cierre + 1, "low": cierre - 1, "close": cierre})
    return _phase([{**b, "ts": como(b["ts"])} for b in barras], RANGO, {"bias": "neutral"}, [])


@pytest.mark.parametrize(("cierre", "estado"), [(125.0, "markup_fuera_del_rango"), (75.0, "markdown_fuera_del_rango")])
def test_un_dia_es_consecutivo_y_ni_cero_ni_dos_ni_hacia_atras(cierre, estado):
    for como in (lambda ts: ts, lambda ts: ts.date(), lambda ts: ts.isoformat()):  # las tres formas en que llega la fecha
        fase = _lee(cierre, 1, como)
        assert (fase["code"], fase["state"]) == ("E", estado) and fase["explanation"].startswith("Dos cierres diarios consecutivos")
    for separa in (2, 5, 0, -1):  # falta uno, faltan cuatro, el mismo dia repetido, desordenados
        fase = _lee(cierre, separa)
        assert fase["code"] == "B", separa
        assert "no son dias seguidos" in fase["explanation"] and "rotando dentro" not in fase["explanation"]
    assert _lee(cierre, 1, lambda ts: None)["code"] != "E"  # sin fecha no se sabe si son seguidos


def test_dice_las_dos_fechas_y_no_toca_las_demas_fases():
    dice = _lee(125.0, 5)["explanation"]
    assert "son del 2026-07-29 y del 2026-08-03" in dice
    barras = _range_bars()
    evento = {"type": "spring", "bars_ago": 3, "detail": "Spring del dia tal."}
    assert _phase(barras, RANGO, {"bias": "neutral"}, [evento])["explanation"] == "Spring del dia tal."
    assert _phase(barras, RANGO, {"bias": "neutral"}, [])["explanation"] == "El precio sigue rotando dentro del rango sin ruptura confirmada."
    # el borde del precio: cerrar justo en la resistencia no es estar sobre ella, y dos cierres uno a cada lado no son una salida
    assert _lee(110.0, 5)["explanation"].startswith("El precio sigue rotando") and _lee(110.0, 1)["code"] == "B"
    un_lado = [{**b} for b in barras[-2:]]
    un_lado[0]["close"], un_lado[1]["close"] = 75.0, 125.0
    assert _phase(un_lado, RANGO, {"bias": "neutral"}, [])["explanation"].startswith("El precio sigue rotando")


@pytest.mark.parametrize("quita", [2, 7])
def test_por_la_lectura_entera_la_vela_que_falta_en_medio_quita_la_E_y_la_que_falta_antes_no(quita):
    barras = _range_bars()
    for _ in range(1, 4):
        barras.append({**barras[-1], "ts": barras[-1]["ts"] + timedelta(days=1), "open": 125.0, "high": 126.0, "low": 124.0, "close": 125.0})
    entera = wyckoff_auto_read(barras, _sessions(barras, 1_000.0))
    assert entera["phase"]["code"] == "E"
    coja = [b for i, b in enumerate(barras) if i != len(barras) - quita]
    assert (wyckoff_auto_read(coja, _sessions(coja, 1_000.0))["phase"]["code"] == "E") is (quita != 2)
