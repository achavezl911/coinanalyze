"""Z3-14 · El BOS y el CHoCH salen del cierre y el nivel originales, no de la distancia redondeada."""

import pytest

from app.scalp_logic import _structure_from_swings
from app.setups import _structure_event, build_setup_context, evaluate_setup

# LH_LL: invalidacion (ultimo high) en 100 000 y BOS (ultimo low) en 97 000. Su espejo es HH_HL.
BAJISTA = [99000, 100000, 101000, 100000, 99000, 98000, 99000, 99500, 100000, 99000, 98000, 97000, 98000, 99000]
ACTIVOS = {"BTC": (1.0, 0.1), "ETH": (0.03, 0.01), "SOL": (0.0015, 0.01)}  # (escala, tick)


def _horizonte(estado: str, clave: str, activo: str, ticks: int) -> dict:
    """El horizonte que sirve `structure_detail`, con el cierre a `ticks` del nivel pedido."""
    escala, tick = ACTIVOS[activo]
    precios = [round((p if estado == "LH_LL" else 200000 - p) * escala, 2) for p in BAJISTA]
    nivel = _structure_from_swings(precios, precios, list(range(14)), precios[-1])[clave]
    cierre = round(nivel + ticks * tick, 2)
    h = _structure_from_swings([*precios, cierre], [*precios, cierre], list(range(15)), cierre)
    assert h["state"] == estado and h[clave] == nivel and h["close"] == cierre
    return h


@pytest.mark.parametrize("activo", ACTIVOS)
@pytest.mark.parametrize("estado,clave,hacia,evento", [
    ("HH_HL", "bos_level", 1, ("BOS", "alcista")),
    ("HH_HL", "invalidation_level", -1, ("CHoCH", "bajista")),
    ("LH_LL", "bos_level", -1, ("BOS", "bajista")),
    ("LH_LL", "invalidation_level", 1, ("CHoCH", "alcista")),
])
def test_un_tick_a_cada_lado_del_nivel(activo, estado, clave, hacia, evento):
    assert _structure_event(_horizonte(estado, clave, activo, hacia)) == evento
    # en el nivel justo no se ha roto, y a un tick por dentro tampoco
    assert _structure_event(_horizonte(estado, clave, activo, 0)) == (None, None)
    assert _structure_event(_horizonte(estado, clave, activo, -hacia)) == (None, None)


def test_la_distancia_servida_a_un_tick_guarda_su_lado():
    """Salia 0 por el redondeo a 3 decimales; SL-A la sirve sin redondear cuando el redondeo le borra el signo."""
    for activo in ("BTC", "ETH"):
        d = [_horizonte("LH_LL", "invalidation_level", activo, t)["distance_to_invalidation_pct"] for t in (-1, 0, 1)]
        assert d[0] < 0 == d[1] < d[2] and round(d[0], 3) == round(d[2], 3) == 0


@pytest.mark.parametrize("ticks,confirma", [(-1, False), (0, False), (1, True)])
def test_la_reversion_solo_se_confirma_con_el_cruce(ticks, confirma):
    for activo in ACTIVOS:
        scalp = {"fut_delta_3m": 500, "spot_delta_3m": 100, "oi_chg_15m_pct": 0.2, "price_move_15m_pct": 0.4}
        ctx = build_setup_context(
            scalp, {}, structure={"horizons": {"4h": _horizonte("LH_LL", "invalidation_level", activo, ticks)}},
            direction="long", setup="reversion")
        assert (evaluate_setup("reversion", "long", ctx)["state"] == "CONFIRMADO") is confirma


# PAN-1: el nivel se lee de choch_level, el mismo numero; invalidation_level calla cuando el cierre ya lo cruzo.
@pytest.mark.parametrize("falta", ["close", "choch_level", "state"])
def test_sin_cierre_nivel_o_estado_no_hay_evento(falta):
    h = _horizonte("LH_LL", "invalidation_level", "BTC", 5)
    assert _structure_event(h) == ("CHoCH", "alcista")
    assert _structure_event({**h, falta: None}) == (None, None)
    assert _structure_event({k: v for k, v in h.items() if k != falta}) == (None, None)
    assert _structure_event({**h, "state": "mixed"}) == (None, None)


def test_un_nivel_sin_medir_no_tapa_al_otro():
    h = _horizonte("HH_HL", "invalidation_level", "ETH", -1)
    assert _structure_event({**h, "bos_level": None}) == ("CHoCH", "bajista")
