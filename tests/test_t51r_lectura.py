"""T51-R, decisiones 3, 6 y 7 · lo que se sirve: por que una operacion no tiene aun su cierre, las que no se vieron abrir, contextos de
otra version, sigmas de dos clases; y dos guardas que no tenian prueba: el stop quitado (N1) y la conexion de mas. TODO ES INVENTADO."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import asyncpg
import pytest
from t51_apoyo import (  # noqa: F401
    MIN,
    SEG,
    SIM,
    Bot,
    T,
    c,
    cerrada,
    cierre_de,
    ident,
    lectura,
    velas_1m,
    velas_5m,
)
from test_t51_rutas import _empuja, _op, ruta  # noqa: F401

from app.bot import servicio as sv
from app.registro import analitica as an
from app.registro import contexto as cx
from app.registro import escritor

BTC = SIM["BTCUSDT"]
SIN_FILAS = {"estado": "espera_control", "lista_en": None}


async def _espera(c, i: str, t) -> dict:  # noqa: F811
    r = await an.registro(c, None, 50, t)
    o = next(o for o in r["operaciones"] if o["posicion"] == i)
    assert (o["cierre"] is None) == (o["espera"] is not None) == (o["cierre_motivo"] is not None)
    return o["espera"] or {"estado": "apuntada"}


async def test_los_tres_estados_y_sus_bordes(c):  # noqa: F811
    """Abierta; esperando su control, con la hora en que estara listo; esperando velas, y cuales. Cada estado acaba en su segundo, y al
    pasar el ultimo el escritor la apunta: la espera que se dice es la que hay."""
    await velas_1m(c, BTC, T.replace(hour=0, minute=0, second=0), 3 * 1440, 50000.0)
    await velas_5m(c, BTC, T)
    await c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = ANY($1::timestamptz[])",
                    [T.replace(second=0) + k * MIN for k in (0, 3, 4, 5, 8, 10)])  # 10:37 y 10:47 son los bordes: no cuentan
    i, fin, bot = ident(), T + 10 * MIN, Bot(c, {ident(): lectura()})
    assert await bot.registro.pasa((T + 100 * SEG).timestamp()) == []
    e = await _espera(c, i, T + 5 * MIN)
    assert e["estado"] == "abierta" and e["texto"].startswith("abierta: ") and e["lista_en"] is None
    await cerrada(c, i, [("e1", 0.01, 50000, 50100, 0.45, fin)], 0.45, primera=lectura())
    lista, tope = T.replace(hour=11, minute=7, second=30), fin + timedelta(days=1)
    e = await _espera(c, i, lista - SEG)
    assert (e["estado"], e["lista_en"], e["velas"]) == ("espera_control", "2026-12-15T11:07:30.000Z", []) and "a las 11:07 UTC" in e["texto"]
    for t in (lista, tope - SEG):
        assert await bot.registro.pasa(t.timestamp()) == [] and await cierre_de(c, i) is None
        e = await _espera(c, i, t)
        assert (e["estado"], e["lista_en"], e["velas_faltan"]) == ("espera_velas", "2026-12-16T10:47:05.000Z", 4)
        assert [(v["desde"][11:16], v["hasta"][11:16], v["minutos"]) for v in e["velas"]] == [("10:40", "10:42", 3), ("10:45", "10:45", 1)]
        assert "4 velas de 1 min que faltan (10:40 a 10:42, 10:45 UTC)" in e["texto"]
    assert (await _espera(c, i, tope))["texto"] == "cerrada: su control ya está listo y se apunta en la próxima pasada"
    assert await bot.registro.pasa(tope.timestamp()) == [] and (await _espera(c, i, tope))["estado"] == "apuntada"
    # sin sus filas de closed-pnl no hay nada que esperar; y una que no se vio abrir, ni control ni velas
    otra, ciega = ident(T + SEG), ident(T + 2 * SEG)
    bot = Bot(c, {otra: lectura()})
    assert await bot.registro.pasa((T + 100 * SEG).timestamp()) == []
    await cerrada(c, otra, [], None, nota="sin filas", primera=lectura())
    assert SIN_FILAS.items() <= (await _espera(c, otra, T + 5 * MIN)).items()
    bot = Bot(c, {ciega: lectura()}, ciego=True)
    assert await bot.registro.pasa((T + 100 * SEG).timestamp()) == []
    await cerrada(c, ciega, [("e3", 0.01, 50000, 50100, 0.45, fin)], 0.45, primera=lectura())
    e = await _espera(c, ciega, fin + 89 * SEG)
    assert e["lista_en"] == "2026-12-15T10:48:35.000Z"
    assert e["texto"] == "cerrada: sin control, que la apertura no se vio; se apunta a las 10:48 UTC del 15-12-2026"
    assert (await _espera(c, ciega, fin + 90 * SEG))["texto"] == "cerrada: se apunta en la próxima pasada"
    assert await bot.registro.pasa((fin + 90 * SEG).timestamp()) == [] and (await _espera(c, ciega, fin + 90 * SEG))["estado"] == "apuntada"


async def test_la_que_no_se_vio_abrir_se_sirve_asi_y_no_cuenta(ruta, c):  # noqa: F811
    for k in range(6):
        await _op(c, k, 10.0 * k, campos=_empuja(1))
    await _op(c, 7, 9999.0, campos=_empuja(1), de="bolsa")
    await _op(c, 8, 60.0, campos=_empuja(1), de="ejecuciones")
    ops = {o["apertura_de"]: o for o in (await ruta.get("/api/registro")).json()["operaciones"]}
    assert (ops["bolsa"]["apertura_vista"], ops["bolsa"]["apertura_texto"]) == (False, "la bolsa da esta hora; la apertura no se vio")
    assert (ops["ejecuciones"]["apertura_vista"], ops["lecturas"]["apertura_vista"]) == (False, True)
    for corte in ("empuje", "moneda", "lado", "sesion"):
        d = (await ruta.get("/api/registro/analitica", params={"corte": corte})).json()
        assert (d["total"], d["n"], d["fuera"]["apertura_no_vista"], d["fuera"]["sin_dato"]) == (8, 7, 1, 0), corte
        assert "1 con la apertura sin ver" in d["texto"] and max(x["neto_pb"] or 0 for x in d["celdas"]) < 100


async def test_contextos_de_otra_version(ruta, c):  # noqa: F811
    """contexto-2: un campo que no viene, uno con otra forma y uno que solo trae la nueva. Ninguno tumba la ruta ni cae en una celda."""
    for k in range(5):
        await _op(c, k, 10.0, campos=_empuja(1))
    nuevo = {"tendencia_4h": {"valor": {"sentido": 1}, "hora": "x", "fuente": "x", "estado": "ok"}}
    await _op(c, 5, 10.0, campos=nuevo | {"empuja": {"valor": {"otra": 1}, "hora": "x", "fuente": "x", "estado": "ok"}}, version="contexto-2")
    raro = await _op(c, 6, 10.0, campos=nuevo, version="contexto-2")
    await c.execute("ALTER TABLE operacion_contexto DISABLE TRIGGER USER")
    await c.execute("UPDATE operacion_contexto SET contexto = contexto - 'empuja' - 'sesion' - 'funding_bybit' WHERE posicion = $1", raro)
    await c.execute("ALTER TABLE operacion_cierre DISABLE TRIGGER USER")
    await c.execute("UPDATE operacion_cierre SET detalle = '{}' WHERE posicion = $1", raro)
    assert (await ruta.get("/api/registro")).json()["n"] == 7
    d = {k: (await ruta.get("/api/registro/analitica", params={"corte": k})).json() for k in an.CORTES}
    assert (d["empuje"]["n"], d["empuje"]["fuera"]["por_estado"], d["empuje"]["versiones"]) == (5, {"sin_dato": 2}, {"contexto-1": 5})
    assert (d["tendencia"]["n"], d["tendencia"]["fuera"]["por_estado"], d["tendencia"]["versiones"]) == (2, {"sin_calcular": 5}, {"contexto-2": 2})
    assert (d["sesion"]["n"], d["sesion"]["fuera"]["por_estado"], d["moneda"]["n"]) == (6, {"sin_dato": 1}, 7)
    assert cx.lee({}, "x") == cx.lee({"x": 3}, "x") == cx.sin_dato(cx.NO_LO_TRAE, "el contexto guardado")


async def test_dos_sigmas_nunca_en_una_media(ruta, c):  # noqa: F811
    for k in range(5):
        await _op(c, k, 10.0)
    d = (await ruta.get("/api/registro/analitica", params={"corte": "moneda"})).json()["celdas"][0]
    assert (d["mae_sigmas"], d["mfe_sigmas"], d["n_excursion"], [x["sigma"] for x in d["por_sigma"]]) == (0.5, 1.5, 5, [cx.SIGMA_CLASE])
    for k in range(5, 9):
        await _op(c, k, 10.0, sigma="prevista", version="contexto-2")
    await _op(c, 9, 10.0, sigma=None, version="contexto-3")
    d = (await ruta.get("/api/registro/analitica", params={"corte": "moneda"})).json()["celdas"][0]
    assert (d["n"], d["mae_sigmas"], d["mfe_sigmas"], d["n_excursion"]) == (10, None, None, None)
    assert [(x["sigma"], x["n_excursion"], x["mae_sigmas"]) for x in d["por_sigma"]] == [
        (cx.SIGMA_CLASE, 5, 0.5), ("prevista", 4, None), ("sin clase (contexto-3)", 1, None)]


@pytest.mark.parametrize("ultimo, motivo", [(None, "otro"), (49000.0, "stop"), (48900.0, "otro"), ("sin lecturas", "stop")])
async def test_un_stop_quitado_no_es_el_motivo(c, ultimo, motivo):  # noqa: F811
    """N1: entro con el stop en 49000 y cierra a mano en 48990. Si el stop se quito antes, no la saco el."""
    await velas_1m(c, BTC, T.replace(hour=0, minute=0, second=0), 2 * 1440, 50000.0)
    await velas_5m(c, BTC, T)
    if ultimo != "sin lecturas":
        for t, stop in ((T + 15 * SEG, 49000.0), (T + 5 * MIN, ultimo)):
            await c.execute("INSERT INTO bot_crudo(ts, tipo, symbol, detalle) VALUES ($1, 'posicion', 'BTCUSDT', $2::jsonb)",
                            t, json.dumps({"side": "Buy", "size": 0.01, "stopLoss": stop}))
    fin = T + 10 * MIN
    sale = 48990.0 if ultimo != 48900.0 else 48960.0  # a 10 pb justos del nuevo, 48948,9
    await cerrada(c, ident(), [("n1", 0.01, 50000, sale, -10.6, fin)], -10.6, primera=lectura(objetivo=None))
    bot = Bot(c)
    for _ in range(2):
        assert await bot.registro.pasa((fin + timedelta(days=2)).timestamp()) == []
    assert (await cierre_de(c, ident()))["motivo"] == motivo


async def test_sin_plan_el_objetivo_sigue_siendo_un_motivo(c):  # noqa: F811
    """No se vio abrir: no hay plan, pero la salida en el objetivo que tenia puesto se dice."""
    fin = T + 10 * MIN
    await cerrada(c, ident(), [("o1", 0.01, 50000, 52000, 19.4, fin)], 19.4, primera=lectura(tras=1800))
    bot = Bot(c, ciego=True)
    for _ in range(2):
        assert await bot.registro.pasa((fin + timedelta(days=2)).timestamp()) == []
    f = await cierre_de(c, ident())
    assert (f["motivo"], f["neto_pb"], f["duracion_min"], f["detalle"]["sin"]["r"]) == ("objetivo", 388.0, None, cx.NO_VISTA)


async def test_el_registro_colgado_no_quita_una_conexion_a_los_avisos(c, monkeypatch):  # noqa: F811
    """El pool que abre el servicio, con el registro ocupando la suya: las cuatro de siempre siguen libres."""
    import os

    pedido: dict = {}

    async def apunta(dsn, **kw):
        pedido.update(kw)
        raise RuntimeError("basta")

    monkeypatch.setattr(sv.asyncpg, "create_pool", apunta)
    with pytest.raises(RuntimeError, match="basta"):
        await sv.principal()
    monkeypatch.undo()
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=pedido["max_size"]) as pool:
        suelta = asyncio.Event()

        async def colgado(conn, *a):
            await suelta.wait()

        bot = Bot(pool, {ident(): lectura()})
        monkeypatch.setattr(bot.registro, "_topes", colgado)
        monkeypatch.setattr(escritor, "TOPE_S", 20)
        tarea = asyncio.create_task(bot.registro.tic())
        try:
            while pool.get_size() - pool.get_idle_size() < 1:
                await asyncio.sleep(0.01)
            otras = [await pool.acquire(timeout=3) for _ in range(4)]
            assert [await x.fetchval("SELECT 1") for x in otras] == [1] * 4 and not tarea.done()
            for x in otras:
                await pool.release(x)
            suelta.set()
            await tarea
        finally:
            pool.terminate()  # si falla, cerrar por las buenas esperaria para siempre a las que no se han devuelto


def test_tramos():
    assert an._tramos([]) == [] and an._tramos([T])[0]["minutos"] == 1
    assert [x["minutos"] for x in an._tramos([T, T + MIN, T + 3 * MIN])] == [2, 1]
    assert an.espera(SimpleNamespace(), None, [], T)["estado"] == "abierta"
