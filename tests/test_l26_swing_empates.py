"""L26 · Z3-11: un empate no es un descenso.

«Descendente» pide DOS comparaciones estrictamente a la baja y «ascendente» dos al alza. Los
empates y las mezclas salen con la etiqueta neutra que ya existia («mixta» / «mixed»): sin
direccion, sin voto y sin nivel de invalidacion.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime

import pytest

from app import scalp_logic
from app.scalp_logic import (
    _PIV_VOTE,
    _pivot_structure,
    _structure_from_swings,
    compute_swing_score,
    horizon_structure,
    market_structure,
)
from app.setups import _structure_event

CORTE = datetime(2026, 9, 1, 16, tzinfo=UTC)
SIGNOS = {"mas-alto": 1, "igual": 0, "mas-bajo": -1}


def _onda(maximos, minimos):
    """Zigzag con esos dos maximos y esos dos minimos como unicos pivotes (k=2 y k=3)."""
    m1, m2 = maximos
    n1, n2 = minimos
    vertices = [(m1 + n1) / 2, m1, n1, m2, n2, (m2 + n2) / 2]
    serie = [vertices[0]]
    for a, b in zip(vertices, vertices[1:], strict=False):
        serie += [a + (b - a) * j / 4 for j in range(1, 5)]
    return serie


def _estado(serie, cierre=102.0):
    return _structure_from_swings(serie, serie, list(range(len(serie))), cierre)


# (a) REGRESION: la prueba original de Z3-11 ----------------------------------------------------
def test_a_dos_maximos_y_minimos_iguales_no_son_descendentes():
    cierres = [100, 102, 104, 106, 104, 102, 100, 98, 96, 98, 100,
               102, 104, 106, 104, 102, 100, 98, 96, 98, 100, 102]
    d = _structure_from_swings(cierres, cierres, list(range(len(cierres))), 102)
    assert d["last_swing_high"]["price"] == d["previous_swing_high"]["price"] == 106
    assert d["last_swing_low"]["price"] == d["previous_swing_low"]["price"] == 96
    etiquetas = (d["state"], _pivot_structure(cierres, cierres))
    assert "LH_LL" not in etiquetas and "LH/LL" not in etiquetas, etiquetas


# (b) LAS NUEVE COMBINACIONES -------------------------------------------------------------------
@pytest.mark.parametrize("bajo", SIGNOS)
@pytest.mark.parametrize("alto", SIGNOS)
def test_b_las_nueve_combinaciones(alto, bajo):
    a, b = SIGNOS[alto], SIGNOS[bajo]
    serie = _onda((106.0, 106.0 + a), (96.0, 96.0 + b))
    d = _estado(serie)
    assert (d["last_swing_high"]["price"], d["last_swing_low"]["price"]) == (106 + a, 96 + b)
    assert d["swing_count"] == {"highs": 2, "lows": 2}
    esperado = {(1, 1): "HH_HL", (-1, -1): "LH_LL"}.get((a, b), "mixed")
    patron = _pivot_structure(serie, serie)
    assert d["state"] == esperado
    assert patron == {"HH_HL": "HH/HL", "LH_LL": "LH/LL", "mixed": "mixta"}[esperado]
    # Voto de la capa y componente de estructura del swing.
    assert _PIV_VOTE.get(patron) is {"HH_HL": True, "LH_LL": False, "mixed": None}[esperado]
    r = compute_swing_score({"structure_detail": {"horizons": {"1d": d, "3d": d}}})
    comp = next(c for c in r["components"] if c["name"] == "Estructura 1d/3d")
    assert comp["contribution"] == {"HH_HL": 25, "LH_LL": -25, "mixed": 0}[esperado]
    assert comp["status"] == ("neutral" if esperado == "mixed" else "signal")
    # Niveles: continuacion e invalidacion solo con direccion; en mixed quedan como referencia.
    if esperado == "LH_LL":
        assert (d["bos_level"], d["choch_level"], d["invalidation_level"]) == (95, 105, 105)
    elif esperado == "HH_HL":
        assert (d["bos_level"], d["choch_level"], d["invalidation_level"]) == (107, 97, 97)
    else:
        assert (d["bos_level"], d["choch_level"]) == (106 + a, 96 + b)
        assert d["invalidation_level"] is None and d["distance_to_invalidation_pct"] is None
        # Ningun evento de estructura, cierre donde cierre el precio.
        for cierre in (50.0, 102.0, 200.0):
            assert _structure_event(_estado(serie, cierre)) == (None, None)


# (b) BORDE EXACTO: un tick a cada lado del empate -----------------------------------------------
@pytest.mark.parametrize(("tick", "esperado"), [(0.01, "HH_HL"), (0.0, "mixed"), (-0.01, "LH_LL")])
def test_b_un_tick_a_cada_lado(tick, esperado):
    assert _estado(_onda((106.0, 106.0 + tick), (96.0, 96.0 + tick)))["state"] == esperado


def test_b_una_meseta_es_un_solo_giro_y_no_un_descenso():
    # TAB-1 (F3): dos barras seguidas con el mismo maximo (y luego el mismo minimo) son UN maximo y UN minimo: aun no hay con que compararlos.
    serie = [100.0, 103.0, 106.0, 106.0, 103.0, 100.0, 96.0, 96.0, 100.0, 103.0]
    d = _estado(serie)
    assert (d["state"], d["invalidation_level"], d["swing_count"]) == (None, None, {"highs": 1, "lows": 1})


# (b) AUSENTE ------------------------------------------------------------------------------------
def test_b_sin_dos_pivotes_no_hay_estado_ni_niveles():
    d = _estado([100.0, 101.0, 102.0, 103.0, 102.0, 101.0])
    claves = ("state", "bos_level", "choch_level", "invalidation_level",
              "distance_to_bos_pct", "distance_to_invalidation_pct")
    assert [d[c] for c in claves] == [None] * 6
    assert _pivot_structure([100.0, None, 102.0], [1.0, 2.0, 3.0]) is None


@pytest.mark.asyncio
async def test_b_el_sesgo_por_horizonte_de_un_empate_es_null(monkeypatch):
    empate = _estado(_onda((106.0, 106.0), (96.0, 96.0)))

    async def detalle(conn, symbol, as_of=None):
        return {"horizons": {"4h": {**empate, "group": "med"}}}

    monkeypatch.setattr(scalp_logic, "structure_detail", detalle)
    r = await horizon_structure(object(), "BTCUSDT_PERP.A", CORTE)
    assert (r["4h"]["structure"], r["4h"]["bias"]) == ("mixed", None)


# (b) LA MISMA REGLA EN LAS LIQUIDACIONES: el empate votaba bajista ---------------------------------
class _SoloLiquidaciones:
    def __init__(self, largos, cortos):
        self.fila = {"long_liq": largos, "short_liq": cortos}

    async def fetch(self, sql, *args):
        return []

    async def fetchval(self, sql, *args):
        return None

    async def fetchrow(self, sql, *args):
        return self.fila


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("largos", "cortos", "voto", "sesgo"),
    [
        (5.0, 5.0, None, "neutral"),
        (5.0, 5.01, True, "alcista"),
        (5.01, 5.0, False, "bajista"),
        (0.0, 0.0, None, "neutral"),
        (None, None, None, None),  # L75: ni una fila no es un empate a 0 (el de arriba): la capa no tiene sesgo
    ],
)
async def test_b_liquidaciones_iguales_no_votan(largos, cortos, voto, sesgo):
    r = await market_structure(_SoloLiquidaciones(largos, cortos), "BTCUSDT_PERP.A", CORTE)
    micro, mid = r["layers"][0], r["layers"][1]
    assert (micro["components"]["liq15m"], micro["bias"]) == (voto, sesgo)
    assert (mid["components"]["liq4h"], mid["bias"]) == (voto, sesgo)


# (c) DIFERENCIAL: sin empates, todo como antes salvo la invalidacion de «mixed» ---------------------
def test_c_sin_empates_solo_cambia_la_invalidacion_de_mixed():
    azar, vistos = random.Random(11), set()
    for _ in range(400):
        serie = [100 + azar.random() * 10 for _ in range(60)]  # sin dos valores iguales
        d = _estado(serie, 105.0)
        hh = d["last_swing_high"]["price"] > d["previous_swing_high"]["price"]
        hl = d["last_swing_low"]["price"] > d["previous_swing_low"]["price"]
        viejo = "HH_HL" if hh and hl else ("LH_LL" if not hh and not hl else "mixed")
        alto, bajo = d["last_swing_high"]["price"], d["last_swing_low"]["price"]
        bos, choch = (bajo, alto) if viejo == "LH_LL" else (alto, bajo)
        assert d["state"] == viejo
        assert (d["bos_level"], d["choch_level"]) == pytest.approx((bos, choch), abs=1e-6)
        assert d["invalidation_level"] == (None if viejo == "mixed" else d["choch_level"])
        vistos.add(viejo)
    assert vistos == {"HH_HL", "LH_LL", "mixed"}
