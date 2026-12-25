"""OJO5-09. /api/posicion calcula el pasado con el tamano y la entrada de AHORA: tras un cierre parcial, el funding ya pagado
encoge; tras un anadido, max_favor mide los precios de antes contra una entrada media que entonces no existia. El bot escribe
(su tic, su latido) y app/posicion.py lee, en PostgreSQL."""

from datetime import UTC, datetime, timedelta

import pytest
from comun import ENTORNO, Mundo, base, pos, sv, tic  # noqa: F401

from app import posicion as ps

SYM = "SOLUSDT_PERP.A"
AB = datetime(2026, 12, 10, 22, 0, tzinfo=UTC)
H = timedelta(hours=1)


def ms(t):
    return int(t.timestamp() * 1000)


async def _corre(db, monkeypatch, pasos, alto, fin):
    """pasos: [(hora, tamano, entrada media)]: lo que position/list ensena desde esa hora. alto: {hora: maximo}. -> la posicion servida."""
    await db.execute("CREATE TABLE funding_rate (LIKE public.funding_rate INCLUDING DEFAULTS)")
    t = AB
    while t < fin:
        a = max((v for h, v in alto.items() if h <= t < h + H), default=150.0)
        await db.execute("INSERT INTO ohlcv (ts, symbol, interval, high, low, close) VALUES ($1, $2, '1min', $3, $4, $4)", t, SYM, a, a - 0.1)
        t += timedelta(minutes=1)
    for k in range(4):  # 0.05 % en la liquidacion de las 00:00Z
        await db.execute("INSERT INTO funding_rate (ts, symbol, interval, fr_open, fr_high, fr_low, fr_close)"
                         " VALUES ($1, $2, '5min', 0.05, 0.05, 0.05, 0.05)", AB + 2 * H + timedelta(minutes=15 + 5 * k), SYM)
    mundo = Mundo([])
    monkeypatch.setattr(sv, "ahora_iso", lambda: datetime.fromtimestamp(sv.time.time(), UTC).isoformat(timespec="seconds"))
    monkeypatch.setattr(sv.time, "time", lambda: AB.timestamp())
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    t = AB
    while t <= fin:
        h, q, e = [p for p in pasos if p[0] <= t][-1]
        mundo.posiciones = [pos(e, ms(h), marca=e, stop=e * 0.9, cantidad=str(q))]
        await tic(bot, monkeypatch, ms(t) + 20_000)
        t += timedelta(minutes=1)
    await bot.latido()
    r = await ps.posicion(db, fin + timedelta(minutes=1))
    assert r["estado"] == "abierta" and r["posiciones"][0]["abierta_ts"] == "2026-12-10T22:00:00Z", r
    return r["posiciones"][0]


async def test_control_sin_tocar_la_posicion(base, monkeypatch):  # noqa: F811
    p = await _corre(base, monkeypatch, [(AB, 10, 150.0)], {AB + H: 152.0}, AB + 4 * H)
    assert p["funding_pagado"] == pytest.approx(0.0005 * 10 * 150)  # 0.75 USD
    assert p["max_favor"] == {"precio": 2.0, "pct": pytest.approx(1.3333)}


async def test_el_funding_ya_pagado_no_encoge_con_un_cierre_parcial(base, monkeypatch):  # noqa: F811
    p = await _corre(base, monkeypatch, [(AB, 10, 150.0), (AB + 3 * H, 1, 150.0)], {}, AB + 4 * H)
    assert p["cantidad"] == 1
    crudo = await base.fetch("SELECT detalle->>'size' FROM bot_crudo WHERE tipo = 'posicion' ORDER BY ts")
    assert [float(x[0]) for x in crudo] == [10, 1]  # el bot sabe que en la liquidacion habia 10
    assert p["funding_pagado"] == pytest.approx(0.75), f"pago 0.75 USD con 10 SOL a las 00:00Z; la ruta dice {p['funding_pagado']}"


async def test_max_favor_no_mide_contra_una_entrada_que_no_existia(base, monkeypatch):  # noqa: F811
    """1 SOL a 150; el precio llega a 152 (+1.33 %) y cae; a las 01:00Z anade 9 a 140: media 141. Nunca fue ganando mas."""
    alto = {AB + H: 152.0} | {AB + k * H: 141.5 for k in (3, 4)}
    p = await _corre(base, monkeypatch, [(AB, 1, 150.0), (AB + 3 * H, 10, 141.0)], alto, AB + 4 * H)
    assert p["max_favor"]["pct"] <= 1.34, f"lo mas que llego a ganar fue +1.33 %; la ruta dice {p['max_favor']}"
