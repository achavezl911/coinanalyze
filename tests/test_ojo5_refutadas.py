"""OJO-5: lo que se sospecho, se probo y esta BIEN. Todas pasan."""

import time

import httpx
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401


def _op(orden, entrada, salida, q, pnl, ms, lado="Sell"):
    return {"symbol": "SOLUSDT", "orderId": orden, "side": lado, "closedSize": str(q), "avgEntryPrice": str(entrada),
            "avgExitPrice": str(salida), "closedPnl": str(pnl), "leverage": "50", "createdTime": str(ms), "updatedTime": str(ms)}


async def _bot(db, mundo):
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    return bot


def _t0():
    return int(time.time() * 1000) // M * M - 240 * M


async def test_el_precio_salta_el_stop_entre_dos_miradas_y_avisa(base, monkeypatch):  # noqa: F811
    t, mundo = _t0(), Mundo([])
    bot = await _bot(base, mundo)
    mundo.posiciones = [pos(150, t, stop=148)]
    await tic(bot, monkeypatch, t + M)
    mundo.posiciones = [pos(150, t, marca=146, stop=148)]
    await tic(bot, monkeypatch, t + 2 * M)
    aviso, = [x for x in mundo.textos if "del stop" in x]
    assert "a -1.35 % del stop" in aviso


async def test_un_aviso_de_stop_que_telegram_rechaza_se_repite_y_uno_dado_no_sale_otra_vez_tras_reiniciar(base, monkeypatch):  # noqa: F811
    t, mundo = _t0(), Mundo([pos(150, _t0(), marca=148.1, stop=148)])
    malas = [httpx.Response(502), httpx.Response(502)]
    mundo.falla.append(lambda ruta, r: malas.pop() if malas and b"del stop" in r.content else None)
    bot = await _bot(base, mundo)
    for n in range(1, 5):
        await tic(bot, monkeypatch, t + n * M)
    bot = await _bot(base, mundo)
    await tic(bot, monkeypatch, t + 6 * M)
    assert len([x for x in mundo.textos if "del stop" in x]) == 1


async def test_parciales_vuelta_de_lado_y_reinicio_dan_la_suma_de_cada_vida(base, monkeypatch):  # noqa: F811
    """Largo de 3 con un parcial; entre dos lecturas cierra el resto y se da la vuelta a corto; el bot se reinicia en medio."""
    t, mundo = _t0(), Mundo([])
    bot = await _bot(base, mundo)
    mundo.posiciones = [pos(150, t, stop=140)]
    await tic(bot, monkeypatch, t + M)
    mundo.ops.insert(0, _op("p1", 150, 152, 1, 1.8, t + M + 30_000))
    mundo.posiciones = [pos(150, t + M + 30_000, stop=140, cantidad="2")]
    await tic(bot, monkeypatch, t + 2 * M)
    mundo.ops.insert(0, _op("p2", 150, 149, 2, -2.3, t + 2 * M + 20_000))
    mundo.posiciones = [pos(149, t + 2 * M + 25_000, lado="Sell", stop=160)]
    bot = await _bot(base, mundo)
    for n in range(3, 12):
        await tic(bot, monkeypatch, t + n * M)
    mundo.ops.insert(0, _op("c1", 149, 148, 3, 2.5, t + 11 * M + 20_000, "Buy"))
    mundo.posiciones = []
    for n in range(12, 60):
        await tic(bot, monkeypatch, t + n * M)
    cerradas = sorted(x.split(" · ")[0] for x in mundo.textos if x.startswith("CERRADA"))
    assert cerradas == ["CERRADA SOLUSDT CORTO: +2.50 USD", "CERRADA SOLUSDT LARGO: -0.50 USD"]


async def test_abierta_y_cerrada_entre_dos_miradas_queda_en_bot_operacion(base, monkeypatch):  # noqa: F811
    t, mundo = _t0(), Mundo([])
    bot = await _bot(base, mundo)
    await tic(bot, monkeypatch, t)
    mundo.ops.insert(0, _op("x", 150, 151, 3, 2.7, t + 30_000))
    for n in range(1, 20):
        await tic(bot, monkeypatch, t + n * M)
    assert await base.fetchval("SELECT pnl_usd FROM bot_operacion WHERE orden = 'x'") == 2.7


async def test_una_lista_vacia_falsa_no_cierra_ni_reevalua(base, monkeypatch):  # noqa: F811
    t, mundo = _t0(), Mundo([])
    bot = await _bot(base, mundo)
    for n in range(1, 60):
        mundo.posiciones = [] if n in (10, 25) else [pos(150, t, stop=140)]
        await tic(bot, monkeypatch, t + n * M)
    assert not [x for x in mundo.textos if x.startswith("CERRADA")]
    assert await base.fetchval("SELECT count(*) FROM bot_evaluacion") == 1
