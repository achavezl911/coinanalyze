"""T41 PR-2: el histograma diario de tamanos de orden (orderflow_tamano, app/orderflow.py suma_tamanos) y el umbral
semanal de «orden grande» con vigencia (orderflow_umbral, recalcula_umbrales; el suelo de PR-1, suelos_efectivos).

Fechas FIJAS posteriores al arranque (2026-12-11): todo va con `ahora` explicito, asi que la prueba no depende del
reloj. Base desechable: TEST_DATABASE_URL, un esquema por prueba.
"""

from __future__ import annotations

import logging
import math
import os
import random
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import asyncpg
import corte_del_pool as corte
import pytest

from app import orderflow as of

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
D = Decimal
HORA = timedelta(hours=1)
DIA = timedelta(days=1)
US = timedelta(microseconds=1)
LUNES = datetime(2026, 12, 14, tzinfo=UTC)  # la semana 12-14 .. 12-20
DOMINGO = LUNES + 6 * DIA
LUNES2 = LUNES + 7 * DIA
AHORA2 = LUNES2 + timedelta(minutes=30)  # el domingo 12-20 ya cerro hace HORA_MARGEN


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"tamano_{uuid.uuid4().hex}"
    connection = await asyncpg.connect(_dsn())
    await connection.execute(f'CREATE SCHEMA "{schema}"')
    await connection.execute(f'SET search_path TO "{schema}", public')
    await connection.execute("SET TIME ZONE 'UTC'")
    await connection.execute(SCHEMA_SQL)
    await connection.execute("SELECT ensure_temporal_partitions($1, 9, 2)", LUNES2)
    try:
        yield connection
    finally:
        await connection.execute("SET search_path TO public")
        await connection.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await connection.close()


class _Adquisicion:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    async def __aenter__(self):
        return self._conexion

    async def __aexit__(self, *_exc) -> bool:
        return False


class _Pool:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    def acquire(self) -> _Adquisicion:
        return _Adquisicion(self._conexion)


async def _cinta(conn, filas) -> None:
    """filas: (ts, venue, symbol, usd, compra); precio fijo 1000, base = usd / 1000, id unico."""
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        [(ts, v, s, D(1000), D(u) / 1000, D(u), c, f"i{k}") for k, (ts, v, s, u, c) in enumerate(filas)])


async def _velas(conn, desde: datetime, hasta: datetime, activos=("BTC",), usd: float = 1000,
                 precio: float = 1000) -> None:
    """Velas de 1 min del perpetuo de Binance con `usd` de volumen cada una a ese precio; sustituyen a las que hubiera."""
    await conn.execute("""
        INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
        SELECT m, s || 'USDT_PERP.A', '1min', $5::float8, $5, $5, $5, $4::float8 / $5, 0, 1, 0
          FROM generate_series($1::timestamptz, $2::timestamptz - interval '1 minute', interval '1 minute') m,
               unnest($3::text[]) s
        ON CONFLICT (symbol, interval, ts) DO UPDATE SET open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                                                         close = EXCLUDED.close, volume = EXCLUDED.volume
    """, desde, hasta, list(activos), float(usd), float(precio))


async def _suma_celdas(conn, desde: datetime, hasta: datetime, activos=("BTC",)) -> None:
    """Las celdas por minuto que tendria un servicio que oyo justo esa cinta, y la marca de sus horas enteras."""
    await conn.execute("""
        INSERT INTO orderflow_minuto(ts, venue, symbol, compra_usd, venta_usd, compra_base, venta_base, compras, ventas,
                                     compra_grande_usd, venta_grande_usd, compras_grandes, ventas_grandes)
        SELECT date_trunc('minute', ts), venue, symbol, coalesce(sum(usd) FILTER (WHERE compra), 0),
               coalesce(sum(usd) FILTER (WHERE NOT compra), 0), 0, 0, 0, 0, 0, 0, 0, 0
          FROM orderflow_cinta WHERE ts >= $1 AND ts < $2 AND symbol = ANY($3::text[])
         GROUP BY 1, 2, 3
        ON CONFLICT (symbol, ts, venue) DO UPDATE SET compra_usd = EXCLUDED.compra_usd, venta_usd = EXCLUDED.venta_usd
    """, desde, hasta, list(activos))
    await conn.execute("""
        INSERT INTO orderflow_minuto_hecha(ts, symbol, filas)
        SELECT h, s, 0 FROM generate_series($1::timestamptz, $2::timestamptz - interval '1 hour', interval '1 hour') h,
                            unnest($3::text[]) s
         WHERE h = date_trunc('hour', h) ON CONFLICT DO NOTHING
    """, desde, hasta, list(activos))


async def _escucha(conn, desde: datetime, hasta: datetime, activos=("BTC",)) -> None:
    """Todo lo que el dia necesita para juzgarse y contar: cobertura entera, celdas iguales a la cinta y velas."""
    await conn.execute("""
        INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo)
        SELECT m, v, s, 60, 0, true
          FROM generate_series($1::timestamptz, $2::timestamptz - interval '1 minute', interval '1 minute') m,
               unnest($3::text[]) v, unnest($4::text[]) s
    """, desde, hasta, list(of.VENUES_CELDA), list(activos))
    await _suma_celdas(conn, desde, hasta, activos)
    await _velas(conn, desde, hasta, activos)


def _ordenes(filas) -> dict:
    """La forma M en Python: (venue, activo, lado, milisegundo) -> usd."""
    m: dict = defaultdict(lambda: D(0))
    for ts, v, s, u, c in filas:
        m[v, s, c, ts - timedelta(microseconds=ts.microsecond % 1000)] += D(u)
    return m


def _histograma_ref(filas, dia: date) -> dict:
    h: dict = defaultdict(lambda: [0, D(0)])
    for (v, s, c, ms), usd in _ordenes(filas).items():
        if ms.date() == dia:
            celda = h[s, v, c, of.escalon(usd)]
            celda[0] += 1
            celda[1] += usd
    return {k: tuple(v) for k, v in h.items()}


async def _histograma(conn, dia: date | None = None) -> dict:
    filas = await conn.fetch("SELECT * FROM orderflow_tamano WHERE $1::date IS NULL OR dia = $1", dia)
    return {(f["symbol"], f["venue"], f["compra"], f["escalon"]): (f["n"], f["usd"]) for f in filas}


def _azar(rnd: random.Random, inicio: datetime, horas: int, n: int, symbol: str = "BTC") -> list:
    """n ejecuciones log-uniformes de 1 a 5 M USD en `horas` horas; 1 de cada 4 cae en el ms de la anterior."""
    venues = ("binance_usdm", "okx_swap", "bybit_linear", "binance_spot", "coinbase_spot")
    filas: list = []
    for _ in range(n):
        if filas and rnd.random() < 0.25:
            ts0, v, s, _u, c = filas[-1]
            ts = ts0 - timedelta(microseconds=ts0.microsecond % 1000) + rnd.randrange(1000) * US
        else:
            ts = inicio + rnd.randrange(horas * 3600 * 10**6) * US
            v, c = rnd.choice(venues), rnd.random() < 0.5
        filas.append((ts, v, symbol, D(str(round(math.exp(rnd.uniform(0, math.log(5e6))), 2))), c))
    return filas


def test_escalon_bordes_exactos() -> None:
    assert of.escalon(D(2 ** 20)) == 40 and of.escalon(D(2 ** 20) - D("0.01")) == 39
    assert of.escalon(D(1482910)) == 40 and of.escalon(D(1482911)) == 41  # 2^20.5 = 1482910.40
    assert of.escalon(D("0.25")) == -4 and of.escalon(D("0.24")) == -5 and of.escalon(D("0.5")) == -2
    assert [of.borde_usd(k) for k in (41, 38, 37, 34, 33, 31)] == [1482910, 524288, 370728, 131072, 92682, 46341]  # 2^18.5 = 370727.6


# (a) un dia sembrado: cada orden M en su escalon, bordes exactos, µs del mismo ms juntos, sumas = la cinta.
async def test_a_un_dia_en_su_histograma(conn) -> None:
    d = DOMINGO
    ms = d + 13 * HORA + timedelta(milliseconds=7)
    filas = [
        (d, "binance_usdm", "BTC", "100", True),  # la cinta empieza a las 00:00Z en punto: el dia esta entero
        (d, "okx_swap", "ETH", "50", False),
        (ms, "binance_usdm", "BTC", "524288", True), (ms + 300 * US, "binance_usdm", "BTC", "262144", True),
        (ms + 999 * US, "binance_usdm", "BTC", "262144", True),  # 3 µs del mismo ms = 2^20 justo: escalon 40
        (ms + 1000 * US, "binance_usdm", "BTC", "1048575.99", True),  # el ms siguiente: otra orden, escalon 39
        (ms, "binance_usdm", "BTC", "1482911", False),  # la venta del mismo ms es otra orden: escalon 41
        (ms, "okx_swap", "BTC", "1482910", True),  # bajo 2^20.5: escalon 40
        (d + 23 * HORA + timedelta(minutes=59, seconds=59, microseconds=999_999), "binance_spot", "BTC", "0.25",
         False),  # 2^-2 en el ultimo µs del dia: escalon -4
        (d + 5 * HORA, "coinbase_spot", "ETH", "0.5", True),
        (d + 5 * HORA, "coinbase_spot", "ETH", "70000", True),  # mismo µs que la anterior: una orden de 70000.5
        (LUNES2 + timedelta(minutes=1), "binance_usdm", "BTC", "999", True),  # el lunes no ha cerrado
    ]
    await _cinta(conn, filas)
    await _escucha(conn, d, LUNES2, ("BTC", "ETH"))
    hechos = await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)
    assert [(a, dia) for a, dia, _s, _f in hechos] == [("BTC", d.date()), ("ETH", d.date())]
    h = await _histograma(conn)
    assert h == _histograma_ref(filas, d.date())
    assert h["BTC", "binance_usdm", True, 40] == (1, D(1048576))
    assert h["BTC", "binance_usdm", True, 39] == (1, D("1048575.99"))
    assert h["BTC", "binance_usdm", False, 41] == (1, D(1482911))
    assert h["BTC", "okx_swap", True, 40] == (1, D(1482910))
    assert h["BTC", "binance_spot", False, -4] == (1, D("0.25"))
    assert h["ETH", "coinbase_spot", True, of.escalon(D("70000.5"))] == (1, D("70000.5"))
    for s in ("BTC", "ETH"):
        cinta = await conn.fetchval("SELECT sum(usd) FROM orderflow_cinta WHERE symbol=$1 AND ts >= $2 AND ts < $3",
                                    s, d, LUNES2)
        assert sum(u for (sy, *_), (_n, u) in h.items() if sy == s) == cinta
    marcas = {(r["symbol"], r["dia"]): (r["filas"], r["perdida"]) for r in
              await conn.fetch("SELECT * FROM orderflow_tamano_hecha")}
    assert marcas == {("BTC", d.date()): (6, False), ("ETH", d.date()): (2, False)}


async def test_a_un_dia_al_azar_igual_que_python(conn) -> None:
    filas = _azar(random.Random(41), DOMINGO, 24, 4000)
    filas.append((DOMINGO, "binance_usdm", "BTC", D(1), True))
    await _cinta(conn, filas)
    await _escucha(conn, DOMINGO, LUNES2)
    await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)
    h = await _histograma(conn)
    assert h == _histograma_ref(filas, DOMINGO.date())
    assert sum(u for _n, u in h.values()) == sum(D(u) for *_x, u, _c in filas)


# (b) idempotente; un dia del que la cinta ya perdio horas, perdido y dicho una vez.
async def test_b_idempotente(conn) -> None:
    filas = _azar(random.Random(7), DOMINGO, 24, 800) + [(DOMINGO, "okx_swap", "BTC", D(5), False)]
    await _cinta(conn, filas)
    await _escucha(conn, DOMINGO, LUNES2)
    assert len(await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)) == 1
    antes = await _histograma(conn)
    assert await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2) == []
    await conn.execute("DELETE FROM orderflow_tamano_hecha")
    assert len(await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)) == 1
    assert await _histograma(conn) == antes


async def test_b_dia_caducado_perdido_y_su_log(conn, caplog) -> None:
    caplog.set_level(logging.WARNING, logger="app.orderflow")
    sabado = DOMINGO - DIA
    # La cinta empieza el sabado a las 05:00: el sabado ya perdio horas; el domingo esta entero.
    await _cinta(conn, [(sabado + 5 * HORA, "okx_swap", "BTC", D(500), True),
                        (DOMINGO + HORA, "okx_swap", "BTC", D(700), True)])
    await _escucha(conn, sabado + 5 * HORA, LUNES2)
    await _suma_celdas(conn, sabado, LUNES2)
    hechos = await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)
    assert [(a, dia) for a, dia, _s, _f in hechos] == [("BTC", DOMINGO.date())]
    marcas = {r["dia"]: (r["filas"], r["perdida"]) for r in await conn.fetch("SELECT * FROM orderflow_tamano_hecha")}
    assert marcas == {sabado.date(): (None, True), DOMINGO.date(): (1, False)}
    assert await _histograma(conn, sabado.date()) == {}
    lineas = [r.getMessage() for r in caplog.records if "orderflow_tamano_perdido" in r.getMessage()]
    assert len(lineas) == 1 and lineas[0].startswith(
        f"orderflow_tamano_perdido symbol=BTC dia={sabado.date()} hasta={sabado.date()} n=1 motivo=volumen falla=perp,")
    # Una semana despues, con marca previa: los dias entre ella y la cinta nueva (que empieza en el lunes 12-28), perdidos.
    caplog.clear()
    await conn.execute("SELECT ensure_temporal_partitions($1, 2, 2)", LUNES2 + 7 * DIA)
    await conn.execute("DELETE FROM orderflow_cinta")
    await _cinta(conn, [(LUNES2 + 7 * DIA, "okx_swap", "BTC", D(9), True)])
    await _escucha(conn, LUNES2 + 7 * DIA, LUNES2 + 8 * DIA)
    ahora3 = LUNES2 + 8 * DIA + timedelta(minutes=30)
    await of.suma_tamanos(_Pool(conn), None, 10, ahora=ahora3)
    perdidos = sorted(r["dia"] for r in await conn.fetch("SELECT dia FROM orderflow_tamano_hecha WHERE perdida"))
    assert perdidos == [sabado.date()] + [(LUNES2 + i * DIA).date() for i in range(7)]
    lineas = [r.getMessage() for r in caplog.records if "orderflow_tamano_perdido" in r.getMessage()]
    assert lineas == [f"orderflow_tamano_perdido symbol=BTC dia={LUNES2.date()} hasta={(LUNES2 + 6 * DIA).date()} n=7 "
                      "motivo=sin_cinta+horas_sin_sumar:24(todas)+velas_del_dia"]
    await of.suma_tamanos(_Pool(conn), None, 10, ahora=ahora3)
    assert len([r for r in caplog.records if "orderflow_tamano_perdido" in r.getMessage()]) == 1


# (c) el umbral semanal.
async def _semana(conn, lunes: datetime, escalones: dict[str, dict[int, int]], dias: int = 7,
                  symbol: str = "BTC") -> None:
    """Siembra el histograma de `dias` dias desde `lunes`: cada escalon con su volumen en cada dia, venue y lado."""
    venues = {"perp": ("binance_usdm", "okx_swap"), "spot": ("binance_spot", "coinbase_spot")}
    for i in range(dias):
        dia = (lunes + i * DIA).date()
        filas = [(dia, v, symbol, c, k, 1, D(usd))
                 for tipo, por_k in escalones.items() for k, usd in por_k.items()
                 for v in venues[tipo] for c in (True, False)]
        await conn.executemany("INSERT INTO orderflow_tamano(dia,venue,symbol,compra,escalon,n,usd) "
                               "VALUES ($1,$2,$3,$4,$5,$6,$7)", filas)
        await conn.execute("INSERT INTO orderflow_tamano_hecha(dia,symbol,filas) VALUES ($1,$2,$3)", dia, symbol,
                           len(filas))


async def _vigentes(conn, symbol: str = "BTC") -> dict:
    return {(r["tipo"], r["nivel"]): (r["escalon"], r["usd"], r["desde"], r["origen"], r["dias"], r["calibrada"])
            for r in await conn.fetch("SELECT * FROM orderflow_umbral WHERE symbol=$1 AND hasta IS NULL", symbol)}


# perp: el 10 % superior empieza justo en 44 (20 + 80 de 1000) y el 2 % en 48; spot: 34 (= arranque) y 34.
SEMANA_A = {"perp": {48: 20_000, 44: 80_000, 40: 900_000}, "spot": {38: 5_000, 34: 95_000, 30: 900_000}}
SEMANA_B = {"perp": {48: 20_000, 46: 200_000, 40: 780_000}, "spot": {38: 5_000, 34: 95_000, 30: 900_000}}


async def test_c_semana_seis_dias_no_cambia(conn, caplog) -> None:
    await _semana(conn, LUNES, SEMANA_A, dias=6)
    antes = await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3, 6")
    out = await of.recalcula_umbrales(_Pool(conn), None, ahora=AHORA2)
    assert ("BTC", "-", "-", "pocos_dias", None, 6) in out
    assert await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3, 6") == antes
    # Un dia perdido no cuenta como completo.
    await conn.execute("INSERT INTO orderflow_tamano_hecha(dia,symbol,filas,perdida) VALUES ($1,'BTC',NULL,true)",
                       DOMINGO.date())
    assert ("BTC", "-", "-", "pocos_dias", None, 6) in await of.recalcula_umbrales(_Pool(conn), None, ahora=AHORA2)
    assert await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3, 6") == antes


async def test_c_semana_umbral_cierra_y_abre(conn) -> None:
    await _semana(conn, LUNES, SEMANA_A)
    out = await of.recalcula_umbrales(_Pool(conn), None, ahora=AHORA2)
    assert {o[1:5] for o in out if o[0] == "BTC"} == {("perp", "grande", "nuevo", 44), ("perp", "muy_grande", "nuevo", 48),
                                                       ("spot", "grande", "nuevo", 34),
                                                       ("spot", "muy_grande", "nuevo", 34)}
    assert {o[3] for o in out if o[0] != "BTC"} == {"pocos_dias"}
    v = await _vigentes(conn)
    assert v["perp", "grande"] == (44, D(4194304), LUNES2, "semanal", 7, True)
    assert v["perp", "muy_grande"] == (48, D(16777216), LUNES2, "semanal", 7, True)
    assert v["spot", "grande"] == (34, D(131072), LUNES2, "semanal", 7, True)  # = arranque, pero ahora calibrada
    cerradas = await conn.fetch("SELECT * FROM orderflow_umbral WHERE symbol='BTC' AND hasta IS NOT NULL")
    assert len(cerradas) == 4 and all(r["origen"] == "arranque" and r["hasta"] == LUNES2 for r in cerradas)
    assert (await _vigentes(conn, "ETH"))["perp", "grande"][3] == "arranque"
    # La funcion de PR-3: el de arranque hasta que el semanal se conoce (L75, Z2-10: `creada`, no el lunes 00:00Z), el
    # semanal desde entonces, nada antes del arranque.
    vig = "SELECT escalon FROM umbral_vigente('BTC', 'perp', 'grande', $1)"
    await conn.execute("UPDATE orderflow_umbral SET creada = $1 WHERE origen = 'semanal'", AHORA2)
    assert await conn.fetchval(vig, LUNES2 - US) == 41
    assert await conn.fetchval(vig, AHORA2 - US) == 41
    assert await conn.fetchval(vig, AHORA2) == 44
    assert await conn.fetchval(vig, datetime(2026, 12, 10, tzinfo=UTC)) is None
    # Dos veces la misma semana (otra vuelta, otra hora del lunes o del martes): igual.
    todo = await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3, 6")
    for ahora in (AHORA2, LUNES2 + timedelta(hours=5), LUNES2 + timedelta(days=1, hours=3)):
        out = await of.recalcula_umbrales(_Pool(conn), None, ahora=ahora)
        assert {o[3] for o in out if o[0] == "BTC"} == {"hecha"}
        assert await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3, 6") == todo
    # La semana siguiente con el mismo U: no escribe.
    lunes3 = LUNES2 + 7 * DIA
    await _semana(conn, LUNES2, SEMANA_A)
    out = await of.recalcula_umbrales(_Pool(conn), None, ahora=lunes3 + timedelta(minutes=20))
    assert {o[3] for o in out if o[0] == "BTC"} == {"igual"}
    assert await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3, 6") == todo
    # Y la otra, con U nuevo en perp grande (46): cierra el vigente en el lunes 00:00Z y abre el nuevo desde ahi.
    lunes4 = lunes3 + 7 * DIA
    await _semana(conn, lunes3, SEMANA_B)
    out = await of.recalcula_umbrales(_Pool(conn), None, ahora=lunes4 + timedelta(hours=2))
    assert {o[1:5] for o in out if o[0] == "BTC" and o[3] == "nuevo"} == {("perp", "grande", "nuevo", 46)}
    v = await _vigentes(conn)
    assert v["perp", "grande"] == (46, D(8388608), lunes4, "semanal", 7, True)
    assert await conn.fetchval("SELECT hasta FROM orderflow_umbral WHERE symbol='BTC' AND tipo='perp' "
                               "AND nivel='grande' AND desde=$1", LUNES2) == lunes4
    assert v["perp", "muy_grande"][2] == LUNES2  # no cambio: no se reescribio
    # Una sola vigente por (symbol, tipo, nivel), la garantiza el esquema.
    with pytest.raises(asyncpg.UniqueViolationError):
        await conn.execute("INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada) "
                           "VALUES ('BTC','perp','grande',65536,32,$1,'semanal',7,true)", lunes4 + DIA)


async def test_c_arranque_sembrado_e_idempotente(conn) -> None:
    filas = await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3")
    assert len(filas) == 12 and {r["origen"] for r in filas} == {"arranque"} and not any(r["calibrada"] for r in filas)
    assert {(r["symbol"], r["tipo"], r["nivel"]): r["usd"] for r in filas if r["nivel"] == "grande"} == {
        ("BTC", "perp", "grande"): 1482910, ("ETH", "perp", "grande"): 524288, ("SOL", "perp", "grande"): 370728,
        ("BTC", "spot", "grande"): 131072, ("ETH", "spot", "grande"): 92682, ("SOL", "spot", "grande"): 46341}
    assert {r["desde"] for r in filas} == {datetime(2026, 12, 11, tzinfo=UTC)}
    await conn.execute(SCHEMA_SQL)
    assert await conn.fetch("SELECT * FROM orderflow_umbral ORDER BY 1, 2, 3") == filas


# (d) C5: el suelo de PR-1 es min(constante, U grande vigente / 4).
async def test_d_suma_ordenes_usa_el_suelo_del_umbral(conn) -> None:
    await conn.execute("UPDATE orderflow_umbral SET hasta=$1 WHERE symbol='BTC' AND tipo='perp' AND nivel='grande'",
                       LUNES2)
    await conn.execute("INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada) "
                       "VALUES ('BTC','perp','grande',262144,36,$1,'semanal',7,true)", LUNES2)
    hora = LUNES2 + HORA
    await _cinta(conn, [(hora - US, "binance_usdm", "BTC", D(10), False), (hora - US, "okx_swap", "ETH", D(10), False),
                        (hora + timedelta(minutes=1), "binance_usdm", "BTC", D(70_000), True),  # >= 65536: entra
                        (hora + timedelta(minutes=2), "binance_usdm", "BTC", D(65_000), True),  # no llega
                        (hora + timedelta(minutes=3), "okx_swap", "ETH", D(99_000), True)])  # ETH sigue en 100k
    await of.suma_ordenes(_Pool(conn), None, 10, ahora=hora + 2 * HORA)
    filas = [(r["symbol"], r["usd"], r["suelo_usd"]) for r in await conn.fetch("SELECT * FROM orderflow_orden")]
    assert filas == [("BTC", D(70_000), D(65536))]
    suelos = of.suelos_efectivos({("BTC", "perp"): D(262144), ("ETH", "perp"): D(524288)})
    assert suelos["BTC", "perp"] == 65536 and suelos["ETH", "perp"] == 100_000 and suelos["SOL", "spot"] == 11_000


# (e) el U del histograma = el U en Python directamente sobre las ordenes sembradas (sin escalon() ni umbral_de()).
async def test_e_equivalencia_con_las_ordenes(conn) -> None:
    filas = _azar(random.Random(2026), LUNES, 7 * 24, 9000)
    filas.append((LUNES, "binance_usdm", "BTC", D(3), True))
    await _cinta(conn, filas)
    await _escucha(conn, LUNES, LUNES2)
    hechos = await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)
    assert len(hechos) == 7
    await of.recalcula_umbrales(_Pool(conn), None, ahora=AHORA2)
    v = await _vigentes(conn)
    ordenes = _ordenes(filas)
    for tipo in ("perp", "spot"):
        tamanos = [Fraction(u) for (ven, _s, _c, _ms), u in ordenes.items() if of.tipo_venue(ven) == tipo]
        total = sum(tamanos)
        for nivel, fraccion in (("grande", Fraction(1, 10)), ("muy_grande", Fraction(1, 50))):
            k = max(k for k in range(-20, 60) if sum(t for t in tamanos if t * t >= Fraction(2) ** k) >= fraccion * total)
            assert v[tipo, nivel][0] == k, (tipo, nivel)


# T41-R1 (revision externa 2026-12-12) ------------------------------------------------------------------------------
async def test_r1_c1_lunes_con_u_que_baja_la_orden_de_70k_queda_guardada(conn, caplog) -> None:
    """La primera vuelta del lunes (01:15Z) suma las 00:00 con el suelo viejo (250k) y DESPUES el U de BTC perp baja a
    262.144 (suelo 65.536, vigente desde las 00:00): la orden de 70k de las 00:30 tiene que acabar guardada."""
    for i in range(7):
        dia = (LUNES + i * DIA).date()
        await conn.execute("INSERT INTO orderflow_tamano(dia,venue,symbol,compra,escalon,n,usd) VALUES "
                           "($1,'binance_usdm','BTC',true,36,1,1e9), ($1,'binance_spot','BTC',true,34,1,1e8)", dia)
        await conn.execute("INSERT INTO orderflow_tamano_hecha(dia,symbol,filas,perdida) VALUES ($1,'BTC',2,false)", dia)
    await _cinta(conn, [(LUNES2 - timedelta(minutes=50), "binance_usdm", "BTC", D(1), True),
                        (LUNES2 + timedelta(minutes=30), "binance_usdm", "BTC", D(70_000), True)])
    ahora, pool = LUNES2 + timedelta(minutes=75), _Pool(conn)
    assert [(s, h) for s, h, _, _ in await of.suma_ordenes(pool, None, 150, ahora=ahora)] == [("BTC", LUNES2)]
    assert await conn.fetchval("SELECT count(*) FROM orderflow_orden") == 0  # con el suelo viejo no llega
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        umbrales = await of.recalcula_umbrales(pool, None, ahora=ahora)
    assert ("BTC", "perp", "grande", "nuevo", 36, 7) in umbrales
    assert [(s, h) for s, h, _, _ in await of.suma_ordenes(pool, None, 150, ahora=ahora)] == [("BTC", LUNES2)]
    filas = [(r["ts"], r["usd"], r["suelo_usd"]) for r in await conn.fetch("SELECT * FROM orderflow_orden")]
    assert filas == [(LUNES2 + timedelta(minutes=30), D(70_000), D(65536))]
    assert f"orderflow_orden_resuma symbol=BTC desde={LUNES2.isoformat()} horas=1" in caplog.text
    # sin cambio de suelo (la semana ya hecha) no se tocan las marcas
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        await of.recalcula_umbrales(pool, None, ahora=ahora)
    assert "orderflow_orden_resuma" not in caplog.text
    assert await of.suma_ordenes(pool, None, 150, ahora=ahora) == []


async def test_r1_c1_la_vuelta_suma_tamanos_y_umbral_antes_que_ordenes(conn, monkeypatch) -> None:
    orden: list[str] = []
    monkeypatch.setenv("ORDERFLOW_UMBRAL_SEMANA", "1")

    def anota(nombre, devuelve):
        async def f(*_a, **_k):
            orden.append(nombre)
            return devuelve
        return f

    for nombre, atributo in (("poda", "_poda_vuelta"), ("horas", "suma_horas"), ("minutos", "suma_minutos"),
                             ("tamanos", "suma_tamanos"), ("umbral", "recalcula_umbrales"),
                             ("ordenes", "suma_ordenes")):
        monkeypatch.setattr(of, atributo, anota(nombre, None if nombre == "poda" else []))
    await of.vuelta_horaria(_Pool(conn), None, set())
    assert orden == ["poda", "horas", "minutos", "tamanos", "umbral", "ordenes"]


async def _otra_conexion(conn, **kw):
    camino = await conn.fetchval("SHOW search_path")
    otra = await asyncpg.connect(_dsn(), **kw)
    await otra.execute(f"SET search_path TO {camino}")
    await otra.execute("SET TIME ZONE 'UTC'")
    return otra


def _dos_dias() -> list:
    """Sabado y domingo enteros (la cinta empieza a las 00:00Z del sabado) de los tres activos."""
    sabado = DOMINGO - DIA
    return [(sabado, "binance_usdm", a, "10", True) for a in of.ACTIVOS] + [
        (d + 13 * HORA, "binance_usdm", a, "70000", True) for d in (sabado, DOMINGO) for a in of.ACTIVOS]


async def test_r1_c2_el_trozo_de_una_hora_no_lo_corta_el_command_timeout_del_pool(conn, monkeypatch) -> None:
    """El pool corta a los 30 s (command_timeout) aunque ORDEN_TIMEOUT de 120 s a Postgres. A escala: el trozo de las 13 h
    tarda diez veces el corte de la conexion (tests/corte_del_pool.py); sin su timeout por llamada no acaba, y con el si."""
    assert of.LLAMADA_TIMEOUT_S > of.ORDEN_TIMEOUT_S >= 10 * corte.TARDA_S
    monkeypatch.setattr(of, "TAMANO_HORA_SQL", corte.lenta(
        of.TAMANO_HORA_SQL, "WHERE c.symbol = $1", "extract(hour FROM $2::timestamptz) = 13"))
    await _cinta(conn, [f for f in _dos_dias() if f[2] == "SOL"])
    await _escucha(conn, DOMINGO - DIA, LUNES2, ("SOL",))
    lenta = await _otra_conexion(conn, connection_class=corte.ConCorte)
    try:
        with monkeypatch.context() as sin_limite:
            sin_limite.setattr(of, "LLAMADA_TIMEOUT_S", None)
            assert await of.suma_tamanos(_Pool(lenta), None, 1, ahora=AHORA2) == []
        hechos = await of.suma_tamanos(_Pool(lenta), None, 1, ahora=AHORA2)
    finally:
        await lenta.close()
    assert [(s, d, f) for s, d, _, f in hechos] == [("SOL", DOMINGO.date(), 1)]


async def test_r1_c2_un_activo_que_falla_no_impide_sumar_los_demas(conn, caplog, monkeypatch) -> None:
    monkeypatch.setattr(of, "TAMANO_HORA_SQL", of.TAMANO_HORA_SQL.replace(
        "WHERE c.symbol = $1", "WHERE 1 / (CASE WHEN $1 = 'BTC' THEN 0 ELSE 1 END) = 1 AND c.symbol = $1"))
    await _cinta(conn, _dos_dias())
    await _escucha(conn, DOMINGO - DIA, LUNES2, of.ACTIVOS)
    with caplog.at_level(logging.ERROR, logger=of.LOGGER.name):
        hechos = await of.suma_tamanos(_Pool(conn), None, 10, ahora=AHORA2)
    assert sorted((s, d) for s, d, _, _ in hechos) == [(s, (DOMINGO - k * DIA).date()) for s in ("ETH", "SOL")
                                                       for k in (1, 0)]
    assert await conn.fetchval("SELECT count(*) FROM orderflow_tamano_hecha WHERE symbol = 'BTC'") == 0
    assert caplog.text.count("orderflow_tamano_failed symbol=BTC") == 1
