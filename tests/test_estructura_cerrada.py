"""Contrato 5 de la mesa. El reloj y las velas se fijan antes de llamar a la API."""

import csv
import gzip
import json
import os
import statistics
import time
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest

from app import api
from app.rutas import comun as rutas_comun
from app.rutas import estructura as rutas_estructura

RUTA = "/api/estructura/cerrada"
DIEZ = datetime(2026, 12, 9, 10, tzinfo=UTC)
MIN = timedelta(minutes=1)
REGLA = {
    "texto": "la tesis sigue viva mientras la ultima vela cerrada no cierre mas alla del SL; "
    "maximos y minimos de las 3 ultimas cerradas",
    "estado": "sin_calibrar",
}


@pytest.fixture
async def mesa(monkeypatch):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("CREATE TEMP TABLE ohlcv (LIKE public.ohlcv INCLUDING ALL)")
        pool = SimpleNamespace(acquire=lambda: nullcontext(conn))
        monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
        ajustes = SimpleNamespace(
            API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",), SYMBOLS=("BTCUSDT_PERP.A",)
        )
        monkeypatch.setattr(api, "SETTINGS", ajustes)
        monkeypatch.setattr(rutas_comun, "SETTINGS", ajustes)  # validate_symbol lee SYMBOLS de alli
        reloj = AsyncMock(return_value=DIEZ + 15 * MIN)
        monkeypatch.setattr(rutas_estructura, "resolve_matrix_as_of", reloj)  # la ruta vive alli (lote 5, C2)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app),
            base_url="http://localhost",
            headers={"X-Internal-Token": "t"},
        ) as cliente:
            yield conn, cliente, reloj
    finally:
        await conn.close()


async def plantar(conn, intervalo, filas):
    await conn.executemany(
        """INSERT INTO ohlcv (symbol, interval, ts, open, high, low, close, volume, buy_volume, tx, btx)
           VALUES ('BTCUSDT_PERP.A', $1, $2, $3, $4, $5, $6, 1, 0, 1, 0)""",
        [(intervalo, DIEZ + m * MIN, *precios) for m, *precios in filas],
    )


async def leer(cliente, **params):
    respuesta = await cliente.get(RUTA, params={"symbol": "BTC", **params})
    assert respuesta.status_code == 200
    assert respuesta.headers["cache-control"] == "no-store"
    marcos = respuesta.json()["tf"]
    assert set(marcos) == set(params.get("tf", "15m,4h").split(","))
    for marco in marcos.values():
        assert marco["regla"] == REGLA
    return marcos


@pytest.mark.parametrize("falta", [10, 5, 0])
async def test_a_cierre_y_huecos(mesa, falta):
    conn, cliente, reloj = mesa
    await plantar(
        conn,
        "5min",
        [
            (-15, 90, 96, 89, 95),
            (-10, 95, 99, 94, 98),
            (-5, 98, 101, 97, 100),
            (0, 100, 105, 99, 103),
            (5, 103, 120, 93, 107),
            (10, 107, 111, 101, 109),
        ],
    )
    reloj.return_value = DIEZ + 15 * MIN - timedelta(seconds=1)
    antes = (await leer(cliente, tf="15m", n=1))["15m"]
    assert datetime.fromisoformat(antes["cerrada_hasta"]) == DIEZ
    assert antes["edad_s"] == 899
    assert [datetime.fromisoformat(v["ts"]) for v in antes["velas"]] == [DIEZ - 15 * MIN]

    reloj.return_value += timedelta(seconds=1)
    justo = (await leer(cliente, tf="15m,4h", n=3))["15m"]
    assert datetime.fromisoformat(justo["cerrada_hasta"]) == DIEZ + 15 * MIN
    assert justo["edad_s"] == 0
    assert justo["velas"][:1] == antes["velas"]
    ultima = justo["velas"][1]
    assert datetime.fromisoformat(ultima["ts"]) == DIEZ
    assert ultima == {"ts": ultima["ts"], "abre": 100, "max": 120, "min": 93, "cierra": 109}

    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", DIEZ + falta * MIN)
    hueco = (await leer(cliente, tf="15m", n=1))["15m"]
    assert hueco == {**antes, "edad_s": 900}


def cuatro_horas(m, p):
    """Las 48 de 5 min de la vela de 4 h que abre en DIEZ+m: abre p, max p+2, min p-1, cierra p+1."""
    filas = []
    for i in range(48):
        alto = p + 2 if i == 20 else p + 1 if i == 47 else p + 0.5
        bajo = p - 1 if i == 30 else p - 0.5
        filas.append((m + 5 * i, p, alto, bajo, p + 1 if i == 47 else p))
    return filas


async def test_b_cuatro_horas(mesa):
    conn, cliente, _ = mesa
    # La de 08:00 esta en curso a las 10:15: sus 48 plantadas no la hacen salir.
    for p, m in enumerate((-1080, -840, -600, -360, -120), 100):
        await plantar(conn, "5min", cuatro_horas(m, p))
    marco = (await leer(cliente, tf="4h", n=3))["4h"]
    assert datetime.fromisoformat(marco["cerrada_hasta"]) == DIEZ - 120 * MIN
    assert marco["edad_s"] == 8100
    assert [datetime.fromisoformat(v["ts"]) for v in marco["velas"]] == [
        DIEZ - m * MIN for m in (840, 600, 360)
    ]
    assert [v["cierra"] for v in marco["velas"]] == [102, 103, 104]
    assert marco["velas"][-1] == {"ts": marco["velas"][-1]["ts"], "abre": 103, "max": 105, "min": 102, "cierra": 104}


@pytest.mark.parametrize("falta", [0, 115, 235])
async def test_d1_foto_4hour_en_curso(mesa, falta):
    """D1: el colector escribe '4hour' con la foto de 59 min antes del cierre; la ruta no la lee."""
    conn, cliente, reloj = mesa
    for p, m in ((100, -600), (200, -360)):
        await plantar(conn, "5min", cuatro_horas(m, p))
    await plantar(conn, "4hour", [(-600, 100, 102, 99, 101), (-360, 200, 201.5, 199.5, 200)])
    reloj.return_value = DIEZ - 120 * MIN + timedelta(seconds=60)
    marco = (await leer(cliente, tf="4h", n=3))["4h"]
    assert datetime.fromisoformat(marco["cerrada_hasta"]) == DIEZ - 120 * MIN
    assert marco["edad_s"] == 60
    assert marco["velas"][-1] == {"ts": marco["velas"][-1]["ts"], "abre": 200, "max": 202, "min": 199, "cierra": 201}

    await conn.execute(
        "DELETE FROM ohlcv WHERE interval='5min' AND ts=$1", DIEZ + (falta - 360) * MIN
    )
    marco = (await leer(cliente, tf="4h", n=3))["4h"]
    assert datetime.fromisoformat(marco["cerrada_hasta"]) == DIEZ - 360 * MIN
    assert marco["edad_s"] == 4 * 3600 + 60
    assert [datetime.fromisoformat(v["ts"]) for v in marco["velas"]] == [DIEZ - 600 * MIN]
    assert marco["velas"][0]["cierra"] == 101


class Espia:
    def __init__(self, conn):
        self.conn, self.consultas = conn, []

    async def fetch(self, sql, *args):
        self.consultas.append((sql, args))
        return await self.conn.fetch(sql, *args)

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)


def nodos(plan):
    yield plan
    for hijo in plan.get("Plans", ()):
        yield from nodos(hijo)


async def test_c2_ventana_por_ts(mesa, monkeypatch):
    """C2: con 40 dias de 5 min, n=20 de 4 h lee solo su ventana (21 intervalos) por el indice."""
    conn, cliente, _ = mesa
    for intervalo, paso in (("5min", 5 * MIN), ("4hour", 240 * MIN)):
        await conn.execute(
            """INSERT INTO ohlcv (symbol, interval, ts, open, high, low, close, volume, buy_volume, tx, btx)
               SELECT 'BTCUSDT_PERP.A', $2, t, 100, 101, 99, 100, 1, 0, 1, 0
               FROM generate_series($1::timestamptz - interval '40 days', $1, $3::interval) t""",
            DIEZ,
            intervalo,
            paso,
        )
    await conn.execute("ANALYZE ohlcv")
    espia = Espia(conn)
    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(espia)))
    marco = (await leer(cliente, tf="4h", n=20))["4h"]
    assert len(marco["velas"]) == 20
    assert len(espia.consultas) == 1
    sql, args = espia.consultas[0]
    plan = json.loads(await conn.fetchval("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, *args))[0]["Plan"]
    lecturas = [x for x in nodos(plan) if x.get("Relation Name") == "ohlcv" or "Index Name" in x]
    assert lecturas and all(x["Node Type"] != "Seq Scan" for x in lecturas)
    assert all("ts >=" in x.get("Index Cond", "") for x in lecturas if "Index Name" in x)
    leidas = sum(x["Actual Rows"] * x["Actual Loops"] for x in lecturas if "Index Name" in x)
    assert leidas <= 21 * 48

    tiempos = []
    for _ in range(20):
        inicio = time.perf_counter()
        await leer(cliente, tf="15m,4h", n=20)
        tiempos.append(time.perf_counter() - inicio)
    print(f"C2 filas leidas {leidas}; n=20 15m,4h: mediana {statistics.median(tiempos) * 1000:.1f} ms, max {max(tiempos) * 1000:.1f} ms")
    assert statistics.median(tiempos) < 0.1


async def test_c_sin_dato_y_parametros(mesa):
    _, cliente, _ = mesa
    for marco in (await leer(cliente, n=20)).values():
        assert marco["velas"] == []
        assert marco["edad_s"] is None and marco["cerrada_hasta"] is None
    # ETH esta soportado pero fuera de SYMBOLS de la mesa: 404 solo si la ruta lee ese SYMBOLS
    for params in ({"symbol": "XYZ"}, {"symbol": "ETH"}, {"n": 0}, {"n": 21}, {"tf": "15m,1h"}):
        respuesta = await cliente.get(RUTA, params={"symbol": "BTC", **params})
        assert 400 <= respuesta.status_code < 500


async def serie(conn, desde, hasta, falta=None):
    """Velas de 5 min de `desde` a `hasta` (la en curso incluida), sin las del tramo `falta`.
    La de las hh:mm abre 100+mm, max +2, min -1, cierra +1: cada agregado se reconoce."""
    filas, t = [], desde
    while t <= hasta:
        if not falta or not falta[0] <= t <= falta[1]:
            p = 100 + t.minute
            filas.append((t, p, p + 2, p - 1, p + 1))
        t += 5 * MIN
    await conn.executemany(
        """INSERT INTO ohlcv (symbol, interval, ts, open, high, low, close, volume, buy_volume, tx, btx)
           VALUES ('BTCUSDT_PERP.A', '5min', $1, $2, $3, $4, $5, 1, 0, 1, 0)""",
        filas,
    )


def espiar(conn, monkeypatch):
    espia = Espia(conn)
    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(espia)))
    return espia


def utc(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def fechas(velas):
    return [datetime.fromisoformat(v["ts"]) for v in velas]


HUECO_1027 = (utc("2026-10-27 00:00"), utc("2026-10-27 00:30"))
HUECO_0814 = (utc("2026-08-14 16:45"), utc("2026-08-14 18:10"))


@pytest.mark.parametrize(
    "hueco, ahora, tf, n, esperado",
    [
        (HUECO_1027, "2026-10-27 00:45", "15m", 1, {"15m": ("2026-10-27 00:00", 2700, ["2026-10-26 23:45"])}),
        (HUECO_1027, "2026-10-27 00:45", "15m", 3,
         {"15m": ("2026-10-27 00:00", 2700, ["2026-10-26 23:15", "2026-10-26 23:30", "2026-10-26 23:45"])}),
        (HUECO_0814, "2026-08-14 17:45", "15m", 3,
         {"15m": ("2026-08-14 16:45", 3600, ["2026-08-14 16:00", "2026-08-14 16:15", "2026-08-14 16:30"])}),
        (HUECO_0814, "2026-08-14 18:10", "15m,4h", 1,
         {"15m": ("2026-08-14 16:45", 5100, ["2026-08-14 16:30"]),
          "4h": ("2026-08-14 16:00", 7800, ["2026-08-14 12:00"])}),
    ],
)
async def test_r2a_huecos_reales(mesa, monkeypatch, hueco, ahora, tf, n, esperado):
    """Huecos reales del ohlcv de 5 min de produccion: varios intervalos seguidos incompletos."""
    conn, cliente, reloj = mesa
    reloj.return_value = utc(ahora)
    await serie(conn, utc(ahora) - timedelta(days=2), utc(ahora), hueco)
    espia = espiar(conn, monkeypatch)
    marcos = await leer(cliente, tf=tf, n=n)
    for marco, (cierre, edad, velas) in esperado.items():
        assert datetime.fromisoformat(marcos[marco]["cerrada_hasta"]) == utc(cierre)
        assert marcos[marco]["edad_s"] == edad
        assert fechas(marcos[marco]["velas"]) == [utc(v) for v in velas]
    assert len(espia.consultas) <= 2 * len(esperado)


async def test_r2b_seis_cuartos_seguidos_incompletos(mesa, monkeypatch):
    """Hueco de 08:50 a 10:10: de 08:45 a 10:00 incompletos a las 10:15; n=20 sale de antes."""
    conn, cliente, _ = mesa
    await serie(conn, DIEZ - timedelta(days=1), DIEZ + 15 * MIN, (DIEZ - 70 * MIN, DIEZ + 10 * MIN))
    espia = espiar(conn, monkeypatch)
    marco = (await leer(cliente, tf="15m", n=20))["15m"]
    assert fechas(marco["velas"]) == [DIEZ - (90 + 15 * i) * MIN for i in range(19, -1, -1)]
    assert datetime.fromisoformat(marco["cerrada_hasta"]) == DIEZ - 75 * MIN
    assert marco["edad_s"] == 90 * 60
    assert marco["velas"][-1] == {"ts": marco["velas"][-1]["ts"], "abre": 130, "max": 142, "min": 129, "cierra": 141}
    assert len(espia.consultas) == 2


async def test_r2c_cuatro_horas_corte_sobre_dos_cierres(mesa, monkeypatch):
    """Corte de 07:55 a 12:05 (cruza los cierres de 08:00 y 12:00); a las 16:30 la ultima es la de 00:00."""
    conn, cliente, reloj = mesa
    dia = DIEZ.replace(hour=0)
    reloj.return_value = dia + 990 * MIN
    await serie(conn, dia - timedelta(days=1), dia + 990 * MIN, (dia + 475 * MIN, dia + 725 * MIN))
    espia = espiar(conn, monkeypatch)
    marco = (await leer(cliente, tf="4h", n=1))["4h"]
    assert datetime.fromisoformat(marco["cerrada_hasta"]) == dia + 240 * MIN
    assert marco["edad_s"] == 750 * 60
    assert fechas(marco["velas"]) == [dia]
    assert marco["velas"][0] == {"ts": marco["velas"][0]["ts"], "abre": 100, "max": 157, "min": 99, "cierra": 156}
    assert len(espia.consultas) == 2


async def test_r2_tope_de_antiguedad(mesa):
    """Con menos de n completas en los 30 dias del tope se sirven las que haya; lo de antes no entra."""
    conn, cliente, reloj = mesa
    reloj.return_value = DIEZ
    await serie(conn, DIEZ - timedelta(days=31), DIEZ - timedelta(days=31) + 25 * MIN)
    await serie(conn, DIEZ - timedelta(days=29), DIEZ - timedelta(days=29) + 10 * MIN)
    marco = (await leer(cliente, tf="15m", n=3))["15m"]
    assert fechas(marco["velas"]) == [DIEZ - timedelta(days=29)]
    assert marco["edad_s"] == 29 * 86400 - 900


async def test_r2d_coste_con_la_muestra(mesa, monkeypatch):
    """Con el ohlcv de 5 min de la muestra de mercado (MUESTRA_MERCADO=<directorio>): sin hueco,
    una consulta por marco; con hueco, dos como mucho."""
    directorio = os.getenv("MUESTRA_MERCADO")
    if not directorio:
        pytest.skip("falta MUESTRA_MERCADO")
    conn, cliente, reloj = mesa
    numeros = ("open", "high", "low", "close", "volume", "buy_volume")
    with gzip.open(Path(directorio) / "ohlcv.csv.gz", "rt") as f:
        filas = [
            (datetime.fromisoformat(r["ts"]), r["symbol"], r["interval"],
             *(float(r[c]) for c in numeros), int(r["tx"]), int(r["btx"]))
            for r in csv.DictReader(f)
            if r["interval"] == "5min"
        ]
    await conn.copy_records_to_table(
        "ohlcv", records=filas, columns=["ts", "symbol", "interval", *numeros, "tx", "btx"]
    )
    await conn.execute("ANALYZE ohlcv")
    simbolos = sorted({f[1] for f in filas})
    monkeypatch.setattr(rutas_comun.SETTINGS, "SYMBOLS", tuple(simbolos))
    ultima = max(f[0] for f in filas)
    espia = espiar(conn, monkeypatch)
    peticiones = 0
    for horas in range(72):
        reloj.return_value = ultima + 4 * MIN - timedelta(hours=horas)
        for simbolo in simbolos:
            for tf in ("15m", "4h"):
                espia.consultas.clear()
                marco = (await leer(cliente, symbol=simbolo.split("USDT")[0], tf=tf, n=20))[tf]
                assert len(marco["velas"]) == 20
                assert len(espia.consultas) == 1
                peticiones += 1

    reloj.return_value = ultima + 4 * MIN
    await conn.execute("DELETE FROM ohlcv WHERE ts BETWEEN $1 AND $2", ultima - 60 * MIN, ultima - 30 * MIN)
    for tf in ("15m", "4h"):
        espia.consultas.clear()
        marco = (await leer(cliente, tf=tf, n=20))[tf]
        assert len(marco["velas"]) == 20
        assert len(espia.consultas) <= 2
    print(f"R2d muestra: {len(filas)} filas de 5 min; {peticiones} peticiones sin hueco, 1 consulta cada una")
