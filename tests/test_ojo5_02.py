"""OJO5-02. El aviso «a X % del stop» (y el de la liquidacion) se guarda por simbolo, lado, entrada y nivel, 30 dias y sin la
vida. Una posicion NUEVA abierta a la misma entrada y con el mismo stop que una de antes (limites a precio redondo) no
recibe ninguno: Bot.clave_aviso y Bot.seguridad de app/bot/servicio.py."""

import time

import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401

H = 60 * M


async def _vida(bot, mundo, monkeypatch, t, entrada, stop, marca, **kw):
    """Abre lejos del stop, el precio llega a `marca` y la posicion desaparece. -> los avisos de esa vida."""
    antes = len(mundo.textos)
    mundo.posiciones = [pos(entrada, t, stop=stop, **kw)]
    await tic(bot, monkeypatch, t + M)
    mundo.posiciones = [pos(entrada, t, marca=marca, stop=stop, **kw)]
    await tic(bot, monkeypatch, t + 2 * M)
    mundo.posiciones = []
    cierre = t + 2 * M + 30_000
    mundo.ops.append({"symbol": "SOLUSDT", "orderId": f"o{t}", "side": "Sell", "closedSize": "3", "avgEntryPrice": str(entrada),
                      "avgExitPrice": str(marca), "closedPnl": "-6.0", "leverage": "50", "createdTime": str(cierre),
                      "updatedTime": str(cierre)})
    for n in range(3, 45):  # vacia, con su fila de closed-pnl y pasada la espera: el bot la da por CERRADA
        await tic(bot, monkeypatch, t + n * M)
    assert any(x.startswith("CERRADA SOLUSDT LARGO: -6.00 USD") for x in mundo.textos[antes:])
    return [x for x in mundo.textos[antes:] if "del stop" in x or "de la liquidacion" in x]


async def _bot(db, mundo):
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    return bot


@pytest.mark.parametrize("reinicio", [False, True])
async def test_control_otra_entrada_si_avisa(base, monkeypatch, reinicio):  # noqa: F811
    mundo, t = Mundo([]), int(time.time() * 1000) // M * M - 30 * H
    bot = await _bot(base, mundo)
    assert len(await _vida(bot, mundo, monkeypatch, t, 150, 148, 148.1)) == 1
    bot = await _bot(base, mundo) if reinicio else bot
    assert len(await _vida(bot, mundo, monkeypatch, t + 24 * H, 150.01, 148, 148.1)) == 1


@pytest.mark.parametrize("reinicio", [False, True])
async def test_la_posicion_de_hoy_avisa_aunque_la_de_ayer_tuviera_la_misma_entrada_y_stop(base, monkeypatch, reinicio):  # noqa: F811
    mundo, t = Mundo([]), int(time.time() * 1000) // M * M - 30 * H
    bot = await _bot(base, mundo)
    assert len(await _vida(bot, mundo, monkeypatch, t, 150, 148, 148.1)) == 1
    bot = await _bot(base, mundo) if reinicio else bot
    hoy = await _vida(bot, mundo, monkeypatch, t + 24 * H, 150, 148, 148.1)
    vidas = await base.fetchval("SELECT count(DISTINCT posicion) FROM bot_evaluacion WHERE tipo = 'veredicto'")
    assert len(hoy) == 1, f"{vidas} vidas distintas para el bot, y avisos de stop en la segunda: {hoy}"


async def test_la_liquidacion_de_la_posicion_de_hoy_tambien_avisa(base, monkeypatch):  # noqa: F811
    mundo, t = Mundo([]), int(time.time() * 1000) // M * M - 30 * H
    bot = await _bot(base, mundo)
    kw = {"liqPrice": "147.5"}
    primera = await _vida(bot, mundo, monkeypatch, t, 150, 140, 147.7, **kw)
    assert any("de la liquidacion" in x for x in primera)
    hoy = await _vida(bot, mundo, monkeypatch, t + 24 * H, 150, 140, 147.7, **kw)
    assert any("de la liquidacion" in x for x in hoy), f"avisos de la segunda posicion: {hoy}"
