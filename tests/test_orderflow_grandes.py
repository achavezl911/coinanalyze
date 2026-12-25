"""T41 PR-3a · las lecturas de «orden grande» (app/orderflow_lectura.py: grandes_ahora, grandes_zona, tamanos,
grandes_spot) y sus rutas /api/orderflow/grandes-ahora, grandes-zona, tamanos y grandes-spot.

(a) C1 con cinta sembrada: ordenes por encima y por debajo de U, perp y spot, los dos lados, microsegundos del mismo
    milisegundo, las ventanas de 1/3/5/15/60 min en sus bordes, el % del volumen, el U y su estado; sin cinta, ceros.
(b) C2: un U semanal que releva al de arranque a mitad del rango juzga cada orden con el U de su momento; dato_desde,
    FALTA DATO y las horas sin marca.
(c) C3: el % por (venue, lado) suma 100; los escalones de U marcados; los dias sin dato listados.
(d) C4: solo venues spot; las horas sin marca se listan y no salen como ceros.
(e) 422 para lo desconocido y para lo que pasa de los topes.
"""

from __future__ import annotations

import json
import os
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import asyncpg
import pytest
from fastapi import HTTPException

from app import api
from app import orderflow_lectura as lec
from app.rutas import orderflow as rutas_orderflow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "sql", "schema.sql"), encoding="utf-8") as _f:
    SCHEMA_SQL = _f.read()
D = Decimal
MS = timedelta(milliseconds=1)
US = timedelta(microseconds=1)
MIN = timedelta(minutes=1)
HORA = timedelta(hours=1)
DIA = timedelta(days=1)
B = datetime(2026, 12, 21, 10, 30, tzinfo=UTC)  # el hasta de C1: ahora - 8 s, en un milisegundo entero
AHORA = B + timedelta(seconds=8, microseconds=500)
SPOT = {"binance_spot", "okx_spot", "bybit_spot", "coinbase_spot"}
# El U de arranque de BTC (sql/schema.sql): round(2^(k/2))
U_PERP, U_PERP_MG, U_SPOT, U_SPOT_MG = D(1482910), D(8388608), D(131072), D(741455)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn(monkeypatch):
    schema = f"grandes_{uuid.uuid4().hex}"
    connection = await asyncpg.connect(_dsn())
    await connection.execute(f'CREATE SCHEMA "{schema}"')
    await connection.execute(f'SET search_path TO "{schema}", public')
    await connection.execute("SET TIME ZONE 'UTC'")
    await connection.execute(SCHEMA_SQL)
    await connection.execute("SELECT ensure_temporal_partitions($1, 12, 2)", AHORA)
    monkeypatch.setattr(lec, "_ahora", lambda: AHORA)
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


class _Peticion:
    def __init__(self, **query) -> None:
        self.query_params = query
        self.app = api.app  # la ruta saca el pool de request.app.state


async def _cinta(conn, filas, symbol: str = "BTC") -> None:
    """filas: (ts, venue, usd, compra); precio 90000, base = usd / 90000."""
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        [(ts, v, symbol, D(90000), D(u) / 90000, D(u), c, f"i{k}") for k, (ts, v, u, c) in enumerate(filas)])


async def _ordenes(conn, filas, symbol: str = "BTC") -> None:
    """filas: (ts, venue, usd, compra, precio_medio)."""
    await conn.executemany(
        """INSERT INTO orderflow_orden(ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo,
                                       suelo_usd) VALUES ($1,$2,$3,$4,$5,$6,$7,1,$8,$1,1)""",
        [(ts, v, symbol, c, "spot" if v in SPOT else "perp", D(u), D(u) / D(p), D(p)) for ts, v, u, c, p in filas])


async def _marcas(conn, horas: list[datetime], perdidas: tuple = (), symbol: str = "BTC") -> None:
    await conn.executemany(
        "INSERT INTO orderflow_orden_hecha(ts, symbol, filas, perdida) VALUES ($1, $2, $3, $4)",
        [(h, symbol, None if h in perdidas else 0, h in perdidas) for h in horas])


# --------------------------------------------------------------------------------------------- (a) C1
CINTA_A = [
    # perp grande compra en 5 min: dos trozos en microsegundos distintos del MISMO milisegundo (solos no llegan)
    (B - MIN + 100 * US, "binance_usdm", 1_000_000, True), (B - MIN + 900 * US, "binance_usdm", 500_000, True),
    (B - 2 * MIN, "bybit_linear", 9_000_000, False),  # perp venta, grande y muy grande
    (B - 3 * MIN, "okx_swap", 1_400_000, True),  # perp por debajo de U
    (B - 5 * MIN, "binance_usdm", 2_000_000, True),  # borde de 5: fuera de 5, dentro de 15
    (B - 5 * MIN + MS, "bitget_usdt", 1_600_000, False),  # el primer ms dentro de 5
    (B + 500 * US, "okx_swap", 1_500_000, False),  # el ms de hasta: dentro de todas
    (B + MS, "binance_usdm", 3_000_000, True),  # despues de hasta: fuera
    (B - 15 * MIN, "bybit_linear", 1_700_000, False),  # borde de 15: fuera de 15, dentro de 60
    (B - 15 * MIN + MS + 200 * US, "deribit_perp", 1_490_000, True),  # dentro de 15
    (B - 60 * MIN, "binance_usdm", 5_000_000, True),  # borde de 60: fuera
    (B - 60 * MIN + MS + 300 * US, "bybit_linear", 2_000_000, False),  # dentro de 60
    (B - 30 * US - 60 * MIN, "okx_swap", 4_000_000, True),  # antes del borde: fuera
    (B - 30 * 1000 * MS, "binance_spot", 140_000, True),  # spot grande compra
    (B - 10 * MIN, "coinbase_spot", 800_000, False),  # spot venta grande y muy grande, en 15 y 60
    (B - MIN, "bybit_spot", 100_000, True),  # spot por debajo
    (B - 4 * MIN + 1 * US, "okx_spot", 70_000, False), (B - 4 * MIN + 999 * US, "okx_spot", 70_000, False),  # 140k
] + [(B - k * 7 * MIN + 3 * US, "binance_usdm", 50_000, k % 2 == 0) for k in range(1, 9)]  # volumen menudo


def _referencia(filas, m: int, tipo: str):
    """En Python: por lado, (vol, n grande, usd grande, n muy grande, usd muy grande) de la ventana (B - m, B]."""
    orden = defaultdict(lambda: D(0))
    for ts, v, u, c in filas:
        ms = ts - timedelta(microseconds=ts.microsecond % 1000)
        if ("spot" if v in SPOT else "perp") == tipo and B - m * MIN < ms <= B:
            orden[v, ms, c] += D(u)
    g, mg = (U_SPOT, U_SPOT_MG) if tipo == "spot" else (U_PERP, U_PERP_MG)
    out = {}
    for lado, c in (("compra", True), ("venta", False)):
        xs = [x for (_v, _ms, cc), x in orden.items() if cc == c]
        out[lado] = (sum(xs, D(0)), sum(x >= g for x in xs), sum((x for x in xs if x >= g), D(0)),
                     sum(x >= mg for x in xs), sum((x for x in xs if x >= mg), D(0)))
    return out


async def test_a_grandes_ahora_ventanas_bordes_y_pct(conn) -> None:
    await _cinta(conn, CINTA_A)
    d = await lec.grandes_ahora(conn, symbol="btc")
    json.dumps(d)
    assert d["hasta"] == lec.iso(B) and d["margen_s"] == 8 and d["fuente"].startswith("cinta")
    assert d["ultimo_dato"] == lec.iso(B + 500 * US) and d["edad_s"] == 8.0
    assert d["estado"] == {"conteos": "HECHO", "umbral": "SIN CALIBRAR"}
    assert d["umbrales"]["perp"]["grande"] == {
        "usd": "1482910", "escalon": 41, "desde": "2026-12-11T00:00:00.000Z", "hasta": None, "origen": "arranque",
        "dias": 0, "calibrada": False, "estado": "SIN CALIBRAR"}
    assert d["umbrales"]["spot"]["muy_grande"]["usd"] == "741455"
    assert [v["minutos"] for v in d["ventanas"]] == [1, 3, 5, 15, 60]
    for v in d["ventanas"]:
        assert v["hasta"] == lec.iso(B) and v["desde"] == lec.iso(B - v["minutos"] * MIN)
        for tipo in ("perp", "spot"):
            ref = _referencia(CINTA_A, v["minutos"], tipo)
            total = ref["compra"][0] + ref["venta"][0]
            assert v[tipo]["volumen_usd"] == {"compra": lec.texto(ref["compra"][0]), "venta": lec.texto(ref["venta"][0]),
                                              "total": lec.texto(total)}
            for nivel, (i, j) in (("grande", (1, 2)), ("muy_grande", (3, 4))):
                blo = v[tipo][nivel]
                assert blo["estado"] == "HECHO"
                for lado in ("compra", "venta"):
                    assert (blo[lado]["n"], blo[lado]["usd"]) == (ref[lado][i], lec.texto(ref[lado][j]))
                    assert blo[lado]["pct_volumen"] == lec._redondea(ref[lado][j] * 100 / total, lec.PCT)
                assert blo["total"]["n"] == ref["compra"][i] + ref["venta"][i]
    # a mano, lo que el Python de referencia tambien podria tener mal
    ventanas = {v["minutos"]: v for v in d["ventanas"]}
    p5, p15, p60 = (ventanas[m]["perp"]["grande"] for m in (5, 15, 60))
    assert (p5["compra"]["n"], p5["compra"]["usd"]) == (1, "1500000")  # los dos trozos del mismo ms
    assert (p5["venta"]["n"], p5["venta"]["usd"]) == (3, "12100000")  # 9M + 1,6M (primer ms) + 1,5M (ms de hasta)
    assert (p15["compra"]["n"], p15["compra"]["usd"]) == (3, "4990000")  # + el borde de 5 y el primer ms de 15
    assert (p60["venta"]["n"], p60["venta"]["usd"]) == (5, "15800000")  # + el borde de 15 y el primer ms de 60
    assert p60["compra"]["n"] == 3  # ni el borde de 60, ni el de antes, ni el posterior a hasta
    assert ventanas[5]["perp"]["muy_grande"]["venta"]["n"] == 1
    s5, s15 = ventanas[5]["spot"]["grande"], ventanas[15]["spot"]["grande"]
    assert (s5["compra"]["n"], s5["venta"]["n"], s5["venta"]["usd"]) == (1, 1, "140000")  # okx_spot: 70k + 70k
    assert (s15["venta"]["n"], ventanas[15]["spot"]["muy_grande"]["venta"]["n"]) == (2, 1)
    assert s5["compra"]["pct_volumen"] == "36.8421"  # 140k / (140k + 100k + 140k)


async def test_a_ventanas_cortas_contra_referencia(conn) -> None:
    filas = [(AHORA - timedelta(seconds=s), "binance_usdm", usd, True)
             for s, usd in ((30, 2_000_000), (120, 3_000_000), (240, 4_000_000))]
    await _cinta(conn, filas)
    d = await lec.grandes_ahora(conn, symbol="BTC")
    ventanas = {v["minutos"]: v["perp"]["grande"]["total"] for v in d["ventanas"]}
    for m, n in ((1, 1), (3, 2), (5, 3)):
        _, cuenta, usd, _, _ = _referencia(filas, m, "perp")["compra"]
        assert ventanas[m]["n"] == cuenta == n
        assert ventanas[m]["usd"] == str(usd)


async def test_a_sin_cinta_falta_dato_y_edad_nula(conn) -> None:
    """CAP9-N12: eran ceros y HECHO. Sin una sola operacion de la moneda no se estaba escuchando, y no saber no es 0."""
    await _cinta(conn, CINTA_A)  # cinta de BTC; ETH no tiene
    d = await lec.grandes_ahora(conn, symbol="ETH")
    assert d["ultimo_dato"] is None and d["edad_s"] is None
    for v in d["ventanas"]:
        for tipo in ("perp", "spot"):
            assert v[tipo]["volumen_usd"] == {"compra": None, "venta": None, "total": None}
            for nivel in ("grande", "muy_grande"):
                assert v[tipo][nivel]["estado"] == "FALTA DATO" and "total" not in v[tipo][nivel]


async def test_a_sin_umbral_falta_dato(conn) -> None:
    await conn.execute("DELETE FROM orderflow_umbral WHERE symbol = 'BTC' AND tipo = 'spot'")
    await _cinta(conn, CINTA_A)
    d = await lec.grandes_ahora(conn, symbol="BTC")
    assert d["umbrales"]["spot"] == {"grande": None, "muy_grande": None}
    assert d["ventanas"][0]["spot"]["grande"]["estado"] == "FALTA DATO"
    assert d["ventanas"][0]["perp"]["grande"]["estado"] == "HECHO"


# --------------------------------------------------------------------------------------------- (b) C2
LUNES = datetime(2026, 12, 14, tzinfo=UTC)


async def test_b_zona_juzga_cada_orden_con_el_u_de_su_momento(conn) -> None:
    # el semanal releva al arranque de BTC perp grande el lunes 12-14: escalon 40 = 1048576 USD, calibrado
    await conn.execute("UPDATE orderflow_umbral SET hasta = $1 WHERE symbol = 'BTC' AND tipo = 'perp' "
                       "AND nivel = 'grande'", LUNES)
    await conn.execute("""INSERT INTO orderflow_umbral(symbol, tipo, nivel, usd, escalon, desde, origen, dias, calibrada, creada)
                          VALUES ('BTC', 'perp', 'grande', 1048576, 40, $1, 'semanal', 7, true, $1)""", LUNES)
    primera = datetime(2026, 12, 12, tzinfo=UTC)
    hueco, perdida = datetime(2026, 12, 13, 5, tzinfo=UTC), datetime(2026, 12, 13, 6, tzinfo=UTC)
    horas = [primera + k * HORA for k in range(72) if primera + k * HORA != hueco]
    await _marcas(conn, horas, perdidas=(perdida,))
    await _ordenes(conn, [
        (LUNES - 14 * HORA, "binance_usdm", 1_200_000, True, "90005.5"),  # con el U de arranque (1482910): fuera
        (LUNES + 10 * HORA, "binance_usdm", 1_200_000, True, "90005.5"),  # con el semanal (1048576): dentro
        (LUNES + 11 * HORA, "okx_swap", 1_048_576, False, "90012"),  # justo en el U semanal: dentro
        (LUNES - HORA - MS, "bybit_linear", 1_482_909, False, "90012"),  # un dolar por debajo del de arranque: fuera
        (LUNES - 14 * HORA, "coinbase_spot", 200_000, False, "90100.25"),  # spot >= 131072: dentro
        (LUNES + 2 * HORA, "binance_spot", 100_000, True, "90100.25"),  # spot por debajo: fuera
        (datetime(2026, 12, 15, 1, tzinfo=UTC), "binance_usdm", 9_000_000, True, "90000"),  # fuera del rango
    ])
    d = await lec.grandes_zona(conn, symbol="BTC", desde="2026-12-11T00:00:00Z", hasta="2026-12-15T00:00:00Z",
                               paso="10")
    json.dumps(d)
    assert [{k: n[k] for k in ("nivel", "compra", "venta")} for n in d["niveles"]] == [
        {"nivel": "90000", "compra": {"n": 1, "usd": "1200000"}, "venta": {"n": 0, "usd": "0"}},
        {"nivel": "90010", "compra": {"n": 0, "usd": "0"}, "venta": {"n": 1, "usd": "1048576"}},
        {"nivel": "90100", "compra": {"n": 0, "usd": "0"}, "venta": {"n": 1, "usd": "200000"}}]
    assert d["dato_desde"] == lec.iso(primera)
    assert d["falta_dato"][0]["desde"] == "2026-12-11T00:00:00.000Z" and d["falta_dato"][0]["hasta"] == lec.iso(primera)
    assert d["falta_dato"][0]["estado"] == "FALTA DATO" and len(d["falta_dato"]) == 1
    assert d["horas_sin_dato"] == [{"hora": lec.iso(hueco), "motivo": "sin marca"},
                                   {"hora": lec.iso(perdida), "motivo": "perdida"}]
    assert d["estado"] == {"conteos": "HECHO", "umbral": "SIN CALIBRAR"}
    perp = [u for u in d["umbrales"] if u["tipo"] == "perp"]
    assert [(u["origen"], u["usd"], u["estado"]) for u in perp] == [("arranque", "1482910", "SIN CALIBRAR"),
                                                                     ("semanal", "1048576", "CALIBRADA")]
    assert d["ultima_hora"] == lec.iso(primera + 71 * HORA) and d["paso"] == "10" and d["paso_base"] == "1"
    # el rango que empieza con dato: sin FALTA DATO
    d2 = await lec.grandes_zona(conn, symbol="BTC", desde="2026-12-14T00:00:00Z", hasta="2026-12-15T00:00:00Z",
                                paso=None)
    assert d2["falta_dato"] == [] and d2["horas_sin_dato"] == []
    assert [u["origen"] for u in d2["umbrales"] if u["tipo"] == "perp"] == ["semanal"]  # el de arranque ya cerro
    assert d2["estado"]["umbral"] == "SIN CALIBRAR"  # el de spot sigue siendo el de arranque
    assert [n["nivel"] for n in d2["niveles"]] == ["90005", "90012"]  # paso base 1


async def test_b_zona_por_tipo_y_lado(conn) -> None:
    await _marcas(conn, [LUNES])
    await _ordenes(conn, [
        (LUNES, "binance_usdm", 2_000_000, True, "90001"),
        (LUNES, "okx_swap", 3_000_000, False, "90002"),
        (LUNES, "coinbase_spot", 200_000, True, "90003"),
        (LUNES, "binance_spot", 150_000, True, "90004"),
        (LUNES, "bybit_spot", 250_000, False, "90005"),
        (LUNES, "okx_spot", 180_000, False, "90010"),
    ])
    d = await lec.grandes_zona(conn, symbol="BTC", desde=lec.iso(LUNES), hasta=lec.iso(LUNES + HORA), paso="10")
    assert d["que"] == "ordenes grandes ejecutadas por nivel de precio, compra y venta por separado"
    regla = d["regla_desglose"]
    assert all(v in regla for v in SPOT)
    assert all(texto in regla for texto in ("compra", "venta", "nivel", "venue", "perp + spot", "total"))
    mixto, solo_spot = d["niveles"]
    assert (mixto["nivel"], solo_spot["nivel"]) == ("90000", "90010")
    assert mixto["perp"] == {"compra": {"n": 1, "usd": "2000000"}, "venta": {"n": 1, "usd": "3000000"}}
    assert mixto["spot"] == {"compra": {"n": 2, "usd": "350000"}, "venta": {"n": 1, "usd": "250000"}}
    assert solo_spot["perp"] == {"compra": {"n": 0, "usd": "0"}, "venta": {"n": 0, "usd": "0"}}
    assert solo_spot["spot"]["venta"] == {"n": 1, "usd": "180000"}
    for nivel in d["niveles"]:
        for lado in ("compra", "venta"):
            perp, spot = nivel["perp"][lado], nivel["spot"][lado]
            assert perp["n"] + spot["n"] == nivel[lado]["n"]
            assert D(perp["usd"]) + D(spot["usd"]) == D(nivel[lado]["usd"])


async def test_b_zona_sin_marcas_todo_falta_dato(conn) -> None:
    d = await lec.grandes_zona(conn, symbol="SOL", desde="2026-12-14T00:00:00Z", hasta="2026-12-15T00:00:00Z",
                               paso=None)
    assert d["dato_desde"] is None and d["niveles"] == [] and d["horas_sin_dato"] == [] and d["edad_s"] is None
    assert [(f["desde"], f["hasta"]) for f in d["falta_dato"]] == [("2026-12-14T00:00:00.000Z",
                                                                    "2026-12-15T00:00:00.000Z")]


# --------------------------------------------------------------------------------------------- (c) C3
async def test_c_tamanos_pct_suma_100_marca_u_y_dias_sin_dato(conn) -> None:
    filas = [("binance_usdm", True, 30, 10, "40000"), ("binance_usdm", True, 41, 2, "3000000"),
             ("binance_usdm", True, 46, 1, "9000000"), ("binance_usdm", False, 35, 5, "1000000"),
             ("coinbase_spot", True, 34, 3, "400000"), ("coinbase_spot", True, 39, 1, "800000"),
             ("coinbase_spot", True, 20, 7, "7000.33")]
    for dia in (date(2026, 12, 18), date(2026, 12, 20), date(2026, 12, 10)):  # el 12-10 queda fuera de 7 dias
        await conn.executemany(
            "INSERT INTO orderflow_tamano(dia, venue, symbol, compra, escalon, n, usd) VALUES ($1,$2,'BTC',$3,$4,$5,$6)",
            [(dia, v, c, k, n, D(u)) for v, c, k, n, u in filas])
    await conn.executemany("INSERT INTO orderflow_tamano_hecha(dia, symbol, filas, perdida) VALUES ($1,'BTC',$2,$3)",
                           [(date(2026, 12, 18), 7, False), (date(2026, 12, 19), None, True),
                            (date(2026, 12, 20), 7, False), (date(2026, 12, 10), 7, False)])
    d = await lec.tamanos(conn, symbol="BTC", dias=7)
    json.dumps(d)
    assert (d["desde"], d["hasta"], d["dias_sumados"], d["estado"]) == ("2026-12-14", "2026-12-21", 2, "HECHO")
    assert d["dias_sin_dato"] == [{"dia": f"2026-12-{x}", "motivo": "sin marca"} for x in (14, 15, 16, 17)] + [
        {"dia": "2026-12-19", "motivo": "perdido"}]
    assert d["ultimo_dia"] == "2026-12-20" and d["edad_s"] == round((AHORA - datetime(2026, 12, 21, tzinfo=UTC)).total_seconds(), 3)
    grupos = defaultdict(list)
    for f in d["matriz"]:
        grupos[f["venue"], f["lado"]].append(f)
    assert set(grupos) == {("binance_usdm", "compra"), ("binance_usdm", "venta"), ("coinbase_spot", "compra")}
    for fs in grupos.values():
        assert abs(sum(D(f["pct_volumen"]) for f in fs) - 100) <= D("0.0001") * len(fs)
    por = {(f["venue"], f["escalon"]): f for f in d["matriz"]}
    assert por["binance_usdm", 41]["n"] == 4 and por["binance_usdm", 41]["usd"] == "6000000"  # dos dias
    assert por["binance_usdm", 41]["pct_volumen"] == "24.9169"  # 6M / (80k + 6M + 18M)
    assert por["binance_usdm", 41]["tipo"] == "perp" and por["binance_usdm", 41]["borde_usd"] == "1482910.4"
    assert {k: f["umbral"] for k, f in por.items() if f["umbral"]} == {
        ("binance_usdm", 41): "grande", ("binance_usdm", 46): "muy_grande",
        ("coinbase_spot", 34): "grande", ("coinbase_spot", 39): "muy_grande"}
    assert por["binance_usdm", 35]["pct_volumen"] == "100"
    assert d["umbrales"]["spot"]["grande"]["escalon"] == 34
    for malo in (0, 31):
        with pytest.raises(lec.Peticion, match="dias tiene que ir de 1 a 30"):
            await lec.tamanos(conn, symbol="BTC", dias=malo)


# --------------------------------------------------------------------------------------------- (d) C4
async def test_d_grandes_spot_solo_spot_y_sin_ceros_inventados(conn) -> None:
    h = [datetime(2026, 12, 21, x, tzinfo=UTC) for x in range(6, 10)]  # 06..09: horas=4 desde AHORA (10:30)
    await _marcas(conn, [h[0], h[2], h[3]], perdidas=(h[2],))
    await _marcas(conn, [datetime(2026, 12, 19, tzinfo=UTC) + k * HORA for k in range(24)])  # un dia entero
    await _ordenes(conn, [
        (h[0] + 10 * MIN, "binance_spot", 200_000, True, "90000"), (h[0] + 20 * MIN, "coinbase_spot", 150_000, False,
                                                                     "90000"),
        (h[0] + 21 * MIN, "coinbase_spot", 131_072, False, "90000"),  # justo en U
        (h[0] + 30 * MIN, "okx_spot", 100_000, True, "90000"),  # por debajo de U spot
        (h[0] + 40 * MIN, "binance_usdm", 5_000_000, True, "90000"),  # perp: no sale
        (h[1] + 5 * MIN, "binance_spot", 900_000, True, "90000"),  # hora sin marca: no sale
        (h[3] + 15 * MIN, "bybit_spot", 1_000_000, False, "90000"),
    ])
    d = await lec.grandes_spot(conn, symbol="BTC", horas=4)
    json.dumps(d)
    assert (d["desde"], d["hasta"]) == (lec.iso(h[0]), lec.iso(h[3] + HORA))
    assert set(d["venues"]) == SPOT and len(d["venues"]) == 4
    assert [f["hora"] for f in d["filas"]] == [lec.iso(h[0]), lec.iso(h[3])]
    assert d["horas_sin_dato"] == [{"hora": lec.iso(h[1]), "motivo": "sin marca"},
                                   {"hora": lec.iso(h[2]), "motivo": "perdida"}]
    for f in d["filas"]:
        assert {v["venue"] for v in f["venues"]} == SPOT
    h0 = {v["venue"]: v for v in d["filas"][0]["venues"]}
    assert h0["binance_spot"]["compra"] == {"n": 1, "usd": "200000"}
    assert h0["coinbase_spot"]["venta"] == {"n": 2, "usd": "281072"}
    assert h0["okx_spot"]["compra"] == {"n": 0, "usd": "0"}  # hora con marca: el 0 es de verdad
    h3 = {v["venue"]: v for v in d["filas"][1]["venues"]}
    assert h3["bybit_spot"]["venta"] == {"n": 1, "usd": "1000000"}
    assert d["etiqueta_fuerte"]["estado"] == "SIN CALIBRAR" and d["etiqueta_fuerte"]["n_dias"] == 1
    assert d["ultima_hora"] == lec.iso(h[3]) and d["edad_s"] == round((AHORA - h[3] - HORA).total_seconds(), 3)
    assert d["estado"] == {"conteos": "HECHO", "umbral": "SIN CALIBRAR"}
    assert [u["usd"] for u in d["umbrales"]] == ["131072"]


# --------------------------------------------------------------------------------------------- (e) rutas
async def test_e_las_cuatro_rutas_dicen_422(conn, monkeypatch) -> None:
    monkeypatch.setattr(api.app.state, "pool", _Pool(conn), raising=False)
    desde, hasta = "2026-12-14T00:00:00Z", "2026-12-15T00:00:00Z"
    ok = [await rutas_orderflow.orderflow_grandes_ahora(_Peticion(symbol="BTC"), symbol="BTC"),
          await rutas_orderflow.orderflow_grandes_zona(_Peticion(symbol="BTC", desde=desde, hasta=hasta), symbol="BTC",
                                           desde=desde, hasta=hasta),
          await rutas_orderflow.orderflow_tamanos(_Peticion(symbol="BTC"), symbol="BTC"),
          await rutas_orderflow.orderflow_grandes_spot(_Peticion(symbol="BTC"), symbol="BTC")]
    for r in ok:
        json.dumps(r)
        assert r["as_of"].endswith("Z")
    assert ok[2]["dias"] == 7 and ok[3]["horas"] == 24
    malos = [
        (rutas_orderflow.orderflow_grandes_ahora, {"symbol": "BTC"}, {"hora": "1"}, "no reconocidos"),
        (rutas_orderflow.orderflow_grandes_ahora, {"symbol": "XRP"}, {}, "symbol"),
        (rutas_orderflow.orderflow_grandes_zona, {"symbol": "BTC", "desde": desde, "hasta": hasta}, {"venues": "okx_spot"}, ""),
        (rutas_orderflow.orderflow_grandes_zona, {"symbol": "BTC", "desde": "2026-11-13T00:00:00Z", "hasta": hasta}, {}, "31"),
        (rutas_orderflow.orderflow_grandes_zona, {"symbol": "BTC", "desde": "2026-12-14T00:30:00Z", "hasta": hasta}, {}, "borde"),
        (rutas_orderflow.orderflow_grandes_zona, {"symbol": "BTC", "desde": desde, "hasta": hasta, "paso": "0.5"}, {}, "paso"),
        (rutas_orderflow.orderflow_grandes_zona, {"symbol": "BTC", "desde": None, "hasta": hasta}, {}, "falta desde"),
        (rutas_orderflow.orderflow_tamanos, {"symbol": "BTC", "dias": 31}, {}, "1 a 30"),
        (rutas_orderflow.orderflow_tamanos, {"symbol": "BTC", "dias": 0}, {}, "1 a 30"),
        (rutas_orderflow.orderflow_tamanos, {"symbol": "BTC"}, {"desde": desde}, ""),
        (rutas_orderflow.orderflow_grandes_spot, {"symbol": "BTC", "horas": 169}, {}, "1 a 168"),
        (rutas_orderflow.orderflow_grandes_spot, {"symbol": "BTC", "horas": 0}, {}, "1 a 168"),
        (rutas_orderflow.orderflow_grandes_spot, {"symbol": "BTC"}, {"limit": "5"}, ""),
    ]
    for ruta, kw, extra, motivo in malos:
        q = {k: str(v) for k, v in kw.items() if v is not None}
        with pytest.raises(HTTPException) as exc:
            await ruta(_Peticion(**q, **extra), **kw)
        assert exc.value.status_code == 422, (ruta.__name__, kw, extra)
        assert motivo in str(exc.value.detail), (ruta.__name__, exc.value.detail)
