"""OJO5-04. Un reinicio mientras Bybit no contesta a la lectura de la clave (red, 10002, 10006, 403 sin JSON) deja al bot SIN
leer posiciones y sin decirlo: lee_clave solo lo apunta, tic_bybit sale con «activo» a False y el interruptor
(vigia.problemas) exige `bybit.activo` para mirar el tic. Con las mismas horas de fallo SIN reinicio, si avisa."""

import json
import time
from datetime import UTC, datetime

import httpx
import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401

from app.bot import vigia

FALLOS = {"red": lambda: httpx.Response(403, text="<html>forbidden</html>"),
          "reloj": lambda: httpx.Response(200, json={"retCode": 10002, "retMsg": "invalid request, please check your server timestamp"}),
          "limite": lambda: httpx.Response(200, json={"retCode": 10006, "retMsg": "Too many visits!"})}


async def _seis_horas(db, monkeypatch, fallo, antes: int):
    """Una posicion SIN stop puesto. `antes` tics buenos y despues seis horas en que Bybit falla en todo; un tic cada 5 min.
    -> (los textos de Telegram, lo que ve el interruptor al final)."""
    t = int(time.time() * 1000) // M * M - 8 * 60 * M
    mundo = Mundo([pos(150, t, marca=149)])
    monkeypatch.setattr(sv, "ahora_iso", lambda: datetime.fromtimestamp(sv.time.time(), UTC).isoformat(timespec="seconds"))
    monkeypatch.setattr(sv.time, "time", lambda: t / 1000)
    bot = sv.Bot(ENTORNO, db, mundo.http())
    bot.estado["arranque"] = datetime.fromtimestamp(t / 1000, UTC).isoformat(timespec="seconds")
    await bot.carga()
    bot.cargado = True
    for n in range(antes):
        await tic(bot, monkeypatch, t + n * M)
    mundo.falla.append(lambda ruta, r: FALLOS[fallo]() if ruta in ("/v5/user/query-api", "/v5/position/list") else None)
    fin = t + antes * M
    for n in range(0, 361, 5):
        fin = t + (antes + n) * M
        await tic(bot, monkeypatch, fin)
        await bot.latido()
    guardado = json.loads(await db.fetchval("SELECT estado FROM bot_estado WHERE clave = 'bot'"))
    ahora = datetime.fromtimestamp(fin / 1000, UTC)
    p = vigia.problemas(ahora, {"ActiveState": "active", "SubState": "running", "Result": "success"}, None, None, ahora, True, True, None,
                        bybit=guardado["bybit"] | {"arranque": guardado["arranque"]})
    return mundo.textos, p


@pytest.mark.parametrize("fallo", FALLOS)
async def test_control_sin_reinicio_el_interruptor_lo_dice(base, monkeypatch, fallo):  # noqa: F811
    textos, p = await _seis_horas(base, monkeypatch, fallo, 2)
    assert any("sin stop" in x for x in textos) and "bybit" in p, (textos, p)


@pytest.mark.parametrize("fallo", FALLOS)
async def test_seis_horas_sin_leer_posiciones_tras_un_reinicio_se_dicen(base, monkeypatch, fallo):  # noqa: F811
    textos, p = await _seis_horas(base, monkeypatch, fallo, 0)
    assert textos or "bybit" in p, f"seis horas sin leer posiciones: Telegram {textos}, interruptor {p}"
