"""LR8-C · scripts/orderflow_bordes.py: cada minuto, de la fuente que lo tiene; y OKX, que no se escribe, se dice aparte."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, todo  # noqa: F401 -- base es una fixture
from test_lr6_bordes import busca
from test_lr8_deribit_historico import HIST, Deribit, V, abre, mercado, oido
from test_orderflow_repone import RedOkx, _okx, es_vela
from test_orderflow_repone_pg import MIN, M, R, bd, cubre, dsn, entero, fila, hueco, ms, oye, un_dia  # noqa: F401 -- bd y dsn son fixtures

import orderflow_bordes as B  # isort: skip  -- scripts/ esta en sys.path desde test_orderflow_repone_pg

US = timedelta(microseconds=1)
X = "okx_swap"


async def segundos(bd, venue, t=M):  # noqa: F811
    return await bd.fetchval("SELECT segundos FROM orderflow_cobertura WHERE ts = $1 AND venue = $2 AND symbol = 'BTC'", t, venue)


# ------------------------------------------------------------------------------------------------ Deribit
async def borde_deribit(bd, ops, corto: bool) -> None:  # noqa: F811
    """M-1 entero; M, con 60 s, entero o sin las dos ultimas; detras, el corte."""
    await oido(bd, ops, M - MIN)
    suyas = [x for x in ops if ms(M) <= x["timestamp"] < ms(M + MIN)]
    await oido(bd, suyas[:2] if corto else suyas, M)
    await abre(bd, M + MIN, M + 2 * MIN)


@pytest.mark.parametrize("hace", [timedelta(minutes=6), timedelta(hours=23), timedelta(hours=23, minutes=1), timedelta(days=3)])
@pytest.mark.parametrize("corto", [False, True])
async def test_6_un_borde_de_deribit_a_cualquier_edad(base, hace, corto):  # noqa: F811
    """Con mas de un dia el servidor normal ya no lo tiene: antes salia «distinto» y 1."""
    ops = mercado(M - 10 * MIN, 30)
    await borde_deribit(base, ops, corto)
    red = Deribit(ops, M + hace)
    cuenta, codigo, texto = await busca(base, red, venue=V, ahora=M + hace)
    assert (codigo, cuenta["bajados"], red.hosts()) == (0, int(corto), {HIST}), texto
    assert await segundos(base, V) == (20 if corto else 60)
    assert ("CORTO, 20 s y no 60; 2 de las 4 operaciones" if corto else "igual, 4 operaciones, celda a celda") in texto


@pytest.mark.parametrize(("ahora", "codigo"), [(M + 6 * MIN, 0), (M + 6 * MIN - US, 2)])
async def test_2_un_borde_de_hace_menos_de_cinco_minutos_espera(base, ahora, codigo):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    await borde_deribit(base, ops, False)
    red = Deribit(ops, ahora)
    _, sale, texto = await busca(base, red, venue=V, ahora=ahora)
    assert sale == codigo and bool(red.pedidos) == (codigo == 0) and ("pendiente, acabo hace menos de 5 minutos" in texto) == (codigo == 2)


async def test_6_deribit_corto_no_es_un_minuto_igual_ni_se_baja(base):  # noqa: F811
    """La fuente calla las dos ultimas del minuto: no se sabe. Con el lector de antes era «hay algo guardado que la fuente no trae»."""
    ops = mercado(M - 10 * MIN, 30)
    await borde_deribit(base, ops, False)
    antes = await todo(base)

    def calla(host, p, r):
        r["result"]["trades"] = [x for x in r["result"]["trades"] if not ms(M, 20_000) < x["timestamp"] < ms(M + MIN)]
        return r

    cuenta, codigo, texto = await busca(base, Deribit(ops, M + timedelta(days=3), rompe=calla), venue=V)
    assert (codigo, cuenta["pendientes"]) == (2, 1) and "no viene y la" in texto and await todo(base) == antes


# ------------------------------------------------------------------------------------------------ OKX, aparte
def sueltas(t) -> list[dict]:
    """El minuto de `minuto_okx` como lo da el historico: las dos primeras son de una misma orden, y aqui van sueltas."""
    return [_okx(ms(t) // 1000 * 10 + 2 * i, ms(t, 10_000 * i + 5), px, sz, lado) for i, (px, sz, lado) in enumerate(
        [("100000", "3", "buy"), ("100000", "2", "buy"), ("100001", "4", "sell")])]


async def minuto_okx(bd, t, que="igual de volumen") -> None:  # noqa: F811
    """60 s oidos: el vivo cuenta 2 operaciones donde el historico trae 3."""
    celdas = {}
    for acc in [a for _, a in R.reconstruye(RedOkx(sueltas(t), limite=100), X, "BTC", [t], D(1), D(10**9))]:
        celdas = {n: x[:4] for n, x in acc.celdas.items()}
    if que == "hueco":
        celdas = {}
    elif que == "le falta":
        celdas.pop(D(100001))
    elif que == "le sobra":
        celdas[D(100001)][1] += D(1)
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,$3,true)",
                     t, X, len(celdas))
    await bd.executemany("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)",
                         [(t, X, n, *x, int(x[0] > 0), int(x[1] > 0)) for n, x in celdas.items()])


@pytest.mark.parametrize(("que", "codigo", "dice"), [
    ("igual de volumen", 0, "aparte, volumen exacto en los 2 niveles; no se escribe: su historico no dice que ejecuciones"),
    ("le falta", 0, "aparte, la fuente trae mas volumen; guardadas, 1 operaciones; no se escribe:"),
    ("hueco", 0, "aparte, la fuente trae mas volumen; guardadas, 0 operaciones; no se escribe:"),
    ("sin celdas", 0, "aparte, ya no tiene celdas, y su cuenta no se puede comparar; no se escribe:"),
    ("le sobra", 1, "distinto, hay volumen guardado que la fuente no trae: nivel 100001"),
    ("caida", 2, "pendiente, okx")])
async def test_6_okx_se_dice_aparte_y_no_cambia_la_salida(bd, que, codigo, dice):  # noqa: F811
    await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, que)
    await hueco(bd, X, M + MIN, M + 2 * MIN)
    if que == "sin celdas":
        await bd.execute("DELETE FROM orderflow_celda WHERE ts = $1", M)
    red = RedOkx([*sueltas(M - MIN), *sueltas(M)], limite=100)
    if que == "caida":
        red.json = lambda *a, **k: {"code": "50011", "data": []}
    antes = await todo(bd)
    cuenta, sale, texto = await busca(bd, red, venue=X)
    assert (sale, cuenta["aparte"], cuenta["bajados"]) == (codigo, int(codigo == 0), 0) and dice in texto, texto
    assert await todo(bd) == antes


async def test_6_un_rango_con_okx_no_acaba_en_1_por_okx_y_si_por_otro(bd):  # noqa: F811
    v = "bybit_spot"
    op = ("m0", ms(M, 5_000), 100_000, "0.1", True)
    await minuto_okx(bd, M)
    await oye(bd, v, M, [op], segundos=60)
    for venue in (X, v):
        await hueco(bd, venue, M + MIN, M + 2 * MIN)

    class Las2(type(un_dia(v))):
        def json(self, url, params, pausa=0):
            if es_vela(url):
                return super().json(url, params)
            return RedOkx(sueltas(M), limite=100).json(url, params)

    async def sale(*filas):
        red = un_dia(v, *filas)
        red.__class__ = Las2
        return await B.busca(bd, red, [v, X], M - timedelta(hours=1), M + timedelta(hours=1), escribe=True, ahora=M + timedelta(days=2),
                             log=lambda x: None)

    bien = await sale(fila(v, *op))
    assert (B.codigo(bien), bien["enteros"], bien["aparte"], bien["fallidos"]) == (0, 1, 1, 0)
    assert B.codigo(await sale(fila(v, "otra", ms(M, 5_000), 100_009, "0.1", True))) == 1


# ------------------------------------------------------------------------------------------------ --dia
@pytest.mark.parametrize("caso", ["como el 23 de noviembre", "nadie opero", "sin publicar", "okx", "siete seguidos"])
async def test_7_la_orden_por_dia_dice_de_cada_hueco_por_que_se_queda(bd, caso):  # noqa: F811
    """Ninguno se baja, y cada uno sale con su motivo. Pedido por rango, la salida es la de antes."""
    v, motivo, huecos, red = "bybit_spot", "", [M], None
    if caso == "como el 23 de noviembre":                     # 13:58Z perdio 27 s, 13:59Z esta corto y a las 14:00Z no hay nada
        ops = [(f"n{i}", ms(M - 2 * MIN, 30_000 * i + 5), 100_000, "1", True) for i in range(6)]
        red, motivo = un_dia(v, *(fila(v, *x) for x in ops)), "Sin testigo (08:58Z: ya, no tiene 60 s oidos en vivo): no se escribe"
        await cubre(bd, v, M - 2 * MIN, 33, 1)
        await oye(bd, v, M - MIN, ops[2:3], segundos=60)
        await cubre(bd, v, M, 60, 0)
    elif caso == "nadie opero":
        red, motivo = un_dia(v, antes=M - MIN), "minuto hueco, se queda con sus 60 s: la fuente tampoco trae ninguna operacion"
        await entero(bd, v, M - MIN)
        await cubre(bd, v, M, 60, 0)
    elif caso == "sin publicar":
        red, motivo = type(un_dia(v))({}), "minuto hueco, se queda con sus 60 s: no se pudo comparar: "
        await cubre(bd, v, M, 60, 0)
    elif caso == "okx":
        v, red = X, RedOkx(sueltas(M), limite=100)
        motivo = "minuto hueco, se queda con sus 60 s: la fuente trae mas volumen; guardadas, 0 operaciones; su historico no dice que"
        await minuto_okx(bd, M, "hueco")
    else:
        huecos = [M + i * MIN for i in range(7)]
        red, motivo = un_dia(v, *(fila(v, f"s{i}", ms(t, 5), 100_000, "1", True) for i, t in enumerate(huecos))), "no se escribe"
        for t in huecos:
            await cubre(bd, v, t, 60, 0)
        await cubre(bd, v, M - MIN, 30, 0)
    antes, salidas = await todo(bd), []
    for dia in (M.date(), None):
        lineas: list[str] = []
        cuenta = await B.busca(bd, red, [v], M - timedelta(hours=1), M + timedelta(hours=1), escribe=True, dia=dia,
                               ahora=M + timedelta(days=2), log=lineas.append)
        assert cuenta["bajados"] == 0 and await todo(bd) == antes
        salidas.append(lineas)
    por_dia, por_rango = salidas
    for t in huecos:
        assert len([x for x in por_dia if x.startswith(f"{v} BTC {t:%Y-%m-%dT%H:%MZ}: ") and motivo in x]) == 1, por_dia
    assert [x for x in por_dia if "minuto hueco" not in x] == por_rango
