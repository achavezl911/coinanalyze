"""L10. Solo la ultima pagina de cierres termina la pasada, tambien al reanudar."""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest
from test_bot import base  # noqa: F401
from test_bot_r3 import ENTORNO, _mundo, _op, _pos
from test_bot_r4 import M, _t0, _tic

from app.bot.servicio import Bot, errores_vigentes
from app.bot.vidas import ESPERA_MS


def test_reanuda_segunda_pagina_tras_error():
    async def caso():
        bot = Bot({}, AsyncMock(), None)
        bot.bybit = AsyncMock()
        def pagina(n, cursor):
            return {"retCode": 0, "result": {"nextPageCursor": cursor, "list": [
                dict(orderId=str(i), symbol="SOLUSDT", closedSize="1", avgEntryPrice="100",
                     avgExitPrice="101", closedPnl="0.89", updatedTime=str(1797200000000-i*60000))
                for i in n]}}
        primera = pagina(range(100), "sig")
        bot.bybit.get.side_effect = [primera, {"retCode": 10016}, primera, pagina([100], "")]
        await bot.operaciones()
        assert len(bot.libro.ordenes) == 100
        await bot.operaciones()
        assert len(bot.libro.ordenes) == 101
    asyncio.run(caso())


def _pagina(filas, cursor=""):
    return {"retCode": 0, "result": {"list": filas, "nextPageCursor": cursor}}


def _filas(t, desde, hasta):
    return [_op(str(i), 110000, 110500, 1.5, t - i * M) for i in range(desde, hasta)]


async def _estado(db):
    estado = await db.fetchval("SELECT estado FROM bot_estado WHERE clave = 'bot'")
    assert estado is not None
    return json.loads(estado)


def _paginas(bot, *respuestas):
    get = bot.bybit.get
    paginas = AsyncMock(side_effect=respuestas)

    async def lee(ruta, **kw):
        if ruta.endswith("/closed-pnl"):
            return await paginas(**kw)
        return await get(ruta, **kw)

    bot.bybit.get = lee
    return paginas


async def test_segunda_de_tres_se_recupera_al_siguiente_tic_sin_posiciones(base, monkeypatch):  # noqa: F811
    t = _t0()
    bot = Bot(ENTORNO, base, _mundo([[]], [], {}))
    peticiones = _paginas(bot, _pagina(_filas(t, 0, 100), "dos"), {"retCode": 10016},
                          _pagina(_filas(t, 100, 200), "tres"), _pagina(_filas(t, 200, 250)))
    await _tic(bot, monkeypatch, t)
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 100
    assert bot.libro.sin_cierres
    await _tic(bot, monkeypatch, t + M)
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 250
    assert {r[0] for r in await base.fetch("SELECT orden FROM bot_operacion")} == {str(i) for i in range(250)}
    assert len(bot.libro.ordenes) == 250 and not bot.libro.sin_cierres
    assert [p.kwargs.get("cursor") for p in peticiones.await_args_list] == [None, "dos", "dos", "tres"]
    assert all("startTime" not in p.kwargs for p in peticiones.await_args_list)


async def test_reinicio_entre_paginas_sin_esperar_al_latido_periodico(base):  # noqa: F811
    t = _t0()
    bot = Bot({}, base, None)
    bot.bybit = AsyncMock()
    bot.bybit.get.side_effect = [_pagina(_filas(t, 0, 2), "sig"), asyncio.CancelledError()]
    with pytest.raises(asyncio.CancelledError):
        await bot.operaciones()
    assert (await _estado(base))["cursor_cierres"] == "sig"
    # El latido de un arranque que aun no pudo cargar tampoco debe pisar el progreso.
    otro = Bot({}, base, None)
    otro.cargado = False
    await otro.latido()
    assert await otro.recarga()
    assert otro.libro.sin_cierres and set(otro.libro.ordenes) == {"0", "1"}
    otro.bybit = AsyncMock()
    otro.bybit.get.side_effect = [_pagina(_filas(t, 1, 3), "fin"), _pagina(_filas(t, 3, 4))]
    await otro.operaciones()
    assert [p.kwargs["cursor"] for p in otro.bybit.get.await_args_list] == ["sig", "fin"]
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 4
    assert (await _estado(base))["cursor_cierres"] is None


async def test_el_error_sigue_abierto_tras_reiniciar_y_hasta_el_fin_real(base, monkeypatch):  # noqa: F811
    t = _t0()
    bot = Bot(ENTORNO, base, _mundo([[]], [], {}))
    _paginas(bot, _pagina(_filas(t, 0, 1), "dos"), {"retCode": 10016})
    await _tic(bot, monkeypatch, t)
    [clave] = [k for k, e in bot.estado["errores"].items() if e["op"] == "closed-pnl"]
    assert bot.estado["errores"][clave]["resuelto"] is None
    sin_cargar = Bot({}, base, None)
    sin_cargar.cargado = False
    await sin_cargar.latido()
    otro = Bot(ENTORNO, base, _mundo([[]], [], {}))
    await otro.carga()
    assert clave in otro.estado["errores"]
    assert otro.estado["errores"][clave]["resuelto"] is None
    assert "closed-pnl" in errores_vigentes(otro.estado["errores"], datetime.now(UTC) + timedelta(days=1))
    peticiones = _paginas(otro, _pagina(_filas(t, 1, 2), "tres"), httpx.ReadTimeout("sin respuesta"),
                          _pagina(_filas(t, 2, 3)))
    await _tic(otro, monkeypatch, t + M)
    estado = await _estado(base)
    assert estado["cursor_cierres"] == "tres" and estado["libro"]["sin_cierres"]
    abiertos = [e for e in estado["errores"].values() if e["op"] == "closed-pnl"]
    assert len(abiertos) == 2 and all(e["resuelto"] is None for e in abiertos)
    await _tic(otro, monkeypatch, t + 2 * M)
    estado = await _estado(base)
    assert estado["cursor_cierres"] is None and not estado["libro"]["sin_cierres"]
    assert estado["errores"][clave]["resuelto"]
    assert all(e["resuelto"] for e in estado["errores"].values() if e["op"] == "closed-pnl")
    assert [p.kwargs["cursor"] for p in peticiones.await_args_list] == ["dos", "tres", "tres"]


async def test_reimportar_con_importe_tardio_solo_corrige_una_vez(base, monkeypatch):  # noqa: F811
    t, ops, cuenta = _t0(), [], {}
    bot = Bot(ENTORNO, base, _mundo([[_pos(110000, t)], []], ops, cuenta))
    await _tic(bot, monkeypatch, t)
    fila = _op("fin", 110000, 110500, "", t + 50_000)
    ops.append(fila)
    await _tic(bot, monkeypatch, t + M)
    fin = t + M + ESPERA_MS
    await _tic(bot, monkeypatch, fin)
    sql = "SELECT pnl_usd, acierto, detalle->'correccion'->>'orden' FROM bot_evaluacion WHERE tipo = 'cierre' ORDER BY ts"
    assert [tuple(r) for r in await base.fetch(sql)] == [(None, None, None)]
    completa = fila | {"closedPnl": "0.000001"}
    paginas = [_pagina([fila], "sig"), _pagina([completa, completa])]
    peticiones = _paginas(bot, *paginas, *paginas)
    await _tic(bot, monkeypatch, fin + 16 * M)
    assert [tuple(r) for r in await base.fetch(sql)] == [(None, None, None), (0.000001, True, "fin")]
    await _tic(bot, monkeypatch, fin + 32 * M)
    assert [p.kwargs.get("cursor") for p in peticiones.await_args_list] == [None, "sig", None, "sig"]
    await bot.latido()
    otro = Bot(ENTORNO, base, _mundo([[]], [], cuenta))
    await otro.carga()
    _paginas(otro, *paginas)
    await _tic(otro, monkeypatch, fin + 48 * M)
    assert [tuple(r) for r in await base.fetch(sql)] == [(None, None, None), (0.000001, True, "fin")]
    assert [r[0] for r in await base.fetch("SELECT pnl_usd FROM bot_operacion")] == [None]
    assert sum(s.startswith("CORRECCION") for s in cuenta["textos"]) == 1


async def test_diez_paginas_con_cursor_no_son_el_fin(base, monkeypatch):  # noqa: F811
    t = _t0()
    bot = Bot(ENTORNO, base, _mundo([[]], [], {}))
    paginas = [_pagina(_filas(t, i, i + 1), str(i + 1)) for i in range(10)]
    peticiones = _paginas(bot, {"retCode": 10016}, *paginas, _pagina(_filas(t, 10, 11)))
    await _tic(bot, monkeypatch, t)
    await _tic(bot, monkeypatch, t + M)
    assert len(bot.libro.ordenes) == 10 and bot.libro.sin_cierres
    [clave] = [k for k, e in bot.estado["errores"].items() if e["op"] == "closed-pnl"]
    assert (await _estado(base))["errores"][clave]["resuelto"] is None
    await _tic(bot, monkeypatch, t + 2 * M)
    assert peticiones.await_args.kwargs["cursor"] == "10"
    assert len(bot.libro.ordenes) == 11 and not bot.libro.sin_cierres
    assert bot.estado["errores"][clave]["resuelto"]


@pytest.mark.parametrize("fallo", [{"retCode": 0, "result": {}}, _pagina([], "sig"), {"retCode": 10001}])
async def test_pagina_incompleta_o_cursor_inutil_no_resuelven(base, fallo, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.bot.servicio.ESPERA_PAGINA_S", 0)  # (L10-R) la pagina sin lista se pide otra vez a los 15 s
    bot = Bot({}, base, None)
    bot.bybit = AsyncMock()
    primera = _pagina(_filas(_t0(), 0, 1), "sig")
    bot.bybit.get.side_effect = [primera] + [fallo] * 9
    await bot.operaciones()
    assert bot.libro.sin_cierres
    [clave] = [k for k, e in bot.estado["errores"].items() if e["op"] == "closed-pnl"]
    assert bot.estado["errores"][clave]["resuelto"] is None
    if fallo.get("retCode") == 10001 or fallo.get("result", {}).get("nextPageCursor"):
        assert (await _estado(base))["cursor_cierres"] is None
    bot.bybit.get.side_effect = [primera, _pagina(_filas(_t0(), 1, 2))]
    await bot.operaciones()
    assert set(bot.libro.ordenes) == {"0", "1"}
    assert bot.estado["errores"][clave]["resuelto"]


async def test_falla_el_segundo_insert_de_una_pagina_se_repite_entera(base, monkeypatch):  # noqa: F811
    t = _t0()
    bot = Bot(ENTORNO, base, _mundo([[]], [], {}))
    a, b, c = _filas(t, 0, 3)
    # El CHECK de la base rechaza un importe no finito.
    peticiones = _paginas(bot, _pagina([a], "dos"), _pagina([b, c | {"closedPnl": "Infinity"}], "tres"),
                          _pagina([b, c], "tres"), _pagina(_filas(t, 3, 4)))
    await _tic(bot, monkeypatch, t)
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 2
    estado = await _estado(base)
    assert estado["cursor_cierres"] == "dos"
    assert estado["errores"]["BASE closed-pnl"]["resuelto"] is None
    await _tic(bot, monkeypatch, t + M)
    assert [p.kwargs.get("cursor") for p in peticiones.await_args_list] == [None, "dos", "dos", "tres"]
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 4
    assert bot.estado["errores"]["BASE closed-pnl"]["resuelto"]


async def test_dos_lectores_de_la_misma_orden_solo_la_registran_una_vez(base):  # noqa: F811
    ajustes = {"search_path": await base.fetchval("SHOW search_path")}
    pagina = _pagina(_filas(_t0(), 0, 1))
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=2, max_size=2, server_settings=ajustes) as pool:
        bots = [Bot({}, pool, None) for _ in range(2)]
        for bot in bots:
            bot.bybit = AsyncMock()
            bot.bybit.get.return_value = pagina
        nuevas = await asyncio.gather(*(bot.operaciones() for bot in bots))
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 1
    assert sum(map(len, nuevas)) == 1
    assert await base.fetchval("SELECT count(*) FROM bot_crudo WHERE tipo = 'fila'") == 1


@pytest.mark.parametrize("campo", ["orderId", "updatedTime"])
async def test_fila_sin_identidad_u_hora_no_adelanta_el_cursor(base, campo):  # noqa: F811
    bot = Bot({}, base, None)
    bot.bybit = AsyncMock()
    a, b = _filas(_t0(), 0, 2)
    bot.bybit.get.side_effect = [_pagina([a], "sig"), _pagina([b | {campo: ""}]), _pagina([b])]
    await bot.operaciones()
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 1
    assert bot.libro.sin_cierres and (await _estado(base))["cursor_cierres"] == "sig"
    await bot.operaciones()
    assert bot.bybit.get.await_args.kwargs["cursor"] == "sig"
    assert await base.fetchval("SELECT count(*) FROM bot_operacion") == 2
    assert not bot.libro.sin_cierres
