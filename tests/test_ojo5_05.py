"""OJO5-05. Con position/list sin contestar, /evalua inventa: recien arrancado dice «no hay posicion abierta que evaluar» (no
ha leido ninguna) y con una lectura de hace tres horas evalua -y paga- la posicion vieja como si fuera de ahora, y apunta en
bot_evaluacion detalle.horas.posicion la hora de la pregunta y no la de la lectura (Bot.atiende y Bot.evalua)."""

import json
import time
from datetime import UTC, datetime

import httpx
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401


async def _bot(db, monkeypatch, tics_buenos: int, tics_malos: int):
    t = int(time.time() * 1000) // M * M - 5 * 60 * M
    mundo = Mundo([pos(150, t, marca=149.5, stop=147)])
    monkeypatch.setattr(sv, "ahora_iso", lambda: datetime.fromtimestamp(sv.time.time(), UTC).isoformat(timespec="seconds"))
    monkeypatch.setattr(sv.time, "time", lambda: t / 1000)
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    for n in range(tics_buenos):
        await tic(bot, monkeypatch, t + n * M)
    mundo.falla.append(lambda ruta, r: httpx.Response(502, text="bad gateway") if ruta == "/v5/position/list" else None)
    for n in range(tics_malos):
        await tic(bot, monkeypatch, t + (tics_buenos + n) * M)
    return bot, mundo


async def test_control_con_position_list_sana_la_evalua(base, monkeypatch):  # noqa: F811
    bot, mundo = await _bot(base, monkeypatch, 2, 0)
    antes = len(mundo.textos)
    assert await bot.atiende("/evalua SOL") == ""
    assert any("EVALUACION SOLUSDT LARGO (a peticion)" in x for x in mundo.textos[antes:])


async def test_control_leida_y_vacia_no_hay_posicion(base, monkeypatch):  # noqa: F811
    bot, mundo = await _bot(base, monkeypatch, 0, 0)
    mundo.falla.clear()
    mundo.posiciones = []
    await tic(bot, monkeypatch, int(time.time() * 1000))
    assert await bot.atiende("/evalua SOL") == "no hay posicion abierta que evaluar"


async def test_sin_ninguna_lectura_no_dice_que_no_hay_posicion(base, monkeypatch):  # noqa: F811
    bot, _ = await _bot(base, monkeypatch, 0, 5)
    assert bot.estado["bybit"]["activo"] and bot.bybit_leida is None
    r = await bot.atiende("/evalua SOL")
    assert r != "no hay posicion abierta que evaluar", "hay una abierta en Bybit y el bot no ha podido leer ninguna"


async def test_una_posicion_leida_hace_tres_horas_no_se_evalua_como_de_ahora(base, monkeypatch):  # noqa: F811
    bot, mundo = await _bot(base, monkeypatch, 2, 180)
    leida, antes = bot.bybit_leida, len(mundo.textos)
    r = await bot.atiende("/evalua SOL")
    dicho = "\n".join([r, *mundo.textos[antes:]])
    fila = await base.fetchval("SELECT detalle FROM bot_evaluacion WHERE detalle->>'motivo' = 'a peticion'")
    if fila is not None:  # la evaluo: que la fila diga de cuando es la posicion
        horas = json.loads(fila)["horas"]
        assert horas["posicion"] == leida, f"posicion leida {leida}, la fila dice {horas['posicion']}; el mensaje: {dicho[-160:]!r}"
