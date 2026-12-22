"""L39 · /api/level/breakout: las 48 h y los dos cierres seguidos se cuentan por tiempo, no por filas.

Z3-23: con velas de 4 h ausentes, las 12 filas siguientes al intento duraban mas de 48 h, y dos cierres
separados por un hueco (o viejos) contaban como consecutivos, en la tasa base y en la lista en vivo.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest

from app.breakout import (
    ATTEMPT_LOOKBACK,
    CONFIRM_CLOSES,
    OUTCOME_HORIZON,
    _confirmation_checks,
    breakout_read,
    build_corpus,
    classify_outcome,
    find_attempts,
)
from app.interpretation import number

BAR_STEP = timedelta(hours=4)
T0 = datetime(2026, 9, 1, tzinfo=UTC)
INTENTO = {"index": 0, "level": 100}


def _vela(i, cierre, **extra):
    return {"ts": T0 + BAR_STEP * i, "close": cierre, "high": 102, "low": 98,
            "volume": 100, "buy_volume": 70, **extra}


def _tras(barras):
    """El instante en que acaba la ultima vela de la lista."""
    return barras[-1]["ts"] + BAR_STEP


def _sostenimiento(barras, as_of, arriba=True, nivel=100):
    return next(c for c in _confirmation_checks(barras, nivel, arriba, {}, as_of) if c["key"] == "sostenimiento")


# ----------------------------------------------------------------- el hallazgo
def test_no_hay_dos_cierres_consecutivos_si_falta_el_de_las_48_horas():
    """La prueba 23 del hallazgo; en vivo, con el reloj en el final de la ultima vela."""
    barras = [_vela(i, 101 if i >= 11 else 99) for i in range(14)]
    assert classify_outcome(barras[:13], INTENTO, True) == "sostenida"
    con_hueco = barras[:12] + barras[13:]
    assert classify_outcome(con_hueco, INTENTO, True) is None
    assert _sostenimiento(con_hueco, _tras(con_hueco))["met"] is False
    assert _sostenimiento(barras, _tras(barras))["met"] is True


# ----------------------------------------------------------------- el horizonte
@pytest.mark.parametrize("falta", range(1, OUTCOME_HORIZON + 1))
@pytest.mark.parametrize("cierres", ["sostenida", "falsa", "rechazo"])
def test_un_hueco_en_cualquier_paso_del_horizonte_deja_el_intento_fuera(falta, cierres):
    """1 es justo despues del intento y 12 la ultima vela; detras hay filas de sobra que antes las suplian."""
    valor = {"sostenida": lambda i: 101, "falsa": lambda i: 101 if i < 5 else 99, "rechazo": lambda i: 99}[cierres]
    barras = [_vela(0, 99)] + [_vela(i, valor(i)) for i in range(1, 30)]
    assert classify_outcome(barras, INTENTO, True) == cierres
    assert classify_outcome([b for b in barras if b is not barras[falta]], INTENTO, True) is None


def test_un_hueco_fuera_del_horizonte_no_toca_el_resultado():
    barras = [_vela(i, 99 if i < 6 else 101) for i in range(20)]
    intento = {"index": 4, "level": 100}
    assert classify_outcome(barras, intento, True) == "sostenida"
    sin_antes = barras[:2] + barras[3:]
    assert classify_outcome(sin_antes, {"index": 3, "level": 100}, True) == "sostenida"
    assert classify_outcome(barras[:17] + barras[18:], intento, True) == "sostenida"


def test_filas_repetidas_o_desordenadas_dan_lo_mismo():
    azar = random.Random(39)
    barras = [_vela(i, 101 if i >= 11 else 99) for i in range(13)]
    # Repetir la vela de 101 no fabrica un segundo cierre: la 12 es 99.
    una_sola = [_vela(i, 101 if i == 11 else 99) for i in range(13)]
    assert classify_outcome(una_sola[:12] + [dict(una_sola[11])] + una_sola[12:], INTENTO, True) == "rechazo"
    for _ in range(50):
        resto = barras[1:] + azar.sample(barras, 5)
        azar.shuffle(resto)
        assert classify_outcome([barras[0], *resto], INTENTO, True) == "sostenida"


def _larga(ciclos=14, desde=0):
    precios = []
    for c in range(ciclos):
        precios += [100.0 + c] * ATTEMPT_LOOKBACK + [112.0 + c] + [(116.0 if c % 2 else 95.0) + c] * (OUTCOME_HORIZON + 2)
    return [{"ts": T0 + BAR_STEP * (desde + i), "close": p, "high": p + 1, "low": p - 1,
             "volume": 1000.0, "buy_volume": 500.0} for i, p in enumerate(precios)]


def _al_azar(azar, n):
    precio, barras = 100.0, []
    for i in range(n):
        precio *= 1 + azar.gauss(0, 0.01)
        barras.append({"ts": T0 + BAR_STEP * i, "close": precio, "high": precio * (1 + azar.random() / 100),
                       "low": precio * (1 - azar.random() / 100), "volume": 10.0, "buy_volume": 5.0})
    return barras


@pytest.mark.parametrize("resultado", ["sostenida", "falsa", "rechazo"])
def test_el_corpus_pierde_solo_los_intentos_incompletos(resultado):
    """Ni exito, ni fallo, ni en curso: el intento con el hueco no esta, y los ya resueltos siguen igual."""
    barras = _al_azar(random.Random(5), 1800)

    def resueltos(filas):
        return {filas[a["index"]]["ts"]: r for a in find_attempts(filas, True)
                if (r := classify_outcome(filas, a, True)) is not None}

    antes = resueltos(barras)
    intento = [ts for ts, r in antes.items() if r == resultado][-1]
    falta = intento + BAR_STEP * OUTCOME_HORIZON
    con_hueco = [b for b in barras if b["ts"] != falta]
    despues = resueltos(con_hueco)
    assert intento not in despues
    # Los de antes del hueco: fuera los que lo tienen en su horizonte, identicos los demas.
    previos = {ts: r for ts, r in antes.items() if ts + BAR_STEP * OUTCOME_HORIZON < falta}
    assert len(previos) >= 3
    assert {ts: r for ts, r in despues.items() if ts < falta} == previos
    corpus = build_corpus({"A": con_hueco}, True)
    assert [f["outcome"] for f in corpus] == list(despues.values())


def test_breakout_read_no_depende_del_orden_ni_de_las_repetidas():
    barras = _larga()
    revueltas = barras + barras[40:90]
    random.Random(7).shuffle(revueltas)
    ahora = _tras(barras)
    esperado = breakout_read({"A": barras, "B": barras}, barras, 110.0, True, as_of=ahora)
    assert esperado["available"] is True
    assert breakout_read({"A": revueltas, "B": revueltas}, revueltas, 110.0, True, as_of=ahora) == esperado


# ----------------------------------------------------------------- en vivo
@pytest.mark.parametrize("arriba", [True, False])
def test_en_vivo_hacen_falta_las_dos_ultimas_velas_cerradas(arriba):
    fuera, dentro = (101, 99) if arriba else (99, 101)
    barras = [_vela(i, fuera if i >= 8 else dentro) for i in range(10)]
    fin = _tras(barras)

    def lee(filas, as_of):
        c = _sostenimiento(filas, as_of, arriba)
        return c["met"], c["detail"]

    seguidas = (True, "2 de los últimos 2 cierres fuera del nivel.")
    assert lee(barras, fin) == seguidas
    assert lee(barras, fin + BAR_STEP - timedelta(seconds=1)) == seguidas
    # Ya cerro otra vela y no esta: las dos filas son viejas.
    assert lee(barras, fin + BAR_STEP) == (
        False, "Sin 2 cierres seguidos que medir: no hay vela de 4 h con apertura 2026-09-02 16:00Z.")
    # Hueco entre los dos cierres de confirmacion.
    assert lee(barras[:8] + barras[9:], fin) == (
        False, "Sin 2 cierres seguidos que medir: no hay vela de 4 h con apertura 2026-09-02 08:00Z.")
    assert lee(barras[:9], fin)[0] is False
    assert lee(barras, fin + 9 * BAR_STEP)[0] is False
    # Repetida: una sola vela fuera no son dos cierres.
    una = [_vela(i, fuera if i == 9 else dentro) for i in range(10)]
    assert lee(una + [dict(una[9])], fin) == (False, "1 de los últimos 2 cierres fuera del nivel.")
    assert lee(list(reversed(barras)), fin) == seguidas


def test_sin_as_of_manda_el_reloj():
    """Sin instante, la ultima cerrada se mide contra ahora (level_breakout pasa el suyo: tests/test_slcr_breakout.py)."""
    paso = BAR_STEP.total_seconds()
    while True:  # si la vela de 4 h cambia entre medias, se repite con la nueva (L18: no se salta)
        vela = datetime.now(UTC).timestamp() // paso
        cerrada = datetime.fromtimestamp(vela * paso, UTC) - BAR_STEP
        frescas = [{**_vela(0, 101), "ts": cerrada - BAR_STEP * k} for k in range(5, -1, -1)]
        viejas = [{**b, "ts": b["ts"] - 3 * BAR_STEP} for b in frescas]
        leidas = _sostenimiento(frescas, None)["met"], _sostenimiento(viejas, None)["met"]
        if datetime.now(UTC).timestamp() // paso == vela:
            break
    assert leidas == (True, False)


# ----------------------------------------------------------------- serie completa: igual que antes
def _clasifica_por_filas(bars, attempt, upward):
    """classify_outcome de aa328505, tal cual."""
    index, level = attempt["index"], attempt["level"]
    future = bars[index + 1 : index + 1 + OUTCOME_HORIZON]
    if len(future) < OUTCOME_HORIZON:
        return None
    beyond = [
        (number(b["close"]) > level) if upward else (number(b["close"]) < level) for b in future
    ]
    run = 0
    confirmed = False
    for flag in beyond:
        run = run + 1 if flag else 0
        if run >= CONFIRM_CLOSES:
            confirmed = True
            break
    if confirmed and beyond[-1]:
        return "sostenida"
    if confirmed:
        return "falsa"
    return "rechazo"


def _seguidos_por_filas(bars, level, upward):
    """El recuento de «sostenimiento» de aa328505, tal cual."""
    recent_closes = [number(b["close"]) for b in bars[-CONFIRM_CLOSES:]]
    closes_beyond = sum((c > level) if upward else (c < level) for c in recent_closes)
    return closes_beyond >= CONFIRM_CLOSES, f"{closes_beyond} de los últimos {CONFIRM_CLOSES} cierres fuera del nivel."


def test_con_la_serie_completa_no_cambia_nada():
    """2.400 series al azar sin huecos contra la funcion anterior: 0 diferencias, y salen los cuatro casos."""
    azar = random.Random(2026)
    vistos: dict[str | None, int] = {}
    for _ in range(2400):
        barras = _al_azar(azar, azar.randrange(ATTEMPT_LOOKBACK + 2, 90))
        for arriba in (True, False):
            intentos = find_attempts(barras, arriba)
            intentos.append({"index": azar.randrange(len(barras)), "level": barras[-1]["close"], "atr": 1.0})
            for intento in intentos:
                viejo = _clasifica_por_filas(barras, intento, arriba)
                assert classify_outcome(barras, intento, arriba) == viejo
                vistos[viejo] = vistos.get(viejo, 0) + 1
            nivel = azar.choice(barras[-6:])["close"]
            c = _sostenimiento(barras, _tras(barras), arriba, nivel)
            assert (c["met"], c["detail"]) == _seguidos_por_filas(barras, nivel, arriba)
    assert set(vistos) == {None, "sostenida", "falsa", "rechazo"} and min(vistos.values()) > 200, vistos
