"""BOT-1 (OJO5-08 y 14): el centinela no da por visto un minuto cuya vela no ha llegado, ni inventa la hora de la ultima."""

import pytest
from comun import ENTORNO, Mundo, base, sv  # noqa: F401
from test_bot import _filas

from app.bot import al_dia
from app.bot import centinela as cen

DIA = 29_870_000 // 1440 * 1440


async def _mete(db, filas, desde, hasta, activos=cen.ACTIVOS):
    await db.executemany(
        "INSERT INTO ohlcv VALUES (to_timestamp($1::bigint * 60), $2, '1min', $3, $4, $5, $6::float8 + $7::float8, $6)",
        [(m, cen.SIMBOLO[a], *x) for a in activos for m, x in filas[a].items() if desde <= m < hasta])


def _f(*tramos):
    return {m: (1,) for a, b in tramos for m in range(a, b)}


@pytest.mark.parametrize("filas, marca", [
    ({"a": _f((900, 1000)), "b": _f((900, 1000))}, 985),  # al dia: lo de siempre, ahora - 15
    ({"a": _f((900, 1000)), "b": _f((900, 990))}, 975),  # b va 10 min tarde
    ({"a": _f((900, 1000)), "b": _f((900, 966))}, 951),  # un minuto despues de `desde`
    ({"a": _f((900, 1000)), "b": _f((900, 965))}, 950),  # borde: no avanza
    ({"a": _f((900, 1000)), "b": _f((900, 920))}, 950),  # ni vuelve atras
    ({"a": _f((900, 1000)), "b": {}}, 950),  # sin ninguna
    ({"a": _f((900, 970), (980, 1000)), "b": _f((900, 1000))}, 955),  # llega lo nuevo antes que lo viejo: el hueco manda
])
def test_08_hasta_donde_ha_visto(filas, marca):
    assert al_dia.minuto_visto(950, 1000, filas) == marca


async def _vida(db, monkeypatch, minuto, llega, reinicios=(), atrasadas=cen.ACTIVOS):
    """Una rafaga en `minuto`; las velas de `atrasadas` se paran 5 min antes y llegan juntas en `llega`. -> filas de bot_evento."""
    filas = _filas(DIA - cen.CALIENTA, minuto - DIA + cen.CALIENTA + 90, rafaga=minuto)
    puntuales = [a for a in cen.ACTIVOS if a not in atrasadas]
    await _mete(db, filas, DIA - cen.CALIENTA, minuto - 5)
    bot, escritas = sv.Bot({}, db, None), []
    for ahora in range(minuto - 10, llega + 16):
        await _mete(db, filas, max(ahora - 1, minuto - 5), ahora, puntuales)
        if ahora == llega:
            await _mete(db, filas, minuto - 5, llega, atrasadas)
        elif ahora > llega:
            await _mete(db, filas, ahora - 1, ahora, atrasadas)
        monkeypatch.setattr(sv.time, "time", lambda a=ahora: a * 60 + 20)
        if ahora in reinicios:
            bot = sv.Bot({}, db, None)
            await bot.carga()
        mete = bot.evento

        async def cuenta(tipo, a, m, *x, mete=mete, **kw):
            escritas.append((tipo, a, m))
            await mete(tipo, a, m, *x, **kw)
        bot.evento = cuenta
        await bot.tic_centinela()
        bot.evento = mete
        await bot.latido()
    assert len(set(escritas)) == len(escritas) or reinicios  # con reinicio, el duplicado lo para bot_evento_unico
    return sorted(tuple(f) for f in await db.fetch(
        "SELECT tipo, symbol, (extract(epoch FROM minuto)::bigint / 60)::int FROM bot_evento WHERE tipo IN ('rafaga', 'clase')"))


@pytest.mark.parametrize("minuto", [DIA + 1430, DIA + 1439, DIA + 1440, DIA + 1441])  # 23:50Z, 23:59Z, 00:00Z y 00:01Z
@pytest.mark.parametrize("reinicio", [False, True])
async def test_08_la_rafaga_y_su_clase_a_los_dos_lados_de_la_medianoche(base, monkeypatch, minuto, reinicio):  # noqa: F811
    llega = minuto + 40
    vistas = await _vida(base, monkeypatch, minuto, llega, (minuto + 30, llega) if reinicio else ())
    assert vistas == sorted((t, a, minuto) for t in ("rafaga", "clase") for a in cen.ACTIVOS)


async def test_08_solo_un_activo_atrasado(base, monkeypatch):  # noqa: F811
    minuto = DIA + 1430
    assert await _vida(base, monkeypatch, minuto, minuto + 40, (), ("SOLUSDT",)) == \
        sorted((t, a, minuto) for t in ("rafaga", "clase") for a in cen.ACTIVOS)


async def test_14_sin_velas_en_la_ventana_dice_mas_de_y_ninguna_hora(base, monkeypatch):  # noqa: F811
    filas, ahora = _filas(DIA - 2 * 1440, 2 * 1440 + 720), DIA + 720
    await _mete(base, filas, 0, ahora, ["BTCUSDT", "ETHUSDT"])
    mundo = Mundo([])
    bot = sv.Bot(ENTORNO, base, mundo.http())
    monkeypatch.setattr(sv.time, "time", lambda: ahora * 60 + 20)
    await bot.tic_centinela()
    n = 720 + cen.CALIENTA
    assert mundo.textos == [f"SOL: velas de 1 min con mas de {n} min de retraso: sin ellas no veo sus rafagas"]
    assert await base.fetchval("SELECT minuto FROM bot_evento WHERE tipo = 'vigia'") is None
    datos = bot.estado["datos"]
    assert (datos["ultima_vela"], datos["activos"]["SOLUSDT"]) == (None, {"ultima_vela": None, "retraso_min": n})
    s = {"bybit": bot.estado["bybit"], "validacion": None, "fuentes": {}, "datos": datos, "alertas_24h": {}, "errores": {}, "arranque":
         "2026-12-25T00:00:00Z", "latido": "2026-12-25T00:00:00Z", "ultima_alerta": "ninguna", "gasto_hoy": 0, "tope": 3, "gasto_ayer": 0,
         "telegram": "ok", "informe": "-"}
    dice = bot.texto_salud(s, "ESTADO").split("\n")[1]
    assert dice == f"datos: velas 1 min: ninguna en los ultimos {n} min · ATRASADAS: SOL ninguna en los ultimos {n} min; "


async def test_14_con_velas_el_estado_es_el_de_siempre(base, monkeypatch):  # noqa: F811
    filas, ahora = _filas(DIA - cen.CALIENTA, cen.CALIENTA + 720), DIA + 720
    await _mete(base, filas, 0, ahora - 30, ["SOLUSDT"])
    await _mete(base, filas, 0, ahora, ["BTCUSDT", "ETHUSDT"])
    bot = sv.Bot(ENTORNO, base, Mundo([]).http())
    monkeypatch.setattr(sv.time, "time", lambda: ahora * 60 + 20)
    await bot.tic_centinela()
    assert bot.estado["datos"] == {"ultima_vela": "11:29Z", "retraso_min": 30, "activos": {
        "BTCUSDT": {"ultima_vela": "11:59Z", "retraso_min": 0}, "ETHUSDT": {"ultima_vela": "11:59Z", "retraso_min": 0},
        "SOLUSDT": {"ultima_vela": "11:29Z", "retraso_min": 30}}}
