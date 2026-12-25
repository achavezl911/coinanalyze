"""SEN-1 (OJO6-04) · el retest que se dice es el del episodio que se juzga: empieza a buscarse en la vela que lo abre."""

import random

import pytest

from app import setups as S

ZONA = {"low": 99.0, "high": 100.0, "center": 99.5}
PASO = 900
DENTRO, FUERA, ALTA, TOCA = (99.2, 99.4, 98.9), (101.0, 101.2, 100.8), (102.0, 102.2, 101.7), (100.4, 100.7, 100.1)


def mide(formas: list[tuple], setup: str = "ruptura", lado: str = "long", atr: float | None = 1.0) -> dict:
    barras = [{"ts": 1_800_000_000 + i * PASO, "open": None, "close": c, "high": h, "low": lo} for i, (c, h, lo) in enumerate(formas)]
    return S.setup_observables(direction=lado, setup=setup, zone=ZONA, bundle={"timeframe": "15m", "bar_seconds": PASO, "bars": barras, "atr": atr,
                                                                              "pivots": {}, "source": "doble", "as_of": ""})["retest_done"]


def vela(r: dict) -> int:
    return (r["retest_time"] - 1_800_000_000) // PASO


def test_el_de_la_ruptura_vieja_no_vale_y_el_de_esta_si():
    vieja = [DENTRO, FUERA, TOCA, FUERA, DENTRO]
    assert (mide([*vieja, FUERA, ALTA])["value"], mide([*vieja, FUERA, ALTA])["retest_status"]) == (False, "not_yet")
    r = mide([*vieja, FUERA, TOCA, ALTA])
    assert (r["value"], vela(r)) == (True, 6)
    assert mide(vieja[:-1])["value"] is True  # el de la vieja, mientras la vieja es la que se juzga


def test_la_vela_que_rompe_no_es_su_propio_retest_y_hace_falta_reaccion():
    assert mide([DENTRO, TOCA])["value"] is None  # la de apertura es la ultima: sin periodo posterior
    assert mide([DENTRO, TOCA, ALTA])["value"] is False  # la que rompe queda cerca, pero romper no es volver
    assert mide([DENTRO, FUERA, TOCA])["value"] is False  # volvio y nadie ha reaccionado todavia
    assert mide([DENTRO, FUERA, TOCA, FUERA])["value"] is True


def test_sin_episodio_vivo_no_hay_retest_que_decir():
    n = S.EPISODIO_MAX_VELAS
    cola = [FUERA, TOCA]
    assert mide([DENTRO, *cola, *[ALTA] * (n - 1)])["value"] is True  # la que rompe es la ultima que aun cuenta
    r = mide([DENTRO, *cola, *[ALTA] * n])
    assert (r["value"], r["retest_status"], r["coverage"]) == (None, "none", "sin ruptura en el episodio que se juzga")
    assert mide([DENTRO, DENTRO])["value"] is None and mide([])["value"] is None
    assert mide([FUERA, TOCA, ALTA])["value"] is None  # no se ve el cruce: no se sabe de que ruptura seria


@pytest.mark.parametrize("semilla", range(3))
def test_con_una_sola_ruptura_lo_anterior_no_cambia_nada_y_el_orden_tampoco(semilla):
    azar = random.Random(semilla)
    for _ in range(60):
        despues = [azar.choice((FUERA, ALTA, TOCA)) for _ in range(azar.randint(1, 12))]
        corta, larga = mide([DENTRO, FUERA, *despues]), mide([DENTRO] * 20 + [FUERA, *despues])
        assert (corta["value"], corta["retest_status"]) == (larga["value"], larga["retest_status"])
        con_vieja = mide([DENTRO, FUERA, TOCA, FUERA, DENTRO, FUERA, *despues])
        assert (con_vieja["value"], con_vieja["retest_status"]) == (corta["value"], corta["retest_status"])
