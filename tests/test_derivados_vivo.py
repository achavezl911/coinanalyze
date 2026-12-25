"""T30a (fase 2, PR 9) · los derivados en vivo (app/derivados.py, app/derivados_lectura.py, derivados_vivo).

(a) interpretacion con respuestas REALES grabadas desde 143 el 2026-12-14 (tests/fixtures/derivados_vivo_20261214.json,
    Bybit recortado a los campos que se leen): campos, unidades, ts y oi_usd; una respuesta rota -> Rota, no muestra.
(b) el colector contra un servidor falso (httpx.MockTransport) con reloj simulado: 60 s -> una fila cada 5 s +-1 por
    serie; valores sin cambiar -> ninguna fila; venue que deja de contestar -> viejo, luego hueco declarado que se
    alarga y se cierra al volver, sin filas repetidas; Binance con el OI caido y la prima viva -> ninguna fila.
(c) la ruta: ok, viejo y sin_dato, con Cache-Control: no-store (base de prueba).
(d) el esquema: aplicado dos veces sin error, la tabla partida por dia en las funciones de particion, filas y huecos
    por las sentencias del colector, la retencion por apply_temporal_retention.
"""

from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
from reloj_fijo import RelojFijo, calienta

from app import derivados as d

ROOT = Path(__file__).resolve().parents[1]
GRABADO = json.loads((ROOT / "tests/fixtures/derivados_vivo_20261214.json").read_text(encoding="utf-8"))
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
T0 = 1_797_220_000.0  # 2026-12-14, en la rejilla de 5 s


# --------------------------------------------------------------------------------------------- (a)
@pytest.mark.parametrize("activo", d.ACTIVOS)
def test_a_binance_grabado(activo):
    oi, prima = GRABADO["binance"][activo]["openInterest"], GRABADO["binance"][activo]["premiumIndex"]
    m = d.binance(oi, prima, activo, 1797221240.5)
    assert (m.venue, m.symbol) == ("binance_usdm", activo)
    assert m.oi_base == Decimal(oi["openInterest"]) and m.marca == Decimal(prima["markPrice"])
    assert m.indice == Decimal(prima["indexPrice"]) and m.funding_previsto == Decimal(prima["lastFundingRate"])
    assert m.funding_proximo_ms == prima["nextFundingTime"]
    assert m.ts_ms == max(oi["time"], prima["time"])  # la mas reciente de las dos horas del exchange
    assert m.oi_usd == (m.oi_base * m.marca).quantize(Decimal("0.01"))
    fila = m.fila()
    assert fila[0] == datetime.fromtimestamp(m.ts_ms / 1000, UTC) and fila[1] == datetime.fromtimestamp(1797221240.5, UTC)
    assert fila[2:4] == ("binance_usdm", activo) and fila[9] == datetime.fromtimestamp(prima["nextFundingTime"] / 1000, UTC)
    assert json.loads(m.carga())["oi_usd"] == str(m.oi_usd)


@pytest.mark.parametrize("activo", d.ACTIVOS)
def test_a_bybit_grabado(activo):
    r = GRABADO["bybit"][activo]
    t = r["result"]["list"][0]
    m = d.bybit(r, activo, 1797221240.5)
    assert (m.venue, m.symbol, m.ts_ms) == ("bybit_linear", activo, r["time"])  # la hora de la respuesta
    assert m.oi_base == Decimal(t["openInterest"]) and m.marca == Decimal(t["markPrice"])
    assert m.indice == Decimal(t["indexPrice"]) and m.funding_previsto == Decimal(t["fundingRate"])
    assert m.funding_proximo_ms == int(t["nextFundingTime"])
    # oi_usd = oi_base x marca casa con el openInterestValue del venue (al centimo de su redondeo)
    assert abs(m.oi_usd - Decimal(t["openInterestValue"])) <= Decimal("0.01")


def _rompe(x, ruta, valor):
    x = json.loads(json.dumps(x))
    y = x
    for k in ruta[:-1]:
        y = y[k]
    if valor is KeyError:
        del y[ruta[-1]]
    else:
        y[ruta[-1]] = valor
    return x


ROTAS_BINANCE = [
    ("openInterest", ("openInterest",), KeyError), ("openInterest", ("openInterest",), "abc"),
    ("openInterest", ("openInterest",), "-1"), ("openInterest", ("openInterest",), "NaN"),
    ("openInterest", ("time",), KeyError), ("openInterest", ("symbol",), "ETHUSDT"),
    ("premiumIndex", ("markPrice",), "0"), ("premiumIndex", ("markPrice",), 47000.5),
    ("premiumIndex", ("indexPrice",), "Infinity"), ("premiumIndex", ("lastFundingRate",), None),
    ("premiumIndex", ("nextFundingTime",), "manana"), ("premiumIndex", ("time",), 0),
]


@pytest.mark.parametrize(("pieza", "ruta", "valor"), ROTAS_BINANCE)
def test_a_binance_roto_no_da_muestra(pieza, ruta, valor):
    b = GRABADO["binance"]["BTC"]
    partes = {k: (_rompe(b[k], ruta, valor) if k == pieza else b[k]) for k in ("openInterest", "premiumIndex")}
    with pytest.raises(d.Rota):
        d.binance(partes["openInterest"], partes["premiumIndex"], "BTC", 1.0)


ROTAS_BYBIT = [
    (("retCode",), 10006), (("time",), KeyError), (("result", "list"), []), (("result", "list"), None),
    (("result", "list", 0, "symbol"), "ETHUSDT"), (("result", "list", 0, "openInterest"), ""),
    (("result", "list", 0, "markPrice"), "-5"), (("result", "list", 0, "fundingRate"), KeyError),
    (("result", "list", 0, "nextFundingTime"), "-1"), (("result",), "x"),
]


@pytest.mark.parametrize(("ruta", "valor"), ROTAS_BYBIT)
def test_a_bybit_roto_no_da_muestra(ruta, valor):
    with pytest.raises(d.Rota):
        d.bybit(_rompe(GRABADO["bybit"]["BTC"], ruta, valor), "BTC", 1.0)
    with pytest.raises(d.Rota):
        d.bybit([], "BTC", 1.0)


# --------------------------------------------------------------------------------------------- (b)
class Servidor:
    """Los dos venues, con el reloj del test: los valores cambian cada segundo salvo `congelado`; `caido` es el
    conjunto de rutas que no contestan (ConnectError) y `roto` el de las que dan JSON roto."""

    def __init__(self) -> None:
        self.ahora = T0
        self.congelado = False
        self.caido: set[str] = set()
        self.roto: set[str] = set()
        self.pedidas = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.pedidas += 1
        ruta = req.url.path
        if ruta in self.caido or req.url.host in self.caido:
            raise httpx.ConnectError("caido", request=req)
        if ruta in self.roto:
            return httpx.Response(200, content=b"{roto", request=req)
        par = req.url.params["symbol"]
        activo = par.removesuffix("USDT")
        base = GRABADO["binance"][activo]["premiumIndex"]
        k = 0 if self.congelado else int(self.ahora - T0)
        ms = int(self.ahora * 1000)
        marca = Decimal(base["markPrice"]) + k
        if ruta == "/fapi/v1/openInterest":
            return httpx.Response(200, json={"symbol": par, "openInterest": str(1000 + k), "time": ms - 500})
        if ruta == "/fapi/v1/premiumIndex":
            return httpx.Response(200, json={**base, "markPrice": str(marca), "time": ms})
        t = {**GRABADO["bybit"][activo]["result"]["list"][0], "markPrice": str(marca), "openInterest": str(2000 + k)}
        return httpx.Response(200, json={"retCode": 0, "retMsg": "OK", "result": {"category": "linear", "list": [t]},
                                         "time": ms})


@pytest.fixture
async def banco():
    srv = Servidor()
    async with httpx.AsyncClient(transport=httpx.MockTransport(srv)) as cliente:
        yield srv, d.Colector(cliente, T0)


async def simula(srv: Servidor, col: d.Colector, desde: int, hasta: int, cada: dict | None = None) -> None:
    """Segundos [desde, hasta) desde T0: Binance cada 2 s, Bybit cada 5 s y el corte a mitad del cubo de 5 s. `cada`
    se llama en cada segundo con el reloj del test (para cambiar el servidor a mitad)."""
    for s in range(desde, hasta):
        srv.ahora = T0 + s
        if cada and s in cada:
            cada[s]()
        if s % 2 == 0:
            await col.sondea("binance_usdm", reloj=lambda: srv.ahora)
        if s % 5 == 0:
            await col.sondea("bybit_linear", reloj=lambda: srv.ahora)
        if s % 5 == 2:
            col.corte(srv.ahora + 0.5)


def filas_de(col: d.Colector, venue: str, activo: str) -> list[tuple]:
    return [f for f in col.filas if f[2:4] == (venue, activo)]


def sin_repetidas(filas: list[tuple]) -> None:
    assert len({f[0] for f in filas}) == len(filas), "dos filas con la misma ts"
    for a, b in zip(filas, filas[1:], strict=False):
        assert b[0] > a[0] and (b[4], b[6], b[7], b[8], b[9]) != (a[4], a[6], a[7], a[8], a[9]), "un valor repetido"


async def test_b_una_fila_cada_5_s_por_serie(banco):
    srv, col = banco
    await simula(srv, col, 0, 60)
    for v in d.VENUES:
        for a in d.ACTIVOS:
            filas = filas_de(col, v, a)
            assert 11 <= len(filas) <= 13, (v, a, len(filas))
            sin_repetidas(filas)
            assert all(f[1] - f[0] < timedelta(seconds=1) for f in filas)  # la ts es la del dato, no la del corte
    assert all(e == "ok" for e, _ in col.estados(srv.ahora).values())
    assert not col.huecos


async def test_b_un_valor_que_no_cambio_no_da_otra_fila(banco):
    """REV-3: la misma fila (su ts, la clave) vuelve con la hora de la ultima respuesta; antes no volvia y la ruta la daba por vieja."""
    srv, col = banco
    srv.congelado = True  # el servidor contesta (con su hora nueva) pero ningun valor cambia
    await simula(srv, col, 0, 60)
    for k in col.series:
        filas = filas_de(col, *k)
        assert len({(f[0], *f[2:]) for f in filas}) == 1 and len(filas) == 12  # una fila, y una escritura por corte como mucho
        assert [f[1] for f in filas] == sorted({f[1] for f in filas}) and srv.ahora - filas[-1][1].timestamp() <= 5
    assert all(e == "ok" for e, _ in col.estados(srv.ahora).values())  # contesta: no es un venue caido


async def test_b_venue_caido_viejo_luego_hueco_y_sin_repetidas(banco):
    srv, col = banco
    await simula(srv, col, 0, 30)
    ultima = {a: col.series[("bybit_linear", a)].muestra.recibido for a in d.ACTIVOS}
    assert ultima == dict.fromkeys(d.ACTIVOS, T0 + 25)
    srv.caido.add("api.bybit.com")
    await simula(srv, col, 30, 41)
    assert {a: col.estados(T0 + 40)[("bybit_linear", a)][0] for a in d.ACTIVOS} == dict.fromkeys(d.ACTIVOS, "ok")
    assert {a: col.estados(T0 + 41)[("bybit_linear", a)][0] for a in d.ACTIVOS} == dict.fromkeys(d.ACTIVOS, "viejo")
    assert not col.huecos  # viejo aun no es hueco
    await simula(srv, col, 41, 90)
    desde = {(v, a): k for (v, a, k) in col.huecos}
    assert desde == {("bybit_linear", a): T0 + 25 for a in d.ACTIVOS}  # desde la ultima muestra, uno por serie
    assert all(h[0] == T0 + 87.5 and h[1] == "source_failure" and "ConnectError" in h[2] for h in col.huecos.values())
    srv.caido.clear()
    await simula(srv, col, 90, 120)
    for a in d.ACTIVOS:
        hasta, _, _ = col.huecos[("bybit_linear", a, T0 + 25)]
        assert hasta == T0 + 90  # se cierra en la recepcion de la primera muestra nueva
        filas = filas_de(col, "bybit_linear", a)
        assert not [f for f in filas if T0 + 25 < f[1].timestamp() < T0 + 90]  # nada durante la caida
        sin_repetidas(filas)
        assert len(filas_de(col, "binance_usdm", a)) >= 23  # el otro venue sigue
    assert col.series[("bybit_linear", "BTC")].fallos == 12  # los sondeos de 30 a 85 s


async def test_b_binance_sin_oi_no_mezcla_una_marca_nueva_con_un_oi_viejo(banco):
    srv, col = banco
    await simula(srv, col, 0, 10)
    antes = len(filas_de(col, "binance_usdm", "BTC"))
    srv.caido.add("/fapi/v1/openInterest")
    srv.roto.add("/v5/market/tickers")
    await simula(srv, col, 10, 40)
    # la muestra completa de los 8 s aun entra (corte de los 12 s); despues, ninguna
    assert len(filas_de(col, "binance_usdm", "BTC")) == antes + 1 and len(filas_de(col, "bybit_linear", "BTC")) == 2
    assert col.estados(srv.ahora)[("binance_usdm", "BTC")][0] == "viejo"
    assert "JSONDecodeError" in col.series[("bybit_linear", "BTC")].motivo


async def test_b_avisos_uno_por_segundo_y_serie(banco):
    srv, col = banco
    await simula(srv, col, 0, 1)
    primeros = col.avisos(T0)
    assert sorted((json.loads(c)["venue"], json.loads(c)["symbol"]) for c in primeros) == sorted(col.series)
    await simula(srv, col, 1, 3)
    assert col.avisos(T0 + 0.5) == []  # nueva muestra de Binance, pero no ha pasado un segundo
    assert len(col.avisos(T0 + 2)) == 3
    assert all(len(c.encode()) < 8000 for c in primeros)


async def test_b_rate_limit_frena_el_venue():
    pedidas = []

    def limite(req: httpx.Request) -> httpx.Response:
        pedidas.append(req.url.path)
        return httpx.Response(429, headers={"Retry-After": "30"}, request=req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(limite)) as cliente:
        col = d.Colector(cliente, T0)
        await col.sondea("binance_usdm", reloj=lambda: T0)
        n = len(pedidas)
        await col.sondea("binance_usdm", reloj=lambda: T0 + 29)
    assert n == 6 and len(pedidas) == n and col.frena["binance_usdm"] == T0 + 30


# --------------------------------------------------------------------------------------------- (c) y (d): base
def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def base():
    schema = f"t30a_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(_dsn())
    await conn.execute(f'CREATE SCHEMA "{schema}"')
    await conn.execute(f'SET search_path TO "{schema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    try:
        yield conn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


class Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self, timeout=None):
        yield self.conn


def muestra(venue: str, activo: str, recibido: float, oi: str = "1000.5") -> d.Muestra:
    return d.Muestra(venue, activo, int(recibido * 1000) - 300, recibido, Decimal(oi), Decimal("47385.6"),
                     Decimal("47405.14"), Decimal("0.00001806"), 1797235200000)


@pytest.fixture
async def ruta(base, monkeypatch):
    import app.api as api

    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(base)), raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                headers={"X-Internal-Token": "t"}) as cliente:
        yield base, cliente


async def test_c_la_ruta_ok_viejo_sin_dato_y_no_store(ruta, monkeypatch):
    conn, cliente = ruta
    await calienta(cliente)
    await RelojFijo(monkeypatch).en(conn)  # 3 s contra un limite de 15: una pausa de la maquina la hacia vieja
    ahora = (await conn.fetchval("SELECT extract(epoch FROM now())::float8"))
    await conn.executemany(d.FILA_SQL, [muestra("binance_usdm", "BTC", ahora - 3).fila(),
                                        muestra("bybit_linear", "BTC", ahora - 60).fila(),
                                        muestra("bybit_linear", "BTC", ahora - 120, "999").fila()])
    r = await cliente.get("/api/derivados/vivo", params={"symbol": "BTC"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    cuerpo = r.json()
    assert [(v["venue"], v["estado"]) for v in cuerpo["venues"]] == [("binance_usdm", "ok"), ("bybit_linear", "viejo")]
    ok, viejo = cuerpo["venues"]
    assert 2.5 <= ok["edad_s"] <= 15 and 59.5 <= viejo["edad_s"] <= 75
    assert ok["oi_base"] == "1000.5" and ok["marca"] == "47385.6" and ok["oi_usd"] == "47409292.80"
    assert ok["funding_proximo"] == "2026-12-14T08:00:00Z" and viejo["oi_base"] == "1000.5"  # la ULTIMA de bybit
    r = await cliente.get("/api/derivados/vivo", params={"symbol": "ETH"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert [(v["venue"], v["estado"], v["edad_s"], v["marca"]) for v in r.json()["venues"]] == [
        ("binance_usdm", "sin_dato", None, None), ("bybit_linear", "sin_dato", None, None)]
    for malos in ({"symbol": "DOGE"}, {"symbol": "BTC", "venue": "x"}, {}):
        assert (await cliente.get("/api/derivados/vivo", params=malos)).status_code == 422


async def test_d_esquema_dos_veces_particion_filas_huecos_y_poda(base):
    await base.execute(SCHEMA_SQL)  # la segunda vez, sin error
    assert await base.fetchval("SELECT relkind::text FROM pg_class WHERE oid = 'derivados_vivo'::regclass") == "p"
    hoy = datetime.now(UTC).strftime("%Y%m%d")
    assert await base.fetchval("SELECT to_regclass($1) IS NOT NULL", f"derivados_vivo_p{hoy}")
    ahora = datetime.now(UTC).timestamp()
    col = d.Colector(None, ahora - 100)  # type: ignore[arg-type]
    m = muestra("bybit_linear", "SOL", ahora - 50)
    col.filas += [m.fila(), m.fila()]
    col.huecos[("binance_usdm", "ETH", ahora - 80)] = (ahora - 60, "source_failure", "prueba")
    await d.escribe(Pool(base), None, col)
    assert not col.filas and not col.huecos and col.escritas == 2
    col.huecos[("binance_usdm", "ETH", ahora - 80)] = (ahora - 40, "source_failure", "prueba")  # el mismo, alargado
    await d.escribe(Pool(base), None, col)
    assert await base.fetchval("SELECT count(*) FROM derivados_vivo") == 1  # la misma fila dos veces: una
    huecos = await base.fetch("SELECT feed, exchange, market, symbol, granularity, evidence_type, status,"
                              " extract(epoch FROM end_ts - start_ts)::int AS s FROM data_gap")
    assert [tuple(h) for h in huecos] == [("derivados", "binance_usdm", "perp", "ETH", "5s", "source_failure",
                                           "unrecoverable", 40)]
    assert await d.declara_parada_anterior(Pool(base), None, ahora) == 1  # SOL de bybit, de su ultima fila a ahora
    r = await d.apply_temporal_retention(base, "derivados_vivo", 24)
    assert r.completa
    assert await base.fetchval("SELECT count(*) FROM derivados_vivo") == 1
