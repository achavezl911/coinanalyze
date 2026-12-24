"""T34 · el OI de opciones de Deribit por vencimiento y strike (app/opciones_oi.py)."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import httpx
import pytest

from app import ingest
from app import opciones_oi as oo
from app.config import get_settings

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
# Respuestas reales de get_book_summary_by_currency (kind=option) del 2026-12-10 ~17:53Z, recortadas: por grupo unas
# filas con OI > 0, una con OI 0 (BTC) y una de un activo que no va (TRX_USDC, con strike decimal).
FIXTURE = json.loads((ROOT / "tests/fixtures/deribit_opciones_20261210.json").read_text(encoding="utf-8"))
TS = datetime(2026, 12, 10, 17, 5, tzinfo=UTC)


# --------------------------------------------------------------------------------------------- (a) nombres


@pytest.mark.parametrize(
    ("nombre", "esperado"),
    [
        ("BTC-18DEC26-50000-C", ("BTC", datetime(2026, 12, 18, 8, tzinfo=UTC), Decimal("50000"), "C")),
        ("ETH-1JAN27-1460-P", ("ETH", datetime(2027, 1, 1, 8, tzinfo=UTC), Decimal("1460"), "P")),
        ("SOL_USDC-5MAR27-62d5-C", ("SOL_USDC", datetime(2027, 3, 5, 8, tzinfo=UTC), Decimal("62.5"), "C")),
        ("TRX_USDC-11DEC26-0d265-P", ("TRX_USDC", datetime(2026, 12, 11, 8, tzinfo=UTC), Decimal("0.265"), "P")),
        ("BTC_USDC-26MAR27-48000-P", ("BTC_USDC", datetime(2027, 3, 26, 8, tzinfo=UTC), Decimal("48000"), "P")),
    ],
)
def test_parsea_nombres_de_inversas_y_lineales(nombre, esperado):
    assert oo.parse_nombre(nombre) == esperado


@pytest.mark.parametrize("nombre", ["BTC-32DEC26-50000-C", "BTC-18XYZ26-50000-C", "BTC-18DEC26-50000",
                                    "BTC-18DEC26-50000-X", "BTC-18DEC26-5d0d1-C", "BTC-PERPETUAL", "BTC-18DEC26-0-C",
                                    "BTC-180DEC26-50000-C"])
def test_un_nombre_mal_formado_no_parsea(nombre):
    assert oo.parse_nombre(nombre) is None


def test_un_nombre_o_una_cifra_mal_formados_se_saltan_y_se_cuentan_sin_romper_la_foto():
    buena = dict(FIXTURE["BTC"][0])
    malas = [dict(buena, instrument_name="BTC-31FEB27-50000-C"), dict(buena, instrument_name="BTC-18DEC26-x-C"),
             dict(buena, mark_price=None), dict(buena, underlying_price="47527"), {"open_interest": 3.0}, "basura",
             dict(buena, open_interest=float("nan"))]
    filas, saltadas = oo.filas_de([*malas, buena], "BTC", TS)
    assert [f[4] for f in filas] == [buena["instrument_name"]]
    assert saltadas == len(malas)


# --------------------------------------------------------------------------------------------- (b) unidades


def test_normaliza_una_inversa_y_una_lineal_contra_el_calculo_a_mano():
    inv, _ = oo.filas_de(FIXTURE["BTC"][:1], "BTC", TS)
    # BTC-18DEC26-50000-C: OI 497.6 BTC, marca 0.01965721 BTC, subyacente 47527.27
    (_, venue, symbol, liq, nombre, vence, strike, tipo, oi, oi_usd, marca, iv, sub, vol) = inv[0]
    assert (venue, symbol, liq, nombre, tipo) == ("deribit", "BTC", "inversa", "BTC-18DEC26-50000-C", "C")
    assert (vence, strike) == (datetime(2026, 12, 18, 8, tzinfo=UTC), Decimal("50000"))
    assert oi == 497.6
    assert oi_usd == pytest.approx(23_649_569.552)  # 497.6 x 47527.27
    assert marca == pytest.approx(934.2535271167)  # 0.01965721 x 47527.27
    assert (iv, sub, vol) == (68.58, 47527.27, 37968.69)
    lin, _ = oo.filas_de(FIXTURE["USDC"], "USDC", TS)
    sol = next(f for f in lin if f[4] == "SOL_USDC-25DEC26-96-P")
    # contract_size de SOL_USDC = 10 (get_instruments, 2026-12-10), pero open_interest ya va en SOL: 1160 es multiplo
    # de 10 y la marca (36.94 USDC) es la de 1 SOL. Multiplicar por contract_size daria 10 veces mas.
    assert (sol[2], sol[3], sol[8]) == ("SOL", "usdc", 1160.0)
    assert sol[9] == pytest.approx(68_679.772)  # 1160 x 59.2067
    assert sol[10] == 36.93848881  # en USDC, tal cual
    btc_usdc = next(f for f in lin if f[4].startswith("BTC_USDC-"))
    assert btc_usdc[9] == pytest.approx(2_800_224.978) and btc_usdc[10] == 133.57301712  # 58.9 x 47542.02


# --------------------------------------------------------------------------------------------- con base


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"opciones_{uuid.uuid4().hex}"
    connection = await asyncpg.connect(_dsn())
    await connection.execute(f'CREATE SCHEMA "{schema}"')
    await connection.execute(f'SET search_path TO "{schema}", public')
    await connection.execute("SET TIME ZONE 'UTC'")
    await connection.execute(SCHEMA_SQL)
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


def _cliente(responde) -> httpx.AsyncClient:
    """Un cliente cuya fuente contesta `responde(currency)`: una respuesta, o una excepcion que se lanza."""
    def manejador(peticion: httpx.Request) -> httpx.Response:
        assert peticion.url.params["kind"] == "option"
        r = responde(peticion.url.params["currency"])
        if isinstance(r, Exception):
            raise r
        return r
    return httpx.AsyncClient(transport=httpx.MockTransport(manejador))


def _real(currency: str) -> httpx.Response:
    return httpx.Response(200, json={"jsonrpc": "2.0", "result": FIXTURE[currency]})


async def _tabla(conn) -> list[tuple]:
    return [tuple(f) for f in await conn.fetch("SELECT * FROM opciones_oi ORDER BY symbol, ts, instrumento")]


async def _foto(conn, responde, ahora=None) -> dict:
    async with _cliente(responde) as c:
        return await oo.foto(_Pool(conn), get_settings(), ahora=ahora or datetime.now(UTC), client=c)


# --------------------------------------------------------------------------------------------- (c) fixture real


async def test_la_respuesta_guardada_da_las_filas_esperadas_y_repetir_la_foto_no_duplica(conn):
    ahora = datetime.now(UTC)
    r = await _foto(conn, _real, ahora)
    ts = ahora.replace(minute=5, second=0, microsecond=0)
    assert (r["ts"], r["estado"], r["filas"], r["saltadas"]) == (ts, "ok", 8, 0)
    filas = await _tabla(conn)
    assert {(f[2], f[3], f[4]) for f in filas} == {
        ("BTC", "inversa", "BTC-18DEC26-50000-C"), ("BTC", "inversa", "BTC-25DEC26-53000-P"),
        ("BTC", "inversa", "BTC-1JAN27-40000-P"), ("ETH", "inversa", "ETH-11DEC26-1460-C"),
        ("ETH", "inversa", "ETH-25DEC26-1700-C"), ("BTC", "usdc", "BTC_USDC-25DEC26-60000-C"),
        ("ETH", "usdc", "ETH_USDC-25DEC26-4600-C"), ("SOL", "usdc", "SOL_USDC-25DEC26-96-P")}
    assert {f[0] for f in filas} == {ts}
    # la misma hora otra vez (otro minuto): mismas filas, una sola foto
    r2 = await _foto(conn, _real, ahora.replace(minute=40) if ahora.minute < 40 else ahora.replace(minute=10))
    assert r2["ts"] == ts and await _tabla(conn) == filas
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi_foto") == 1
    assert await conn.fetchval("SELECT estado FROM opciones_oi_foto WHERE ts = $1", ts) == "ok"


# --------------------------------------------------------------------------------------------- (d) fuente caida


HORAS_PERDIDAS_SQL = """
SELECT h FROM generate_series($1::timestamptz, $2::timestamptz, interval '1 hour') AS h
 WHERE NOT EXISTS (SELECT 1 FROM opciones_oi_foto f WHERE f.ts = h AND f.estado = 'ok') ORDER BY h"""


@pytest.mark.parametrize(
    "fallo",
    [lambda c: httpx.ReadTimeout("timeout"), lambda c: httpx.Response(500, text="boom"),
     lambda c: httpx.Response(200, text='{"result": [ {"instrument_'), lambda c: httpx.Response(200, json={"x": 1})],
    ids=["timeout", "500", "json_roto", "sin_result"],
)
async def test_la_fuente_caida_no_lanza_y_la_hora_perdida_queda_visible(conn, fallo):
    ahora = datetime.now(UTC)
    await _foto(conn, _real, ahora - timedelta(hours=1))
    r = await _foto(conn, fallo, ahora)
    assert (r["estado"], r["filas"]) == ("error", 0) and len(r["errores"]) == 3
    t1 = ahora.replace(minute=5, second=0, microsecond=0)
    assert await conn.fetch(HORAS_PERDIDAS_SQL, t1 - timedelta(hours=1), t1) == [(t1,)]
    assert (await conn.fetchrow("SELECT estado, filas FROM opciones_oi_foto WHERE ts = $1", t1))[:] == ("error", 0)
    # un reintento que falla no pisa una foto buena de la misma hora
    await _foto(conn, fallo, ahora - timedelta(hours=1))
    assert await conn.fetchval("SELECT estado FROM opciones_oi_foto WHERE ts = $1", t1 - timedelta(hours=1)) == "ok"
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi WHERE ts = $1", t1 - timedelta(hours=1)) == 8


async def test_un_grupo_que_cae_no_tumba_a_los_demas(conn):
    r = await _foto(conn, lambda c: _real(c) if c == "BTC" else httpx.Response(503))
    assert (r["estado"], r["filas"]) == ("parcial", 3)
    assert (await conn.fetchval("SELECT detalle FROM opciones_oi_foto")).count("HTTPStatusError") == 2
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi WHERE symbol = 'BTC'") == 3


async def test_el_ciclo_de_metricas_sigue_con_la_fuente_de_opciones_colgada(monkeypatch):
    async def colgada(_client, _currency):
        await asyncio.sleep(3600)

    monkeypatch.setattr(oo, "_baja", colgada)
    ciclos: list[float] = []

    async def metricas() -> None:
        ciclos.append(asyncio.get_running_loop().time())

    stop = asyncio.Event()
    tareas = [asyncio.create_task(ingest.run_aligned_feed(stop, metricas, cadence_seconds=1, offset_seconds=0,
                                                          name="metrics_5m")),
              asyncio.create_task(ingest.run_aligned_feed(stop, lambda: oo.vuelta(None, get_settings()),
                                                          cadence_seconds=1, offset_seconds=0, name="opciones_oi"))]
    await asyncio.sleep(3.2)
    stop.set()
    for t in tareas:
        t.cancel()
    await asyncio.gather(*tareas, return_exceptions=True)
    assert len(ciclos) >= 2
    # y la tarea de opciones va fuera del ciclo de metricas y de las criticas del servicio
    import inspect
    assert "opciones" not in inspect.getsource(ingest.ingest_metrics_cycle)
    corre = inspect.getsource(ingest._corre)
    assert "extras += (" in corre and corre.index("opciones_por_hora(") > corre.index("extras += (")


# --------------------------------------------------------------------------------------------- (e) poda


async def test_la_poda_tira_la_particion_vieja_a_los_n_dias(conn):
    s = get_settings()
    dias = s.OPCIONES_OI_RETENTION_DAYS
    ahora = await conn.fetchval("SELECT now()")
    vieja, viva = (ahora - timedelta(days=dias + 1)).date(), (ahora - timedelta(days=dias - 2)).date()
    for dia in (vieja, viva):
        await conn.execute(f"CREATE TABLE opciones_oi_p{dia:%Y%m%d} PARTITION OF opciones_oi FOR VALUES FROM "
                           f"('{dia} 00:00+00') TO ('{dia + timedelta(days=1)} 00:00+00')")
        ts = datetime(dia.year, dia.month, dia.day, 12, 5, tzinfo=UTC)
        filas, _ = oo.filas_de(FIXTURE["BTC"][:1], "BTC", ts)
        await conn.executemany(oo.INSERT_SQL, filas)
        await conn.execute("INSERT INTO opciones_oi_foto(ts, estado, filas, saltadas, segundos) "
                           "VALUES ($1, 'ok', 1, 0, 0.1)", ts)
    await oo.poda(_Pool(conn), s)
    assert await conn.fetchval("SELECT to_regclass($1)", f"opciones_oi_p{vieja:%Y%m%d}") is None
    assert await conn.fetchval("SELECT to_regclass($1)", f"opciones_oi_p{viva:%Y%m%d}") is not None
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi") == 1
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi_foto") == 1


# --------------------------------------------------------------------------------- (f) el reintento dentro de la hora


class _Hora:
    """Un reloj que solo corre al esperar, y la fuente: `dice` contesta segun (moneda, cuantas veces se le ha pedido)."""

    def __init__(self, dice, minuto: int = 5) -> None:
        self.t = datetime.now(UTC).replace(minute=minuto, second=0, microsecond=0)
        self.dice, self.pedido, self.esperas = dice, [], []
        self.dentro = self.peor = 0

    async def _contesta(self, peticion: httpx.Request) -> httpx.Response:
        self.dentro += 1
        self.peor = max(self.peor, self.dentro)
        await asyncio.sleep(0)
        self.dentro -= 1
        c = peticion.url.params["currency"]
        self.pedido.append(c)
        r = self.dice(c, self.pedido.count(c))
        if isinstance(r, Exception):
            raise r
        return r

    async def espera(self, s: float) -> None:
        self.esperas.append(s)
        self.t += timedelta(seconds=s)

    async def corre(self, conn) -> dict:
        async with httpx.AsyncClient(transport=httpx.MockTransport(self._contesta)) as c:
            return await oo.foto_de_la_hora(_Pool(conn), get_settings(), client=c, reloj=lambda: self.t, espera=self.espera)


async def test_lo_que_falto_se_vuelve_a_pedir_en_su_hora_de_uno_en_uno_y_lo_que_llego_no(conn):
    h = _Hora(lambda c, n: _real(c) if c == "ETH" or n == 3 else httpx.Response(503))
    r = await h.corre(conn)
    assert (r["estado"], r["filas"], r["ts"]) == ("ok", 8, h.t.replace(minute=5))
    assert h.pedido == ["BTC", "ETH", "USDC", "BTC", "USDC", "BTC", "USDC"] and h.peor == 1
    assert h.esperas == [60.0, 180.0]
    assert tuple(await conn.fetchrow("SELECT ts, estado, filas, detalle FROM opciones_oi_foto")) == (r["ts"], "ok", 8, "")
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi") == 8


async def test_con_la_fuente_caida_son_cuatro_intentos_y_ni_uno_mas(conn):
    h = _Hora(lambda c, n: httpx.ReadTimeout("timeout"))
    r = await h.corre(conn)
    assert (r["estado"], len(h.pedido), h.esperas) == ("error", 12, [60.0, 180.0, 600.0])
    assert await conn.fetchval("SELECT count(*) FROM opciones_oi_foto WHERE estado = 'error'") == 1


@pytest.mark.parametrize("codigo", [403, 418, 429])
async def test_a_un_freno_no_se_le_insiste_ni_se_pide_lo_que_quedaba(conn, codigo):
    h = _Hora(lambda c, n: _real(c) if c == "BTC" else httpx.Response(codigo))
    r = await h.corre(conn)
    assert (r["estado"], r["filas"], h.pedido, h.esperas) == ("parcial", 3, ["BTC", "ETH"], [])
    assert r["faltan"] == ["ETH", "USDC"]


@pytest.mark.parametrize(("minuto", "intentos"), [(58, 2), (59, 1)])
async def test_borde_una_foto_no_se_pone_con_la_hora_de_otra(conn, minuto, intentos):
    """Reiniciado a las :58, el segundo intento cae a las :59 y vale; el tercero seria ya de la hora siguiente. A las :59, ni el segundo."""
    h = _Hora(lambda c, n: httpx.Response(503), minuto=minuto)
    r = await h.corre(conn)
    assert len(h.pedido) == 3 * intentos and await conn.fetchval("SELECT count(*) FROM opciones_oi_foto") == 1
    assert await conn.fetchval("SELECT ts FROM opciones_oi_foto") == r["ts"]


async def test_la_vuelta_de_cada_hora_usa_el_reintento():
    import inspect
    assert '("foto", foto_de_la_hora)' in inspect.getsource(oo.vuelta)
