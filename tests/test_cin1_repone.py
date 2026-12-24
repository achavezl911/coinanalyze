"""CIN-1, decisiones 3 y 4 · orderflow_repone --lista (esos minutos y ninguno mas, con sus grandes y sus ordenes) y --grandes (las que faltan
en un minuto que tiene enteras sus celdas). Contra Postgres de verdad, con ficheros diarios de mentira."""
from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_cin1_bordes import AHORA, HORA, V, fuente, ops, segundos
from test_lr2_copia import base, copias, todo  # noqa: F401 -- base es una fixture
from test_lr8b_okx import FALTAN, OKX, SIGUE, TODOS, corte, red_de, sueltas
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    DIA,
    MIN,
    M,
    bd,
    dsn,
    fila,
    hueco,
    ms,
    oye,
    un_dia,
)

import orderflow_repone as R  # isort: skip  -- scripts/ esta en sys.path desde test_orderflow_repone_pg
from app import orderflow as OF

CORTE = HORA[10:15]


@pytest.fixture
async def b(base):  # noqa: F811
    await base.execute("CREATE TABLE IF NOT EXISTS orderflow_orden_resto PARTITION OF orderflow_orden DEFAULT")
    await base.execute("TRUNCATE orderflow_orden, orderflow_orden_hecha")
    yield base
    await base.execute("TRUNCATE orderflow_orden, orderflow_orden_hecha")


async def cortada(bd, v=V, leidas=1) -> None:  # noqa: F811
    """Una hora oida entera menos cinco minutos seguidos, de los que se oyo una operacion, en un solo hueco."""
    for t in HORA:
        await oye(bd, v, t, ops(t)[:leidas] if t in CORTE else ops(t), 5 if t in CORTE else 60)
    await hueco(bd, v, CORTE[0], CORTE[-1] + MIN)


async def corre(bd, red, lista, *, v=V, escribe=True, carpeta=None, n=1):  # noqa: F811
    lineas: list[str] = []
    ms_ = lista[v]
    inf = await R.repone(bd, red, [v], min(ms_), max(ms_) + MIN, contraste_n=n, escribe=escribe, ahora=AHORA, log=lineas.append, copias=carpeta,
                         lista=lista)
    return inf, "\n".join(lineas)


async def fuera_de(bd, minutos) -> dict:  # noqa: F811
    q = "SELECT x::text FROM {} x WHERE date_trunc('minute', ts, 'UTC') <> ALL($1::timestamptz[]) ORDER BY 1"
    return {t: [f[0] for f in await bd.fetch(q.format(t), list(minutos))]
            for t in ("orderflow_celda", "orderflow_cobertura", "orderflow_grande", "orderflow_orden")}


async def ordenes(bd) -> list[tuple]:  # noqa: F811
    return [tuple(f) for f in await bd.fetch("SELECT ts, venue, compra, tipo, usd, base, trozos, ts_ultimo, suelo_usd FROM orderflow_orden ORDER BY ts, compra")]


async def sumada(bd, perdida=False) -> None:  # noqa: F811
    await bd.execute("INSERT INTO orderflow_orden_hecha(ts, symbol, filas, perdida) VALUES ($1, 'BTC', $2, $3)", M, None if perdida else 0, perdida)


# ------------------------------------------------------------------------------------------------------------ 3 · --lista
async def test_3_repone_el_de_la_lista_y_deja_los_vecinos_byte_a_byte(b, tmp_path):
    await cortada(b)
    antes, uno = await todo(b), CORTE[2]
    vecinos = await fuera_de(b, [uno])
    inf, _ = await corre(b, fuente(), {V: [uno]}, escribe=False)
    assert inf["cuenta"]["por_escribir"] == 1 and await todo(b) == antes
    inf, texto = await corre(b, fuente(), {V: [uno]}, carpeta=tmp_path)
    assert [m["ts"] for m in inf["minutos"]] == [uno.isoformat()] and R.codigo(inf) == 0, texto
    assert await fuera_de(b, [uno]) == vecinos
    assert {t for t, s in (await segundos(b)).items() if s != 60} == set(CORTE) - {uno}
    assert await b.fetchval("SELECT status FROM data_gap") == "unrecoverable"                      # le quedan cuatro
    assert await b.fetchval("SELECT sum(compras + ventas) FROM orderflow_celda WHERE ts = $1", uno) == 6
    otra, texto = await corre(b, fuente(), {V: [uno]}, carpeta=tmp_path)
    assert otra["minutos"] == [] and "1 minutos de la lista no estan por reponer" in texto
    assert await R.deshace(b, copias(tmp_path)[0], escribe=True, log=lambda _: None) == (1, 0) and await todo(b) == antes


async def test_3_por_horas_enteras_se_llevaba_a_los_vecinos(b):
    """Lo de siempre, sin lista: la hora entera. Es lo que la lista evita."""
    await cortada(b)
    inf = await R.repone(b, fuente(), [V], M, M + timedelta(hours=1), contraste_n=1, escribe=True, ahora=AHORA, log=lambda _: None)
    assert len(inf["minutos"]) == 5


async def test_3_lo_que_no_esta_por_reponer_se_dice(b):
    await cortada(b)
    antes = await todo(b)
    inf, texto = await corre(b, fuente(), {V: [HORA[0], HORA[1]]})
    assert inf["minutos"] == [] and R.codigo(inf) == 0 and await todo(b) == antes
    assert "bybit_spot: 2 minutos de la lista no estan por reponer en ningun activo" in texto and f"{HORA[0]:%Y-%m-%dT%H:%MZ}" in texto


async def test_3_su_contraste_vale_aunque_los_de_antes_no_tengan_fila(b):
    """Hasta el 2026-11-21 un minuto entero no tenia fila: con sus celdas y sin hueco hace de contraste igual."""
    await cortada(b)
    await b.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60")
    inf, texto = await corre(b, fuente(), {V: CORTE}, n=5)
    assert len(inf["minutos"]) == 5 and R.codigo(inf) == 0 and "5 de 5 minutos" in texto


@pytest.mark.parametrize("hecha", ["sumada", "sin sumar", "perdida"])
async def test_3_las_ordenes_vienen_con_el_minuto_si_su_hora_esta_sumada(b, tmp_path, hecha):
    """Lo de un mismo milisegundo y lado es una orden, desde su suelo; la que ya estaba del minuto a medias se cambia por la entera."""
    await cortada(b)
    if hecha != "sin sumar":
        await sumada(b, hecha == "perdida")
    uno, t = CORTE[2], ms(CORTE[2], 40_000)
    red = un_dia(V, *(fila(V, *x) for m in HORA for x in sorted([*ops(m), *((("g1", t, 100_000, 3, True), ("g2", t, 100_010, 9, True),
                                                                            ("g3", t, 100_000, "0.1", False)) if m == uno else ())],
                                                                key=lambda x: x[1])), antes=None)
    suelo = OF.suelos_efectivos({})["BTC", "spot"]
    if hecha != "perdida":
        cual = uno + timedelta(seconds=40)
        await b.execute("INSERT INTO orderflow_orden VALUES ($1,$2,'BTC',true,'spot',300000,3,1,100000,$1,$3)", cual, V, suelo)
    antes, previas = await todo(b), await ordenes(b)
    inf, texto = await corre(b, red, {V: [uno]}, carpeta=tmp_path)
    assert len(inf["minutos"]) == 1, texto
    if hecha == "sumada":
        assert [x[4:7] for x in await ordenes(b) if x[0] == uno + timedelta(seconds=40)] == [(D(1_200_090), D(12), 2)] and "sin sus ordenes" not in texto
        assert all(x[4] >= suelo for x in await ordenes(b))
    else:
        assert await ordenes(b) == previas and "1 minutos repuestos sin sus ordenes" in texto
    assert await b.fetchval("SELECT count(*) FROM orderflow_grande WHERE venue = $1", V) == 0                # 9 BTC no llegan al umbral
    assert await R.deshace(b, copias(tmp_path)[0], escribe=True, log=lambda _: None) == (1, 0)
    assert await todo(b) == antes and await ordenes(b) == previas


async def test_3_las_ordenes_son_las_que_sumaria_el_servicio(b):
    """El mismo minuto por los dos caminos: la cinta sumada por SUMA_ORDEN_SQL y el fichero."""
    uno, t = CORTE[2], CORTE[2] + timedelta(seconds=40)
    sueltas_ = [(ms(t) + d, D(p), D(q), c) for d, p, q, c in ((0, "100000", "3", True), (0, "100010.5", "0.7", True), (1, "100000", "4", True),
                                                              (0, "99999", "2.5", False), (700, "100000", "0.001", False))]
    for i, (x, p, q, c) in enumerate(sueltas_):
        await b.execute("INSERT INTO orderflow_cinta(ts,venue,symbol,compra,precio,base,usd,id) VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7)",
                        OF.EPOCH + timedelta(milliseconds=x), V, c, p, q, p * q, str(i))
    suelo = OF.suelos_efectivos({})["BTC", "spot"]
    await b.execute(OF.SUMA_ORDEN_SQL, "BTC", M, [V], ["spot"], [suelo])
    q = "SELECT ts, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo, suelo_usd FROM orderflow_orden ORDER BY 1, 2"
    del_servicio = [tuple(f) for f in await b.fetch(q)]
    await b.execute("TRUNCATE orderflow_orden")
    await sumada(b)
    await cortada(b)
    red = un_dia(V, *(fila(V, *x) for m in HORA for x in sorted(
        [*ops(m), *([(f"o{i}", *o) for i, o in enumerate(sueltas_)] if m == uno else [])], key=lambda x: x[1])), antes=None)
    await corre(b, red, {V: [uno]})
    suyas = {OF.EPOCH + timedelta(milliseconds=x) for x, *_ in sueltas_}
    assert [tuple(f) for f in await b.fetch(q) if f["ts"] in suyas] == del_servicio and len(del_servicio) == 3


@pytest.mark.parametrize("v", OKX)
async def test_3_okx_dice_una_vez_que_sus_grandes_no_vienen(b, tmp_path, v):
    await corte(b, v)
    await sumada(b)
    antes, grandes = await todo(b), await b.fetchval("SELECT count(*) FROM orderflow_grande")
    inf, texto = await corre(b, red_de(v, sueltas(v, TODOS)), {v: [FALTAN[1], FALTAN[3]]}, v=v, carpeta=tmp_path, n=5)
    assert [m["ts"] for m in inf["minutos"]] == [FALTAN[1].isoformat(), FALTAN[3].isoformat()], texto
    assert texto.count("y ninguna grande") == 1 and await b.fetchval("SELECT count(*) FROM orderflow_grande") == grandes
    marcas = [json.loads(f[0]) for f in await b.fetch(                                       # el hueco queda partido: cada trozo, lo suyo
        "SELECT recovery_metadata->'repone' FROM data_gap WHERE recovery_metadata ? 'repone' ORDER BY start_ts")]
    assert [[x[0] for x in k["cuenta_ajena"]] for k in marcas] == [[FALTAN[1].isoformat()], [FALTAN[3].isoformat()]]
    assert {(x[0], x[5], x[6]) for x in await ordenes(b) if x[5] > 1} == {(FALTAN[i], D(11), 3) for i in (1, 3)}      # en tres ejecuciones
    assert await b.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE segundos = 60") == len(TODOS) - 2 and SIGUE in TODOS
    assert await R.deshace(b, copias(tmp_path)[0], escribe=True, log=lambda _: None) == (2, 0)
    assert await todo(b) == antes and await ordenes(b) == []


# ---------------------------------------------------------------------------------------------------------- 4 · --grandes
GR = [("a", 1_000, 100_000, 11, True), ("b", 2_000, 100_001, 12, False), ("c", 3_000, 100_000, 11, True), ("d", 4_000, 100_000, 1, True)]


def con_grandes(t):
    return [(f"{t:%d%H%M}{i}", ms(t, x), p, q, c) for i, x, p, q, c in GR]


async def lee_grandes(bd, *t):  # noqa: F811
    return [tuple(f)[:-1] for f in await bd.fetch(
        "SELECT ts, venue, symbol, precio, base, usd, compra, umbral_usd FROM orderflow_grande"
        + (" WHERE date_trunc('minute', ts, 'UTC') = ANY($1::timestamptz[])" if t else "") + " ORDER BY ts, id", *([list(t)] if t else []))]


async def mira(bd, red, *, v=V, escribe=True, carpeta=None):  # noqa: F811
    lineas: list[str] = []
    cuenta = await R.repone_grandes(bd, red, [v], M, M + timedelta(hours=1), escribe=escribe, ahora=AHORA, copias=carpeta, log=lineas.append)
    return cuenta, "\n".join(lineas)


async def test_4_pone_solo_las_grandes_que_faltan(b, tmp_path):
    """Tres minutos con sus celdas enteras: uno sin ninguna grande, otro con una de tres, otro con todas."""
    for t in HORA[:4]:
        await oye(b, V, t, con_grandes(t), 60)
    enteras = await lee_grandes(b)
    await b.execute("DELETE FROM orderflow_grande WHERE ts >= $1 AND ts < $2", HORA[1], HORA[2])
    await b.execute("DELETE FROM orderflow_grande WHERE ts = ANY($1::timestamptz[])", [HORA[2] + timedelta(seconds=s) for s in (1, 2)])
    await b.execute("INSERT INTO orderflow_minuto_hecha(ts, symbol, filas) VALUES ($1, 'BTC', 4)", M)
    antes, red = await todo(b), un_dia(V, *(fila(V, *x) for t in HORA[:4] for x in con_grandes(t)), antes=None)
    cuenta, texto = await mira(b, red, escribe=False)
    assert (cuenta["minutos"], cuenta["sin_grandes"], cuenta["faltan"], cuenta["escritas"]) == (4, 2, 5, 0) and await todo(b) == antes, texto
    cuenta, texto = await mira(b, red, carpeta=tmp_path)
    assert (cuenta["sin_grandes"], cuenta["faltan"], cuenta["escritas"], cuenta["fallidos"]) == (2, 5, 5, 0), texto
    assert await lee_grandes(b) == enteras
    ahora = await todo(b)
    assert {k: x for k, x in ahora.items() if k != "orderflow_grande"} == {k: x for k, x in antes.items() if k != "orderflow_grande"}
    assert not await b.fetchval("SELECT count(*) FROM orderflow_minuto_hecha")                                # su hora se vuelve a sumar
    assert (await mira(b, red, carpeta=tmp_path))[0]["faltan"] == 0
    assert (await R.deshace(b, copias(tmp_path)[0], escribe=True, log=lambda _: None))[1] == 0 and await todo(b) == antes


async def test_4_con_las_celdas_cortas_o_una_grande_que_no_es_no_se_toca(b, tmp_path):
    await oye(b, V, HORA[0], con_grandes(HORA[0]), 60)
    await oye(b, V, HORA[1], con_grandes(HORA[1])[:1], 60)                                                     # celdas cortas
    await oye(b, V, HORA[2], con_grandes(HORA[2]), 60)
    await b.execute("DELETE FROM orderflow_grande WHERE ts >= $1", HORA[2] + timedelta(seconds=2))
    await b.execute("UPDATE orderflow_grande SET base = 10.5, usd = 1050000 WHERE ts >= $1", HORA[2])         # otra cantidad
    antes, red = await todo(b), un_dia(V, *(fila(V, *x) for t in HORA[:3] for x in con_grandes(t)), antes=None)
    cuenta, texto = await mira(b, red, carpeta=tmp_path)
    assert (cuenta["escritas"], cuenta["fallidos"]) == (0, 2) and "sus celdas no son las de la fuente" in texto and "no cuadran" in texto
    assert await todo(b) == antes and not copias(tmp_path)


@pytest.mark.parametrize("v", ["okx_spot", "okx_swap", "deribit_perp", "coinbase_spot"])
async def test_4_los_venues_que_no_valen_se_dicen(b, v):
    cuenta, texto = await mira(b, None, v=v)
    assert cuenta["minutos"] == 0 and texto.startswith(f"{v}: no se mira; ")
