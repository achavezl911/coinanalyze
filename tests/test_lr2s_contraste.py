"""LR2-S, puntos 2, 3 y 4 · cada hueco se contrasta con sus propios minutos, los vacios no prueban nada y el ensayo dice lo que
se escribiria.

Antes solo se contrastaba el primer hueco de cada activo: si el fichero estaba bien ahi y le faltaban filas mas adelante, los
huecos siguientes se certificaban con cero operaciones y salida 0 (AUD-LR2R, punto 4 y N2). Contra Postgres de verdad; las
fuentes que paginan, con su doble."""
from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, copias, todo  # noqa: F401 -- base es una fixture
from test_lr2s_lectores import Calla, filas_de
from test_orderflow_repone import TS, Base
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    DIA,
    MIN,
    Ficheros,
    M,
    R,
    V,
    bd,
    cubre,
    dsn,
    fila,
    hueco,
    limpia,
    ms,
    oye,
    un_dia,
)

DOS = ["bybit_spot", "bybit_linear"]


def op(t, base=1, precio=100000):  # noqa: F811
    """La operacion de un minuto, con la que se oye y con la que viene en el fichero."""
    return (f"{t:%d%H%M}", ms(t, 500), precio, base, True)


async def oidos(bd, v, *minutos, segundos=60):  # noqa: F811
    for t in minutos:
        await oye(bd, v, t, [op(t)], segundos)


def fichero(v, desde, hasta, *, sin=(), cambia=None):
    """Una operacion por minuto de [desde, hasta), menos los de `sin`; `cambia`: {minuto: base}."""
    ts, t = [], desde
    while t < hasta:
        if t not in sin:
            ts.append(t)
        t += MIN
    return un_dia(v, *(fila(v, *op(t, (cambia or {}).get(t, 1))) for t in ts), antes=None)


async def corre(bd, red, v, desde=DIA, hasta=DIA + timedelta(days=1), *, n=5, escribe=True, **x):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [v], desde, hasta, contraste_n=n, escribe=escribe, ahora=DIA + timedelta(days=9),
                         log=lineas.append, **x)
    return inf, "\n".join(lineas)


async def a_60(bd) -> set:  # noqa: F811
    return {f["ts"] for f in await bd.fetch("SELECT ts FROM orderflow_cobertura WHERE segundos = 60")}


async def dos_huecos(bd, v):  # noqa: F811
    """M .. M+4 y M+10 .. M+14, con lo de alrededor oido entero. Devuelve (los del primero, los del segundo)."""
    uno, dos = [M + i * MIN for i in range(5)], [M + i * MIN for i in range(10, 15)]
    await oidos(bd, v, *(M + i * MIN for i in (*range(-5, 0), *range(5, 10), *range(15, 20))))
    for h in (uno, dos):
        await hueco(bd, v, h[0], h[-1] + MIN)
    return uno, dos


def filas_cambiadas(caso, dos):
    """Lo que le pasa al fichero desde las 09:05, donde el primer hueco ya no mira."""
    tras = [M + i * MIN for i in range(5, 20)]
    return {"no trae nada": {"sin": tras}, "por mil": {"cambia": dict.fromkeys(tras, 1000)},
            "una milesima menos": {"cambia": dict.fromkeys(tras, D("0.999"))}}[caso]


# ------------------------------------------------------------------------------------------- 2: hueco a hueco
@pytest.mark.parametrize("v", DOS)
@pytest.mark.parametrize("caso", ["no trae nada", "por mil", "una milesima menos"])
async def test_2_el_segundo_hueco_no_se_escribe_si_su_contraste_no_cuadra(base, tmp_path, v, caso):  # noqa: F811
    """El primero cuadra y se escribe; el segundo se certificaba con ceros (o por mil) y salida 0."""
    uno, dos = await dos_huecos(base, v)
    antes, enteros = await todo(base), await a_60(base)
    red = fichero(v, M - 10 * MIN, M + 30 * MIN, **filas_cambiadas(caso, dos))
    inf, log = await corre(base, red, v, copias=tmp_path)
    assert inf["contraste"][v]["cuadra"] and R.codigo(inf) == 1
    assert await a_60(base) == enteros | set(uno)
    assert "hueco 2026-10-10T09:10 .. 2026-10-10T09:14: contraste NO CUADRA" in log and "NO se escribe" in log
    assert R.resumen(inf) == "minutos hechos 5, pendientes 0, fallidos 5"
    assert [f["status"] for f in await base.fetch("SELECT status FROM data_gap ORDER BY start_ts")] == ["recovered", "unrecoverable"]
    # otra vez: el primero ya esta; el segundo sigue sin cuadrar y no cambia nada
    puesto = await todo(base)
    inf, _ = await corre(base, red, v)
    assert inf["minutos"] == [] and R.codigo(inf) == 1 and await todo(base) == puesto
    assert (await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None)) == (5, 0) and await todo(base) == antes
    # con el fichero bueno, todo
    inf, _ = await corre(base, fichero(v, M - 10 * MIN, M + 30 * MIN), v)
    assert R.codigo(inf) == 0 and await a_60(base) == enteros | set(uno) | set(dos)


async def test_2_lo_que_sigue_al_que_no_cuadra_tampoco(base):  # noqa: F811
    """Se para ahi: el tercer hueco, y el del dia siguiente, cuentan como fallidos aunque el fichero vuelva a estar bien."""
    uno, dos = await dos_huecos(base, V)
    tres = M + 20 * MIN
    await hueco(base, V, tres, tres + MIN)
    otro = DIA + timedelta(days=1, hours=5)
    await oidos(base, V, otro - MIN)
    await hueco(base, V, otro, otro + 2 * MIN)
    red = fichero(V, M - 10 * MIN, M + 30 * MIN, sin=[M + i * MIN for i in range(5, 15)])
    red.dias |= un_dia(V, fila(V, *op(otro - MIN)), dia=DIA + timedelta(days=1), antes=None).dias
    inf, log = await corre(base, red, V, hasta=DIA + timedelta(days=2))
    assert {m["ts"] for m in inf["minutos"]} == {t.isoformat() for t in uno} and R.codigo(inf) == 1
    assert R.resumen(inf) == "minutos hechos 5, pendientes 0, fallidos 8" and "lo que le sigue: 8 minutos" in log


@pytest.mark.parametrize(("exactos", "pasa"), [(0, False), (1, True), (4, True), (5, True)])
async def test_2_basta_uno_exacto_si_la_fuente_contiene_los_demas(base, exactos, pasa):  # noqa: F811
    """Como las 23:18 del 12-04: un minuto dado por entero al que le falta algo de lo que trae la fuente no para la corrida."""
    uno, dos = await dos_huecos(base, V)
    for t in [M + i * MIN for i in range(5, 10)][exactos:]:
        await base.execute("UPDATE orderflow_celda SET compra_base = compra_base - 0.001 WHERE ts = $1", t)
    inf, log = await corre(base, fichero(V, M - 10 * MIN, M + 30 * MIN), V)
    assert (R.codigo(inf) == 0) == pasa and ({t.isoformat() for t in dos} <= {m["ts"] for m in inf["minutos"]}) == pasa
    assert ("contraste cuadra (5 de 5 minutos exactos)" in log)                                  # el primer hueco
    assert (f"09:14: contraste cuadra ({exactos} de 5 minutos exactos)" if pasa else
            "ninguno de los 5 minutos enteros de antes sale exacto") in log


@pytest.mark.parametrize("cual", range(5, 10))
@pytest.mark.parametrize("cambio", ["compra_base = compra_base + 0.00000001", "compras = compras + 1", "nivel = nivel + 1"])
async def test_2_un_solo_minuto_con_mas_en_vivo_que_en_la_fuente_lo_para(base, cual, cambio):  # noqa: F811
    """El borde exacto de «contenido»: un satoshi o una operacion de mas en uno de los cinco, y los otros cuatro exactos."""
    await dos_huecos(base, V)
    await base.execute(f"UPDATE orderflow_celda SET {cambio} WHERE ts = $1", M + cual * MIN)
    inf, log = await corre(base, fichero(V, M - 10 * MIN, M + 30 * MIN), V)
    assert R.codigo(inf) == 1 and len(inf["minutos"]) == 5 and f"en 2026-10-10T09:{cual:02d} la fuente trae MENOS que el vivo" in log


async def test_2_lo_que_escribe_la_corrida_no_contrasta_el_siguiente(base):  # noqa: F811
    """Entre los dos huecos solo hay un minuto entero, y es de los falsos. Los del primero, recien repuestos, saldrian exactos
    siempre: se comparan con la misma fuente que los escribio."""
    await oidos(base, V, *(M - i * MIN for i in range(1, 4)))
    await cubre(base, V, M + 3 * MIN, 60)                                    # sin su operacion
    await hueco(base, V, M, M + 3 * MIN)
    await hueco(base, V, M + 4 * MIN, M + 6 * MIN)
    red = fichero(V, M - 10 * MIN, M + 30 * MIN)
    for escribe in (False, True):
        inf, log = await corre(base, red, V, n=1, escribe=escribe)
        assert "09:05: contraste NO CUADRA, ninguno de los 1 minutos" in log and R.codigo(inf) == 1
        assert inf["cuenta"]["hechos" if escribe else "por_escribir"] == 3 and inf["cuenta"]["fallidos"] == 2


@pytest.mark.parametrize("v", DOS)
async def test_2_en_bybit_solo_minutos_del_mismo_dia(base, v):  # noqa: F811
    """El hueco empieza a las 00:03: de sus cinco de antes valen los tres del dia. Los de la vispera son de otro fichero, que
    para esto ni se baja; que uno de ellos no cuadre no dice nada del de hoy."""
    d1 = DIA + timedelta(days=1)
    await oidos(base, v, *(M - i * MIN for i in range(1, 6)), *(d1 + i * MIN for i in range(-5, 3)))
    await hueco(base, v, M, M + MIN)
    await hueco(base, v, d1 + 3 * MIN, d1 + 5 * MIN)
    await base.execute("UPDATE orderflow_celda SET compras = 99 WHERE ts = $1", d1 - MIN)
    red = fichero(v, M - 10 * MIN, M + 5 * MIN)
    red.dias |= un_dia(v, *(fila(v, *op(d1 + i * MIN)) for i in range(8)), dia=d1, antes=None).dias
    inf, log = await corre(base, red, v, hasta=d1 + timedelta(days=1))
    assert R.codigo(inf) == 0 and "contraste cuadra (3 de 3 minutos exactos); se escriben 2 minutos" in log
    assert red.pedidos == ["2026-10-10", "2026-10-10", "2026-10-11"]        # el contraste y los dos dias


@pytest.mark.parametrize("v", DOS)
@pytest.mark.parametrize("con_operaciones", [True, False])
async def test_2_en_bybit_lo_que_empieza_con_el_dia_vale_con_el_contraste_de_la_corrida(base, v, con_operaciones):  # noqa: F811
    """Un corte que pasa de medianoche, o la segunda mitad cuando el fichero sale un dia despues: en el de hoy no hay nada antes
    de las 00:00. Sigue valiendo el contraste de la corrida, con la vispera, si en el hubo alguna operacion."""
    d1 = DIA + timedelta(days=1)
    if con_operaciones:
        await oidos(base, v, d1 - MIN)
    else:
        await cubre(base, v, d1 - MIN, 60)
    await hueco(base, v, d1, d1 + 3 * MIN)
    red = Ficheros(un_dia(v, *([fila(v, *op(d1 - MIN))] if con_operaciones else []), antes=None).dias
                   | un_dia(v, *(fila(v, *op(d1 + i * MIN)) for i in range(4)), dia=d1, antes=None).dias)
    if con_operaciones:                                                      # la ultima de un_dia cae en el minuto del contraste
        red.dias["2026-10-10"].pop()
        red.dias["2026-10-10"][-1] = fila(v, "x", ms(d1 - MIN, 500), 100000, 1)
    else:
        red.dias["2026-10-10"][-1] = fila(v, "x", ms(d1, -60_001), 100000, 1)
    inf, log = await corre(base, red, v, d1, d1 + timedelta(days=1), n=1)
    assert inf["contraste"][v]["cuadra"], log
    if con_operaciones:
        assert R.codigo(inf) == 0 and len(inf["minutos"]) == 3 and "porque empieza con el fichero del dia" in log
    else:
        assert R.codigo(inf) == 1 and inf["minutos"] == [] and "en el contraste de antes no hubo operaciones" in log


# --------------------------------------------------------------------------------------------- 3: los vacios
@pytest.mark.parametrize(("con_ops", "pasa"), [(0, False), (1, True), (5, True)])
async def test_3_minutos_sin_operaciones_no_prueban_nada(base, con_ops, pasa):  # noqa: F811
    """AUD-LR2R N2: cinco minutos con cero y una fuente que contesta vacio son iguales, y certificaban ceros."""
    antes_ = [M - i * MIN for i in range(1, 6)]
    await oidos(base, V, *antes_[:con_ops])
    for t in antes_[con_ops:]:
        await cubre(base, V, t, 60)
    await hueco(base, V, M, M + 3 * MIN)
    antes = await todo(base)
    red = un_dia(V, *(fila(V, *op(t)) for t in reversed(antes_[:con_ops])), antes=None)
    for escribe in (False, True):
        inf, log = await corre(base, red, V, escribe=escribe)
        assert (R.codigo(inf) == 0) == pasa
        if not pasa:
            assert "en los 5 minutos enteros de antes no se oyo ninguna operacion y la fuente tampoco trae" in log
            assert R.resumen(inf).endswith("minutos hechos 0, pendientes 0, fallidos 3") and await todo(base) == antes
    assert len(inf["minutos"]) == (3 if pasa else 0)                         # y con contraste, el cero si se certifica


async def test_3_cero_en_vivo_y_operaciones_en_la_fuente_esta_contenido_pero_no_es_exacto(base):  # noqa: F811
    uno, dos = await dos_huecos(base, V)
    await base.execute("DELETE FROM orderflow_celda WHERE ts >= $1 AND ts < $2", M + 5 * MIN, M + 10 * MIN)
    inf, log = await corre(base, fichero(V, M - 10 * MIN, M + 30 * MIN), V)
    assert R.codigo(inf) == 1 and len(inf["minutos"]) == 5 and "ninguno de los 5 minutos enteros de antes sale exacto" in log


async def test_2_un_hueco_sin_ningun_minuto_entero_delante_no_se_escribe(base):  # noqa: F811
    """Ausente: nada en las 6 h de antes. A las 6 h justas ya hay uno."""
    lejos = M + 7 * timedelta(hours=1)
    await oidos(base, V, *(M - i * MIN for i in range(1, 6)))
    await hueco(base, V, M, M + MIN)
    await hueco(base, V, lejos, lejos + MIN)
    red = un_dia(V, *(fila(V, *op(t)) for t in (*(M - i * MIN for i in range(5, 0, -1)), M, lejos - timedelta(hours=6, minutes=1),
                                                lejos - timedelta(hours=6), lejos)), antes=None)
    await oidos(base, V, lejos - timedelta(hours=6, minutes=1))
    inf, log = await corre(base, red, V, escribe=False)
    assert R.codigo(inf) == 1 and "no hay ningun minuto entero en las 6 h anteriores de ese dia" in log
    await oidos(base, V, lejos - timedelta(hours=6))
    inf, log = await corre(base, red, V)
    assert R.codigo(inf) == 0 and "contraste cuadra (1 de 1 minutos exactos)" in log and len(inf["minutos"]) == 2


async def test_2_por_horas_el_contraste_de_cada_hueco_tampoco_sale_de_lo_pedido(base):  # noqa: F811
    """Desde las 09: del segundo hueco valen los enteros de dentro; uno que no cuadra a las 08:59 no estorba."""
    await oidos(base, V, *(M + i * MIN for i in (-2, -1, 0, 1, 3)))
    await base.execute("UPDATE orderflow_celda SET compras = 99 WHERE ts = $1", M - MIN)
    await hueco(base, V, M + 2 * MIN, M + 3 * MIN)
    await hueco(base, V, M + 4 * MIN, M + 5 * MIN)
    red = fichero(V, M - 10 * MIN, M + 30 * MIN)
    inf, _ = await corre(base, red, V, M, M + timedelta(hours=1), n=2, por_horas=True)
    assert R.codigo(inf) == 0 and [len(t.previos) for t in inf["tramos"]] == [2, 2]
    assert min(m for t in inf["tramos"] for m in t.previos) == M


# ------------------------------------------------------------------------------------ las fuentes que paginan
def base_pagina(v, con_ops):
    """Dos huecos, TS .. TS+2 y TS+12 .. TS+14; en `con_ops`, los minutos enteros con su operacion."""
    b = Base()
    for i in (*range(-5, 0), *range(3, 12)):
        b.cob[v, "BTC", TS + i * MIN] = [60, 1 if i in con_ops else 0, True]
        if i in con_ops:
            b.celdas[v, "BTC", TS + i * MIN] = {D(100000): [D(1), D(0), D(100000), D(0), 1, 0]}
    for k, a in enumerate((0, 12)):
        b.gaps.append({"id": 1 + k, "venue": v, "symbol": "BTC", "start_ts": TS + a * MIN, "end_ts": TS + (a + 3) * MIN,
                       "status": "unrecoverable", "recovery_metadata": {}, "evidence_type": "disconnect"})
    return b


async def pagina(b, v, red, escribe=True):
    lineas: list[str] = []
    inf = await R.repone(b, red, (v,), TS - MIN, TS + 30 * MIN, contraste_n=5, escribe=escribe, ahora=TS + timedelta(days=1),
                         log=lineas.append)
    return inf, "\n".join(lineas)


@pytest.mark.parametrize("v", ["bitget_usdt", "binance_spot", "binance_usdm"])
async def test_2_las_fuentes_que_paginan_tambien_hueco_a_hueco(v):
    """La fuente deja de traer desde TS+6: el segundo hueco daba ceros."""
    todas = [ms(TS + i * MIN, 500) for i in range(-10, 40)]
    inf, _ = await pagina(base_pagina(v, range(-5, 12)), v, Calla(v, filas_de(v, todas), 0))
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 6
    inf, log = await pagina(base_pagina(v, range(-5, 12)), v, Calla(v, filas_de(v, [t for t in todas if t < ms(TS + 6 * MIN)]), 0))
    calla = f"PENDIENTE, {v} BTCUSDT: "                   # LR8-D: Binance numera, y se ve que no llega; Bitget no, y su vela dice lo mismo
    acaba = v != "bitget_usdt"
    assert R.codigo(inf) == 1 + acaba and len(inf["minutos"]) == 3 and (calla if acaba else "la fuente trae MENOS que el vivo") in log
    # y si alli tampoco se oyo nada, contesta vacio y no prueba nada
    inf, log = await pagina(base_pagina(v, range(-5, 0)), v, Calla(v, filas_de(v, [t for t in todas if t < ms(TS + 3 * MIN)]), 0))
    if acaba:                                                    # del ultimo minuto escrito tampoco se sabe si esta entero
        assert R.codigo(inf) == 2 and len(inf["minutos"]) < 3 and calla in log
    else:
        assert R.codigo(inf) == 1 and len(inf["minutos"]) == 3 and "la fuente tampoco trae: no prueba nada" in log


async def test_2_la_fuente_que_cae_antes_de_acabar_el_contraste_deja_pendiente_el_hueco():
    """Tarde: sin haber visto los minutos del contraste no hay veredicto. Ni fallido ni escrito: para otra corrida."""
    v, todas = "bitget_usdt", [ms(TS + i * MIN, 500) for i in range(-10, 40)]

    class Cae(Calla):
        def json(self, url, params, pausa=0):
            if params["startTime"] == ms(TS + 7 * MIN):                      # el segundo hueco, desde su primer minuto de contraste
                raise R.Pendiente("HTTP 500")
            return super().json(url, params, pausa)

    b = base_pagina(v, range(-5, 12))
    inf, log = await pagina(b, v, Cae(v, filas_de(v, todas), 0))
    assert R.codigo(inf) == 2 and len(inf["minutos"]) == 3 and inf["cuenta"]["pendientes"] == 3 and "HTTP 500: 3 minutos" in log
    inf, _ = await pagina(b, v, Calla(v, filas_de(v, todas), 0))
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 3 and {g["status"] for g in b.gaps} == {"recovered"}


# --------------------------------------------------------------------------------------- 4: el ensayo y la escritura
async def test_4_el_ensayo_dice_cada_hueco_su_contraste_y_sus_minutos(base):  # noqa: F811
    uno, dos = await dos_huecos(base, V)
    await oye(base, V, uno[2], [op(uno[2]), ("otra", ms(uno[2], 900), 100000, 1, True)], 30)   # mas de lo que trae la fuente
    antes = await todo(base)
    red = fichero(V, M - 10 * MIN, M + 30 * MIN)
    inf, log = await corre(base, red, V, escribe=False)
    assert ("bybit_spot BTC: hueco 2026-10-10T09:00 .. 2026-10-10T09:04: contraste cuadra (5 de 5 minutos exactos); se escribirian "
            "4 minutos: 2026-10-10T09:00 .. 2026-10-10T09:01, 2026-10-10T09:03 .. 2026-10-10T09:04") in log
    assert "09:14: contraste cuadra (5 de 5 minutos exactos); se escribirian 5 minutos: 2026-10-10T09:10 .. 2026-10-10T09:14" in log
    assert R.resumen(inf) == ("ensayo, no se escribe (9 minutos listos para --escribe): minutos hechos 0, pendientes 0, fallidos 1")
    assert R.codigo(inf) == 1 and await todo(base) == antes
    otro, log2 = await corre(base, red, V)
    assert {m["ts"] for m in otro["minutos"]} == {m.isoformat() for t in inf["tramos"] for m in t.entran} and R.codigo(otro) == 1
    # la escritura dice lo mismo, con su verbo
    suyas = [x for x in log.split("\n") if "hueco 2" in x]
    assert [x.replace("se escribirian", "se escriben") for x in suyas] == [x for x in log2.split("\n") if ": contraste cuadra" in x
                                                                           and "hueco 2" in x]


async def test_4_sin_contraste_el_ensayo_solo_lista(base):  # noqa: F811
    await dos_huecos(base, V)
    red = Ficheros({})
    inf, log = await corre(base, red, V, n=0, escribe=False)
    assert red.pedidos == [] and inf["cuenta"]["por_escribir"] == 10 and "contraste" not in log and R.codigo(inf) == 0


async def test_4_un_hueco_que_se_queda_a_medias_dice_lo_que_si_se_escribe(base):  # noqa: F811
    """El fichero acaba a las 09:03: los tres minutos de antes salen, y el ensayo y la escritura los nombran igual."""
    await oidos(base, V, M - MIN)
    await hueco(base, V, M, M + 6 * MIN)
    red = fichero(V, M - MIN, M + 4 * MIN)
    red.dias["2026-10-10"].pop()                                             # la ultima del dia
    for escribe, verbo in ((False, "escribirian"), (True, "escriben")):
        inf, log = await corre(base, red, V, n=1, escribe=escribe)
        assert f"se {verbo} 3 minutos: 2026-10-10T09:00 .. 2026-10-10T09:02\n" in log
        assert R.codigo(inf) == 2 and inf["cuenta"]["pendientes"] == 3 and "acaba a las 09:03:00" in log


async def test_4_un_fichero_que_no_vale_lo_dice_ya_el_ensayo(base):  # noqa: F811
    """El contraste cuadra con la vispera y el fichero del dia no vale: antes el ensayo decia «listos» y salia con 0."""
    d1 = DIA + timedelta(days=1)
    await cubre(base, V, d1 - MIN, 60, 1)
    await base.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',100000,1,0,100000,0,1,0)", d1 - MIN, V)
    await hueco(base, V, d1, d1 + 2 * MIN)
    antes = await todo(base)
    red = Ficheros(un_dia(V).dias | {"2026-10-11": ["nada"]})
    inf, _ = await corre(base, red, V, d1, d1 + timedelta(days=1), n=1, escribe=False)
    assert R.codigo(inf) == 1 and inf["cuenta"] == {"hechos": 0, "por_escribir": 0, "pendientes": 0, "fallidos": 2}
    assert await todo(base) == antes


@pytest.mark.parametrize("v", DOS)
async def test_4_sesenta_dias_al_azar_el_ensayo_y_la_escritura_son_lo_mismo(base, v):  # noqa: F811
    """Huecos, minutos enteros, falsos, vacios y a medias al azar, y una fuente a la que a veces le faltan o le sobran cosas. Lo
    que el ensayo dice que se escribiria es, minuto a minuto, lo que se escribe; y lo escrito de un hueco que no cuadra, nada."""
    azar, vistos = random.Random(7), {"todo": 0, "para": 0, "algun minuto no": 0}
    for vuelta in range(60):
        await limpia(base)
        largo = 40
        minutos = [M + i * MIN for i in range(largo)]
        ops = {t: azar.choice((0, 1, 1, 1, 2)) for t in minutos}
        mal = azar.randrange(largo) if azar.random() < .85 else largo        # desde ahi la fuente falla
        como, hasta = azar.choice(("nada", "doble", "mitad")), azar.choice((mal + 1, largo))       # un minuto, o hasta el final
        await oidos(base, v, *(M - i * MIN for i in range(1, 4)))
        i = 0
        while i < largo:
            k = azar.randrange(1, 6)
            trozo = minutos[i:i + k]
            if (i // 7) % 2 == vuelta % 2:
                await hueco(base, v, trozo[0], trozo[-1] + MIN)
                for t in trozo:
                    if azar.random() < .6:
                        await oye(base, v, t, [op(t, ops[t])] if ops[t] else [], 30)
            else:
                for t in trozo:
                    falso = azar.random() < .2
                    await oye(base, v, t, [op(t, ops[t])] if ops[t] and not falso else [], 60)
            i += k
        lineas = [fila(v, *op(M - i * MIN)) for i in (3, 2, 1)]
        for i, t in enumerate(minutos):
            cuanto = ops[t] if not mal <= i < hasta else {"nada": 0, "doble": ops[t] * 2, "mitad": D(ops[t]) / 2}[como]
            if cuanto:
                lineas.append(fila(v, *op(t, cuanto)))
        red, antes, enteros = un_dia(v, *lineas, antes=None), await todo(base), await a_60(base)
        ensayo, _ = await corre(base, red, v, n=3, escribe=False)
        assert await todo(base) == antes, vuelta
        inf, _ = await corre(base, red, v, n=3)
        dichos = {m for t in ensayo["tramos"] for m in t.entran}
        assert await a_60(base) == enteros | dichos and {m["ts"] for m in inf["minutos"]} == {m.isoformat() for m in dichos}, vuelta
        assert R.codigo(ensayo) == R.codigo(inf) and ensayo["menos"] == inf["menos"], vuelta
        assert ensayo["cuenta"]["por_escribir"] == inf["cuenta"]["hechos"], vuelta
        assert ensayo["cuenta"]["fallidos"] == inf["cuenta"]["fallidos"], vuelta
        assert inf["cuenta"]["hechos"] + inf["cuenta"]["fallidos"] == sum(inf["elegidos"].values()), vuelta
        parado = [t for t in inf["tramos"] if t.motivo()]
        assert len(parado) <= 1 and all(not t.entran for t in parado)
        vistos["para" if parado else "algun minuto no" if inf["menos"] else "todo"] += 1
    assert min(vistos.values()) >= 4, vistos
