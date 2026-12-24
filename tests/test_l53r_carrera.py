"""L53-R · la herramienta de reposicion contra el servicio en vivo, a la vez y sobre la misma fila de data_gap.

El cierre en vivo de un minuto que nadie oyo alarga su hueco sin tomar el cerrojo de la suma horaria. Si la fila crecia
entre que la herramienta contaba sus minutos y la cerraba, quedaba `recovered` con un minuto sin cubrir: nadie volvia a
elegirlo. Con dos conexiones de verdad y, en las cien vueltas, con dos procesos de verdad."""
from __future__ import annotations

import asyncio
import multiprocessing
import random
import time
from datetime import timedelta

import asyncpg
import l53r_vivo
import pytest
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    MIN,
    M,
    R,
    bd,
    corre,
    cubre,
    dsn,
    entero,
    fila,
    hueco,
    limpia,
    ms,
    un_dia,
)

V = "bybit_spot"
N = 4                                   # minutos del hueco; el que el vivo cierra es M + N
NUEVO = M + N * MIN


async def _planta(bd):  # noqa: F811
    await entero(bd, V, M - MIN)
    await hueco(bd, V, M, NUEVO)
    return un_dia(V, *(fila(V, i, ms(M + i * MIN, 7), 100000 + i, 1) for i in range(N + 2)),
                  fila(V, "z", ms(M.replace(hour=23, minute=59)), 100000, 1))


async def _huecos(bd) -> list[tuple]:  # noqa: F811
    return [((a - M) / MIN, (b - M) / MIN, e) for a, b, e in await bd.fetch(
        "SELECT start_ts, end_ts, status FROM data_gap WHERE exchange = $1 AND symbol = 'BTC' ORDER BY 1", V)]


async def _cerrados_sin_cubrir(bd) -> list:  # noqa: F811
    """Los minutos sin 60 s que ninguna fila abierta declara (con la carrera, los de una fila cerrada)."""
    return await bd.fetch("""
        SELECT c.ts FROM orderflow_cobertura c WHERE c.venue = $1 AND c.symbol = 'BTC' AND c.segundos < 60
           AND NOT EXISTS (SELECT 1 FROM data_gap g WHERE g.exchange = c.venue AND g.symbol = c.symbol
                              AND g.status = 'unrecoverable' AND g.start_ts <= c.ts AND g.end_ts > c.ts)""", V)


LUEGO = [(0, N, "recovered"), (N, N + 1, "unrecoverable")]      # el vivo llego con la fila ya cerrada: abre otra
ANTES = [(0, N + 1, "unrecoverable")]                           # llego antes: la fila crece y sigue abierta


@pytest.mark.parametrize("donde", ["_escribe_minuto", "_cierra"])
async def test_1_el_vivo_alarga_el_hueco_entre_la_cuenta_y_el_cierre(bd, dsn, monkeypatch, donde):  # noqa: F811
    """El hueco exacto de la carrera, plantado: con la fila ya contada, el vivo cierra el minuto siguiente. `_cierra`: los
    cuatro minutos ya estaban cubiertos y solo queda cerrar la fila."""
    red = await _planta(bd)
    if donde == "_cierra":
        for i in range(N):
            await cubre(bd, V, M + i * MIN, 60, 1)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC", "lock_timeout": "1s"})
    tareas: list[asyncio.Task] = []
    cuenta = R._cuenta

    async def cuenta_y_llega_el_vivo(db, g):
        k, completo = await cuenta(db, g)
        # HUE-1: la fila entera; de un hueco a medias tambien se cuentan sus trozos repuestos, y esos no cierran nada
        if completo and k["minutos"] == N and db.is_in_transaction() and not tareas:
            tareas.append(asyncio.create_task(l53r_vivo.cierra(otra, int(NUEVO.timestamp()))))
            await asyncio.wait(tareas, timeout=0.3)
        return k, completo

    monkeypatch.setattr(R, "_cuenta", cuenta_y_llega_el_vivo)
    try:
        await corre(bd, red, V, M, NUEVO)
        await tareas[0]                                          # el vivo no espero mas de 1 s (lock_timeout)
        assert await _cerrados_sin_cubrir(bd) == []
        assert await _huecos(bd) == LUEGO
        monkeypatch.setattr(R, "_cuenta", cuenta)
        if donde == "_escribe_minuto":                           # y ese minuto lo repone otra corrida
            await bd.execute("DELETE FROM data_gap WHERE symbol <> 'BTC'")       # el doble de la fuente solo trae BTC
            await bd.execute("DELETE FROM orderflow_cobertura WHERE symbol <> 'BTC'")
            _, log = await corre(bd, red, V, M, NUEVO + MIN)
            assert await _huecos(bd) == [(0, N, "recovered"), (N, N + 1, "recovered")], log
    finally:
        await otra.close()


async def test_1_la_fila_que_crecio_antes_de_leerla_no_se_cierra(bd, dsn, monkeypatch):  # noqa: F811
    """El vivo tiene la fila alargada y sin confirmar cuando la herramienta la va a leer: espera y lee la nueva."""
    red = await _planta(bd)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    filas, tx = R._filas, otra.transaction()
    empezada: list[asyncio.Task] = []

    async def filas_con_el_vivo_a_medias(db, venue, activo, desde, hasta):
        if desde == NUEVO - MIN and not empezada:
            await tx.start()
            await l53r_vivo.cierra(otra, int(NUEVO.timestamp()))

            async def confirma():
                await asyncio.sleep(0.2)
                await tx.commit()
            empezada.append(asyncio.create_task(confirma()))
        return await filas(db, venue, activo, desde, hasta)

    monkeypatch.setattr(R, "_filas", filas_con_el_vivo_a_medias)
    try:
        await corre(bd, red, V, M, NUEVO)
        await empezada[0]
        assert await _huecos(bd) == LUEGO and await _cerrados_sin_cubrir(bd) == []     # HUE-1: a medias, se queda en lo que falta
    finally:
        await otra.close()


async def test_1_cien_vueltas_con_dos_procesos(bd, dsn, monkeypatch):  # noqa: F811
    """Cien veces: la herramienta repone el ultimo minuto del hueco y el servicio, en su proceso, cierra el siguiente."""
    ctx = multiprocessing.get_context("spawn")
    tubo, suyo = ctx.Pipe()
    hijo = ctx.Process(target=l53r_vivo.proceso, args=(dsn, suyo), daemon=True)
    hijo.start()
    escribe, azar = R._escribe_minuto, random.Random(53)

    async def con_el_vivo(db, venue, activo, m, acc, umbral):
        nonlocal dura
        if m == NUEVO - 2 * MIN:                                 # en cualquier punto de los dos ultimos minutos
            tubo.send((int(NUEVO.timestamp()), azar.uniform(0, 2 * dura)))
        t = time.perf_counter()
        try:
            return await escribe(db, venue, activo, m, acc, umbral)
        finally:
            dura = time.perf_counter() - t

    monkeypatch.setattr(R, "_escribe_minuto", con_el_vivo)
    await bd.execute("SET synchronous_commit = off")
    salidas, tardo, dura = [], [], 0.0
    try:
        assert await asyncio.to_thread(tubo.poll, 60) and tubo.recv() == "listo"
        for vuelta in range(100):
            red = await _planta(bd)
            await corre(bd, red, V, M, NUEVO)
            assert await asyncio.to_thread(tubo.poll, 30), vuelta
            segundos, fallo = tubo.recv()
            assert fallo is None, (vuelta, fallo)                # ni una espera de mas de 1 s, ni un abrazo mortal
            tardo.append(segundos)
            h = await _huecos(bd)
            assert await _cerrados_sin_cubrir(bd) == [] and h in (ANTES, LUEGO), (vuelta, h)
            salidas.append(h == LUEGO)
            await limpia(bd)
        tubo.send(None)
        hijo.join(30)
    finally:
        if hijo.is_alive():
            hijo.kill()
    print(f"cien vueltas: {sum(salidas)} con la fila ya cerrada; el vivo tardo {max(tardo) * 1000:.0f} ms como mucho")


async def test_1_un_hueco_de_treinta_dias_no_deja_al_vivo_esperando(bd, dsn, monkeypatch):  # noqa: F811
    """El borde de la espera: la cuenta mas larga que cabe en la retencion, con la fila bloqueada."""
    red = await _planta(bd)
    await limpia(bd)
    ini = M - timedelta(days=30)
    await bd.execute("""INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)
                        SELECT t, v, s, CASE WHEN t = $2 THEN 0 ELSE 60 END, 1, true
                          FROM generate_series($1::timestamptz, $2, interval '1 minute') t,
                               unnest(ARRAY['BTC','ETH','SOL']) s, unnest(ARRAY['bybit_spot','okx_spot']) v""",
                     ini, NUEVO - MIN)
    await bd.execute("ANALYZE orderflow_cobertura")
    await bd.execute("DELETE FROM orderflow_cobertura WHERE ts = $1 AND operaciones = 1 AND segundos = 0", NUEVO - MIN)
    await bd.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',100002,1,0,100002,0,1,0)", NUEVO - 2 * MIN, V)  # su contraste
    await hueco(bd, V, ini, NUEVO)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC", "lock_timeout": "1s"})
    filas, tareas = R._filas, []

    async def bloqueadas(*args):
        r = await filas(*args)
        if not tareas:
            tareas.append(asyncio.create_task(l53r_vivo.cierra(otra, int(NUEVO.timestamp()))))
        return r

    async def cuadra(*args):
        return {"cuadra": True, "minutos": 1, "difieren": [], "invalidos": {}, "aplazados": [], "listos": args[3], "probados": set(),
                "sin_probar": []}

    monkeypatch.setattr(R, "_filas", bloqueadas)
    monkeypatch.setattr(R, "contrasta", cuadra)                  # aqui solo se mide el bloqueo
    try:
        await corre(bd, red, V, NUEVO - MIN, NUEVO)
        await tareas[0]
        assert await _huecos(bd) == [(-30 * 1440, N, "recovered"), (N, N + 1, "unrecoverable")]
    finally:
        await otra.close()
