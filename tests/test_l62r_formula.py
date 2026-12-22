"""L62-R, F1 · la barra de OI que sale de nuestra captura se hace como la del proveedor: OHLC de los contratos por UN precio,
el ultimo del bucket. La de L62 hacia el OHLC de oi_usd, que mete el recorrido del precio en el interes abierto.

Los numeros esperados van escritos a mano.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from l62_apoyo import (
    BTC,
    ETH,
    P5,
    PREVISTO,
    SOL,
    Proveedor,
    S,
    corre,
    esquema_nuevo,
    fila,
    foto,
    hueco,
)

import app.data_gaps as G

T = datetime(2026, 12, 20, 12, tzinfo=UTC)
B = T - timedelta(hours=3)
D = Decimal
TABLAS = ("open_interest", "data_gap", "derivados_vivo")


@pytest.fixture
async def base():
    async with esquema_nuevo() as (conn, _):
        await conn.execute("SELECT ensure_temporal_partitions($1, 12, 3)", T)
        await conn.execute("ALTER TABLE derivados_vivo ALTER COLUMN oi_base DROP NOT NULL, ALTER COLUMN marca DROP NOT NULL,"
                           " ALTER COLUMN oi_usd DROP NOT NULL")  # para plantar lo que hoy el esquema no deja entrar
        G._DIFERENCIAS.clear()
        yield conn


def _bucket(contratos=lambda i: D(1000), precio=lambda i: D(100), ini=B) -> list[tuple]:
    """60 muestras, una cada 5 s desde el segundo 1."""
    return [(ini + i * 5 * S + S, contratos(i), precio(i)) for i in range(60)]


async def _guarda(conn, muestras, activo="BTC") -> None:
    await conn.executemany(
        "INSERT INTO derivados_vivo(ts,recibido,venue,symbol,oi_base,oi_usd,marca,indice,funding_previsto,funding_proximo)"
        " VALUES($1,$1,'binance_usdm',$2,$3,$4,$5,1,0.0001,$1)",
        [(t, activo, q, None if q is None or p is None else q * p, p) for t, q, p in muestras])


async def _barra(conn, symbol=BTC) -> tuple | None:
    r = await conn.fetchrow("SELECT oi_open, oi_high, oi_low, oi_close FROM open_interest WHERE symbol=$1 AND ts=$2", symbol, B)
    return None if r is None else tuple(r)


def _precio_un_1_por_ciento(i):  # 100 -> 101 (i=40) -> 100,5
    return D(100) + (D(i) / 40 if i <= 40 else D(1) - D(i - 40) / 38)


def _contratos_se_mueven(i):  # abre en 1000, sube a 1040 (i=20), baja a 970 (i=50) y cierra en 990
    return D({0: 1000, 20: 1040, 50: 970, 59: 990}.get(i, 1005))


@pytest.mark.parametrize("contratos,precio,esperada", [
    # el precio se mueve un 1 % y los contratos no: el OI no se movio, las cuatro columnas son la misma
    (lambda i: D(1000), _precio_un_1_por_ciento, (100_500.0,) * 4),
    # el precio quieto: el OHLC de los contratos
    (_contratos_se_mueven, lambda i: D(100), (100_000.0, 104_000.0, 97_000.0, 99_000.0)),
    # los dos: el OHLC de los contratos, todo al ultimo precio (100,5)
    (_contratos_se_mueven, _precio_un_1_por_ciento, (100_500.0, 104_520.0, 97_485.0, 99_495.0)),
], ids=["solo_precio", "solo_contratos", "los_dos"])
async def test_la_barra_es_la_de_los_contratos_al_ultimo_precio(base, contratos, precio, esperada) -> None:
    gid = await hueco(base, B)
    await _guarda(base, _bucket(contratos, precio))
    await corre(base, Proveedor(salta={B}), T)
    assert await _barra(base) == esperada
    f = await fila(base, gid)
    assert (f["status"], json.loads(f["recovery_metadata"])["column"]) == ("recovered", "oi_base x last marca")


async def test_tres_monedas_y_una_segunda_corrida_no_cambia_nada(base) -> None:
    casos = {BTC: ("BTC", D(1000), D(90_000)), ETH: ("ETH", D(20_000), D(3_000)), SOL: ("SOL", D("500000.5"), D(200))}
    for simbolo, (activo, q, p) in casos.items():
        await hueco(base, B, symbol=simbolo)
        # el primer precio es un 1 % mas alto; los contratos suben 1 en medio
        await _guarda(base, _bucket(lambda i, q=q: q + (i == 30), lambda i, p=p: p * D("1.01") if i == 0 else p), activo)
    p = Proveedor(salta={B})
    r = await corre(base, p, T, permitidos=tuple(casos))
    assert r["rellenados_captura"] == 3
    assert await _barra(base, BTC) == (90_000_000.0, 90_090_000.0, 90_000_000.0, 90_000_000.0)
    assert await _barra(base, ETH) == (60_000_000.0, 60_003_000.0, 60_000_000.0, 60_000_000.0)
    assert await _barra(base, SOL) == (100_000_100.0, 100_000_300.0, 100_000_100.0, 100_000_100.0)
    antes = await foto(base, *TABLAS)
    r = await corre(base, p, T, permitidos=tuple(casos))
    assert await foto(base, *TABLAS) == antes and "rellenados_captura" not in r


@pytest.mark.parametrize("nada", [None, D("NaN")], ids=["nulo", "nan"])
@pytest.mark.parametrize("columna,donde,llega", [
    ("marca", 0, True), ("marca", 30, True), ("marca", 58, True), ("marca", 59, False),
    ("oi_base", 0, False), ("oi_base", 30, False), ("oi_base", 59, False),
])
async def test_una_muestra_sin_precio_o_sin_contratos(base, columna, donde, llega, nada) -> None:
    """Sin precio en medio: no cuenta para la cobertura y las otras 59 bastan. Sin precio en la ultima, o sin contratos en
    cualquiera: el bucket no se rellena, y el hueco queda como estaba."""
    gid = await hueco(base, B)
    antes = await fila(base, gid)
    await _guarda(base, [(t, nada if columna == "oi_base" and i == donde else q, nada if columna == "marca" and i == donde else p)
                         for i, (t, q, p) in enumerate(_bucket(_contratos_se_mueven))])
    await corre(base, Proveedor(), B + timedelta(hours=192, minutes=5))
    if llega:
        assert await _barra(base) == (100_000.0, 104_000.0, 97_000.0, 99_000.0)
        assert json.loads((await fila(base, gid))["recovery_metadata"])["min_samples"] == 59
    else:
        assert await _barra(base) is None and await fila(base, gid) == antes


@pytest.mark.parametrize("sin_precio,llega", [
    (range(3, 60, 10), True), (range(3, 60, 9), False),  # 54 y 53 con las dos columnas, repartidas
    (range(20, 25), True), (range(20, 26), False),  # agujero de 30 s y de 35 s entre las que tienen las dos
    (range(0, 5), True), (range(0, 6), False),  # la primera completa, a 26 s y a 31 s del borde
], ids=["54", "53", "agujero_30s", "agujero_35s", "inicio_26s", "inicio_31s"])
def test_la_regla_se_mide_sobre_las_muestras_con_las_dos_columnas(sin_precio, llega) -> None:
    m = [(t, q, None if i in sin_precio else p) for i, (t, q, p) in enumerate(_bucket())]
    assert (G.barra_con_precio(m, B, D(0)) is not None) is llega


@pytest.mark.parametrize("resta,llega", [(30, True), (31, False)])
def test_de_la_ultima_al_final_del_bucket(resta, llega) -> None:
    m = [(B + timedelta(seconds=(300 - resta) * i / 59), D(7), D(3)) for i in range(60)]
    barra = G.barra_con_precio(m, B, D(0))
    assert (barra is not None) is llega
    if llega:
        assert (barra["c"], barra["agujero_s"]) == (D(21), 30.0)


def test_repetidas_desordenadas_y_bordes() -> None:
    m = _bucket(_contratos_se_mueven, _precio_un_1_por_ciento)
    barra = G.barra_con_precio(m, B, D(0))
    assert barra is not None and G.barra_con_precio(m[::-1], B, D(0)) == G.barra_con_precio(m + m, B, D(0)) == barra
    assert G.barra_con_precio(m[:50] * 2, B, D(0)) is None  # 100 filas, 50 instantes
    # la del instante final es del bucket siguiente: no entran sus contratos ni su precio, ni estorba que le falten
    for q, p in ((D(9), D(9)), (D(9), None), (None, D(9))):
        assert G.barra_con_precio([*m, (B + P5, q, p)], B, D(0)) == barra
        assert G.barra_con_precio([(B - timedelta(microseconds=1), q, p), *m], B, D(0)) == barra
    # la del ultimo microsegundo si es de este: su precio es el que vale
    fin = G.barra_con_precio([*m, (B + P5 - timedelta(microseconds=1), D(990), D(200))], B, D(0))
    assert (fin["o"], fin["c"]) == (D(200_000), D(198_000))
    assert G.barra_con_precio([], B, D(0)) is None


def test_un_cero_no_es_un_dato() -> None:
    m = _bucket()
    assert G.barra_con_precio([*m[:30], (m[30][0], D(0), D(100)), *m[31:]], B, D(0)) is None
    assert G.barra_con_precio([*m[:59], (m[59][0], D(1000), D(0))], B, D(0)) is None


async def test_el_funding_previsto_no_lleva_precio(base) -> None:
    """Es una tasa: con el precio moviendose y sin algun precio ni contratos, sus cuatro columnas son la fraccion x 100."""
    gid = await hueco(base, B, feed="predicted_funding_rate")
    await _guarda(base, [(t, None if i == 7 else q, None if i == 59 else p)
                         for i, (t, q, p) in enumerate(_bucket(_contratos_se_mueven, _precio_un_1_por_ciento))])
    await corre(base, Proveedor(salta={(PREVISTO, B)}), T)
    assert tuple(await base.fetchrow("SELECT pfr_open, pfr_high, pfr_low, pfr_close FROM predicted_funding_rate"
                                     " WHERE ts=$1", B)) == (0.01,) * 4
    assert json.loads((await fila(base, gid))["recovery_metadata"])["column"] == "funding_previsto"
