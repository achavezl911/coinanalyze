"""T41 PR-3b · la capa «ordenes grandes» del footprint (app/orderflow_lectura.py grandes_capa) y su ruta
/api/orderflow/grandes-capa.

(a) celdas desde orderflow_orden: precio_medio en los bordes de nivel y de vela, el U semanal que releva al de arranque a
    mitad del rango, perp y spot con su U, muy grande aparte; contra una referencia en Python.
(b) la parte de la cinta: horas sin marca agrupadas desde la cinta (microsegundos del mismo milisegundo) dan las mismas
    celdas que cuando el escritor (SUMA_ORDEN_SQL) las suma a orderflow_orden; la frontera entre fuentes no duplica ni
    pierde la orden del milisegundo del borde; lo posterior a ahora - margen es FALTA DATO.
(c) paso=auto y paso fijo dan el paso del footprint para el mismo rango; FALTA DATO por tramo; los 422.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal, localcontext

import asyncpg
import pytest
from fastapi import HTTPException

from app import api
from app import orderflow as of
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
AHORA = datetime(2026, 12, 21, 10, 30, 8, 500, tzinfo=UTC)  # cerrado = ahora - 8 s = 10:30:00.000
CERRADO = datetime(2026, 12, 21, 10, 30, tzinfo=UTC)
LUNES = datetime(2026, 12, 14, tzinfo=UTC)
SPOT = {"binance_spot", "okx_spot", "bybit_spot", "coinbase_spot"}
# El U de arranque de BTC (sql/schema.sql) y el semanal que lo releva el lunes en (a)
U_PERP, U_PERP_MG, U_SPOT, U_SPOT_MG, U_SEMANAL = D(1482910), D(8388608), D(131072), D(741455), D(1048576)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn(monkeypatch):
    schema = f"capa_{uuid.uuid4().hex}"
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


async def _ordenes(conn, filas, symbol: str = "BTC") -> None:
    """filas: (ts, venue, usd, compra, precio_medio)."""
    await conn.executemany(
        """INSERT INTO orderflow_orden(ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo,
                                       suelo_usd) VALUES ($1,$2,$3,$4,$5,$6,$7,1,$8,$1,1)""",
        [(ts, v, symbol, c, "spot" if v in SPOT else "perp", D(u), D(u) / D(p), D(p)) for ts, v, u, c, p in filas])


async def _marcas(conn, horas, perdidas=(), symbol: str = "BTC") -> None:
    await conn.executemany(
        "INSERT INTO orderflow_orden_hecha(ts, symbol, filas, perdida) VALUES ($1, $2, $3, $4)",
        [(h, symbol, None if h in perdidas else 0, h in perdidas) for h in horas])


async def _cinta(conn, filas, symbol: str = "BTC") -> None:
    """filas: (ts, venue, usd, compra, precio); base = usd / precio."""
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        [(ts, v, symbol, D(p), D(u) / D(p), D(u), c, f"i{k}") for k, (ts, v, u, c, p) in enumerate(filas)])


async def _suma_y_marca(conn, hora: datetime, symbol: str = "BTC") -> None:
    """Lo que hace el escritor (app/orderflow.py suma_ordenes) con una hora, con suelo 1 USD para todos los venues."""
    vs = list(of.VENUES_CELDA)
    filas = int((await conn.execute(of.SUMA_ORDEN_SQL, symbol, hora, vs, [of.tipo_venue(v) for v in vs],
                                    [D(1)] * len(vs))).split()[-1])
    await conn.execute(of.MARCA_ORDEN_SQL, symbol, hora, filas)


def _u(ts: datetime, tipo: str, nivel: str, semanal: bool) -> Decimal:
    if tipo == "spot":
        return U_SPOT if nivel == "grande" else U_SPOT_MG
    if nivel == "muy_grande":
        return U_PERP_MG
    return U_SEMANAL if semanal and ts >= LUNES else U_PERP


def _referencia(ordenes, a: datetime, minutos: int, paso: Decimal, semanal: bool = False) -> dict:
    """{vela iso: [niveles]} como la ruta, desde (ms, venue, usd, compra, precio_medio) en Python."""
    marco = timedelta(minutes=minutos)
    celdas: dict = {}
    for ts, v, usd, compra, pm in ordenes:
        t = "spot" if v in SPOT else "perp"
        if usd < _u(ts, t, "grande", semanal):
            continue
        vela = a + (ts - a) // marco * marco
        n = (pm / paso).to_integral_value(ROUND_FLOOR) * paso
        lado = celdas.setdefault((vela, n), {True: [0, D(0), 0, D(0)], False: [0, D(0), 0, D(0)]})[compra]
        lado[0] += 1
        lado[1] += usd
        if usd >= _u(ts, t, "muy_grande", semanal):
            lado[2] += 1
            lado[3] += usd
    salida: dict = {}
    for (vela, n), lados in sorted(celdas.items()):
        salida.setdefault(lec.iso(vela), []).append({"nivel": lec.texto(n), **{
            lado: {"n": x[0], "usd": lec.texto(x[1]), "muy_grande": {"n": x[2], "usd": lec.texto(x[3])}}
            for lado, x in (("compra", lados[True]), ("venta", lados[False]))}})
    return salida


def _por_vela(d: dict) -> dict:
    return {v["ts"]: v["niveles"] for v in d["velas"] if v["niveles"]}


# --------------------------------------------------------------------------------------------- (a) orderflow_orden
ORDENES_A = [
    (LUNES - HORA, "binance_usdm", 1_200_000, True, "90000"),  # con el U de arranque: fuera
    (LUNES - 15 * MIN - MS, "binance_usdm", 1_500_000, False, "89999.99"),  # ultimo ms de la vela 23:30, nivel 89990
    (LUNES - 15 * MIN, "bybit_linear", 9_000_000, True, "90000"),  # primer ms de 23:45, borde de nivel; muy grande
    (LUNES - MS, "okx_swap", 1_200_000, True, "90010"),  # aun con el de arranque: fuera
    (LUNES, "binance_usdm", 1_200_000, True, "90009.999"),  # ya con el semanal: dentro, nivel 90000
    (LUNES + 20 * MIN, "okx_swap", 1_048_576, False, "90010"),  # justo en el U semanal
    (LUNES + 20 * MIN + MS, "coinbase_spot", 200_000, True, "90010"),  # spot grande, no muy grande
    (LUNES + 21 * MIN, "binance_spot", 800_000, True, "90019.99"),  # spot muy grande, misma celda
    (LUNES + 30 * MIN, "binance_spot", 100_000, False, "90000"),  # spot por debajo de U
    (LUNES + 40 * MIN, "deribit_perp", 8_388_608, False, "90000"),  # justo en el U muy grande perp
    (LUNES + HORA, "binance_usdm", 9_000_000, True, "90000"),  # hasta: fuera del rango
    (LUNES - HORA - MS, "binance_usdm", 9_000_000, True, "90000"),  # antes de desde: fuera
]


async def _semanal(conn) -> None:
    await conn.execute("UPDATE orderflow_umbral SET hasta = $1 WHERE symbol = 'BTC' AND tipo = 'perp' "
                       "AND nivel = 'grande'", LUNES)
    await conn.execute("""INSERT INTO orderflow_umbral(symbol, tipo, nivel, usd, escalon, desde, origen, dias, calibrada, creada)
                          VALUES ('BTC', 'perp', 'grande', 1048576, 40, $1, 'semanal', 7, true, $1)""", LUNES)


async def test_a_celdas_de_orderflow_orden_con_el_u_de_su_momento(conn) -> None:
    await _semanal(conn)
    await _marcas(conn, [LUNES + k * HORA for k in range(-2, 2)])
    await _ordenes(conn, ORDENES_A)
    a, b = LUNES - HORA, LUNES + HORA
    d = await lec.grandes_capa(conn, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(b), marco="15m", paso="10",
                               venues=None)
    json.dumps(d)
    filas = [(ts, v, D(u), c, D(p)) for ts, v, u, c, p in ORDENES_A if a <= ts < b]
    ref = _referencia(filas, a, 15, D(10), semanal=True)
    assert _por_vela(d) == ref
    # a mano, lo que la referencia podria tener mal tambien
    assert ref == {
        "2026-12-13T23:30:00.000Z": [{"nivel": "89990", "compra": {"n": 0, "usd": "0", "muy_grande": {"n": 0, "usd": "0"}},
                                      "venta": {"n": 1, "usd": "1500000", "muy_grande": {"n": 0, "usd": "0"}}}],
        "2026-12-13T23:45:00.000Z": [{"nivel": "90000", "compra": {"n": 1, "usd": "9000000",
                                                                   "muy_grande": {"n": 1, "usd": "9000000"}},
                                      "venta": {"n": 0, "usd": "0", "muy_grande": {"n": 0, "usd": "0"}}}],
        "2026-12-14T00:00:00.000Z": [{"nivel": "90000", "compra": {"n": 1, "usd": "1200000",
                                                                   "muy_grande": {"n": 0, "usd": "0"}},
                                      "venta": {"n": 0, "usd": "0", "muy_grande": {"n": 0, "usd": "0"}}}],
        "2026-12-14T00:15:00.000Z": [{"nivel": "90010", "compra": {"n": 2, "usd": "1000000",
                                                                   "muy_grande": {"n": 1, "usd": "800000"}},
                                      "venta": {"n": 1, "usd": "1048576", "muy_grande": {"n": 0, "usd": "0"}}}],
        "2026-12-14T00:30:00.000Z": [{"nivel": "90000", "compra": {"n": 0, "usd": "0", "muy_grande": {"n": 0, "usd": "0"}},
                                      "venta": {"n": 1, "usd": "8388608", "muy_grande": {"n": 1, "usd": "8388608"}}}],
    }
    assert [v["ts"] for v in d["velas"]] == [lec.iso(a + k * 15 * MIN) for k in range(8)]
    assert {v["estado"] for v in d["velas"]} == {"HECHO"} and d["tramos_sin_dato"] == []
    assert d["fuentes"] == [{"desde": lec.iso(a), "hasta": lec.iso(b), "fuente": "orderflow_orden"}]
    assert (d["paso"], d["paso_base"], d["marco"], d["celdas"]) == ("10", "1", "15m", 5)
    assert d["ultimo_dato"] == lec.iso(b) and d["edad_s"] == round((AHORA - b).total_seconds(), 3)
    assert d["estado"] == {"conteos": "HECHO", "umbral": "SIN CALIBRAR"}
    assert [(u["tipo"], u["nivel"], u["origen"], u["usd"]) for u in d["umbrales"]] == [
        ("perp", "grande", "arranque", "1482910"), ("perp", "grande", "semanal", "1048576"),
        ("perp", "muy_grande", "arranque", "8388608"), ("spot", "grande", "arranque", "131072"),
        ("spot", "muy_grande", "arranque", "741455")]
    assert "precio medio" in d["regla"] and d["venues"] == list(lec.MERCADOS)
    # solo spot: cada tipo con su U, las perp no entran
    s = await lec.grandes_capa(conn, symbol="BTC", desde=lec.iso(a), hasta=lec.iso(b), marco="15m", paso="10",
                               venues="coinbase_spot,binance_spot")
    assert _por_vela(s) == _referencia([f for f in filas if f[1] in SPOT], a, 15, D(10))
    assert [u["tipo"] for u in s["umbrales"]] == ["spot", "spot"]


# --------------------------------------------------------------------------------------------- (b) la cinta
H = datetime(2026, 12, 21, 9, tzinfo=UTC)
CINTA_B = [
    # (ts, venue, usd, compra, precio)
    (H - HORA, "binance_usdm", 800_000, True, "90003"), (H - HORA + 700 * US, "binance_usdm", 800_000, True, "90021"),
    (H - MS + 300 * US, "bybit_linear", 1_500_000, False, "90011"),  # el ultimo ms de la hora con marca
    (H, "okx_swap", 900_000, True, "90031"), (H + 999 * US, "okx_swap", 900_000, True, "90053"),  # el ms del borde
    (H + 400 * US, "binance_spot", 150_000, True, "90002"),  # mismo ms, otro venue: otra orden
    (H + 10 * MIN, "binance_usdm", 1_000_000, True, "90100"),  # dos ms distintos: ninguno llega
    (H + 10 * MIN + MS, "binance_usdm", 1_000_000, True, "90100"),
    (H + 20 * MIN + 1 * US, "bitget_usdt", 400_000, False, "90205"),  # tres trozos de un ms: solo juntos
    (H + 20 * MIN + 2 * US, "bitget_usdt", 400_000, False, "90215"),
    (H + 20 * MIN + 3 * US, "bitget_usdt", 800_000, False, "90225"),
    (H + HORA - MS + 5 * US, "deribit_perp", 9_000_000, False, "89995"),  # muy grande, ultimo ms de la hora
    (H + HORA, "binance_usdm", 1_500_000, True, "90103"),  # la hora abierta
    (CERRADO - MS + 999 * US, "binance_usdm", 2_000_000, False, "90107"),  # el ultimo ms antes de ahora - margen
    (CERRADO + 100 * US, "binance_usdm", 3_000_000, True, "90107"),  # el ms de ahora - margen: aun no
]


def _ordenes_de_cinta(filas, hasta: datetime):
    """(ms, venue, usd, compra, precio_medio) agrupando la cinta por (venue, ms, lado), en Python."""
    grupos: dict = {}
    for ts, v, u, c, p in filas:
        ms = ts.replace(microsecond=ts.microsecond // 1000 * 1000)
        if ms >= hasta:
            continue
        g = grupos.setdefault((ms, v, c), [D(0), D(0)])
        g[0] += D(u)
        g[1] += D(u) / D(p)
    with localcontext() as ctx:
        ctx.prec = 60
        return [(ms, v, usd, c, usd / base) for (ms, v, c), (usd, base) in grupos.items()]


async def test_b_la_cinta_da_las_celdas_de_orderflow_orden_y_la_frontera_no_duplica(conn) -> None:
    await _cinta(conn, CINTA_B)
    await _suma_y_marca(conn, H - HORA)  # la hora 08: con marca; 09 y 10 sin marca, en la cinta
    a, b = H - HORA, H + 2 * HORA
    q = {"symbol": "BTC", "desde": lec.iso(a), "hasta": lec.iso(b), "marco": "5m", "paso": "10", "venues": None}
    d1 = await lec.grandes_capa(conn, **q)
    json.dumps(d1)
    assert d1["fuentes"] == [{"desde": lec.iso(a), "hasta": lec.iso(H), "fuente": "orderflow_orden"},
                             {"desde": lec.iso(H), "hasta": lec.iso(CERRADO), "fuente": "cinta"}]
    assert d1["tramos_sin_dato"] == [{"desde": lec.iso(CERRADO), "hasta": lec.iso(b), "estado": "FALTA DATO",
                                      "motivo": lec.EN_CURSO}]
    assert [v["estado"] for v in d1["velas"]] == ["HECHO"] * 30 + ["FALTA DATO"] * 6
    ref = _referencia(_ordenes_de_cinta(CINTA_B, CERRADO), a, 5, D(10))
    assert _por_vela(d1) == ref
    # la orden del ms del borde (09:00:00.000) y la del ultimo ms de la hora con marca, una vez cada una
    assert ref["2026-12-21T08:55:00.000Z"][0]["venta"]["n"] == 1 and ref["2026-12-21T09:00:00.000Z"] == [
        {"nivel": "90040", "compra": {"n": 1, "usd": "1800000", "muy_grande": {"n": 0, "usd": "0"}},
         "venta": {"n": 0, "usd": "0", "muy_grande": {"n": 0, "usd": "0"}}},
        {"nivel": "90000", "compra": {"n": 1, "usd": "150000", "muy_grande": {"n": 0, "usd": "0"}},
         "venta": {"n": 0, "usd": "0", "muy_grande": {"n": 0, "usd": "0"}}}][::-1]
    assert sum(n[lado]["n"] for v in d1["velas"] for n in v["niveles"] for lado in ("compra", "venta")) == 8
    ultimo = CINTA_B[-2][0]
    assert d1["ultimo_dato"] == lec.iso(ultimo) and d1["edad_s"] == round((AHORA - ultimo).total_seconds(), 3)
    # el escritor suma la hora 09: mismas celdas, ahora de orderflow_orden
    await _suma_y_marca(conn, H)
    d2 = await lec.grandes_capa(conn, **q)
    assert d2["fuentes"] == [{"desde": lec.iso(a), "hasta": lec.iso(H + HORA), "fuente": "orderflow_orden"},
                             {"desde": lec.iso(H + HORA), "hasta": lec.iso(CERRADO), "fuente": "cinta"}]
    assert d2["velas"] == d1["velas"]
    # y la hora 10 entera: lo de antes de ahora - margen no cambia; la orden del ms de ahora - margen ya entra
    await _suma_y_marca(conn, H + HORA)
    d3 = await lec.grandes_capa(conn, **q)
    assert d3["tramos_sin_dato"] == [] and d3["velas"][:30] == d1["velas"][:30]
    assert d3["velas"][30]["niveles"][0]["compra"]["usd"] == "3000000" and d1["velas"][30]["niveles"] == []


async def test_b_sin_cinta_ni_marca_todo_falta_dato(conn) -> None:
    d = await lec.grandes_capa(conn, symbol="ETH", desde="2026-12-20T00:00:00Z", hasta="2026-12-20T02:00:00Z",
                               marco="1h", paso=None, venues=None)
    assert d["fuentes"] == [] and d["velas"][0]["niveles"] == [] and d["ultimo_dato"] is None and d["edad_s"] is None
    assert d["tramos_sin_dato"] == [{"desde": "2026-12-20T00:00:00.000Z", "hasta": "2026-12-20T02:00:00.000Z",
                                     "estado": "FALTA DATO", "motivo": lec.FUERA}]
    assert {v["estado"] for v in d["velas"]} == {"FALTA DATO"} and d["dato_desde"] is None


# --------------------------------------------------------------------------------------------- (c) paso, tramos, 422
async def _celdas(conn, a: datetime, minutos: int) -> None:
    filas = []
    for k in range(minutos):
        lo = D(90000) + k * 7 % 300
        for j, n in enumerate((lo, lo + 13 * (k % 9 + 1), lo + 41 * (k % 4))):
            filas.append((a + k * MIN, "binance_usdm" if j % 2 else "okx_swap", n, D(1), D(0), n, D(0), 1, 0))
    await conn.executemany(
        """INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,compras,
                                       ventas) VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9) ON CONFLICT DO NOTHING""",
        filas)


async def test_c_velas_3m_footprint_y_capa(conn) -> None:
    borde = H + 3 * MIN
    await _celdas(conn, H, 6)
    await _marcas(conn, [H])
    await _ordenes(conn, [
        (borde - MS, "binance_usdm", 2_000_000, True, "90000"),
        (borde, "binance_usdm", 3_000_000, True, "90000"),
        (borde + MIN, "binance_usdm", 4_000_000, False, "90000"),
    ])
    q = {"symbol": "BTC", "desde": lec.iso(H), "hasta": lec.iso(H + 6 * MIN), "paso": "1", "venues": "binance_usdm"}
    fp = await lec.footprint(conn, marco="3m", unidad="usd", **q)
    capa = await lec.grandes_capa(conn, marco="3m", **q)
    minutos = await lec.grandes_capa(conn, marco="1m", **q)
    for d in (fp, capa):
        assert [v["ts"] for v in d["velas"]] == [lec.iso(H), lec.iso(borde)]
        assert (d["tope_velas"], d["tope_celdas"]) == (minutos["tope_velas"], minutos["tope_celdas"])
    assert [[n["nivel"] for n in v["niveles"]] for v in fp["velas"]] == [
        ["90013", "90033", "90053"], ["90073", "90093", "90113"]]
    assert [v["niveles"][0]["compra"]["usd"] for v in capa["velas"]] == ["2000000", "3000000"]
    for i, vela in enumerate(capa["velas"]):
        tramo = minutos["velas"][3 * i:3 * i + 3]
        for lado in ("compra", "venta"):
            for campo in ("n", "usd"):
                assert D(vela["niveles"][0][lado][campo]) == sum(
                    D(n[lado][campo]) for v in tramo for n in v["niveles"])


async def test_c_paso_auto_y_fijo_son_los_del_footprint(conn) -> None:
    a = datetime(2026, 12, 20, 6, tzinfo=UTC)
    await _celdas(conn, a, 6 * 60)
    vistos = set()
    for marco, hasta, venues in (("15m", a + 6 * HORA, None), ("1h", a + 6 * HORA, None),
                                 ("5m", a + 2 * HORA, "okx_swap"), ("1m", a + HORA, None)):
        for paso in ("auto", "50", None):
            q = {"symbol": "BTC", "desde": lec.iso(a), "hasta": lec.iso(hasta), "marco": marco, "paso": paso,
                 "venues": venues}
            f = await lec.footprint(conn, unidad=None, **q)
            c = await lec.grandes_capa(conn, **q)
            assert (c["paso"], c.get("paso_auto"), c["venues"]) == (f["paso"], f.get("paso_auto"), f["venues"])
            assert [v["ts"] for v in c["velas"]] == [v["ts"] for v in f["velas"]]
            vistos.add((paso, c["paso"]))
    assert {p for x, p in vistos if x == "auto"} - {"1"}, vistos  # el auto no sale del paso base en algun marco


async def test_c_falta_dato_por_tramo(conn) -> None:
    # el U de arranque es de 12-11 00Z: antes, FALTA DATO; 00 con marca, 01 perdida, 02 sin marca y sin cinta, 03 marca
    h0 = datetime(2026, 12, 11, tzinfo=UTC)
    await _marcas(conn, [h0, h0 + HORA, h0 + 3 * HORA], perdidas=(h0 + HORA,))
    await _ordenes(conn, [(h0 + 3 * HORA + MIN, "binance_usdm", 2_000_000, True, "90000")])
    d = await lec.grandes_capa(conn, symbol="BTC", desde="2026-12-10T22:00:00Z", hasta="2026-12-11T04:00:00Z",
                               marco="1h", paso=None, venues=None)
    assert [v["estado"] for v in d["velas"]] == ["FALTA DATO", "FALTA DATO", "HECHO", "FALTA DATO", "FALTA DATO",
                                                 "HECHO"]
    assert [(t["desde"][11:16], t["hasta"][11:16], t["motivo"]) for t in d["tramos_sin_dato"]] == [
        ("22:00", "00:00", lec.SIN_U), ("01:00", "02:00", lec.PERDIDA), ("02:00", "03:00", lec.FUERA)]
    assert {t["estado"] for t in d["tramos_sin_dato"]} == {"FALTA DATO"}
    assert [(f["desde"][11:16], f["hasta"][11:16]) for f in d["fuentes"]] == [("00:00", "01:00"), ("03:00", "04:00")]
    assert d["dato_desde"] == lec.iso(h0) and d["velas"][5]["niveles"][0]["compra"]["n"] == 1
    # un rango que no cae en hora entera parte el tramo dentro de la hora
    m = await lec.grandes_capa(conn, symbol="BTC", desde="2026-12-11T00:30:00Z", hasta="2026-12-11T01:30:00Z",
                               marco="1m", paso=None, venues=None)
    assert [(f["desde"][11:16], f["hasta"][11:16]) for f in m["fuentes"]] == [("00:30", "01:00")]
    assert [(t["desde"][11:16], t["hasta"][11:16]) for t in m["tramos_sin_dato"]] == [("01:00", "01:30")]
    assert [v["estado"] for v in m["velas"]] == ["HECHO"] * 30 + ["FALTA DATO"] * 30


async def test_c_la_ruta_y_sus_422(conn, monkeypatch) -> None:
    monkeypatch.setattr(api.app.state, "pool", _Pool(conn), raising=False)
    desde, hasta = "2026-12-14T00:00:00Z", "2026-12-15T00:00:00Z"
    ok = await rutas_orderflow.orderflow_grandes_capa(_Peticion(symbol="BTC", desde=desde, hasta=hasta, marco="15m"),
                                          symbol="BTC", desde=desde, hasta=hasta, marco="15m")
    json.dumps(ok)
    assert ok["as_of"].endswith("Z") and len(ok["velas"]) == 96 and ok["tope_celdas"] == lec.TOPE_CELDAS
    malos = [
        ({"symbol": "BTC", "desde": desde, "hasta": hasta}, {"unidad": "usd"}, "no reconocidos"),
        ({"symbol": "XRP", "desde": desde, "hasta": hasta}, {}, "symbol"),
        ({"symbol": "BTC", "desde": desde, "hasta": hasta, "marco": "2m"}, {}, "marco"),
        ({"symbol": "BTC", "desde": "2026-11-13T00:00:00Z", "hasta": hasta, "marco": "1h"}, {}, "31"),
        ({"symbol": "BTC", "desde": "2026-12-14T00:05:00Z", "hasta": hasta, "marco": "15m"}, {}, "borde"),
        ({"symbol": "BTC", "desde": "2026-12-13T00:00:00Z", "hasta": hasta, "marco": "1m"}, {}, "tope de 1500"),
        ({"symbol": "BTC", "desde": desde, "hasta": hasta, "marco": "1h", "paso": "0.5"}, {}, "paso"),
        ({"symbol": "BTC", "desde": desde, "hasta": hasta, "marco": "1h", "venues": "kraken"}, {}, "venues"),
        ({"symbol": "BTC", "desde": None, "hasta": hasta, "marco": "1h"}, {}, "falta desde"),
        ({"symbol": "BTC", "desde": hasta, "hasta": desde, "marco": "1h"}, {}, "posterior"),
    ]
    for kw, extra, motivo in malos:
        q = {k: str(v) for k, v in kw.items() if v is not None}
        with pytest.raises(HTTPException) as exc:
            await rutas_orderflow.orderflow_grandes_capa(_Peticion(**q, **extra), **kw)
        assert exc.value.status_code == 422, (kw, extra)
        assert motivo in str(exc.value.detail), exc.value.detail
    # el tope de celdas: dos celdas con un tope de una
    await _marcas(conn, [LUNES])
    await _ordenes(conn, [(LUNES + MIN, "binance_usdm", 2_000_000, True, "90000"),
                          (LUNES + MIN, "okx_swap", 2_000_000, True, "90100")])
    monkeypatch.setattr(lec, "TOPE_CELDAS", 1)
    kw = {"symbol": "BTC", "desde": desde, "hasta": hasta, "marco": "1h", "paso": "10"}
    with pytest.raises(HTTPException) as exc:
        await rutas_orderflow.orderflow_grandes_capa(_Peticion(**kw), **kw)
    assert exc.value.status_code == 422 and "mas de 1 celdas" in exc.value.detail
    kw["paso"] = "1000"  # las dos en una celda: cabe
    r = await rutas_orderflow.orderflow_grandes_capa(_Peticion(**kw), **kw)
    assert r["celdas"] == 1 and r["velas"][0]["niveles"][0]["compra"]["n"] == 2
