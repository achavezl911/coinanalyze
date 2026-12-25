"""L34 · cuatro lecturas de app/rutas/series.py que contaban mal (Z4-08, Z4-09, Z4-17, Z4-19).

Contra Postgres de verdad y con el esquema del repo: se llama a la ruta, no se copia su SELECT.
"""

from __future__ import annotations

import asyncio
import os
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import asyncpg
import pytest
from base_barrido import detalle

from app.rutas import series

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
PERP, ACTIVO = "BTCUSDT_PERP.A", "BTC"
MIN = timedelta(minutes=1)
T = datetime(2026, 12, 10, 12, tzinfo=UTC)


TABLAS = ("ohlcv", "spot_trades_agg", "open_interest", "liquidations", "data_gap", "pipeline_heartbeat")


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture(scope="module")
def esquema():
    """El esquema del repo, cargado UNA vez para el fichero; cada prueba vacia las tablas que usa."""
    dsn, nombre = _dsn(), f"l34_{uuid.uuid4().hex}"

    async def corre(*ordenes):
        c = await asyncpg.connect(dsn)
        try:
            for orden in ordenes:
                await c.execute(orden)
        finally:
            await c.close()

    asyncio.run(corre(
        f'CREATE SCHEMA "{nombre}"', f'SET search_path TO "{nombre}", public', SCHEMA_SQL,
        f"INSERT INTO market_assets(base_asset) VALUES('{ACTIVO}') ON CONFLICT DO NOTHING",
    ))
    yield nombre
    asyncio.run(corre(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE'))


@pytest.fixture
async def conn(esquema):
    c = await asyncpg.connect(_dsn())
    await c.execute(f'SET search_path TO "{esquema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    for tabla in TABLAS:
        await c.execute(f"DELETE FROM {tabla}")
    try:
        yield c
    finally:
        await c.close()


def peticion(conn):
    class Prestada:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *_exc):
            return False

    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=Prestada))))


async def hueco(conn, feed, exchange, market, symbol, desde, hasta):
    await conn.execute(
        "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,"
        "evidence_type,detection_reason,detection_source)"
        " VALUES($1,'cadence',$2,$3,$4,'1min',$5,$6,interval '1 minute','missing_interval','prueba','prueba')",
        feed, exchange, market, symbol, desde, hasta,
    )


@pytest.fixture
def reloj(monkeypatch):
    """La hora con la que se juzga la ventana pedida; las rutas no la aceptan como parametro."""
    original = series.lo_pedido

    def pon(ahora):
        async def con_hora(*args, **kwargs):
            return await original(*args, **(kwargs | {"ahora": ahora}))
        monkeypatch.setattr(series, "lo_pedido", con_hora)
    return pon


# --- Z4-08 · /api/cvd/divergence -------------------------------------------------------------------------------------
# 1000 USD por minuto en cada pata, de 11:50 a 13:01: con limit=12 y 5min se sirven 12:00..12:55 (60 minutos); los
# dos cubos de delante quedan fuera por el limite y el de 13:00 todavia no ha cerrado.
MINUTOS = range(-10, 62)


async def futuro(conn, minutos):
    await conn.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
        " VALUES($1,$2,'1min',1000,1000,1000,1000,1,1,1,1)"
        " ON CONFLICT (symbol,interval,ts) DO UPDATE SET close=EXCLUDED.close",
        [(T + m * MIN, PERP) for m in minutos],
    )


async def contado(conn, minutos, compra=0.0, venta=0.0):
    """Un minuto combinado de contado: 1000 USD al por menor mas lo que se pida en operaciones grandes."""
    await conn.executemany(
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
        "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)"
        " VALUES($1,$2,'combined',2,'1min',1000+$3::float8,$4,$3,$4,0,0,1000,0,10,60)"
        " ON CONFLICT (symbol,exchange,interval,ts) DO UPDATE SET buy_vol_usd=EXCLUDED.buy_vol_usd,"
        "sell_vol_usd=EXCLUDED.sell_vol_usd,inst_buy_usd=EXCLUDED.inst_buy_usd,inst_sell_usd=EXCLUDED.inst_sell_usd",
        [(T + m * MIN, ACTIVO, compra, venta) for m in minutos],
    )


async def divergencia(conn, interval="5min", limit=12):
    """La ruta, un minuto despues del ultimo que tenga cualquiera de las dos patas (FIN1-N2: el sobre se mide hasta ahora)."""
    ultimo = await conn.fetchval("SELECT GREATEST((SELECT max(ts) FROM ohlcv), (SELECT max(ts) FROM spot_trades_agg))")
    with mock.patch.object(series, "_reloj", lambda: (ultimo or T) + MIN):
        return await series.cvd_divergence(peticion(conn), ACTIVO, interval, limit)


async def quita(conn, tabla, *minutos):
    n = await conn.execute(f"DELETE FROM {tabla} WHERE ts = ANY($1)", [T + m * MIN for m in minutos])
    assert n == f"DELETE {len(minutos)}", "la adulteracion tiene que haber ocurrido"


def cuentas(respuesta):
    v = respuesta["coverage"]["served_window"]
    return {k: (p["expected_buckets"], p["observed_buckets"]) for k, p in v["sources"].items()}, v["complete"]


async def test_divergencia_con_todo_presente_es_la_de_siempre(conn) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    r = await divergencia(conn)
    assert r["rows"] == [
        {"bucket": T + 5 * i * MIN, "cvd_fut": 5000.0 * (i + 1), "cvd_spot": 5000.0 * (i + 1), "cvd_diff": 0.0,
         "tramo": 0}
        for i in range(12)
    ]
    assert r["tramos"] == [{"start": T, "end": T + 60 * MIN, "bars": 12, "missing_minutes": []}]
    # Minutos nativos, no cubos de 5 min: 60 por pata.
    assert cuentas(r) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 60)}, True)
    assert r["coverage"]["served_window"]["expected_buckets"] == 120
    assert set(r) == {"symbol", "interval", "rows", "tramos", "coverage", "data_gaps"}
    assert r["data_gaps"]["status"] == "clean" and r["data_gaps"]["age_seconds"] == 0


def falta(pata, desde, minutos=1):
    """Un rango de `missing_minutes`, en minutos desde las 12:00."""
    return {"leg": pata, "start": T + desde * MIN, "end": T + (desde + minutos) * MIN, "minutes": minutos}


def tramo(desde, hasta, *faltas):
    """Un tramo [desde, hasta) en minutos, de cubos de 5; sin cubos si desde es None."""
    if desde is None:
        return {"start": None, "end": None, "bars": 0, "missing_minutes": list(faltas)}
    return {"start": T + desde * MIN, "end": T + hasta * MIN, "bars": (hasta - desde) // 5,
            "missing_minutes": list(faltas)}


@pytest.mark.parametrize("minuto", [0, 32, 59], ids=["primero", "interior", "ultimo"])
@pytest.mark.parametrize("patas", [("fut",), ("spot",), ("fut", "spot")], ids=["futuros", "contado", "las-dos"])
async def test_divergencia_con_un_minuto_ausente(conn, patas, minuto) -> None:
    """El cubo del minuto ausente vale null y el siguiente empieza la suma en 0; la otra pata sigue entera."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    if "fut" in patas:
        await quita(conn, "ohlcv", minuto)
    if "spot" in patas:
        await quita(conn, "spot_trades_agg", minuto)
    r = await divergencia(conn)
    roto = minuto // 5

    def acumulado(pata, i):
        if pata not in patas or i < roto:
            return 5000.0 * (i + 1)
        return None if i == roto else 5000.0 * (i - roto)

    assert r["rows"] == [
        {"bucket": T + 5 * i * MIN, "cvd_fut": acumulado("fut", i), "cvd_spot": acumulado("spot", i),
         "cvd_diff": None if i == roto else 0.0, "tramo": int(0 < roto <= i)}
        for i in range(12)
    ]
    faltas = [falta(p, minuto) for p in patas]
    assert r["tramos"] == {
        0: [tramo(5, 60, *faltas)],
        6: [tramo(0, 30), tramo(35, 60, *faltas)],
        11: [tramo(0, 55), tramo(None, None, *faltas)],
    }[roto]
    assert cuentas(r) == (
        {"ohlcv_1min": (60, 60 - ("fut" in patas)), "spot_trades": (60, 60 - ("spot" in patas))}, False,
    )


@pytest.mark.parametrize("interval,segundos,entera", [
    ("5min", {32: 53}, False),            # 7 s de 300: mas del 2 %
    ("5min", {32: 54}, True),             # 6 de 300, justo el 2 %
    ("5min", {31: 57, 32: 57, 33: 59}, False),  # se juntan los del cubo
    ("5min", {31: 57, 36: 56}, True),     # y no los de dos cubos
    ("5min", {32: None}, False),          # CAB-1: sin cuenta de segundos no se sabe si se oyo, y no saberlo no vale por entero
    ("15min", {32: 53}, True),            # 7 de 900
])
async def test_divergencia_con_un_minuto_de_contado_corto_no_dice_que_esta_completa(conn, interval, segundos, entera) -> None:
    """CAP7-N9: desde CAP-7 el minuto que se corta en un reinicio tiene fila. CAP7-N3: por debajo del 98 % el cubo no tiene cifra, y si
    llega, la respuesta es la misma."""
    await futuro(conn, range(-15, 62))
    await contado(conn, range(-15, 62))
    lo_que_hay = 12 if interval == "5min" else 5  # a 15min hay cinco cubos: pedir doce es una ventana que no esta entera
    limpia = await divergencia(conn, interval, lo_que_hay)
    assert limpia["coverage"]["served_window"]["complete"] is True
    for m, s in segundos.items():
        assert await conn.execute("UPDATE spot_trades_agg SET covered_seconds=$2 WHERE ts=$1", T + m * MIN, s) == "UPDATE 1"
    r = await divergencia(conn, interval, lo_que_hay)
    assert r["coverage"]["served_window"].pop("complete") is entera and limpia["coverage"]["served_window"].pop("complete")
    if entera:
        assert r == limpia
        return
    malo = T + min(segundos) // 5 * 5 * MIN
    antes, ahora = ({x["bucket"]: x for x in y["rows"]} for y in (limpia, r))
    assert ahora[malo]["cvd_spot"] is None and antes[malo]["cvd_spot"] is not None
    assert all(ahora[b]["cvd_fut"] is not None for b in antes)  # la otra pata no se toca
    assert [m for t in r["tramos"] for x in t["missing_minutes"] for m in [x]] != []


@pytest.mark.parametrize("pata", ["fut", "spot"])
async def test_divergencia_da_lo_mismo_con_y_sin_fila_en_data_gap(conn, pata) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    identidad = {"fut": ("ohlcv_1min", "binance", "perpetual", PERP),
                 "spot": ("spot_trades", "combined", "spot", ACTIVO)}[pata]
    async with conn.transaction():
        await quita(conn, {"fut": "ohlcv", "spot": "spot_trades_agg"}[pata], 32)
        sin_declarar = await divergencia(conn)
        await hueco(conn, *identidad, T + 32 * MIN, T + 33 * MIN)
        declarado = await divergencia(conn)
        # el sobre si dice si lo apunto alguien; las cifras y la cobertura son las mismas
        pata_de = {b["leg"]: b for b in declarado["data_gaps"]["legs"]}[pata]
        assert pata_de["status"] == "declared" and len(pata_de["requested_window"]["declared"]) == 1
        assert sin_declarar["data_gaps"]["status"] == "clean"
        assert {k: v for k, v in sin_declarar.items() if k != "data_gaps"} == {k: v for k, v in declarado.items() if k != "data_gaps"}
        await conn.execute("DELETE FROM data_gap")
        await futuro(conn, [32])
        await contado(conn, [32])
        # El enmascarado de referencia: el de un hueco declarado con los minutos en la tabla.
        await hueco(conn, *identidad, T + 32 * MIN, T + 33 * MIN)
        con_minutos = await divergencia(conn)
        assert (con_minutos["rows"], con_minutos["tramos"]) == (sin_declarar["rows"], sin_declarar["tramos"])
        # Los minutos estan y se cuentan; la respuesta corta, asi que tampoco se declara completa.
        assert cuentas(con_minutos) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 60)}, False)


async def test_divergencia_borde_de_la_ventana(conn) -> None:
    """Un minuto a cada lado: el 11:59 queda fuera de lo servido y no corta; el 12:00 corta el primer cubo."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    entero = await divergencia(conn)
    await quita(conn, "spot_trades_agg", -1)
    assert await divergencia(conn) == entero
    # El 13:00 tampoco: su cubo no se sirve.
    await quita(conn, "spot_trades_agg", 60)
    assert await divergencia(conn) == entero
    await quita(conn, "spot_trades_agg", 0)
    assert [f["cvd_spot"] for f in (await divergencia(conn))["rows"]] == [None] + [5000.0 * i for i in range(1, 12)]


async def test_divergencia_la_cola_que_no_ha_llegado_no_es_un_hueco(conn) -> None:
    """Si a la pata lenta le falta el final, el cubo no se sirve (complete_until): ni null ni minuto ausente."""
    await futuro(conn, MINUTOS)
    await contado(conn, range(-10, 59))
    r = await divergencia(conn)
    assert [r["rows"][0]["bucket"], r["rows"][-1]["bucket"]] == [T - 5 * MIN, T + 50 * MIN]
    assert r["rows"][-1]["cvd_diff"] == 0 and r["coverage"]["served_window"]["complete"] is True


async def test_divergencia_tarde_repetido_y_desordenado(conn) -> None:
    desorden = list(MINUTOS)
    random.Random(34).shuffle(desorden)
    await futuro(conn, desorden)
    await contado(conn, desorden)
    entero = await divergencia(conn)
    assert entero["coverage"]["served_window"]["complete"] is True and entero["rows"][-1]["cvd_spot"] == 60000
    await quita(conn, "spot_trades_agg", 32)
    assert (await divergencia(conn))["rows"][6]["cvd_diff"] is None
    await contado(conn, [32])  # llega tarde: la serie vuelve entera
    assert await divergencia(conn) == entero
    await contado(conn, [32, 32, 33])  # repetido: ni suma dos veces ni tapa el que falta
    assert await divergencia(conn) == entero
    await quita(conn, "spot_trades_agg", 40)
    await contado(conn, [32, 33])
    assert [f["cvd_diff"] is None for f in (await divergencia(conn))["rows"]] == [i == 8 for i in range(12)]


@pytest.mark.parametrize("interval,limit", [("1min", 60), ("5min", 12), ("15min", 4)])
async def test_divergencia_a_otras_escalas(conn, interval, limit) -> None:
    """La cobertura son minutos a cualquier escala; a 1min el minuto ausente es una fila con su null."""
    await futuro(conn, range(0, 62))
    await contado(conn, range(0, 62))
    await quita(conn, "spot_trades_agg", 30)
    r = await divergencia(conn, interval, limit)
    paso = int(interval[:-3])
    ini = (r["rows"][0]["bucket"] - T) // MIN
    assert [f["bucket"] for f in r["rows"]] == [T + (ini + i * paso) * MIN for i in range(limit)]
    assert cuentas(r) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 59)}, False)
    for f in r["rows"]:
        m = (f["bucket"] - T) // MIN
        assert f["cvd_fut"] == 1000 * (m - ini + paso)
        assert f["cvd_spot"] == (None if m == 30 else 1000 * (m - (ini if m < 30 else 30 + paso) + paso))
        assert f["cvd_diff"] == (None if m == 30 else 0) and f["tramo"] == int(m >= 30)
    assert [(t["start"], t["end"], t["bars"], t["missing_minutes"]) for t in r["tramos"]] == [
        (T + ini * MIN, T + 30 * MIN, (30 - ini) // paso, []),
        (T + (30 + paso) * MIN, T + (ini + 60) * MIN, (30 + ini) // paso - 1, [falta("spot", 30)]),
    ]


async def test_divergencia_cubo_entero_sin_una_pata(conn) -> None:
    """El cubo sin fila en una pata tambien es una fila: null en la pata que falta y la otra sigue."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await quita(conn, "spot_trades_agg", *range(30, 35))
    r = await divergencia(conn)
    assert r["rows"][6] == {"bucket": T + 30 * MIN, "cvd_fut": 35000.0, "cvd_spot": None, "cvd_diff": None, "tramo": 1}
    assert r["rows"][-1]["cvd_fut"] == 60000 and r["rows"][-1]["cvd_spot"] == 25000
    assert r["tramos"] == [tramo(0, 30), tramo(35, 60, falta("spot", 30, 5))]
    assert cuentas(r) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 55)}, False)


async def diferencias(conn):
    """El tramo de cada cubo (None si su cvd_diff vale null), los tramos y la respuesta."""
    r = await divergencia(conn)
    return [None if f["cvd_diff"] is None else f["tramo"] for f in r["rows"]], r["tramos"], r


async def test_divergencia_dos_cubos_seguidos_son_un_solo_corte(conn) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await quita(conn, "spot_trades_agg", 34, 35)  # el ultimo de un cubo y el primero del siguiente
    marcas, tramos, _ = await diferencias(conn)
    assert marcas == [0] * 6 + [None] * 2 + [1] * 4
    assert tramos == [tramo(0, 30), tramo(40, 60, falta("spot", 34, 2))]


async def test_divergencia_las_dos_patas_en_el_mismo_cubo_a_distinto_minuto(conn) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await quita(conn, "ohlcv", 31)
    await quita(conn, "spot_trades_agg", 33)
    marcas, tramos, r = await diferencias(conn)
    assert marcas == [0] * 6 + [None] + [1] * 5
    assert tramos == [tramo(0, 30), tramo(35, 60, falta("fut", 31), falta("spot", 33))]
    assert r["rows"][6]["cvd_fut"] is None and r["rows"][6]["cvd_spot"] is None


async def test_divergencia_las_dos_patas_en_cubos_distintos(conn) -> None:
    """Cada pata corta por lo suyo; la diferencia, por las dos, y sus dos sumas arrancan en el mismo cubo."""
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS, venta=400.0)  # 600 netos por minuto: la diferencia es -400 por minuto
    await quita(conn, "ohlcv", 11)
    await quita(conn, "spot_trades_agg", 27)
    marcas, tramos, r = await diferencias(conn)
    assert marcas == [0, 0, None, 1, 1, None, 2, 2, 2, 2, 2, 2]
    # el corte del contado no toca los futuros, y al reves
    assert tramos == [tramo(0, 10), tramo(15, 25, falta("fut", 11)), tramo(30, 60, falta("spot", 27))]
    assert [f["cvd_fut"] for f in r["rows"]] == [5e3, 1e4, None] + [5e3 * i for i in range(1, 10)]
    assert [f["cvd_spot"] for f in r["rows"]] == [3e3 * i for i in range(1, 6)] + [None] + [3e3 * i for i in range(1, 7)]
    assert [f["cvd_diff"] for f in r["rows"]] == [-2e3, -4e3, None, -2e3, -4e3, None] + [-2e3 * i for i in range(1, 7)]
    # detras de un corte la diferencia NO es la resta de los dos acumulados de la fila
    assert r["rows"][6]["cvd_spot"] - r["rows"][6]["cvd_fut"] != r["rows"][6]["cvd_diff"]


async def test_divergencia_tramo_de_un_solo_cubo(conn) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await quita(conn, "spot_trades_agg", 29, 35)
    marcas, tramos, r = await diferencias(conn)
    assert marcas == [0] * 5 + [None, 1, None] + [2] * 4
    assert tramos[1] == tramo(30, 35, falta("spot", 29)) and tramos[1]["bars"] == 1
    assert r["rows"][6]["cvd_spot"] == 5000 and r["rows"][6]["cvd_diff"] == 0


async def test_divergencia_declarado_y_sin_declarar_en_la_misma_ventana(conn) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await hueco(conn, "ohlcv_1min", "binance", "perpetual", PERP, T + 10 * MIN, T + 13 * MIN)  # los minutos estan
    await quita(conn, "spot_trades_agg", 40)
    marcas, tramos, r = await diferencias(conn)
    assert marcas == [0, 0, None] + [1] * 5 + [None] + [2] * 3
    assert tramos == [tramo(0, 10), tramo(15, 40, falta("fut", 10, 3)), tramo(45, 60, falta("spot", 40))]
    assert cuentas(r) == ({"ohlcv_1min": (60, 60), "spot_trades": (60, 59)}, False)


@pytest.mark.parametrize("desde,hasta,rotos", [
    (30, 35, [6]), (30 - 1 / 60, 35, [5, 6]), (30, 35 + 1 / 60, [6, 7]), (-9, 0, []), (60, 61, []), (-9, 99, range(12)),
], ids=["justo", "un-segundo-antes", "un-segundo-despues", "acaba-al-empezar", "empieza-al-acabar", "toda-la-ventana"])
async def test_divergencia_bordes_del_hueco_declarado(conn, desde, hasta, rotos) -> None:
    await futuro(conn, MINUTOS)
    await contado(conn, MINUTOS)
    await hueco(conn, "spot_trades", "bybit", "spot", ACTIVO, T + desde * MIN, T + hasta * MIN)
    marcas, tramos, r = await diferencias(conn)
    assert [i for i, m in enumerate(marcas) if m is None] == list(rotos)
    assert r["coverage"]["served_window"]["complete"] is (not rotos)
    if len(rotos) == 12:
        assert tramos == [tramo(None, None, falta("spot", 0, 60))]
        assert r["rows"][-1]["cvd_fut"] == 60000


async def test_divergencia_la_regresion_del_hallazgo(conn) -> None:
    """Los datos de Z4-08: sin el minuto 12:12 la base servia -1000 USD hasta el final y se decia completa.

    La prueba original pide null en la ULTIMA fila; la decision del dueno (L34-R1) la cambia por un tramo nuevo.
    """
    await futuro(conn, range(50))
    await contado(conn, range(50))
    await quita(conn, "spot_trades_agg", 12)
    r = await divergencia(conn, limit=10)
    assert [f["cvd_diff"] for f in r["rows"]] == [0, 0, None] + [0] * 7
    assert r["coverage"]["served_window"]["complete"] is False


def oraculo(fut, spot, declarados, paso, limite):
    """La respuesta calculada desde los minutos, sin SQL y sin el codigo de la ruta: por cada cubo se busca hacia
    atras el ultimo cortado y se suma todo desde el siguiente. ``fut``/``spot`` son {minuto: USD}."""
    fin = min(max(fut), max(spot)) + 1
    fin -= fin % paso
    comunes = {m // paso for m in fut} & {m // paso for m in spot}
    comunes = [c * paso for c in comunes if (c + 1) * paso <= fin]
    if not comunes:
        return None
    ini = max(min(comunes), fin - limite * paso)
    malos = {
        "fut": {m for m in range(ini, fin) if m not in fut or m in declarados["fut"]},
        "spot": {m for m in range(ini, fin) if m not in spot or m in declarados["spot"]},
    }

    def suma(datos, malas, cubo):
        desde = cubo + paso
        while desde > ini and not any(m in malas for m in range(desde - paso, desde)):
            desde -= paso
        return None if desde == cubo + paso else sum(datos[m] for m in range(desde, cubo + paso))

    todos = malos["fut"] | malos["spot"]
    filas = []
    for cubo in range(ini, fin, paso):
        s, f = suma(spot, todos, cubo), suma(fut, todos, cubo)
        filas.append((cubo, suma(fut, malos["fut"], cubo), suma(spot, malos["spot"], cubo), None if s is None else s - f))
    return filas, malos


def no_llega(datos, ahora, paso, limite, tope):
    """FIN1-N2: el ultimo minuto de la pata acabo hace mas de ``tope`` segundos, o a los ``limite`` cubos cerrados de ahora les
    faltan mas que los que caben en ese tope."""
    fin = ahora // paso
    vacios = sum(not any(m in datos for m in range(c * paso, (c + 1) * paso)) for c in range(fin - limite, fin))
    return (ahora - max(datos) - 1) * 60 > tope or vacios > -(-tope // (paso * 60))


def ventana_al_azar(azar, paso):
    """Dos patas con minutos sueltos y trozos seguidos ausentes: {pata: {minuto: USD}}."""
    largo = azar.randint(paso + 1, 200)
    datos = {}
    for pata in ("fut", "spot"):
        quitar = set(azar.sample(range(largo), min(largo - 1, azar.choice([0, 0, 1, 2, 5, 20]))))
        if azar.random() < 0.3:  # un trozo que se lleva cubos enteros
            a = azar.randrange(largo)
            quitar |= set(range(a, a + azar.randint(1, 40)))
        datos[pata] = {m: float(azar.randint(-9, 9)) for m in range(largo) if m not in quitar} or {0: 1.0}
    return datos, largo


async def test_divergencia_contra_un_oraculo_en_300_ventanas_al_azar(conn) -> None:
    azar = random.Random(341)
    nulas = cortadas = enteras = cortas = 0
    for n in range(300):
        paso, limite = azar.choice([1, 3, 5, 15]), azar.randint(10, 40)
        for tabla in ("ohlcv", "spot_trades_agg", "data_gap"):
            await conn.execute(f"DELETE FROM {tabla}")
        datos, largo = ventana_al_azar(azar, paso)
        declarados = {"fut": set(), "spot": set()}
        for pata, ident in (("fut", ("ohlcv_1min", "binance", "perpetual", PERP)),
                            ("spot", ("spot_trades", azar.choice(["binance", "bybit", "combined"]), "spot", ACTIVO))):
            if azar.random() < 0.3:
                a = azar.randint(-5, largo)
                b = a + azar.randint(1, 12)
                await hueco(conn, *ident, T + a * MIN, T + b * MIN)
                declarados[pata] = set(range(a, b))
        await conn.executemany(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
            " VALUES($1,$2,'1min',1,1,1,1,9,$3,1,1)",
            [(T + m * MIN, PERP, (9 + v) / 2) for m, v in datos["fut"].items()],
        )
        await conn.executemany(
            "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
            "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)"
            " VALUES($1,$2,'combined',2,'1min',$3,$4,0,0,0,0,0,0,1,60)",
            [(T + m * MIN, ACTIVO, max(v, 0.0), max(-v, 0.0)) for m, v in datos["spot"].items()],
        )
        r = await divergencia(conn, f"{paso}min", limite)
        esperado = oraculo(datos["fut"], datos["spot"], declarados, paso, limite)
        if esperado is None:
            assert (r["rows"], r["tramos"]) == ([], []), n
            continue
        filas, malos = esperado
        assert [((f["bucket"] - T) // MIN, f["cvd_fut"], f["cvd_spot"], f["cvd_diff"]) for f in r["rows"]] == filas, n
        # los tramos: sus cubos son los que no valen null, y cada minuto que falta sale una sola vez, en su pata
        for k, t in enumerate(r["tramos"]):
            suyas = [f["bucket"] for f in r["rows"] if f["tramo"] == k and f["cvd_diff"] is not None]
            assert (t["start"], t["end"]) == ((suyas[0], suyas[-1] + paso * MIN) if suyas else (None, None)), n
            assert t["bars"] == len(suyas) and (k == 0 or t["missing_minutes"]), n
            assert not suyas or suyas == [suyas[0] + i * paso * MIN for i in range(len(suyas))], n
        assert {f["tramo"] for f in r["rows"]} == set(range(len(r["tramos"]))), n
        for pata in ("fut", "spot"):
            rangos = [x for t in r["tramos"] for x in t["missing_minutes"] if x["leg"] == pata]
            minutos = [(x["start"] - T) // MIN + i for x in rangos for i in range(x["minutes"])]
            assert minutos == sorted(malos[pata]) and all(x["end"] - x["start"] == x["minutes"] * MIN for x in rangos), n
        ahora = max(max(datos["fut"]), max(datos["spot"])) + 1
        corta = any(no_llega(datos[p], ahora, paso, limite, tope) for p, tope in (("fut", 120), ("spot", 300)))
        assert r["coverage"]["served_window"]["complete"] is not bool(malos["fut"] | malos["spot"] or corta), n
        enteras += r["coverage"]["served_window"]["complete"]
        cortas += corta and not (malos["fut"] | malos["spot"])
        nulas += sum(f["cvd_diff"] is None for f in r["rows"])
        cortadas += len(r["tramos"]) > 1
    assert enteras > 10 and cortas > 2, (enteras, cortas)
    assert nulas > 500 and cortadas > 100, "el azar tiene que haber cortado de verdad"


async def test_divergencia_sin_filas(conn) -> None:
    r = await divergencia(conn)
    assert (r["rows"], r["tramos"], r["coverage"]) == ([], [], {"served_window": None, "status": "no_data"})


# --- Z4-17 · /api/liquidations ---------------------------------------------------------------------------------------
# Diez horas cerradas, de 12:00 a 22:00, con sus doce puntos de 5 min salvo en las que diga cada prueba. Doce y no uno
# (LR3): una hora con puntos sin fila que ningun barrido certifica ya no cuenta como observada.
HORA = timedelta(hours=1)


async def liquida(conn, horas):
    await conn.executemany(
        "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',1000,0)"
        " ON CONFLICT (symbol,interval,ts) DO UPDATE SET long_liq=EXCLUDED.long_liq",
        [(T + h * HORA + k * 5 * MIN, PERP) for h in horas for k in range(12)],
    )


async def barrido(conn, desde, hasta, estado="ok"):
    await conn.execute(
        "INSERT INTO pipeline_heartbeat(service,status,detail,updated_at)"
        " VALUES('ingest:liquidations_history',$1,$2,greatest(now(),$3::timestamptz))"  # nadie barre lo que aun no paso
        " ON CONFLICT (service) DO UPDATE SET status=EXCLUDED.status, detail=EXCLUDED.detail, updated_at=EXCLUDED.updated_at",
        estado, detalle(desde, hasta)[1], hasta,
    )


async def liquidaciones(conn, limit=10):
    r = await series.liquidation_series(peticion(conn), ACTIVO, "1hour", limit)
    v = r["coverage"]["served_window"]
    return r, (r["data_gaps"]["status"], r["data_gaps"]["undeclared_buckets"], v["expected_buckets"],
               v["observed_buckets"], v["complete"])


async def test_liquidaciones_el_cero_certificado_cuenta_en_las_dos_ventanas(conn, reloj) -> None:
    reloj(T + 10 * HORA)
    await liquida(conn, [0, 1, 2, 3, 4, 6, 7, 8, 9])
    await barrido(conn, T, T + 10 * HORA)
    r, servida = await liquidaciones(conn)
    assert servida == ("clean", 0, 10, 10, True)
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == 0
    assert T + 5 * HORA not in [f["bucket"] for f in r["rows"]], "el cero se cuenta; no se inventa una fila"


@pytest.mark.parametrize("desde,hasta,estado,falta", [
    (5, 6 + 1 / 12, "ok", 0),  # el barrido cubre justo la hora vacia: sus ultimos 5 min no los certifica (LR5)
    (5 + 1 / 3600, 10, "ok", 1),  # empieza un segundo tarde
    (0, 6 + 1 / 12 - 1 / 3600, "ok", 1),  # acaba un segundo antes
    (0, 3, "ok", 1),  # cubre solo una parte, sin la hora vacia
    (0, 10, "error", 1),  # el barrido fallo: no certifica nada
])
async def test_liquidaciones_borde_del_certificado(conn, reloj, desde, hasta, estado, falta) -> None:
    reloj(T + 10 * HORA)
    await liquida(conn, [0, 1, 2, 3, 4, 6, 7, 8, 9])
    await barrido(conn, T + desde * HORA, T + hasta * HORA, estado)
    r, servida = await liquidaciones(conn)
    assert servida == (("undeclared" if falta else "clean"), falta, 10, 10 - falta, not falta)
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == falta, "las dos ventanas dicen lo mismo"


async def test_liquidaciones_sin_barrido_o_con_dos_huecos_y_uno_certificado(conn, reloj) -> None:
    reloj(T + 10 * HORA)
    await liquida(conn, [9, 0, 7, 1, 4, 3, 6, 0])  # desordenadas y una repetida; faltan 2, 5 y 8
    assert (await liquidaciones(conn))[1] == ("undeclared", 3, 10, 7, False)
    await barrido(conn, T + 4 * HORA, T + 10 * HORA)
    assert (await liquidaciones(conn))[1] == ("undeclared", 1, 10, 9, False)
    # El barrido siguiente, mas largo, llega tarde: certifica tambien la hora 2.
    await barrido(conn, T, T + 10 * HORA)
    assert (await liquidaciones(conn))[1] == ("clean", 0, 10, 10, True)


async def test_liquidaciones_con_todas_las_horas_no_depende_del_barrido(conn, reloj) -> None:
    reloj(T + 10 * HORA)
    await liquida(conn, range(10))
    sin = (await liquidaciones(conn))[0]
    await barrido(conn, T, T + 10 * HORA)
    con = (await liquidaciones(conn))[0]
    assert sin == con and con["coverage"]["served_window"]["complete"] is True


# --- Z4-09 · /api/oi -------------------------------------------------------------------------------------------------
# Doce muestras de 5 min, de 12:00 a 12:55, y a las 13:00 en punto.
ESCALAS = [("1min", 60), ("3min", 20), ("5min", 12), ("15min", 4)]


async def interes(conn, minutos):
    await conn.executemany(
        "INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)"
        " VALUES($1,$2,'5min',$3,$3,$3,$3) ON CONFLICT (symbol,interval,ts) DO UPDATE SET oi_close=EXCLUDED.oi_close",
        [(T + m * MIN, PERP, 1000.0 + m) for m in minutos],
    )


async def oi(conn, interval, limit):
    r = await series.oi(peticion(conn), ACTIVO, interval, limit)
    v = r["coverage"]["served_window"]
    return r, (v["observed_buckets"], v["expected_buckets"], v["window_start"], v["window_end"], v["complete"],
               r["data_gaps"]["undeclared_buckets"], r["data_gaps"]["status"])


@pytest.mark.parametrize("interval,limit", ESCALAS)
async def test_oi_entero_cubre_sus_doce_cubos_nativos_a_cualquier_escala(conn, reloj, interval, limit) -> None:
    reloj(T + HORA)
    muestras = [5 * i for i in range(12)]
    random.Random(9).shuffle(muestras)
    await interes(conn, [*muestras, 25, 25])  # desordenadas y una repetida
    r, servida = await oi(conn, interval, limit)
    assert servida == (12, 12, T.isoformat(), (T + HORA).isoformat(), True, 0, "clean")
    assert (r["data_gaps"]["as_of"], r["data_gaps"]["age_seconds"]) == ((T + HORA).isoformat(), 0)
    pedida = r["data_gaps"]["requested_window"]
    assert (pedida["window_start"], pedida["window_end"], pedida["undeclared_buckets"]) == (
        T.isoformat(), (T + HORA).isoformat(), 0)
    assert all(set(f) == {"bucket", "oi"} for f in r["rows"])
    # Cada vela sigue siendo la ultima muestra que cae en ella.
    paso = series.HISTORICAL_INTERVALS[interval]
    ultimas = {series.align_down(T + 5 * i * MIN, paso): 1000.0 + 5 * i for i in range(12)}
    assert {f["bucket"]: f["oi"] for f in r["rows"]} == ultimas


@pytest.mark.parametrize("interval,limit", ESCALAS)
@pytest.mark.parametrize("ausente", [5, 30, 50])
async def test_oi_una_muestra_ausente_se_ve_a_cualquier_escala(conn, reloj, interval, limit, ausente) -> None:
    """A 15min las velas estan todas y aun asi falta una muestra de 12."""
    reloj(T + HORA)
    await interes(conn, [m for m in range(0, 60, 5) if m != ausente])
    r, servida = await oi(conn, interval, limit)
    assert servida == (11, 12, T.isoformat(), (T + HORA).isoformat(), False, 1, "undeclared")
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == 1
    await interes(conn, [ausente])  # llega tarde
    assert (await oi(conn, interval, limit))[1][:2] == (12, 12)


async def test_oi_a_15min_la_primera_muestra_de_la_ventana(conn, reloj) -> None:
    """Borde: falta la de 12:00 y la vela de 12:00 se sirve con 12:05 y 12:10; la de 11:55 no es de la ventana."""
    reloj(T + HORA)
    await interes(conn, range(5, 60, 5))
    assert (await oi(conn, "15min", 4))[1] == (11, 12, T.isoformat(), (T + HORA).isoformat(), False, 1, "undeclared")
    await interes(conn, range(0, 60, 5))
    assert (await oi(conn, "15min", 4))[1][:2] == (12, 12)


@pytest.mark.parametrize("interval,limit", ESCALAS)
async def test_oi_la_ventana_acaba_donde_acaba_la_ultima_muestra(conn, reloj, interval, limit) -> None:
    """La vela de 12:45 a 15min solo tiene su primera muestra: lo servido llega a las 12:50, no a las 13:00."""
    reloj(T + 58 * MIN)
    await interes(conn, range(-60, 50, 5))
    r, servida = await oi(conn, interval, limit)
    assert servida[3:] == ((T + 50 * MIN).isoformat(), True, 0, "clean")
    assert r["data_gaps"]["age_seconds"] == 8 * 60
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == 1  # el cubo de 12:50, dentro de lo normal


@pytest.mark.parametrize("ultima,estado", [(45, "clean"), (40, "undeclared")])
async def test_oi_el_retraso_tolerado_son_dos_cubos_nativos_tambien_a_15min(conn, reloj, ultima, estado) -> None:
    reloj(T + HORA)
    await interes(conn, range(-60, ultima + 5, 5))
    r, servida = await oi(conn, "15min", 4)
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == (55 - ultima) // 5
    assert (servida[4], servida[6]) == (estado == "clean", estado)


@pytest.mark.parametrize("minuto", [0, 1, 4, 5, 9, 10, 14, 15])
async def test_oi_a_15min_sano_es_clean_en_cualquier_minuto_de_la_vela(conn, reloj, minuto) -> None:
    """Con la vela en curso servida, el limite recorta la mas antigua: esas muestras no son una perdida."""
    ahora = T + HORA + minuto * MIN
    reloj(ahora)
    await interes(conn, range(-120, 60 + minuto, 5))  # tambien la muestra del cubo que se esta formando
    r, servida = await oi(conn, "15min", 4)
    assert servida[4:] == (True, 0, "clean")
    pedida = r["data_gaps"]["requested_window"]
    assert pedida["undeclared_buckets"] == 0
    assert pedida["window_end"] == series.align_down(ahora, 5 * MIN).isoformat()


async def test_oi_hueco_declarado_y_sin_filas(conn, reloj) -> None:
    reloj(T + HORA)
    r = await series.oi(peticion(conn), ACTIVO, "15min", 4)
    assert (r["coverage"]["served_window"], r["data_gaps"]["status"]) == (None, "no_data")
    await interes(conn, [m for m in range(0, 60, 5) if m != 30])
    await hueco(conn, "open_interest_5min", "binance", "perpetual", PERP, T + 30 * MIN, T + 35 * MIN)
    r, servida = await oi(conn, "15min", 4)
    assert servida[:2] == (11, 12) and servida[4:] == (False, 0, "declared")
    assert [f["oi"] is None for f in r["rows"]] == [False, False, True, False]


async def test_oi_la_peticion_mas_larga_se_recorre_entera(conn, reloj) -> None:
    """2000 velas de 4hour son 96 000 cubos nativos: el recuento sigue siendo un numero, no null."""
    reloj(T + 4 * HORA)
    await interes(conn, [m for m in range(-240, 240, 5) if m != 30])
    r, servida = await oi(conn, "4hour", 2000)
    assert servida[:2] == (95, 96) and servida[4:] == (False, 1, "undeclared")
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == 96_000 - 95


# --- Z4-19 · /api/whale/delta ----------------------------------------------------------------------------------------
CLAVES_BALLENA = {"bucket", "whale_delta", "covered_seconds_min", "short_minutes", "unknown_minutes",
                  "minutes_expected", "missing_minutes", "minutes_present"}


async def ballena(conn):
    r = await series.whale_delta(peticion(conn), ACTIVO, "5min", 10)
    assert all(set(f) == CLAVES_BALLENA for f in r["rows"])
    return r, [f["whale_delta"] for f in r["rows"]]


@pytest.mark.parametrize("compra,venta", [(6e6, 6e6), (6e6, 5e6), (5e6, 6e6), (6e6, 0), (0, 6e6)])
async def test_ballena_con_operaciones_grandes_no_dice_que_no_se_ven(conn, compra, venta) -> None:
    """La compra y la venta caen en minutos distintos del mismo cubo; iguales, el neto es cero y las hubo."""
    await contado(conn, range(50))
    await contado(conn, [21], compra=compra)
    await contado(conn, [23], venta=venta)
    r, netos = await ballena(conn)
    assert netos == [0] * 4 + [compra - venta] + [0] * 5
    assert "tramo_no_medible" not in r


async def test_ballena_compensada_en_el_mismo_minuto_repetida_y_desordenada(conn) -> None:
    await contado(conn, [m for m in reversed(range(50)) if m != 21])
    r, _ = await ballena(conn)
    assert r["tramo_no_medible"]["cubos_con_tramo"] == 0
    for _ in range(2):  # llega tarde, y dos veces
        await contado(conn, [21], compra=6e6, venta=6e6)
    r, netos = await ballena(conn)
    assert netos == [0] * 10 and "tramo_no_medible" not in r


async def test_ballena_sin_operaciones_grandes_lo_sigue_diciendo(conn) -> None:
    """Y el borde de la ventana: la operacion grande del minuto anterior a lo servido no cuenta."""
    await contado(conn, range(-5, 50))
    await contado(conn, [-1], compra=6e6, venta=6e6)
    r, _ = await ballena(conn)
    assert (r["tramo_no_medible"]["cubos_con_tramo"], r["tramo_no_medible"]["cubos_servidos"]) == (0, 10)
    await contado(conn, [0], compra=5e6, venta=5e6)
    assert "tramo_no_medible" not in (await ballena(conn))[0]


async def test_ballena_sin_filas_no_dice_nada(conn) -> None:
    r, netos = await ballena(conn)
    assert netos == [] and "tramo_no_medible" not in r
