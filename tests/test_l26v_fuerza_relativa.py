"""L26-V punto 6 (AUD-SLA N4): el lado de la fuerza relativa sale del valor exacto; solo se redondea lo que se ensena.

`cross_asset` redondeaba a 3 decimales y `compute_swing_score` leia el signo de ESA cifra: con el activo a menos de
0,0005 % de BTC los 5 puntos se perdian y el componente salia «neutral».
"""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime, timedelta
from fractions import Fraction

import pytest

from app.config import WS_SYMBOL_MAP
from app.scalp_logic import compute_swing_score, cross_asset

CORTE = datetime(2026, 9, 1, 16, tzinfo=UTC)
CINCO = timedelta(minutes=5)
ACTIVOS = list(WS_SYMBOL_MAP)
BASE = next(s for s in ACTIVOS if s.startswith("BTC"))
OTRO = next(s for s in ACTIVOS if s.startswith("ETH"))


class Precios:
    def __init__(self, extremos):
        self.extremos = extremos

    async def fetch(self, _sql, simbolo, *_a):
        antes, ahora = self.extremos.get(simbolo, (100.0, 100.0))
        # 289 cierres: el primero del horizonte de 4 h y los de despues valen `ahora`, los anteriores `antes`.
        return [{"b": CORTE - CINCO * (i + 1), "c": antes if i >= 48 else ahora} for i in range(289)]


def _fuerza(otro, base) -> tuple[float | None, dict]:
    ca = asyncio.run(cross_asset(Precios({OTRO: otro, BASE: base}), OTRO, as_of=CORTE))
    puntos = compute_swing_score({"structure_detail": {}, "macro_context": {}, "cross_asset": ca, "passive_flow": {},
                                  "trend_matrix": {}})
    parte, = (c for c in puntos["components"] if c["name"] == "Fuerza relativa vs BTC")
    return ca["relative_strength_vs_base_pct"]["4h"], parte


def _lado(x) -> int:
    return (x > 0) - (x < 0)


@pytest.mark.parametrize(("otro", "lado"), [
    ((3000.0, 3000.01), 1), ((3000.0, 2999.99), -1),  # un tick: 0,00033 %, que a 3 decimales es 0
    ((3000.0, 3000.02), 1), ((3000.0, 2999.98), -1),  # dos ticks: 0,00067 %, que ya no
    ((3000.0, 3000.0), 0),
])
def test_un_tick_a_cada_lado_guarda_su_lado(otro, lado):
    valor, parte = _fuerza(otro, (90000.0, 90000.0))
    assert _lado(valor) == lado
    assert parte["contribution"] == 5 * lado
    assert parte["status"] == ("signal" if lado else "neutral")


@pytest.mark.parametrize("k", [0.1, 0.3, 1.1, 1.0007, 3.0])
def test_moverse_igual_que_btc_es_cero_exacto_y_no_ruido_de_coma_flotante(k):
    """a/b entre c/d no da 1 clavado en coma flotante. Ese resto no es un lado."""
    for p, q in ((3000.07, 90000.1), (173.31, 61234.5), (0.1, 0.7)):
        valor, parte = _fuerza((p, p * k), (q, q * k))
        assert (valor, str(valor)) == (0.0, "0.0"), (p, q, k)
        assert (parte["contribution"], parte["status"]) == (0, "neutral")


def test_el_signo_es_el_exacto_y_la_cifra_de_siempre_no_cambia():
    """2000 pares de precios con su tick, contra el signo en fracciones exactas."""
    azar = random.Random(26)
    recuperados = 0
    for _ in range(2000):
        b0 = azar.randrange(600000, 1200000)
        o0 = azar.randrange(150000, 500000)
        movimiento = azar.choice((0, 1e-6, 5e-6, 1e-5, 1e-3)) * azar.uniform(-1, 1)
        b1, o1 = round(b0 * (1 + movimiento)), round(o0 * (1 + movimiento)) + azar.randrange(-2, 3)
        exacto = Fraction(o1, b1) / Fraction(o0, b0) - 1
        valor, parte = _fuerza((o0 / 100, o1 / 100), (b0 / 10, b1 / 10))
        assert _lado(valor) == _lado(exacto) == _lado(parte["contribution"])
        antes = round(((o1 / 100) / (b1 / 10) / ((o0 / 100) / (b0 / 10)) - 1) * 100, 3)
        if antes:
            assert valor == antes  # la cifra que no se borraba sale igual
        elif exacto:
            recuperados += 1
            assert abs(valor) <= 0.0005
    assert recuperados > 100


def test_sin_un_cierre_no_hay_fuerza_y_no_cuenta_como_medida():
    valor, parte = _fuerza((None, 3000.0), (90000.0, 90000.0))
    assert valor is None and parte["status"] == "unavailable" and parte["contribution"] is None  # L75
