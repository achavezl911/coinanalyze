"""LR6 (punto 5): scripts/orderflow_bordes.py contra PostgreSQL. Encuentra los minutos de 60 s justo antes de un corte declarado, los
compara con la fuente publica de su venue y, con --escribe, solo baja sus segundos y declara el hueco. Las fuentes son los dobles
de la herramienta que repone: los ficheros diarios de Bybit y el zip y la API de binance_usdm."""

from __future__ import annotations

import argparse
from datetime import timedelta

import pytest
import test_lr2t_fichero_usdm as T
from test_lr2t_fichero_usdm import red  # noqa: F401 -- fixture
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    CAB,
    DIA,
    MIN,
    Ficheros,
    M,
    bd,
    corre,
    cubre,
    dsn,
    entero,
    fila,
    foto,
    hueco,
    ms,
    oye,
    un_dia,
)

import orderflow_bordes as B  # isort: skip  -- scripts/ esta en sys.path desde test_orderflow_repone_pg
import orderflow_repone as R  # isort: skip

V = "bybit_spot"
# Las seis operaciones del minuto M en la fuente: a los 5, 15, 25, 35, 45 y 55 s, con precio, base y lado distintos.
OPS = [(f"m{i}", ms(M, 10_000 * i + 5_000), 100_000 + i % 3, f"0.{i + 1}", i % 2 == 0) for i in range(6)]


def fuente(*mas: tuple, ops=OPS, antes=M - MIN) -> Ficheros:
    return un_dia(V, *(fila(V, *x) for x in (*ops, *mas)), antes=antes)


async def borde(bd, guardadas=OPS[:3], *, testigo=True, tipo="disconnect") -> None:  # noqa: F811
    """El minuto M, con 60 s y solo `guardadas`, y el corte declarado en el siguiente."""
    if testigo:
        await entero(bd, V, M - MIN)
    await oye(bd, V, M, list(guardadas), segundos=60)
    await hueco(bd, V, M + MIN, M + 2 * MIN, tipo=tipo)


async def busca(bd, r, escribe=True, venue=V, ahora=M + timedelta(days=2)):  # noqa: F811
    lineas: list[str] = []
    cuenta = await B.busca(bd, r, [venue], M - timedelta(hours=1), M + timedelta(hours=1), escribe=escribe, ahora=ahora, log=lineas.append)
    return cuenta, B.codigo(cuenta), "\n".join(lineas)


async def segundos(bd, t=M):  # noqa: F811
    return await bd.fetchval("SELECT segundos FROM orderflow_cobertura WHERE ts = $1 AND symbol = 'BTC'", t)


async def huecos_en(bd, t=M) -> list[tuple]:  # noqa: F811
    return [tuple(f) for f in await bd.fetch(
        "SELECT evidence_type, detection_source, detection_reason FROM data_gap WHERE feed = 'orderflow' AND start_ts <= $1 AND end_ts > $1", t)]


async def test_sin_escribe_lo_lista_y_no_toca_nada(bd):  # noqa: F811
    await borde(bd)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente(), escribe=False)
    assert (cuenta["bordes"], cuenta["cortos"], cuenta["bajados"], codigo) == (1, 1, 0, 0)
    assert texto == ("bybit_spot BTC 2026-10-10T09:00Z: CORTO, 35 s y no 60; 3 de las 6 operaciones de la fuente")
    assert await foto(bd) == antes


async def test_con_escribe_solo_baja_y_declara_una_vez_y_luego_se_repone(bd):  # noqa: F811
    await borde(bd)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente())
    assert (cuenta["bajados"], codigo) == (1, 0) and texto.endswith("Bajado y declarado")
    hoy = await foto(bd)
    assert (hoy["celdas"], hoy["grandes"]) == (antes["celdas"], antes["grandes"])                        # no repone nada
    assert hoy["cobertura"] == [x if x[0] != M else (*x[:3], 35, *x[4:]) for x in antes["cobertura"]]       # solo `segundos`
    assert [(t, d) for t, d, _ in await huecos_en(bd)] == [("disconnect", "app.orderflow")]
    cuenta, codigo, texto = await busca(bd, fuente())                                                    # otra vez: nada
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (0, 0, 0) and await foto(bd) == hoy
    await cubre(bd, V, M + MIN, 20)
    _, texto = await corre(bd, fuente(), V, M, M + 2 * MIN)                                              # y ya se puede reponer
    assert (await segundos(bd), await segundos(bd, M + MIN)) == (60, 60), texto
    assert await bd.fetchval("SELECT sum(compras + ventas) FROM orderflow_celda WHERE ts = $1", M) == 6
    cuenta, _, texto = await busca(bd, fuente())
    assert cuenta["cortos"] == 0                                                                         # un repuesto no se mira


@pytest.mark.parametrize(("falta", "seg"), [(0, 0), (999, 0), (1_000, 1), (58_999, 58), (59_999, 59)])
async def test_el_segundo_es_el_de_la_primera_que_falta(bd, falta, seg):  # noqa: F811
    """Los dos bordes del minuto: si falta la de los 0 ms, cero segundos; si solo la del ultimo milisegundo, 59."""
    ops = [("x", ms(M, falta), 100_001, 2, True)]
    await borde(bd, ())
    cuenta, _, texto = await busca(bd, fuente(ops=ops))
    assert cuenta["bajados"] == 1, texto
    assert await segundos(bd) == seg


@pytest.mark.parametrize("desorden", [False, True])
async def test_una_de_en_medio_que_falta_cuenta_desde_ella(bd, desorden):  # noqa: F811
    """Guardadas la 1, la 2 y la 5: se oyo hasta la 3 (25 s), y se dice cuantas van seguidas. Lo mismo si llegaron en otro orden."""
    suyas = [OPS[0], OPS[1], OPS[4]]
    await borde(bd, suyas[::-1] if desorden else suyas)
    _, _, texto = await busca(bd, fuente())
    assert await segundos(bd) == 25 and "3 de las 6 operaciones de la fuente; las primeras 2, seguidas" in texto


async def test_un_borde_entero_no_se_toca(bd):  # noqa: F811
    await borde(bd, OPS)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente())
    assert (cuenta["enteros"], cuenta["cortos"], codigo) == (1, 0, 0) and texto.endswith("igual, 6 operaciones, celda a celda")
    assert await foto(bd) == antes


@pytest.mark.parametrize("caso", ["sobra", "repetida", "otro_precio", "otra_base"])
async def test_algo_guardado_que_la_fuente_no_trae_no_deja_escribir(bd, caso):  # noqa: F811
    i, t, p, b, compra = OPS[1]
    suyas = {"sobra": [*OPS[:3], ("raro", ms(M, 9), 100_009, 1, True)], "repetida": [*OPS[:2], OPS[1]],
             "otro_precio": [OPS[0], (i, t, p + 7, b, compra)], "otra_base": [OPS[0], (i, t, p, 9, compra)]}[caso]
    await borde(bd, suyas)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente())
    assert (cuenta["fallidos"], cuenta["bajados"], codigo) == (1, 0, 1), texto
    assert "la fuente no trae" in texto and await foto(bd) == antes


@pytest.mark.parametrize("antes_de", ["nada", "otro_corto", "distinto", "vacios"])
async def test_sin_testigo_no_se_escribe(bd, antes_de):  # noqa: F811
    """Antes del corto no hay ninguno que coincida y tenga operaciones: falta, dice menos de 60 s, no cuadra, o todos vacios."""
    await borde(bd, testigo=False)
    f = fuente(antes=None)
    if antes_de == "otro_corto":
        await cubre(bd, V, M - MIN, 59, 0)
    elif antes_de == "distinto":
        await entero(bd, V, M - MIN)                                                                      # y el fichero no la trae
    elif antes_de == "vacios":
        for i in range(1, 9):
            await cubre(bd, V, M - i * MIN, 60, 0)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, f)
    assert (cuenta["cortos"], cuenta["bajados"], cuenta["fallidos"], codigo) == (1, 0, 1, 1), texto
    assert "Sin testigo" in texto and "no se escribe" in texto and await foto(bd) == antes


async def test_dos_cortos_seguidos_y_un_vacio_hasta_el_testigo(bd):  # noqa: F811
    """El borde y el anterior son cortos, el de antes no tuvo operaciones en ninguno de los dos sitios y el siguiente coincide."""
    await borde(bd, testigo=False)
    await cubre(bd, V, M - MIN, 60, 0)
    await cubre(bd, V, M - 2 * MIN, 60, 0)
    await entero(bd, V, M - 3 * MIN)
    f = un_dia(V, fila(V, "a", ms(M - MIN, 40_000), 100_002, 1), *(fila(V, *x) for x in OPS), antes=M - 3 * MIN)
    cuenta, codigo, texto = await busca(bd, f)
    assert (cuenta["bordes"], cuenta["cortos"], cuenta["bajados"], codigo) == (1, 2, 2, 0), texto
    assert [await segundos(bd, M - i * MIN) for i in range(4)] == [35, 40, 60, 60]
    assert [len(await huecos_en(bd, M - i * MIN)) for i in range(4)] == [1, 1, 0, 0]


@pytest.mark.parametrize("ops", [OPS, OPS[:3]], ids=["igual", "corto"])
async def test_sin_celdas_se_compara_la_cuenta_y_no_se_escribe(bd, ops):  # noqa: F811
    await borde(bd, ops)
    await bd.execute("DELETE FROM orderflow_celda WHERE ts = $1", M)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente())
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (len(ops) < 6, 0, 0) and "solo la cuenta" in texto
    assert ("Sin celdas no se escribe" in texto) is (len(ops) < 6) and await foto(bd) == antes


async def test_lo_que_la_fuente_no_ha_publicado_queda_pendiente(bd):  # noqa: F811
    await borde(bd)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, Ficheros({}))
    assert (cuenta["pendientes"], cuenta["bajados"], codigo) == (1, 0, 2) and "pendiente" in texto and await foto(bd) == antes


async def test_un_fichero_que_no_vale_no_baja_nada(bd):  # noqa: F811
    await borde(bd)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, Ficheros({DIA.date().isoformat(): [CAB[V], "esto,no,es,una,fila,0"]}))
    assert (cuenta["bajados"], codigo) == (0, 1) and "la fuente no vale" in texto and await foto(bd) == antes


@pytest.mark.parametrize("caso", ["queue_full", "historico", "59", "no_definitivo", "otra_fuente", "lejos"])
async def test_lo_que_no_es_un_borde_no_se_mira(bd, caso):  # noqa: F811
    """El corte tiene que ser del servicio, por la conexion y en el minuto siguiente a uno definitivo de 60 s."""
    await borde(bd, tipo="queue_full" if caso == "queue_full" else "disconnect")
    if caso == "historico":
        await hueco(bd, V, M, M + MIN, {"fuente": "x"})
    elif caso == "59":
        await bd.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE ts = $1", M)
    elif caso == "no_definitivo":
        await bd.execute("UPDATE orderflow_cobertura SET definitivo = false WHERE ts = $1", M)
    elif caso == "otra_fuente":
        await bd.execute("UPDATE data_gap SET detection_source = 'otro'")
    elif caso == "lejos":
        await bd.execute("UPDATE data_gap SET start_ts = start_ts + interval '1 minute', end_ts = end_ts + interval '1 minute'")
    antes = await foto(bd)
    cuenta, codigo, _ = await busca(bd, fuente())
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (0, 0, 0) and await foto(bd) == antes


async def test_el_declarado_por_su_cinta_tambien_baja(bd):  # noqa: F811
    """HAL-2 (LR6-N3): K04 exige 60 s donde hay un hueco orderflow_tope; al bajar el minuto, su hueco deja de decirlo."""
    await borde(bd)
    g = await hueco(bd, V, M, M + MIN, tipo="queue_full")
    await bd.execute("""UPDATE data_gap SET recovery_metadata = '{"method": "orderflow_tope"}' WHERE id = $1""", g)
    cuenta, codigo, texto = await busca(bd, fuente())
    assert (cuenta["bajados"], codigo, await segundos(bd)) == (1, 0, 35) and texto.endswith("Bajado y declarado")
    assert await bd.fetchval("SELECT recovery_metadata->>'method' FROM data_gap WHERE id = $1", g) == "orderflow_sin_cobertura"


@pytest.mark.parametrize("por", ["fichero", "api"])
async def test_binance_usdm_por_su_fichero_diario_y_por_su_api(bd, red, por):  # noqa: F811
    """El caso de produccion: el zip del dia si el corte tiene mas de 48 h, y su API si no."""
    v = "binance_usdm"
    dia = [(ms(DIA, i * 60_000 + 500), 100000 + i % 3, 1 + i % 2, i % 2 == 0) for i in range(1440)]
    ops = sorted([*(x for x in dia if x[0] // 60_000 != ms(M) // 60_000), *((t, p, b, c) for _, t, p, b, c in OPS)])
    suyo = {t: str(1000 + i) for i, (t, *_) in enumerate(ops)}
    T.publica(red, DIA, [T.CAB, *T.filas(ops)])
    red.filas = T.como_api(ops)
    await oye(bd, v, M - MIN, [(suyo[x[0]], *x) for x in ops if x[0] // 60_000 == ms(M) // 60_000 - 1], segundos=60)
    await oye(bd, v, M, [(suyo[t], t, p, b, c) for _, t, p, b, c in OPS[:4]], segundos=60)
    await hueco(bd, v, M + MIN, M + 2 * MIN)
    cuenta, codigo, texto = await busca(bd, red, venue=v, ahora=M + timedelta(hours=3 if por == "api" else 72))
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (1, 1, 0), texto
    assert await segundos(bd) == 45 and (red.api > 0) is (por == "api") and len(red.zips()) == (por == "fichero")


async def test_la_orden_de_principio_a_fin(bd, dsn, monkeypatch, capsys):  # noqa: F811
    await borde(bd)
    monkeypatch.setattr(R, "Red", fuente)
    args = argparse.Namespace(dsn=dsn, desde="2026-10-10", hasta="2026-10-11", venue=[V], escribe=False)
    assert await B._main(args) == 0 and await segundos(bd) == 60
    assert capsys.readouterr().out.endswith("minutos cortos 1, bajados 0, sin comparar 0, fallidos 0 (sin --escribe: nada tocado)\n")
    args.escribe = True
    assert await B._main(args) == 0 and await segundos(bd) == 35
    assert "bajados 1," in capsys.readouterr().out
