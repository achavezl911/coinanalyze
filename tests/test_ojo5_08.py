"""OJO5-08. Una rafaga cuyas velas llegan mas de 15 min tarde y al otro lado de la medianoche UTC no se registra nunca:
Bot.tic_centinela adelanta `desde_minuto` a ahora - 15 aunque la vela siga sin llegar, y desde las 00:15Z solo mira el dia de
hoy. A cualquier otra hora la misma tardanza si la deja en bot_evento (mira el dia entero)."""

import pytest
from comun import base, sv  # noqa: F401
from test_bot import _filas

from app.bot import centinela as cen

DIA = 29_870_000 // 1440 * 1440


async def _mete(db, filas, desde, hasta):
    await db.executemany(
        "INSERT INTO ohlcv VALUES (to_timestamp($1::bigint * 60), $2, '1min', $3, $4, $5, $6::float8 + $7::float8, $6)",
        [(m, cen.SIMBOLO[a], *x) for a, f in filas.items() for m, x in f.items() if desde <= m < hasta])


async def _registradas(db, monkeypatch, minuto: int) -> list:
    """Una rafaga en `minuto`; las velas se paran 5 min antes y llegan todas juntas 30 min despues. El bot, vivo, un tic por
    minuto desde 10 min antes hasta 45 despues."""
    filas = _filas(DIA - cen.CALIENTA, minuto - DIA + cen.CALIENTA + 60, rafaga=minuto)
    corte, llegan = minuto - 5, minuto + 30
    await _mete(db, filas, DIA - cen.CALIENTA, corte)
    bot = sv.Bot({}, db, None)
    for ahora in range(minuto - 10, minuto + 46):
        if ahora == llegan:
            await _mete(db, filas, corte, llegan)
        elif ahora > llegan:
            await _mete(db, filas, ahora - 1, ahora)
        monkeypatch.setattr(sv.time, "time", lambda a=ahora: a * 60 + 20)
        await bot.tic_centinela()
        await bot.latido()
    return [tuple(f) for f in await db.fetch("SELECT symbol, (extract(epoch FROM minuto)::bigint / 60)::int FROM bot_evento"
                                             " WHERE tipo = 'rafaga' ORDER BY symbol")]


@pytest.mark.parametrize("minuto", [DIA + 700, DIA + 1380])
async def test_control_la_misma_tardanza_dentro_del_dia_queda_registrada(base, monkeypatch, minuto):  # noqa: F811
    assert await _registradas(base, monkeypatch, minuto) == [(a, minuto) for a in cen.ACTIVOS]


async def test_la_rafaga_de_las_2350_que_llega_a_las_0020_queda_registrada(base, monkeypatch):  # noqa: F811
    minuto = DIA + 1430
    vistas = await _registradas(base, monkeypatch, minuto)
    assert vistas == [(a, minuto) for a in cen.ACTIVOS], f"rafagas de las 23:50Z en bot_evento: {vistas}"
