"""T51-R, decision 3 · cuando se abrio una operacion: vista en las lecturas del bot, sacada de sus ejecuciones, o sin saber. Con el Bot de
verdad (tests/t51r_mundo.py) y una hora verdadera que el registro no conoce. TODO ES INVENTADO."""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from t51_apoyo import MIN, SEG, SIM, T, c, ident, lectura, mercado, ms, velas_1m  # noqa: F401
from t51r_mundo import Mundo, errores, filas, vida

from app.bot.vidas import Libro
from app.registro import apertura as ap
from app.registro import contexto as cx

H = timedelta(hours=1)
SIN_FUENTE = set(cx.SIN_FUENTE)


async def _mundo(c, monkeypatch, vidas, **kw) -> Mundo:  # noqa: F811
    await mercado(c)
    await velas_1m(c, SIM["BTCUSDT"], T.replace(second=0), 36 * 60, 50000.0)
    m = Mundo(c, vidas, monkeypatch, **kw)
    await m.prepara()
    return m


def _larga(fin=T + 8 * H, *mas, funding=()) -> list:
    return [vida(1, "BTCUSDT", 1, sorted([(T, "abre", 0.01, 50000.0), (T + SEG, "stop", 0, 49000.0), *mas, (fin, "cierra", 0, 50500.0)]),
                 objetivo=52000.0, funding=funding)]


CASOS = {  # el bot parado al abrir; la hora de la primera lectura, y lo que la movio (auditoria F3, a y b)
    "stop movido": (_larga(T + 8 * H, (T + 40 * MIN, "stop", 0, 49500.0)), T + 41 * MIN, T + 40 * MIN),
    "solo el funding": (_larga(funding=(T + 5 * H + 23 * MIN,)), T + 5 * H + 30 * MIN, T + 5 * H + 23 * MIN),
    "nada movido": (_larga(), T + 41 * MIN, T + SEG),
}


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("ejecuciones", ["permiso", "ok"])
async def test_el_bot_parado_al_abrir(c, monkeypatch, caso, ejecuciones):  # noqa: F811
    """La auditoria, F3: antes salia `ok` con el precio y el stop de despues. Sin las ejecuciones, la hora es la que da la bolsa y nada
    que dependa del instante se sirve; con ellas, la hora verdadera, y el plan sigue sin saberse."""
    vidas, vuelve, movida = CASOS[caso]
    m = await _mundo(c, monkeypatch, vidas, ejecuciones=ejecuciones)
    await m.corre(T - 10 * MIN, T - 5 * MIN)  # estuvo vivo antes, y paro
    m.bot = None
    await m.corre(vuelve, vuelve + 5 * MIN)
    await m.corre(T + 8 * H - 2 * MIN, T + 8 * H + 80 * MIN)
    (f,) = await filas(c)
    d, sin = f.contexto, (f.detalle or {}).get("sin")
    assert not f.apertura_vista and d["plan"]["estado"] == "sin_dato" and errores(m) == {}
    assert (f.con_cierre, f.motivo, f.r) == (True, "otro", None)
    assert f.neto_pb == pytest.approx((500.0 - 0.00055 * 100500.0) / 50000.0 * 1e4, abs=1e-3)
    if ejecuciones == "ok":
        assert (f.abierta, f.apertura_de) == (T, "ejecuciones")
        assert (d["precio"]["valor"], d["precio"]["hora"], d["precio"]["estado"]) == (50000.0, "2026-12-15T10:37:00.000Z", "ok")
        assert f.duracion_min == 480.0 and f.detalle["control"]["n"] == 12 and f.mae_sigmas == 0.0
    else:
        assert (f.abierta, f.apertura_de) == (movida, "bolsa")
        assert {k for k, v in d.items() if v["estado"] == "sin_dato"} == set(cx.CAMPOS) - SIN_FUENTE
        assert {v["motivo"] for k, v in d.items() if k not in SIN_FUENTE} == {cx.NO_VISTA}
        assert (f.duracion_min, f.mae_sigmas, f.mfe_sigmas, f.detalle["control"]["neto_pb"]) == (None, None, None, None)
        assert sin["duracion"] == sin["mae"] == sin["r"] == f.detalle["control"]["motivo"] == cx.NO_VISTA
        assert f.cerrada == T + 8 * H


async def test_vista_con_el_bot_en_marcha(c, monkeypatch):  # noqa: F811
    """El control: vio las lecturas de antes. Todo ok, sin preguntar por las ejecuciones; el stop movido despues no es el del plan."""
    m = await _mundo(c, monkeypatch, _larga(T + 30 * MIN, (T + 10 * MIN, "stop", 0, 49800.0)))
    await m.corre(T - 6 * MIN + 10 * SEG, T + 110 * MIN)
    (f,) = await filas(c)
    assert (f.apertura_vista, f.apertura_de, f.abierta, m.pedidas) == (True, "lecturas", T + SEG, [])  # updatedTime: el stop, 1 s despues
    assert {k for k, v in f.contexto.items() if v["estado"] != "ok"} == SIN_FUENTE and f.contexto["plan"]["valor"]["stop"] == 49000.0
    assert f.duracion_min == pytest.approx(30 - 1 / 60, abs=1e-3) and f.detalle["control"]["n"] == 12


@pytest.mark.parametrize("hueco, de", [(90, "lecturas"), (91, "bolsa")])
async def test_el_borde_de_los_90_segundos(c, monkeypatch, hueco, de):  # noqa: F811
    """La ultima lectura buena sin la posicion, 90 s antes de la primera con ella: vista. Con 91, no."""
    m = await _mundo(c, monkeypatch, _larga(), ejecuciones="permiso")
    for t in (T - 200 * SEG, T - 140 * SEG, T - 80 * SEG, T - 80 * SEG + hueco * SEG, T + 100 * SEG, T + 160 * SEG):
        await m.tic(ms(t))
    (f,) = await filas(c)
    assert f.apertura_de == de


@pytest.mark.parametrize("n, veces", [(5, 5), (1, 1), (0, 0)])
async def test_reinicios_parcial_reapertura_y_vuelta(c, monkeypatch, n, veces):  # noqa: F811
    """Un largo con un parcial, reabierto en el mismo minuto, que se da la vuelta a corto; con 0, 1 y 5 reinicios sale lo mismo."""
    a, b, d, e = T, T + 20 * MIN + 10 * SEG, T + 41 * MIN, T + 60 * MIN
    vidas = [vida(1, "BTCUSDT", 1, [(a, "abre", 0.02, 50000.0), (a + 2 * SEG, "stop", 0, 49000.0), (a + 9 * MIN, "parcial", 0.01, 50200.0),
                                    (b - 6 * SEG, "cierra", 0, 50300.0)]),
             vida(2, "BTCUSDT", 1, [(b, "abre", 0.01, 50310.0), (d, "cierra", 0, 50100.0)]),
             vida(3, "BTCUSDT", -1, [(d, "abre", 0.01, 50100.0), (e, "cierra", 0, 50000.0)])]
    m = await _mundo(c, monkeypatch, vidas)
    reinicia = [T + 3 * MIN, T + 15 * MIN, b + MIN, T + 50 * MIN, T + 75 * MIN][:n]
    await m.corre(T - 6 * MIN + 10 * SEG, T + 200 * MIN, reinicia=reinicia)
    fs = await filas(c)
    assert [(f.lado, f.apertura_de, f.con_cierre, f.detalle["parciales"]) for f in fs] == [
        (1, "lecturas", True, 1), (1, "lecturas", True, 0), (-1, "lecturas", True, 0)]
    assert [f.neto_pb for f in fs] == [pytest.approx(1e4 * v.pnl / sum(x["q"] * x["e"] for x in v.filas), abs=1e-3) for v in vidas]
    assert [f.abierta for f in fs] == [a + 2 * SEG, b, d]  # la primera, con su stop puesto a los 2 s
    assert errores(m) == {} and len([x for _, x in m.textos if x.startswith("CERRADA")]) == 3
    assert m.pedidas == []


async def test_los_avisos_salen_iguales_a_la_misma_hora(c, monkeypatch):  # noqa: F811
    """Con el registro sano, sin la bolsa que le conteste, roto del todo o sin el: los mismos mensajes, con su hora y su texto."""
    dichos = []
    for modo in ("sin registro", "ok", "caida", "roto"):
        async with c.transaction():
            m = await _mundo(c, monkeypatch, _larga(T + 50 * MIN), ejecuciones=modo) if not dichos else Mundo(c, _larga(T + 50 * MIN), monkeypatch, modo)
            await m.prepara()
            await m.corre(T - 5 * MIN, T - 4 * MIN)
            m.bot = None
            await m.pon(ms(T + 10 * MIN))
            await m.arranca()
            if modo == "roto":
                monkeypatch.setattr(m.bot.registro, "pasa", None)
            if modo == "sin registro":
                async def nada():
                    return None
                monkeypatch.setattr(m.bot.registro, "tic", nada)
            await m.corre(T + 10 * MIN, T + 100 * MIN)
            dichos.append(m.textos)
            await c.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for t in ("bot_evaluacion", "bot_operacion", "bot_evento", "operacion_cierre", "operacion_contexto"):
                await c.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER; DELETE FROM {t}; ALTER TABLE {t} ENABLE TRIGGER USER")
    assert len(dichos[0]) >= 3 and all(d == dichos[0] for d in dichos)


async def test_la_bolsa_no_contesta_y_luego_si(c, monkeypatch):  # noqa: F811
    """Sin respuesta se vuelve a preguntar (1, 2, 4 y 8 min); si contesta a tiempo, la hora es la buena, y a los 15 min, sin ver."""
    for modo, de in (("ok", "ejecuciones"), ("caida", "bolsa")):
        tr = c.transaction()
        await tr.start()
        m = await _mundo(c, monkeypatch, _larga(), ejecuciones="caida")
        await m.corre(T + 41 * MIN, T + 45 * MIN)
        assert await filas(c) == [] and "SinRespuesta" in str(m.bot.estado["errores"])
        m.ejecuciones = modo
        await m.corre(T + 46 * MIN, T + 60 * MIN)
        (f,) = await filas(c)
        assert f.apertura_de == de and len(m.pedidas) == (4 if modo == "ok" else 5)
        await tr.rollback()


# ----------------------------------------------------------------------------------------------- las ejecuciones, a mano
def _x(k: int, t, q: float, p: float, side: str = "Buy", tipo: str = "Trade", cierra: float = 0.0) -> dict:
    return {"execId": str(k), "execTime": str(ms(t)), "execQty": str(q), "execPrice": str(p), "side": side, "execType": tipo, "closedSize": str(cierra)}


ANTES = [_x(1, T - 3 * H, 0.02, 48000.0), _x(2, T - 2 * H, 0.02, 48100.0, "Sell", cierra=0.02)]  # otra vida, ya cerrada
A_TROZOS = [_x(3, T, 0.01, 50000.0), _x(4, T + 40 * SEG, 0.01, 50010.0), _x(5, T + 3 * MIN, 0.02, 50020.0)]
MEDIA = (0.01 * 50000 + 0.01 * 50010 + 0.02 * 50020) / 0.04


def test_las_ejecuciones_a_mano():
    leida = ms(T + 6 * H)
    casos = {
        "a trozos: la primera": (ANTES + A_TROZOS, 1, 0.04, MEDIA, T),
        "un parcial antes de verla no mueve la entrada": (ANTES + A_TROZOS + [_x(6, T + H, 0.015, 51000.0, "Sell", cierra=0.015)], 1, 0.025, MEDIA, T),
        "el funding no es una ejecucion suya": (ANTES + A_TROZOS + [_x(7, T + 5 * H, 0.04, 50500.0, "Sell", "Funding")], 1, 0.04, MEDIA, T),
        "desordenadas": ((ANTES + A_TROZOS)[::-1], 1, 0.04, MEDIA, T),
        "la vuelta en una sola orden": ([_x(1, T - H, 0.01, 50000.0), _x(2, T, 0.03, 50100.0, "Sell", cierra=0.01)], -1, 0.02, 50100.0, T),
        "lo de despues de la lectura no cuenta": (A_TROZOS + [_x(9, T + 7 * H, 0.04, 50000.0, "Sell")], 1, 0.04, MEDIA, T),
        "falta la primera: no llega a 0": (A_TROZOS[1:], 1, 0.04, MEDIA, None),
        "llega a 0 y no rehace la entrada": (ANTES + A_TROZOS, 1, 0.04, MEDIA + 1.0, None),
        "llega a 0 y no rehace la cantidad": (ANTES + A_TROZOS, 1, 0.045, MEDIA, None),
        "ninguna": ([], 1, 0.04, MEDIA, None),
    }
    for que, (fs, lado, q, e, t) in casos.items():
        assert ap.desde_cero(fs, lado, q, e, leida) == (ms(t) if t else None), que
    # una vuelta sin decir cuanto cerro (o vacio) no se sabe: no es «cerro 0»; en las demas ese campo no hace falta
    vuelta, sin = casos["la vuelta en una sola orden"][0], [{k: v for k, v in f.items() if k != "closedSize"} for f in A_TROZOS]
    for raro in ({}, {"closedSize": ""}, {"closedSize": None}):
        f = [vuelta[0], {k: v for k, v in vuelta[1].items() if k != "closedSize"} | raro]
        assert ap.desde_cero(f, -1, 0.02, 50100.0, leida) is None
    assert ap.desde_cero(sin, 1, 0.04, MEDIA, leida) == ms(T)
    # fallo plantado: contar el funding como ejecucion pierde la apertura
    fs = [f | {"execType": "Trade"} for f in casos["el funding no es una ejecucion suya"][0]]
    assert ap.desde_cero(fs, 1, 0.04, MEDIA, leida) is None


@pytest.mark.parametrize("pagina", [1, 2, 100])
async def test_paginas(pagina, monkeypatch):
    """La apertura en la ultima pagina, con una ejecucion por pagina; y con mas paginas que el tope, no se sabe."""
    v = vida(1, "BTCUSDT", 1, [(T, "abre", 0.01, 50000.0)] + [(T + k * MIN, "anade", 0.01, 50000.0 + k) for k in range(1, 9)]
             + [(T + 9 * H, "cierra", 0, 50000.0)], funding=(T + 5 * H,))
    m = Mundo(None, [v], monkeypatch, pagina=pagina)
    m.t = ms(T + 6 * H)
    q, e, u, _ = v.estado(m.t, True, v.pagos)
    x = {"cantidad": q, "entrada": e, "actualizada": u}
    i = f"BTCUSDT:Buy:{u}"
    assert u == ms(T + 5 * H) and await ap.ejecutada(m, i, x) == ms(T) and len(m.pedidas) == {1: 10, 2: 5, 100: 1}[pagina]
    monkeypatch.setattr(ap, "PAGINAS", 4)
    assert await ap.ejecutada(m, i, x) == (ms(T) if pagina == 100 else None)
    for raro in ({"list": [{"execId": "1"}]}, {"list": None}, None):
        async def get(ruta, raro=raro, **kw):
            return {"retCode": 0, "result": raro}
        assert (await ap.de(i, None, SimpleNamespace(get=get), x)).de == "bolsa"
    assert [(await ap.de(i, None, b, y)).de for b, y in ((None, x), (m, None), (m, x | {"entrada": None}))] == ["bolsa"] * 3


def test_vista_en_el_libro_tras_un_reinicio():
    """El libro guardado (sin las ultimas lecturas en memoria) conserva cuando dejo de no verla."""
    p = {"clave": "BTCUSDT:Buy", "cantidad": 0.01, "entrada": 50000.0, "actualizada": ms(T)}
    for vacias, hueco, si in ((5, 60, True), (0, 60, False), (5, 91, False)):
        lib = Libro()
        for k in range(vacias, 0, -1):
            lib.lee(ms(T + 20 * SEG - hueco * SEG) - (k - 1) * 60_000, [])
        lib.lee(ms(T + 20 * SEG), [p])
        lib.aplica(*_calcula(lib, ms(T + 20 * SEG)))
        otro, avisos = Libro.desde({"libro": json.loads(json.dumps(lib.estado()))}, {}, [])
        assert avisos == [] and otro.previas == []
        assert (ap.vista(lib, ident()), ap.vista(otro, ident())) == ((ms(T),) * 2 if si else (None, None)), (vacias, hueco)
    # la bolsa la fecha mucho antes de una lectura que «no la traia»: aquella lectura estaba mal
    lib = Libro()
    for k in range(5):
        lib.lee(ms(T) + k * 60_000, [])
    vieja = p | {"actualizada": ms(T - H)}
    lib.lee(ms(T + 5 * MIN), [vieja])
    lib.aplica(*_calcula(lib, ms(T + 5 * MIN)))
    assert [ap.vista(lib, i) for i in (ident(T - H), "raro", ident(par="SOLUSDT"))] == [None] * 3


def _calcula(lib, t):
    cambios, out = lib.calcula(t)
    assert out["presentes"]
    return cambios, t, out


async def test_la_primera_reconstruccion_llega_a_7_dias(c, monkeypatch):  # noqa: F811
    """Decision 5: a los 7 dias justos se apunta; 1 ms mas vieja, se cuenta y no se escribe. Ninguna se vuelve a mirar en vano."""
    import time

    from t51_apoyo import Bot

    from app.registro import analitica as an

    ahora = T + 100 * SEG
    monkeypatch.setattr(time, "time", lambda: ahora.timestamp())
    justa, vieja, muy, otra = (ident(ahora - timedelta(days=7) - x) for x in (0 * SEG, SEG / 1000, timedelta(days=40), timedelta(days=9)))
    otra = otra.replace("BTC", "ETH")
    for i in (justa, vieja, muy, otra, "un id raro"):
        await c.execute("INSERT INTO bot_evaluacion(ts, tipo, posicion, veredicto, detalle) VALUES ($1, 'veredicto', $2, 'NO EVALUABLE', $3::jsonb)",
                        ahora - timedelta(days=7), i, json.dumps({"motivo": "posicion nueva", "posicion": lectura(ahora - timedelta(days=7))}))
    bot = Bot(c)
    for _ in range(2):
        await bot.registro.tic()
    assert [f.posicion for f in await filas(c)] == [justa] and bot.dicho == []
    assert [(await an._viejas(c, s, ahora))["n"] for s in (None, "BTCUSDT", "ETHUSDT", "SOLUSDT")] == [3, 2, 1, 0]
    r = await an.registro(c, None, 10, ahora)
    assert r["sin_apuntar_por_viejas"]["n"] == 3 and "7 días" in r["sin_apuntar_por_viejas"]["texto"] and r["n"] == 1
    assert (await an.analitica(c, "moneda", ahora))["sin_apuntar_por_viejas"]["n"] == 3
