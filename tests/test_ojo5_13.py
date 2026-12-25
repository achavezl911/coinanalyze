"""OJO5-13. Con dos posiciones de la misma moneda (cobertura) una rafaga solo escala la primera del diccionario, y el mensaje
«ESCALADO SOLUSDT» no dice de cual habla (Bot.rafaga y Bot.escala). La otra queda sin aviso."""

import time

import pytest
from comun import ENTORNO, M, Mundo, _espera, base, pos, sv, tic  # noqa: F401
from test_bot import _filas

from app.bot import centinela as cen


async def _rafaga(db, monkeypatch, lados):
    t = int(time.time() * 1000) // M * M - 24 * 60 * M
    t -= t % (1440 * M)
    minuto = t // M + 300
    mundo = Mundo([pos(150, t + 200 * M + k, lado=lado, stop=140 if lado == "Buy" else 160, positionIdx=k) for k, lado in enumerate(lados)])
    pedidos = []
    mundo.falla.append(lambda ruta, r: pedidos.append(r.content.decode()) if ruta == "/v1/messages" else None)
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    await tic(bot, monkeypatch, (minuto - 5) * M)
    assert len(bot.pos) == len(lados)
    pedidos.clear()
    filas = _filas(t // M - cen.CALIENTA, 600, rafaga=minuto)
    await db.executemany(
        "INSERT INTO ohlcv VALUES (to_timestamp($1::bigint * 60), $2, '1min', $3, $4, $5, $6::float8 + $7::float8, $6)",
        [(m, cen.SIMBOLO[a], *x) for a, f in filas.items() for m, x in f.items() if m <= minuto])
    monkeypatch.setattr(sv.time, "time", lambda: (minuto + 1) * 60 + 20)
    await bot.tic_centinela()
    await _espera(bot)
    return [x for x in mundo.textos if x.startswith("ESCALADO SOLUSDT")], [p for p in pedidos if "ESCALA" in p]


@pytest.mark.parametrize("lado", ["Buy", "Sell"])
async def test_control_una_posicion_un_escalado(base, monkeypatch, lado):  # noqa: F811
    textos, pedidos = await _rafaga(base, monkeypatch, [lado])
    assert len(textos) == 1 and len(pedidos) == 1


async def test_con_las_dos_abiertas_se_escalan_las_dos_o_se_dice_cual(base, monkeypatch):  # noqa: F811
    textos, _ = await _rafaga(base, monkeypatch, ["Buy", "Sell"])
    dicho = " ".join(textos)
    assert len(textos) == 2 or "LARGO" in dicho or "CORTO" in dicho, f"dos posiciones abiertas y esto es todo: {textos}"
