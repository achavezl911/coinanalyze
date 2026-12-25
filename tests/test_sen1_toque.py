"""SEN-1 (OJO6-03) · «% desde el toque» va del cierre de la vela que toco al ultimo precio. Barreras y velas a mano, contexto y juicio de verdad."""

import random

import pytest

from app import setups as S

SOPORTE = {"low": 99.0, "high": 100.0, "center": 99.5}
RESISTENCIA = {"low": 109.0, "high": 110.0, "center": 109.5}
PASO = 900


def velas(cierres: list[float], ancho: float = 0.4) -> list[dict]:
    return [{"ts": 1_800_000_000 + i * PASO, "open": None, "high": c + ancho, "low": c - ancho, "close": c} for i, c in enumerate(cierres)]


def lee(setup: str, lado: str, barras: list[dict] | None, precio: float | None, **scalp) -> tuple[dict, dict]:
    barreras = {"available": True, "current_price": precio, "active_zone": None, "nearest_support": SOPORTE,
                "nearest_resistance": RESISTENCIA, "live_pressure": {}}
    paquete = None if barras is None else {"timeframe": "15m", "bar_seconds": PASO, "source": "doble", "as_of": "", "atr": 1.0,
                                           "pivots": {}, "bars": barras}
    ctx = S.build_setup_context({"price_move_3m_pct": 0.01, **scalp}, {"layers": {}}, None, barreras, {}, direction=lado, setup=setup,
                                observ_bundle=paquete)
    return ctx, S.evaluate_setup(setup, lado, ctx)


def reaccion(ev: dict) -> tuple[str, str]:
    return next((r["estado"], r["detalle"]) for r in ev["requisitos"] if r["requisito"] == "reaccion del precio")


TOCA = [104.0, 102.0, 100.2, 101.0, 103.0]  # la tercera, con su minimo en 99,8, toca el soporte


def test_se_mide_desde_el_cierre_de_la_vela_del_toque_y_no_desde_los_tres_minutos():
    _, ev = lee("rechazo", "long", velas(TOCA), 105.0, price_move_3m_pct=-0.02)
    assert reaccion(ev) == ("cumple", f"{(105 / 100.2 - 1) * 100:+.2f}% desde el toque")
    _, ev = lee("rechazo", "long", velas(TOCA), 100.1, price_move_3m_pct=3.0)  # sube en 3 min, y sigue por debajo del toque
    assert reaccion(ev) == ("pendiente", f"{(100.1 / 100.2 - 1) * 100:+.2f}% desde el toque")
    _, ev = lee("rechazo", "short", velas([105.0, 109.2, 107.0]), 106.0, price_move_3m_pct=0.02)
    assert reaccion(ev) == ("cumple", f"{(106 / 109.2 - 1) * 100:+.2f}% desde el toque")


@pytest.mark.parametrize(("precio", "estado"), [(100.21, "cumple"), (100.2, "pendiente"), (100.19, "pendiente")])
def test_el_borde_es_el_cierre_del_toque_un_tick_a_cada_lado(precio, estado):
    assert reaccion(lee("rechazo", "long", velas(TOCA), precio)[1])[0] == estado


def test_sin_toque_sin_velas_sin_precio_o_sin_medida_de_tres_minutos_no_hay_reaccion():
    lejos = velas([104.0, 103.0, 105.0])
    for barras, precio, tres in ((lejos, 105.0, 0.01), (None, 105.0, 0.01), ([], 105.0, 0.01), (velas(TOCA), None, 0.01), (velas(TOCA), 105.0, None)):
        assert reaccion(lee("rechazo", "long", barras, precio, price_move_3m_pct=tres)[1]) == ("no_evaluable", "sin reaccion medida")


def test_el_toque_mas_viejo_que_el_episodio_ya_no_cuenta_y_el_ultimo_manda():
    n = S.EPISODIO_MAX_VELAS
    for detras, estado in ((n, "cumple"), (n + 1, "no_evaluable")):  # la vela del borde y la siguiente
        assert reaccion(lee("rechazo", "long", velas([100.2] + [104.0] * detras), 105.0)[1])[0] == estado
    dos = [104.0, 100.3, 103.0, 99.9, 103.5]  # toca dos veces: se mide desde la segunda
    assert reaccion(lee("rechazo", "long", velas(dos), 105.0)[1])[1] == f"{(105 / 99.9 - 1) * 100:+.2f}% desde el toque"


def test_las_velas_en_otro_orden_dan_lo_mismo():
    azar, barras = random.Random(3), velas([104.0, 100.3, 103.0, 99.9, 103.5])
    derecho = lee("rechazo", "long", barras, 105.0)
    for _ in range(5):
        azar.shuffle(barras)
        assert lee("rechazo", "long", barras, 105.0) == derecho


def test_los_otros_setups_no_llevan_reaccion():
    for setup in ("ruptura", "reversion", "continuacion"):
        assert lee(setup, "long", velas(TOCA), 105.0)[0]["reaction_pct"] is None
