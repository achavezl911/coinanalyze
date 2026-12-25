"""OJO5-06. CERRADA y CORRECCION (la cifra de una posicion real) salen con un solo intento: si Telegram contesta 429 o 502 en ese
momento, el resultado no llega nunca, y como Bot.manda no apunta un rechazo por codigo, ni /estado ni el parte lo dicen."""

import time

import httpx
import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401


async def _cierre(db, monkeypatch, rechaza):
    """Una posicion que abre, cierra con -6.00 USD, y 90 min de tics. `rechaza`: lo que Telegram contesta UNA vez a CERRADA."""
    t = int(time.time() * 1000) // M * M - 180 * M
    mundo = Mundo([pos(150, t, marca=149.5, stop=147)])
    rechazos = []

    def tele(ruta, r):
        if rechaza and not rechazos and ruta.endswith("/sendMessage") and b"CERRADA" in r.content:
            rechazos.append(1)
            return rechaza()
    mundo.falla.append(tele)
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    await tic(bot, monkeypatch, t + M)
    mundo.posiciones = []
    mundo.ops.append({"symbol": "SOLUSDT", "orderId": "o1", "side": "Sell", "closedSize": "3", "avgEntryPrice": "150", "avgExitPrice": "148",
                      "closedPnl": "-6.0", "leverage": "50", "createdTime": str(t + 2 * M), "updatedTime": str(t + 2 * M)})
    for n in range(3, 95):
        await tic(bot, monkeypatch, t + n * M)
    assert await db.fetchval("SELECT pnl_usd FROM bot_evaluacion WHERE tipo = 'cierre'") == -6.0
    return bot, [x for x in mundo.textos if x.startswith("CERRADA")], rechazos


async def test_control_con_telegram_sano_llega_una_vez(base, monkeypatch):  # noqa: F811
    _, llegadas, _ = await _cierre(base, monkeypatch, None)
    assert len(llegadas) == 1 and "-6.00 USD" in llegadas[0]


@pytest.mark.parametrize("codigo", [429, 502])
async def test_un_rechazo_no_pierde_la_cifra_del_cierre_sin_decirlo(base, monkeypatch, codigo):  # noqa: F811
    bot, llegadas, rechazos = await _cierre(base, monkeypatch, lambda: httpx.Response(codigo, json={"parameters": {"retry_after": 1}}))
    apuntado = [e for e in bot.estado["errores"].values() if "TELEGRAM" in str(e)]
    assert rechazos and (llegadas or apuntado), f"90 min despues: CERRADA llegadas {llegadas}, errores en /estado {apuntado}"
