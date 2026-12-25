"""BOT-1 (OJO5-04 y 05): el bot no se queda ciego sin decirlo ni habla de una lista de posiciones que no ha leido. PostgreSQL de
verdad, el Bot de verdad y un Bybit y un Telegram de mentira con la forma de los suyos (tests/comun.py)."""

import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401
from test_bot import _filas

from app.bot import centinela as cen
from app.bot import vigia

SANA = {"ActiveState": "active", "SubState": "running", "Result": "success"}
AHORA = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _ve(bybit, ahora=AHORA):
    return vigia.problemas(ahora, SANA, None, None, ahora, True, True, None, bybit=bybit).get("bybit")


# ---------------------------------------------------------------------------------------------------- 04, la regla
@pytest.mark.parametrize("segundos, avisa", [(299, False), (300, False), (301, True), (6 * 3600, True)])
def test_04_borde_de_bybit_min_desde_el_arranque(segundos, avisa):
    b = {"activo": False, "error": "no pude leer la clave (red: ConnectError); reintento en 900 s", "arranque": _iso(AHORA - timedelta(seconds=segundos))}
    texto = _ve(b)
    assert bool(texto) is avisa
    if avisa:
        assert f"desde que arranco hace {segundos // 60} min" in texto and "no pude leer la clave" in texto


@pytest.mark.parametrize("codigo", [10003, 10010, 33004])
def test_04_una_clave_rechazada_de_verdad_sigue_como_antes(codigo):
    """Ya se le dijo al dueno al juzgarla («Bybit APAGADO en el bot»): el interruptor no lo repite."""
    b = sv.bb.juzga_clave({"retCode": codigo, "retMsg": "x"}) | {"leida": "2026-12-24T20:00:00Z", "arranque": "2026-12-24T20:00:00Z"}
    assert _ve(b) is None


def test_04_un_bot_sin_clave_sigue_como_antes():
    assert _ve(sv.Bot({}, None, None).estado["bybit"] | {"arranque": "2026-12-24T20:00:00Z"}) is None


def test_04_sin_error_apuntado_tambien_se_dice():
    """Tiene clave y su lectura ni siquiera llego a contestar: `error` a None no es «todo bien»."""
    b = sv.Bot(ENTORNO, None, None).estado["bybit"] | {"arranque": "2026-12-25T01:00:00Z"}
    assert b["error"] is None and "aun no ha leido la clave" in _ve(b)


async def test_04_el_bot_vuelve_solo_cuando_bybit_vuelve(base, monkeypatch):  # noqa: F811
    """query-api falla 40 min tras el arranque: reintenta a los 30, 60, 120, 240, 480 y 900 s (los tics son de 60 s) y, al
    contestar Bybit, lee posiciones en ese mismo tic, avisa del stop que falta y el interruptor deja de verlo."""
    t = int(time.time() * 1000) // M * M - 120 * M
    mundo, pedidas, mal = Mundo([pos(150, t, marca=149)]), [], [True]

    def falla(ruta, r):
        if ruta == "/v5/user/query-api":
            pedidas.append(int(sv.time.time() * 1000 - t) // M)
            if mal[0]:
                return httpx.Response(200, json={"retCode": 10006, "retMsg": "Too many visits!"})
    mundo.falla.append(falla)
    monkeypatch.setattr(sv, "ahora_iso", lambda: _iso(datetime.fromtimestamp(sv.time.time(), UTC)))
    monkeypatch.setattr(sv.time, "time", lambda: t / 1000)
    bot = sv.Bot(ENTORNO, base, mundo.http())
    await bot.carga()

    def ve(n):
        a = datetime.fromtimestamp(t / 1000 + 60 * n, UTC)
        return _ve(bot.estado["bybit"] | {"arranque": bot.estado["arranque"]}, a)
    for n in range(41):
        await tic(bot, monkeypatch, t + n * M)
    assert pedidas == [0, 1, 2, 4, 8, 16, 31]  # la cadencia de siempre: 30 s que se doblan hasta 15 min
    assert mundo.textos == [] and ve(5) is None and "desde que arranco hace 40 min" in ve(40)
    mal[0] = False
    for n in range(41, 48):
        await tic(bot, monkeypatch, t + n * M)
    assert pedidas[-1] == 46 and mundo.textos[0].startswith("Bybit ACTIVO") and any("sin stop puesto" in x for x in mundo.textos)
    assert ve(47) is None and bot.estado["bybit"]["tic"]


# ---------------------------------------------------------------------------------------------------- 05
async def _bot(db, monkeypatch, mundo, t):
    monkeypatch.setattr(sv, "ahora_iso", lambda: _iso(datetime.fromtimestamp(sv.time.time(), UTC)))
    monkeypatch.setattr(sv.time, "time", lambda: t / 1000)
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    return bot


def _pagadas(mundo):
    return mundo.cuenta.get("messages", 0)


@pytest.mark.parametrize("segundos, vale", [(179, True), (180, True), (181, False)])
async def test_05_borde_de_los_3_minutos(base, monkeypatch, segundos, vale):  # noqa: F811
    t = int(time.time() * 1000) // M * M - 60 * M
    mundo = Mundo([pos(150, t, marca=149.5, stop=147)])
    bot = await _bot(base, monkeypatch, mundo, t)
    await tic(bot, monkeypatch, t)
    antes = _pagadas(mundo)
    monkeypatch.setattr(sv.time, "time", lambda: t / 1000 + segundos)
    r = await bot.atiende("/evalua SOL")
    if vale:
        assert r == "" and _pagadas(mundo) == antes + 1
        fila = json.loads(await base.fetchval("SELECT detalle FROM bot_evaluacion WHERE detalle->>'motivo' = 'a peticion'"))
        assert fila["horas"]["posicion"] == bot.bybit_leida  # la hora de la LECTURA, no la de la pregunta
    else:
        assert r == f"no evaluable: la ultima lectura buena de las posiciones es de las {bot.bybit_leida[11:16]}Z, hace 3 min"
        assert _pagadas(mundo) == antes


async def test_05_reinicio_en_medio_de_un_fallo_y_vuelta(base, monkeypatch):  # noqa: F811
    t = int(time.time() * 1000) // M * M - 60 * M
    mundo = Mundo([pos(150, t, marca=149.5, stop=147)])
    bot = await _bot(base, monkeypatch, mundo, t)
    await tic(bot, monkeypatch, t)
    await bot.latido()
    mundo.falla.append(lambda ruta, r: httpx.Response(502, text="bad gateway") if ruta == "/v5/position/list" else None)
    bot, antes = await _bot(base, monkeypatch, mundo, t + 5 * M), _pagadas(mundo)
    for n in range(5, 9):
        await tic(bot, monkeypatch, t + n * M)
    r = await bot.atiende("/evalua SOL")
    assert r.startswith("no evaluable: no he podido leer ninguna posicion desde que arranque (") and _pagadas(mundo) == antes
    mundo.falla.clear()
    await tic(bot, monkeypatch, t + 9 * M)
    assert await bot.atiende("/evalua SOL") == "" and _pagadas(mundo) == antes + 1


async def _rafaga(db, bot, mundo, monkeypatch, minuto):
    filas = _filas(minuto - 300 - cen.CALIENTA, 600, rafaga=minuto)
    await db.executemany(
        "INSERT INTO ohlcv VALUES (to_timestamp($1::bigint * 60), $2, '1min', $3, $4, $5, $6::float8 + $7::float8, $6)",
        [(m, cen.SIMBOLO[a], *x) for a, f in filas.items() for m, x in f.items() if m <= minuto])
    antes = len(mundo.textos), _pagadas(mundo)
    monkeypatch.setattr(sv.time, "time", lambda: (minuto + 1) * 60 + 20)
    await bot.tic_centinela()
    while bot.tareas:
        await sv.asyncio.gather(*list(bot.tareas))
    return [x for x in mundo.textos[antes[0]:] if x.startswith("ESCALADO")], _pagadas(mundo) - antes[1]


@pytest.mark.parametrize("caso", ["al dia", "vieja", "ninguna", "rechazada"])
async def test_05_una_rafaga_no_escala_con_una_lista_vieja(base, monkeypatch, caso):  # noqa: F811
    t = (int(time.time() * 1000) // (1440 * M) - 1) * 1440 * M + 290 * M
    mundo = Mundo([pos(150, t, stop=140)])
    if caso == "rechazada":  # ya se dijo «Bybit APAGADO»: no se repite en cada rafaga
        mundo.falla.append(lambda ruta, r: httpx.Response(200, json={"retCode": 10003, "retMsg": "x"}) if ruta == "/v5/user/query-api" else None)
    if caso == "ninguna":
        mundo.falla.append(lambda ruta, r: httpx.Response(502) if ruta == "/v5/position/list" else None)
    bot = await _bot(base, monkeypatch, mundo, t)
    for n in range(9 if caso in ("al dia", "ninguna") else 1):
        await tic(bot, monkeypatch, t + n * M)
    textos, pagadas = await _rafaga(base, bot, mundo, monkeypatch, t // M + 9)
    if caso == "al dia":
        assert pagadas == 1 and [x.split("\n")[0] for x in textos] == ["ESCALADO SOLUSDT (propuesta, no orden):"]
        return
    assert pagadas == 0
    if caso == "rechazada":
        assert textos == []
    else:
        dice = "la ultima lectura buena de las posiciones es de las 04:50Z" if caso == "vieja" else "no he podido leer ninguna posicion"
        assert len(textos) == 3 and all(dice in x for x in textos)  # las tres monedas dan rafaga


@pytest.mark.parametrize("minutos, dice", [(0, 0), (3, 0), (4, 3)])
async def test_05_recien_arrancado_una_rafaga_no_dice_que_no_pudo_leer(base, monkeypatch, minutos, dice):  # noqa: F811
    """El centinela corre antes que la primera lectura de Bybit: con todo sano, tras cada despliegue con una rafaga reciente salian
    tres «no evaluable». Pasados los 3 min sin leer, si se dice."""
    t = (int(time.time() * 1000) // (1440 * M) - 1) * 1440 * M + 290 * M
    bot = await _bot(base, monkeypatch, mundo := Mundo([]), t + 20_000)
    textos, pagadas = await _rafaga(base, bot, mundo, monkeypatch, t // M + minutos - 1)
    assert (len(textos), pagadas) == (dice, 0)


async def test_05_el_seguimiento_se_para_lo_dice_una_vez_y_vuelve(base, monkeypatch):  # noqa: F811
    t = int(time.time() * 1000) // M * M - 60 * M
    mundo = Mundo([pos(150, t, stop=140)])
    monkeypatch.setitem(ENTORNO, "BOT_SEGUIMIENTO", "enviar")
    bot = await _bot(base, monkeypatch, mundo, t)
    vistas = []

    async def seguidor(db, lista, *_):
        vistas.append(len(lista))
        return []
    monkeypatch.setattr(sv.seg, "tic", seguidor)
    await tic(bot, monkeypatch, t)
    await bot.tic_seguimiento()
    assert vistas == [1]
    malas = [httpx.Response(502), httpx.Response(429, json={"parameters": {"retry_after": 1}})]
    mundo.falla.append(lambda ruta, r: httpx.Response(502) if ruta == "/v5/position/list" else None)
    mundo.falla.append(lambda ruta, r: malas.pop() if malas and b"SEGUIMIENTO parado" in r.content else None)
    bot.seguimiento["pend"] = {"SOL": [[0, "x", "y", 1]]}
    for n in range(1, 20):
        await tic(bot, monkeypatch, t + n * M)
        await bot.tic_seguimiento()
    parado, = [x for x in mundo.textos if x.startswith("SEGUIMIENTO")]  # Telegram fallo dos veces y salio una
    assert "la ultima lectura buena de las posiciones es de las" in parado
    assert vistas == [1, 1, 1, 1] and bot.seguimiento["pend"] == {}  # hasta los 3 min, con la ultima
    mundo.falla.clear()
    await tic(bot, monkeypatch, t + 20 * M)
    await bot.tic_seguimiento()
    assert vistas == [1] * 5 and len([x for x in mundo.textos if x.startswith("SEGUIMIENTO")]) == 1


@pytest.mark.parametrize("error, llegan", [(httpx.ReadTimeout, 1), (httpx.ConnectError, 0)])
async def test_05_la_parada_del_seguimiento_no_se_repite_si_telegram_no_confirma(base, monkeypatch, error, llegan):  # noqa: F811
    """Telegram recibe el mensaje y la respuesta se pierde (ReadTimeout): salia otra vez cada minuto. Si no salio (ConnectError),
    se reintenta."""
    t = int(time.time() * 1000) // M * M - 60 * M
    mundo, intentos = Mundo([pos(150, t, stop=140)]), []
    monkeypatch.setitem(ENTORNO, "BOT_SEGUIMIENTO", "enviar")
    bot = await _bot(base, monkeypatch, mundo, t)
    await tic(bot, monkeypatch, t)

    def tele(ruta, r):
        if ruta.endswith("/sendMessage") and b"SEGUIMIENTO parado" in r.content:
            intentos.append(ruta)
            raise error("x")
        return httpx.Response(502) if ruta == "/v5/position/list" else None
    mundo.falla.append(tele)
    for n in range(1, 30):
        await tic(bot, monkeypatch, t + n * M)
        await bot.tic_seguimiento()
    assert len(intentos) == (1 if llegan else 26)
