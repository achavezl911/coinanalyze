"""LR8-C · scripts/orderflow_bordes.py: cada minuto, de la fuente que lo tiene; y OKX, que no se escribe, se dice aparte."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, todo  # noqa: F401 -- base es una fixture
from test_lr6_bordes import busca
from test_lr8_deribit_historico import HIST, Deribit, V, abre, mercado, oido
from test_orderflow_repone import RedOkx, _okx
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


# ------------------------------------------------------------------------------------------------ OKX, por su volumen
CELDAS_OKX = {D(100000): [D("0.05"), D(0), D(5000), D(0)], D(100001): [D(0), D("0.04"), D(0), D("4000.04")]}


def sueltas(t) -> list[dict]:
    """El minuto de `minuto_okx` como lo da el fichero: las dos primeras son de una misma orden, y aqui van sueltas."""
    n = 1_000 + 3 * ((t - M) // MIN)
    return [_okx(n + i, ms(t, 10_000 * i + 5), px, sz, lado) for i, (px, sz, lado) in enumerate(
        [("100000", "3", "buy"), ("100000", "2", "buy"), ("100001", "4", "sell")])]


async def minuto_okx(bd, t, que="igual de volumen") -> None:  # noqa: F811
    """60 s oidos: el vivo cuenta 2 operaciones donde el fichero trae 3."""
    celdas = {} if que == "hueco" else {n: list(x) for n, x in CELDAS_OKX.items()}
    if que == "le falta":
        celdas.pop(D(100001))
    elif que == "le sobra":
        celdas[D(100001)][1] += D(1)
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,$3,true)",
                     t, X, len(celdas))
    await bd.executemany("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)",
                         [(t, X, n, *x, int(x[0] > 0), int(x[1] > 0)) for n, x in celdas.items()])


RED = [x for i in range(-3, 3) for x in sueltas(M + i * MIN)]


@pytest.mark.parametrize(("que", "codigo", "bajan", "dice"), [
    ("igual de volumen", 0, 0, "2 minutos de 60 s, 2 con el volumen exacto celda a celda, 0 cortos"),
    ("le falta", 0, 1, "CORTO, 20 s y no 60; 1 de los 2 niveles de su fichero con menos volumen, 4000 USD en total"),
    ("hueco", 0, 1, "CORTO, 0 s y no 60; 2 de los 2 niveles de su fichero con menos volumen, 9000 USD en total"),
    ("sin celdas", 0, 0, "aparte, ya no tiene celdas, y su cuenta no se puede comparar"),
    ("le sobra", 1, 0, "distinto, hay volumen guardado que la fuente no trae: nivel 100001"),
    ("caida", 2, 0, "pendiente, "), ("sin testigo", 1, 0, "Sin testigo (ningun minuto de ese fichero sale igual): no se escribe")])
@pytest.mark.parametrize("vecino", ["", "antes", "despues"])
async def test_6_okx_se_compara_por_el_volumen_y_se_deshace(bd, tmp_path, que, codigo, bajan, dice, vecino):  # noqa: F811
    """El corto baja sin necesitar un corte declarado al lado, y su copia lo devuelve todo como estaba, alargara o no el hueco vecino."""
    if que != "sin testigo":
        await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, "le falta" if que == "sin testigo" else que)
    if vecino:
        await hueco(bd, X, *((M - 3 * MIN, M) if vecino == "antes" else (M + MIN, M + 2 * MIN)))
        await bd.execute("UPDATE data_gap SET market = 'perp'")          # el de okx_swap: con otro, el vivo no alarga este, abre uno
    if que == "sin celdas":
        await bd.execute("DELETE FROM orderflow_celda WHERE ts = $1", M)
    red = RedOkx([] if que == "caida" else RED)
    antes = await todo(bd)

    async def sale(escribe):
        lineas: list[str] = []
        cuenta = await B.busca(bd, red, [X], M - timedelta(hours=1), M + timedelta(hours=1), escribe=escribe, ahora=M + timedelta(days=2),
                               copias=tmp_path, log=lineas.append)
        return cuenta, "\n".join(lineas)

    cuenta, texto = await sale(False)
    assert (B.codigo(cuenta), cuenta["bajados"]) == (codigo, 0) and dice in texto, texto
    assert await todo(bd) == antes and not list(tmp_path.iterdir())
    cuenta, texto = await sale(True)
    assert (B.codigo(cuenta), cuenta["bajados"]) == (codigo, bajan) and dice in texto, texto
    if not bajan:
        assert await todo(bd) == antes and not list(tmp_path.iterdir())
        return
    assert await segundos(bd, X) == (20 if que == "le falta" else 0)
    assert await bd.fetchval("SELECT count(*) FROM data_gap WHERE start_ts <= $1 AND end_ts > $1", M) == 1
    assert await bd.fetchval("SELECT count(*) FROM data_gap") == (2 if vecino == "despues" else 1)
    bajado = await todo(bd)
    assert (await sale(True))[0]["bajados"] == 0 and await todo(bd) == bajado          # la segunda no escribe nada
    copia, = tmp_path.glob("*.jsonl.gz")
    assert await R.deshace(bd, copia, escribe=True, log=lambda x: None) == (1, 0) and await todo(bd) == antes


async def test_6_no_se_deshace_si_el_hueco_ya_cubre_otro_minuto(bd, tmp_path):  # noqa: F811
    await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, "le falta")
    await B.busca(bd, RedOkx(RED), [X], M - MIN, M + MIN, escribe=True, ahora=M + timedelta(days=2), copias=tmp_path, log=lambda x: None)
    await bd.execute("UPDATE data_gap SET end_ts = end_ts + interval '1 minute'")
    antes = await todo(bd)
    copia, = tmp_path.glob("*.jsonl.gz")
    with pytest.raises(R.NoDeshace, match="cubre ya minutos que esta corrida no bajo"):
        await R.deshace(bd, copia, escribe=True, log=lambda x: None)
    assert await todo(bd) == antes


async def test_6_deshacer_una_rebaja_no_toca_un_hueco_de_otro_tipo(bd, tmp_path):  # noqa: F811
    """La fila que otro abrio despues sobre el mismo minuto, y por otra razon, no la declaro la rebaja: se queda."""
    await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, "le falta")
    antes = await todo(bd)
    await B.busca(bd, RedOkx(RED), [X], M - MIN, M + MIN, escribe=True, ahora=M + timedelta(days=2), copias=tmp_path, log=lambda x: None)
    otro = await hueco(bd, X, M, M + MIN, tipo="queue_full")
    copia, = tmp_path.glob("*.jsonl.gz")
    assert await R.deshace(bd, copia, escribe=True, log=lambda x: None) == (1, 0)
    assert [f["id"] for f in await bd.fetch("SELECT id FROM data_gap")] == [otro]
    await bd.execute("DELETE FROM data_gap")
    assert await todo(bd) == antes


async def test_6_sin_sitio_para_la_copia_no_se_baja(bd, tmp_path):  # noqa: F811
    await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, "le falta")
    antes = await todo(bd)
    cuenta = await B.busca(bd, RedOkx(RED), [X], M - MIN, M + MIN, escribe=True, ahora=M + timedelta(days=2), copias=tmp_path / "no",
                           log=lambda x: None)
    assert (B.codigo(cuenta), cuenta["bajados"]) == (1, 0) and await todo(bd) == antes


async def test_6_en_un_dia_de_solo_lista_okx_no_baja_si_no_se_pide_por_su_nombre(bd, tmp_path, monkeypatch):  # noqa: F811
    """La decision del 2026-11-23 (SOLO_LISTA) vale tambien para OKX, que no pasa por el camino de las demas bolsas."""
    monkeypatch.setattr(B, "SOLO_LISTA", frozenset({M.date()}))
    await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, "le falta")
    antes = await todo(bd)
    for dia, bajan in ((None, 0), (M.date(), 1)):
        lineas: list[str] = []
        cuenta = await B.busca(bd, RedOkx(RED), [X], M - MIN, M + MIN, escribe=True, ahora=M + timedelta(days=2), dia=dia, copias=tmp_path,
                               log=lineas.append)
        assert (cuenta["cortos"], cuenta["bajados"]) == (1, bajan)
        assert (f"Ese dia solo se lista: para escribir, --dia {M:%Y-%m-%d}" in "\n".join(lineas)) == (not bajan)
        assert (await todo(bd) == antes and not list(tmp_path.iterdir())) == (not bajan)


async def test_6_un_minuto_de_okx_que_su_fichero_no_prueba_no_se_compara(bd, tmp_path):  # noqa: F811
    """Al fichero le falta una operacion de M, que en vivo no se oyo. Lo que trae no es todo: ni es corto ni se baja; queda pendiente."""
    await minuto_okx(bd, M - MIN)
    await minuto_okx(bd, M, "hueco")
    antes, falta = await todo(bd), sueltas(M)[1]["tradeId"]
    lineas: list[str] = []
    cuenta = await B.busca(bd, RedOkx([x for x in RED if x["tradeId"] != falta]), [X], M - MIN, M + MIN, escribe=True,
                           ahora=M + timedelta(days=2), copias=tmp_path, log=lineas.append)
    assert (B.codigo(cuenta), cuenta["pendientes"], cuenta["cortos"], cuenta["bajados"]) == (2, 1, 0, 0), lineas
    assert "sin probar que la fuente lo de entero" in "\n".join(lineas) and await todo(bd) == antes


# ------------------------------------------------------------------------------------------------ --dia
@pytest.mark.parametrize("caso", ["como el 23 de noviembre", "nadie opero", "sin publicar", "siete seguidos"])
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
