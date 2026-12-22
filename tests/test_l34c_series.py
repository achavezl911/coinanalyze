"""L34-C · /api/cvd y /api/cvd/spot siguen la regla de la divergencia: un minuto que falta CORTA la suma en ese cubo, no se
arrastra sin decirlo ni borra lo que sigue.

Contra Postgres de verdad: se llama a la ruta. Los ayudantes y el esquema son los de test_l34_series.
"""

from __future__ import annotations

import random

import pytest
import test_l34_series as l34
from test_l34_series import ACTIVO, MIN, PERP, T, contado, futuro, hueco, peticion, quita

from app.rutas import series

esquema, conn = l34.esquema, l34.conn
RUTAS = {"fut": series.cvd, "spot": series.cvd_spot}
TABLA = {"fut": "ohlcv", "spot": "spot_trades_agg"}
IDENT = {"fut": ("ohlcv_1min", "binance", "perpetual", PERP), "spot": ("spot_trades", "combined", "spot", ACTIVO)}
MARGEN = {"fut": 2, "spot": 10}  # minutos hasta que un cubo cerrado esta asentado
PATAS = pytest.mark.parametrize("pata", ["fut", "spot"])
MINUTOS = range(60)


async def siembra(conn, pata, minutos):
    """1000 USD por minuto en la tabla de esa pata."""
    await (futuro if pata == "fut" else contado)(conn, minutos)


async def pide(conn, pata, interval="5min", limit=12):
    return await RUTAS[pata](peticion(conn), ACTIVO, interval, limit)


@pytest.fixture
async def hora(conn, esquema):
    """La hora de la base, plantada: con ella se decide si un cubo esta asentado."""
    async def pon(ahora):
        await conn.execute(f'CREATE OR REPLACE FUNCTION "{esquema}".now() RETURNS timestamptz LANGUAGE sql STABLE'
                           f" AS $$ SELECT '{ahora.isoformat()}'::timestamptz $$")
        await conn.execute(f'SET search_path TO "{esquema}", public, pg_catalog')
    yield pon
    await conn.execute(f'DROP FUNCTION IF EXISTS "{esquema}".now()')


def falta(pata, desde, minutos=1):
    return {"leg": pata, "start": T + desde * MIN, "end": T + (desde + minutos) * MIN, "minutes": minutos}


def tramo(desde, hasta, *faltas, paso=5):
    if desde is None:
        return {"start": None, "end": None, "bars": 0, "missing_minutes": list(faltas)}
    return {"start": T + desde * MIN, "end": T + hasta * MIN, "bars": (hasta - desde) // paso, "missing_minutes": list(faltas)}


def columna(r, clave):
    return [f[clave] for f in r["rows"]]


@PATAS
async def test_con_todo_presente_es_la_de_siempre_mas_las_claves_nuevas(conn, pata) -> None:
    await siembra(conn, pata, MINUTOS)
    r = await pide(conn, pata)
    assert columna(r, "bucket") == [T + 5 * i * MIN for i in range(12)]
    assert columna(r, "delta_usd") == [5000.0] * 12 and columna(r, "cvd") == [5000.0 * (i + 1) for i in range(12)]
    assert columna(r, "tramo") == [0] * 12 and r["tramos"] == [tramo(0, 60)]
    assert list(r["rows"][0]) == ["bucket", "delta_usd", "cvd"] + {"fut": [], "spot": [
        "covered_seconds_min", "short_minutes", "unknown_minutes", "minutes_present", "minutes_expected",
        "missing_minutes"]}[pata] + ["tramo"]
    assert list(r) == ["symbol", "interval", "rows", "coverage", "data_gaps", "tramos"]


@PATAS
@pytest.mark.parametrize("minuto", [0, 32, 59], ids=["primero", "interior", "ultimo"])
async def test_un_minuto_ausente_corta_su_cubo_y_nada_mas(conn, pata, minuto) -> None:
    await siembra(conn, pata, range(-5, 60))
    await quita(conn, TABLA[pata], minuto)
    r = await pide(conn, pata)
    roto = minuto // 5
    assert columna(r, "cvd") == [None if i == roto else 5000.0 * (i + 1 if i < roto else i - roto) for i in range(12)]
    # el delta del cubo sigue siendo la suma de lo que hay, como antes: solo lo anula un hueco declarado
    assert columna(r, "delta_usd") == [4000.0 if i == roto else 5000.0 for i in range(12)]
    assert columna(r, "tramo") == [int(0 < roto <= i) for i in range(12)]
    assert r["tramos"] == {0: [tramo(5, 60, falta(pata, 0))], 6: [tramo(0, 30), tramo(35, 60, falta(pata, 32))],
                           11: [tramo(0, 55), tramo(None, None, falta(pata, 59))]}[roto]
    if pata == "spot":
        assert columna(r, "missing_minutes") == [int(i == roto) for i in range(12)]
        assert columna(r, "minutes_present") == [5 - (i == roto) for i in range(12)]


@PATAS
@pytest.mark.parametrize("desde,hasta,rotos", [
    (30, 35, [6]), (30 - 1 / 60, 35, [5, 6]), (30, 35 + 1 / 60, [6, 7]), (-9, 0, []), (60, 61, []), (-9, 99, range(12)),
    (0, 1, [0]), (59, 60, [11]),
], ids=["justo", "un-segundo-antes", "un-segundo-despues", "acaba-al-empezar", "empieza-al-acabar", "toda", "inicio", "fin"])
async def test_un_hueco_declarado_corta_sus_cubos_y_no_borra_el_resto(conn, pata, desde, hasta, rotos) -> None:
    await siembra(conn, pata, MINUTOS)  # los minutos estan: lo que corta es la declaracion
    await hueco(conn, *IDENT[pata], T + desde * MIN, T + hasta * MIN)
    r = await pide(conn, pata)
    assert [i for i, v in enumerate(columna(r, "cvd")) if v is None] == list(rotos)
    assert [i for i, v in enumerate(columna(r, "delta_usd")) if v is None] == list(rotos), "el delta, la regla de siempre"
    ultimo = max(rotos, default=-1)
    if ultimo < 11:
        assert r["rows"][-1]["cvd"] == 5000.0 * (11 - ultimo)


@PATAS
async def test_el_cubo_que_falta_entero_es_una_fila_con_su_null(conn, pata) -> None:
    await siembra(conn, pata, MINUTOS)
    await quita(conn, TABLA[pata], *range(29, 41))
    r = await pide(conn, pata)
    assert columna(r, "bucket") == [T + 5 * i * MIN for i in range(12)]
    assert columna(r, "cvd") == [5e3, 1e4, 1.5e4, 2e4, 2.5e4, None, None, None, None, 5e3, 1e4, 1.5e4]
    assert columna(r, "delta_usd") == [5e3] * 5 + [4e3, None, None, 4e3] + [5e3] * 3, "sin dato es null, no cero"
    assert r["tramos"] == [tramo(0, 25), tramo(45, 60, falta(pata, 29, 12))]
    # las dos filas sin dato no cuentan como cubos observados
    v, g = r["coverage"]["served_window"], r["data_gaps"]
    assert (v["expected_buckets"], v["observed_buckets"], v["complete"], g["undeclared_buckets"], g["status"]) == (
        12, 10, False, 2, "undeclared")
    if pata == "spot":
        assert (v["buckets_con_minutos_incompletos"], v["missing_minutes_total"]) == (4, 12)
        assert {k: r["rows"][6][k] for k in ("covered_seconds_min", "minutes_present", "missing_minutes")} == {
            "covered_seconds_min": None, "minutes_present": 0, "missing_minutes": 5}


@PATAS
async def test_la_ventana_que_empieza_dentro_de_un_hueco(conn, pata) -> None:
    await siembra(conn, pata, range(-30, 60))
    await quita(conn, TABLA[pata], *range(-10, 12))
    r = await pide(conn, pata)
    assert columna(r, "cvd") == [None] * 3 + [5000.0 * i for i in range(1, 10)]
    assert r["tramos"] == [tramo(15, 60, falta(pata, 0, 12))], "lo que falta antes de la ventana no es suyo"
    v = r["coverage"]["served_window"]
    assert (v["window_start"], v["expected_buckets"], v["observed_buckets"]) == (T.isoformat(), 12, 10)


@PATAS
async def test_el_ultimo_cubo_sin_asentar_no_es_un_hueco(conn, hora, pata) -> None:
    """Un segundo a cada lado del margen: el mismo cubo corto es, primero, uno que se esta llenando y, luego, un hueco."""
    await siembra(conn, pata, range(58))  # al cubo de 12:55 le faltan los dos ultimos minutos
    asentado = T + (60 + MARGEN[pata]) * MIN
    await hora(asentado - MIN / 60)
    r = await pide(conn, pata)
    assert columna(r, "cvd")[-2:] == [55000.0, 58000.0] and r["tramos"] == [tramo(0, 60)]
    await hora(asentado)
    r = await pide(conn, pata)
    assert columna(r, "cvd")[-2:] == [55000.0, None]
    assert r["tramos"] == [tramo(0, 55), tramo(None, None, falta(pata, 58, 2))]


@PATAS
async def test_a_1min_el_minuto_que_aun_puede_llegar_no_es_fila_ni_hueco(conn, hora, pata) -> None:
    await siembra(conn, pata, MINUTOS)
    await quita(conn, TABLA[pata], 58)
    await hora(T + (59 + MARGEN[pata]) * MIN - MIN / 60)
    r = await pide(conn, pata, "1min", 60)
    assert T + 58 * MIN not in columna(r, "bucket") and r["rows"][-1]["cvd"] == 59000.0 and len(r["tramos"]) == 1
    await hora(T + (59 + MARGEN[pata]) * MIN)
    r = await pide(conn, pata, "1min", 60)
    assert columna(r, "cvd")[-3:] == [58000.0, None, 1000.0] and r["tramos"][1]["missing_minutes"] == [falta(pata, 58)]


@PATAS
async def test_tarde_repetido_y_desordenado(conn, pata) -> None:
    desorden = list(MINUTOS)
    random.Random(35).shuffle(desorden)
    await siembra(conn, pata, desorden)
    entero = await pide(conn, pata)
    assert columna(entero, "cvd")[-1] == 60000.0
    await quita(conn, TABLA[pata], 32, 33)
    assert columna(await pide(conn, pata), "cvd")[6] is None
    await siembra(conn, pata, [33, 33, 34])  # uno llega tarde, otro repetido: sigue faltando el 32
    assert (await pide(conn, pata))["tramos"][1]["missing_minutes"] == [falta(pata, 32)]
    await siembra(conn, pata, [32])
    r = await pide(conn, pata)
    assert (r["rows"], r["tramos"], r["coverage"]) == (entero["rows"], entero["tramos"], entero["coverage"])


@PATAS
async def test_sin_filas(conn, pata) -> None:
    r = await pide(conn, pata)
    assert (r["rows"], r["tramos"], r["data_gaps"]["status"]) == ([], [], "no_data")


def oraculo(datos, declarados, paso, limite):
    """La respuesta desde los minutos, sin SQL y sin el codigo de la ruta: {minuto: USD} y los minutos declarados."""
    cubos = sorted({m - m % paso for m in datos})
    fin = cubos[-1]
    ini = max(cubos[0], fin - (limite - 1) * paso)
    malos = {m for m in range(ini, fin + paso) if m not in datos or m in declarados}
    filas = []
    for cubo in range(ini, fin + paso, paso):
        suyos = range(cubo, cubo + paso)
        hay = [datos[m] for m in suyos if m in datos]
        desde = cubo + paso
        while desde > ini and not any(m in malos for m in range(desde - paso, desde)):
            desde -= paso
        filas.append((
            cubo, None if not hay or any(m in declarados for m in suyos) else sum(hay),
            None if desde == cubo + paso else sum(datos[m] for m in range(desde, cubo + paso)),
        ))
    return filas, sorted(malos), {c: sum(c <= m < c + paso for m in datos) for c, _, _ in filas}


@PATAS
async def test_contra_un_oraculo_en_300_ventanas_al_azar(conn, pata) -> None:
    azar = random.Random(f"l34c-{pata}")
    nulas = cortadas = declaradas = 0
    for n in range(300):
        paso, limite, largo = azar.choice([1, 3, 5, 15]), azar.randint(10, 40), azar.randint(16, 200)
        await conn.execute(f"DELETE FROM {TABLA[pata]}")
        await conn.execute("DELETE FROM data_gap")
        quitar = set(azar.sample(range(largo), azar.choice([0, 0, 1, 2, 5, 15])))
        if azar.random() < 0.3:  # un trozo seguido, que a veces es el del principio o el del final
            a = azar.choice([0, largo - 9, azar.randrange(largo)])
            quitar |= set(range(a, a + azar.randint(1, 30)))
        datos = {m: float(azar.randint(-9, 9)) for m in range(largo) if m not in quitar} or {0: 1.0}
        declarados = set()
        if azar.random() < 0.4:  # sus bordes, en el minuto justo o un segundo a cada lado
            a, b = sorted(azar.sample(range(-3, largo + 3), 2))
            a, b = 60 * a + azar.choice([-1, 0, 1]), 60 * min(b, a + 12) + azar.choice([-1, 0, 1])
            await hueco(conn, *IDENT[pata], T + a * MIN / 60, T + b * MIN / 60)
            declarados = {m for m in range(-5, largo + 20) if 60 * m < b and 60 * (m + 1) > a}
        orden = list(datos)
        azar.shuffle(orden)
        tarde = orden[: len(orden) // 4]
        for tanda in (orden[len(tarde):], tarde, azar.sample(orden, min(3, len(orden)))):  # tarde y repetidos
            await escribe(conn, pata, {m: datos[m] for m in tanda})
        r = await pide(conn, pata, f"{paso}min", limite)
        filas, malos, hay = oraculo(datos, declarados, paso, limite)
        assert [((f["bucket"] - T) // MIN, f["delta_usd"], f["cvd"]) for f in r["rows"]] == filas, n
        for k, t in enumerate(r["tramos"]):
            suyas = [f["bucket"] for f in r["rows"] if f["tramo"] == k and f["cvd"] is not None]
            assert (t["start"], t["end"]) == ((suyas[0], suyas[-1] + paso * MIN) if suyas else (None, None)), n
            assert t["bars"] == len(suyas) and (k == 0 or t["missing_minutes"]), n
        assert {f["tramo"] for f in r["rows"]} == set(range(len(r["tramos"]))), n
        rangos = [x for t in r["tramos"] for x in t["missing_minutes"]]
        assert [(x["start"] - T) // MIN + i for x in rangos for i in range(x["minutes"])] == malos, n
        v = r["coverage"]["served_window"]
        assert (v["expected_buckets"], v["observed_buckets"]) == (len(filas), sum(c > 0 for c in hay.values())), n
        if pata == "spot":
            assert columna(r, "missing_minutes") == [paso - c for c in hay.values()], n
        nulas += sum(f[2] is None for f in filas)
        cortadas += len(r["tramos"]) > 1
        declaradas += bool(declarados & set(range(largo)))
    assert nulas > 300 and cortadas > 80 and declaradas > 50, "el azar tiene que haber cortado de verdad"


async def escribe(conn, pata, datos):
    if pata == "fut":
        await conn.executemany(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
            " VALUES($1,$2,'1min',1,1,1,1,9,$3,1,1) ON CONFLICT (symbol,interval,ts) DO UPDATE SET close=EXCLUDED.close",
            [(T + m * MIN, PERP, (9 + v) / 2) for m, v in datos.items()],
        )
        return
    await conn.executemany(
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
        "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)"
        " VALUES($1,$2,'combined',2,'1min',$3,$4,0,0,0,0,0,0,1,60)"
        " ON CONFLICT (symbol,exchange,interval,ts) DO UPDATE SET buy_vol_usd=EXCLUDED.buy_vol_usd",
        [(T + m * MIN, ACTIVO, max(v, 0.0), max(-v, 0.0)) for m, v in datos.items()],
    )


async def test_las_series_con_huecos_sirven_los_mismos_cubos_que_agrupando_toda_la_historia(conn) -> None:
    """/api/oi, /api/liquidations y /api/whale/delta: los `limit` ultimos cubos CON filas, por lejos que esten."""
    azar = random.Random(36)
    minutos = sorted(azar.sample(range(0, 60 * 24 * 40, 5), 400))  # 400 muestras sueltas en 40 dias
    minutos = [m for m in minutos if not 20000 < m < 45000]  # y mas de dos semanas sin ninguna
    await l34.interes(conn, minutos)
    await conn.executemany("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',$3,1)",
                           [(T + m * MIN, PERP, float(m)) for m in minutos])
    # LR3: entre muestra y muestra no hubo liquidaciones, y lo dice un barrido que cubre la historia entera
    await l34.barrido(conn, T, T + 60 * 24 * 41 * MIN)
    await contado(conn, minutos, compra=7.0)
    pet = peticion(conn)
    for ruta, clave, de in ((series.oi, "oi", lambda ms: 1000.0 + max(ms)), (series.liquidation_series, "long_liq", sum),
                            (series.whale_delta, "whale_delta", lambda ms: 7.0 * len(ms))):
        for interval, paso in (("15min", 15), ("4hour", 240)):
            for limit in (10, 150, 1000):  # corto, uno que cruza las dos semanas y uno mayor que la historia
                cubos = {}
                for m in minutos:
                    cubos.setdefault(m - m % paso, []).append(m)
                r = await ruta(pet, ACTIVO, interval, limit)
                assert [((f["bucket"] - T) // MIN, f[clave]) for f in r["rows"]] == [
                    (c, de(ms)) for c, ms in sorted(cubos.items())[-limit:]], (clave, interval, limit)
