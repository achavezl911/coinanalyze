"""HAL-2 · SLCR-N1: el hipotetico a mercado de una limite que no se lleno se sirve, con un `hasta` pasado, como estaba entonces.

La vara es la peticion viva con el reloj de la base en `hasta` y las velas posteriores borradas (tests/test_slcr_entradas.py)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from test_entradas_resolutor import T, fila
from test_entradas_resultados_postgres import _reloj, base, registra, siembra  # noqa: F401 (base: accesorio)
from test_slcr_entradas import CADUCA, _vivo, pide, resultado

from app.entradas import resolutor as RES
from app.entradas import resultados as RS

MIN, SEG, US = timedelta(minutes=1), timedelta(seconds=1), timedelta(microseconds=1)
# la limite de 99,6 no se cruza: T1 antes de llenarse, invalidada (cierra la vela del perfil en contra) o caducada
CASOS = {
    "t1": ({"2026-10-12T20:30": (100.0, 102.5, 100.0, 102.0)}, 31),
    "t1_y_t2": ({"2026-10-12T20:30": (100.0, 102.5, 100.0, 102.0), "2026-10-12T21:00": (102.0, 103.5, 102.0, 103.0)}, 31),
    "t1_t2_y_t3": ({"2026-10-12T20:30": (100.0, 104.5, 100.0, 102.0)}, 31),
    "caduca": ({}, 240),
}


def _hipotetico(r: dict) -> dict:
    return r["a_favor"]["hipotetico_a_mercado"]


def _limite() -> dict:
    return fila(tipo="limite", precio_limite=99.6)


@pytest.mark.parametrize("podadas", [False, True])
@pytest.mark.parametrize("caso", CASOS)
async def test_va_como_estaba_en_hasta(base, caso, podadas):  # noqa: F811
    cambios, minuto = CASOS[caso]
    await registra(base, _limite())
    await siembra(base, _limite(), cambios)
    sale = T + minuto * MIN  # cuando cierra la vela en que se supo que no se llenaba
    asentada = sale + RES.ASENTAMIENTO
    fin = CADUCA + MIN + RES.ASENTAMIENTO  # el plan entero, asentado
    cortes = [sale, sale + US, sale + MIN, sale + 20 * MIN, asentada - US, asentada, asentada + US, asentada + MIN, fin - US, fin, fin + US]
    # el reloj de la base sigue andando: lo de un microsegundo antes de asentarse se mira medio minuto antes
    vivos = {h: await _vivo(base, h - 30 * SEG if h in (asentada - US, fin - US) else h) for h in cortes}
    await _reloj(base, fin + timedelta(days=9))
    if podadas:
        await RS.asentar_pendientes(base)
        await base.execute("DELETE FROM ohlcv")
    firmezas = set()
    for h in cortes:
        r = resultado(await pide(base, h))
        assert r["salida"] == vivos[h]["salida"] == RES.LIMITE_NO_LLENADA and r["firmeza"] == RES.FINAL, h
        mio, suyo = _hipotetico(r), _hipotetico(vivos[h])
        if podadas and h < fin:  # sin velas no se puede saber si T2 y T3 habian acabado: no se afirma
            assert mio["firmeza"] == RES.PROVISIONAL
            mio = {**mio, "firmeza": suyo["firmeza"]}
        assert mio == suyo, h
        firmezas.add(_hipotetico(r)["firmeza"])
    assert firmezas == {RES.PROVISIONAL, RES.FINAL}


async def test_lo_que_el_hipotetico_hizo_despues_no_se_nombra(base):  # noqa: F811
    """Cierra la vela de 15 min en contra a las 20:44: la limite ya no vale, y el hipotetico sale a la apertura siguiente, cuyo
    minuto aun no ha cerrado."""
    cambios = {"2026-10-12T20:44": (100.0, 100.0, 99.61, 99.61)}
    f = _limite()
    f["foto"]["plan"]["invalidacion"]["nivel"] = 99.7
    await registra(base, f)
    await siembra(base, f, cambios)
    h = T + 45 * MIN
    vivos = {x: await _vivo(base, x) for x in (h, h + MIN - US, h + MIN)}
    await _reloj(base, CADUCA + timedelta(days=9))
    for podadas in (False, True):
        if podadas:
            await RS.asentar_pendientes(base)
            await base.execute("DELETE FROM ohlcv")
        for x, vivo in vivos.items():
            r = _hipotetico(resultado(await pide(base, x)))
            assert r == _hipotetico(vivo) and (r["salida"] is None) is (x < h + MIN) and r["firmeza"] == RES.PROVISIONAL, x


async def test_sin_hasta_o_con_uno_futuro_como_siempre(base):  # noqa: F811
    await registra(base, _limite())
    await siembra(base, _limite(), CASOS["t1"][0])
    ahora = CADUCA + timedelta(days=9)
    await _reloj(base, ahora)
    r = resultado(await pide(base))
    assert _hipotetico(r)["firmeza"] == r["firmeza"] == RES.FINAL
    assert resultado(await pide(base, ahora)) == resultado(await pide(base, ahora + timedelta(days=1))) == r
