"""T41 PR-4 · app/ratio_posiciones.py: el ratio de posiciones de las cuentas grandes de Binance (C1-C5)."""

from __future__ import annotations

import importlib
import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
import pytest

from app.config import get_settings

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
# Respuestas reales de topLongShortPositionRatio (period=5m) del 2026-12-12 ~15:49Z desde 143: BTCUSDT con
# startTime/endTime 30 dias atras (7 filas, ambos bordes incluidos); ETHUSDT y SOLUSDT, las 4 ultimas.
FIXTURE = json.loads((ROOT / "tests/fixtures/binance_top_posiciones_20261212.json").read_text(encoding="utf-8"))
AHORA = datetime(2026, 12, 12, 15, 52, 30, tzinfo=UTC)
PASO = timedelta(minutes=5)


def _rp():
    # Import dentro de cada prueba: con el arbol de antes cada una FALLA por su cuenta (P16), no la coleccion entera.
    return importlib.import_module("app.ratio_posiciones")


def _ts(dia: int, h: int, m: int, mes: int = 12) -> datetime:
    return datetime(2026, mes, dia, h, m, tzinfo=UTC)


# Escrita a mano desde la fixture: fracciones x 100, ratio tal cual, timestamp en ms -> UTC.
REFERENCIA = [
    (_ts(12, 15, 55, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.99, 31.01, 2.2243),
    (_ts(12, 16, 0, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.92, 31.08, 2.2178),
    (_ts(12, 16, 5, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.73, 31.27, 2.1981),
    (_ts(12, 16, 10, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.51, 31.49, 2.1757),
    (_ts(12, 16, 15, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.91, 31.09, 2.2163),
    (_ts(12, 16, 20, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.92, 31.08, 2.2175),
    (_ts(12, 16, 25, 11), "BTCUSDT_PERP.A", "binance_usdm", 68.93, 31.07, 2.2188),
    (_ts(12, 15, 30), "ETHUSDT_PERP.A", "binance_usdm", 64.31, 35.69, 1.8019),
    (_ts(12, 15, 35), "ETHUSDT_PERP.A", "binance_usdm", 64.30, 35.70, 1.8009),
    (_ts(12, 15, 40), "ETHUSDT_PERP.A", "binance_usdm", 64.28, 35.72, 1.7994),
    (_ts(12, 15, 45), "ETHUSDT_PERP.A", "binance_usdm", 64.31, 35.69, 1.8020),
    (_ts(12, 15, 30), "SOLUSDT_PERP.A", "binance_usdm", 60.25, 39.75, 1.5155),
    (_ts(12, 15, 35), "SOLUSDT_PERP.A", "binance_usdm", 60.24, 39.76, 1.5154),
    (_ts(12, 15, 40), "SOLUSDT_PERP.A", "binance_usdm", 60.23, 39.77, 1.5147),
    (_ts(12, 15, 45), "SOLUSDT_PERP.A", "binance_usdm", 60.19, 39.81, 1.5116),
]


@pytest.fixture(autouse=True)
def _limpio():
    try:
        rp = _rp()
    except ImportError:
        yield
        return
    rp._perdidos.clear()
    rp._vacios.clear()
    rp._pausa_hasta = 0.0
    yield
    rp._perdidos.clear()
    rp._vacios.clear()
    rp._pausa_hasta = 0.0


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"ratio_pos_{uuid.uuid4().hex}"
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


def _ms(ts: datetime) -> int:
    return int(ts.timestamp() * 1000)


def _fila_buena(simbolo: str, ms: int) -> dict:
    return {"symbol": simbolo, "longAccount": "0.6000", "longShortRatio": "1.5000", "shortAccount": "0.4000",
            "timestamp": ms}


def _fuente_completa(peticion: httpx.Request) -> httpx.Response:
    """Como la fuente: una fila buena por bucket de [startTime, endTime], ambos incluidos."""
    p = peticion.url.params
    ini, fin = int(p["startTime"]), int(p["endTime"])
    return httpx.Response(200, json=[_fila_buena(p["symbol"], ms) for ms in range(ini, fin + 1, 300_000)])


class _Anota:
    def __init__(self, responde) -> None:
        self.responde = responde
        self.urls: list[httpx.URL] = []

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        self.urls.append(peticion.url)
        r = self.responde(peticion)
        if isinstance(r, Exception):
            raise r
        return r

    def tramos(self) -> list[tuple[str, int, int]]:
        return [(u.params["symbol"], int(u.params["startTime"]), int(u.params["endTime"])) for u in self.urls]


async def _vuelta(conn, anota: _Anota, ahora: datetime = AHORA) -> dict:
    async with httpx.AsyncClient(transport=httpx.MockTransport(anota)) as c:
        return await _rp().vuelta(_Pool(conn), get_settings(), ahora=ahora, client=c, pausa_s=0)


async def _siembra(conn, simbolo: str, desde: datetime, hasta: datetime) -> None:
    await conn.execute(
        """INSERT INTO ratio_posiciones_grandes(ts, symbol, venue, pct_largo, pct_corto, ratio)
           SELECT g, $1, 'binance_usdm', 55, 45, 55.0 / 45 FROM generate_series($2::timestamptz, $3::timestamptz,
                  interval '5 minutes') g""",
        simbolo, desde, hasta)


async def _cuenta(conn) -> int:
    return await conn.fetchval("SELECT count(*) FROM ratio_posiciones_grandes")


def _ventana() -> tuple[datetime, datetime]:
    """(desde, hasta) de la vuelta a AHORA: 29 dias sin el bucket en curso."""
    hasta = datetime(2026, 12, 12, 15, 45, tzinfo=UTC)
    return datetime(2026, 11, 13, 15, 50, tzinfo=UTC), hasta


# ------------------------------------------------------------------------------------------------- (a) fixture real
async def test_a_la_fixture_real_da_las_filas_de_la_referencia_a_mano(conn):
    rp = _rp()
    filas = []
    for simbolo, fuente in rp.SIMBOLOS.items():
        f, descartadas = rp.filas_de(FIXTURE[fuente], simbolo, AHORA)
        assert descartadas == 0
        filas += f
    assert filas == REFERENCIA
    await conn.executemany(rp.INSERT_SQL, filas)
    leidas = [tuple(r) for r in await conn.fetch(
        "SELECT ts, symbol, venue, pct_largo, pct_corto, ratio FROM ratio_posiciones_grandes ORDER BY symbol, ts")]
    assert leidas == REFERENCIA
    await conn.executemany(rp.INSERT_SQL, filas)  # idempotente
    assert await _cuenta(conn) == len(REFERENCIA)


async def test_a_la_vuelta_guarda_la_fixture_real_en_su_ventana(conn):
    """ETH y SOL de la fixture caen en la ventana: la vuelta los pide y los guarda tal cual."""
    rp = _rp()
    desde, hasta = _ventana()
    for simbolo in rp.SIMBOLOS:
        await _siembra(conn, simbolo, desde, hasta - 4 * PASO)

    def responde(peticion):
        s = peticion.url.params["symbol"]
        return httpx.Response(200, json=FIXTURE[s] if s != "BTCUSDT" else [])

    anota = _Anota(responde)
    res = await _vuelta(conn, anota)
    assert res["filas"] == 8 and res["llamadas"] == 3
    leidas = [tuple(r) for r in await conn.fetch(
        "SELECT ts, symbol, venue, pct_largo, pct_corto, ratio FROM ratio_posiciones_grandes WHERE ts >= $1 "
        "ORDER BY symbol, ts", hasta - 3 * PASO)]
    assert leidas == [r for r in REFERENCIA if r[1] != "BTCUSDT_PERP.A"]


# ------------------------------------------------------------------------------------------------------ (b) huecos
async def test_b_pide_exactamente_los_tres_huecos_y_los_llena(conn):
    rp = _rp()
    desde, hasta = _ventana()
    for simbolo in rp.SIMBOLOS:
        await _siembra(conn, simbolo, desde, hasta)
    huecos = [(desde + 100 * PASO, 3), (desde + 1000 * PASO, 40), (desde + 3000 * PASO, 700)]
    for ini, n in huecos:
        await conn.execute("DELETE FROM ratio_posiciones_grandes WHERE symbol = 'BTCUSDT_PERP.A' AND ts BETWEEN $1 AND $2",
                           ini, ini + (n - 1) * PASO)
    antes = await _cuenta(conn)
    anota = _Anota(_fuente_completa)
    res = await _vuelta(conn, anota)
    esperado = [
        ("BTCUSDT", _ms(desde + 100 * PASO), _ms(desde + 102 * PASO)),
        ("BTCUSDT", _ms(desde + 1000 * PASO), _ms(desde + 1039 * PASO)),
        ("BTCUSDT", _ms(desde + 3000 * PASO), _ms(desde + 3499 * PASO)),
        ("BTCUSDT", _ms(desde + 3500 * PASO), _ms(desde + 3699 * PASO)),
    ]
    assert anota.tramos() == esperado
    assert all(u.params["period"] == "5m" and int(u.params["limit"]) <= 500 for u in anota.urls)
    assert res["n"] == 743 and res["filas"] == 743 and res["llamadas"] == 4 and res["perdidos"] == 0
    assert await _cuenta(conn) == antes + 743 == 3 * (29 * 288)
    # Segunda vuelta a la misma hora: nada que pedir.
    otra = _Anota(_fuente_completa)
    res = await _vuelta(conn, otra)
    assert res["filas"] == 0 and len(otra.urls) == 0
    # Y cinco minutos despues: un bucket nuevo por activo, una llamada por activo.
    otra = _Anota(_fuente_completa)
    res = await _vuelta(conn, otra, AHORA + PASO)
    assert [t[0] for t in otra.tramos()] == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    assert all(t[1] == t[2] == _ms(hasta + PASO) for t in otra.tramos())
    assert res["filas"] == 3


async def test_b_la_tabla_vacia_rellena_29_dias_en_17_paginas_por_activo(conn):
    anota = _Anota(_fuente_completa)
    res = await _vuelta(conn, anota)
    assert res["llamadas"] == 3 * 17 and res["filas"] == 3 * 29 * 288
    assert max(int(u.params["endTime"]) - int(u.params["startTime"]) for u in anota.urls) == 499 * 300_000


async def test_b_un_bucket_que_la_fuente_no_da_se_cuenta_perdido_y_no_se_pide_mas(conn, caplog):
    rp = _rp()
    desde, hasta = _ventana()
    for simbolo in rp.SIMBOLOS:
        await _siembra(conn, simbolo, desde, hasta)
    await conn.execute("DELETE FROM ratio_posiciones_grandes WHERE symbol = 'ETHUSDT_PERP.A' AND ts = $1", desde)
    caplog.set_level(logging.INFO, logger="app.ratio_posiciones")
    anota = _Anota(lambda _p: httpx.Response(200, json=[]))
    res = await _vuelta(conn, anota)
    assert res["llamadas"] == 1 and res["perdidos"] == 1
    assert "ratio_posiciones_perdido n=1" in caplog.text
    otra = _Anota(lambda _p: httpx.Response(200, json=[]))
    await _vuelta(conn, otra)
    assert otra.urls == []


# ---------------------------------------------------------------------------------------------------- (c) fuente rota
@pytest.mark.parametrize("fallo", [
    httpx.ReadTimeout("lenta"),
    httpx.Response(500, text="fuera"),
    httpx.Response(400, json={"msg": "parameter 'startTime' is invalid.", "code": -1130}),
    httpx.Response(200, text="[{\"symbol\": "),
    httpx.Response(200, json={"code": 0}),
], ids=["timeout", "500", "400", "json_roto", "no_lista"])
async def test_c_la_fuente_rota_no_lanza_y_no_escribe(conn, caplog, fallo):
    caplog.set_level(logging.INFO, logger="app.ratio_posiciones")
    anota = _Anota(lambda _p: fallo)
    res = await _vuelta(conn, anota)
    assert res["filas"] == 0 and await _cuenta(conn) == 0
    assert 0 < res["llamadas"] <= 60
    assert "ratio_posiciones_fuente_failed" in caplog.text
    assert "ratio_posiciones n=" in caplog.text


async def test_c_un_429_corta_la_vuelta_y_respeta_retry_after(conn, caplog):
    caplog.set_level(logging.INFO, logger="app.ratio_posiciones")
    anota = _Anota(lambda _p: httpx.Response(429, headers={"Retry-After": "120"}))
    res = await _vuelta(conn, anota)
    assert res["llamadas"] == 1 and res["frenado"] and res["filas"] == 0
    assert "ratio_posiciones_frenado status=429 retry_after=120.0" in caplog.text
    otra = _Anota(_fuente_completa)
    res = await _vuelta(conn, otra)
    assert otra.urls == [] and res["frenado"]


async def test_c_un_418_sin_retry_after_corta_solo_esa_vuelta(conn):
    anota = _Anota(lambda _p: httpx.Response(418))
    res = await _vuelta(conn, anota)
    assert res["llamadas"] == 1 and res["frenado"]
    otra = _Anota(_fuente_completa)
    res = await _vuelta(conn, otra)
    assert len(otra.urls) == 51 and not res["frenado"]


# ----------------------------------------------------------------------------------------------- (d) filas invalidas
async def test_d_las_filas_invalidas_se_descartan_y_se_cuentan(conn, caplog):
    rp = _rp()
    desde, hasta = _ventana()
    for simbolo in rp.SIMBOLOS:
        await _siembra(conn, simbolo, desde, hasta)
    hueco = hasta - 10 * PASO
    await conn.execute("DELETE FROM ratio_posiciones_grandes WHERE symbol = 'SOLUSDT_PERP.A' AND ts = $1", hueco)
    ms = _ms(hueco)
    buena = _fila_buena("SOLUSDT", ms)
    malas = [
        {**buena, "longAccount": "0.7000", "longShortRatio": "1.7500"},  # suma 110
        {**buena, "longShortRatio": "1.6000"},  # 0.6/0.4 = 1.5: no cuadra
        {**buena, "longAccount": "NaN"},
        {**buena, "longShortRatio": "Infinity"},
        {**buena, "timestamp": ms + 60_000},  # fuera de frontera
        {**buena, "timestamp": _ms(_ts(12, 16, 0))},  # futuro (en frontera)
        {k: v for k, v in buena.items() if k != "shortAccount"},  # ausente: nunca como 0
        {**buena, "symbol": "BTCUSDT"},  # de otro activo
        {**buena, "longAccount": True},
    ]
    caplog.set_level(logging.INFO, logger="app.ratio_posiciones")
    anota = _Anota(lambda _p: httpx.Response(200, json=[*malas, buena]))
    res = await _vuelta(conn, anota)
    assert res["llamadas"] == 1 and res["filas"] == 1 and res["descartadas"] == len(malas) == 9
    assert "ratio_posiciones_descartadas n=9" in caplog.text
    fila = await conn.fetchrow("SELECT pct_largo, pct_corto, ratio FROM ratio_posiciones_grandes "
                               "WHERE symbol = 'SOLUSDT_PERP.A' AND ts = $1", hueco)
    assert tuple(fila) == (60.0, 40.0, 1.5)


async def test_r1_c5_el_borde_del_1_entra_y_el_bucket_descartado_se_reintenta(conn, caplog):
    """0.5/0.5 con ratio 1.0100 esta justo en la tolerancia (en float salia 0.010000000000000009 > 0.01). Y un bucket
    que la fuente devolvio con una forma rara no es un bucket perdido: se vuelve a pedir en la vuelta siguiente."""
    rp = _rp()
    desde, hasta = _ventana()
    for simbolo in rp.SIMBOLOS:
        await _siembra(conn, simbolo, desde, hasta)
    hueco, raro = hasta - 24 * PASO, hasta - 30 * PASO  # 2 h y 2,5 h atras: si faltaran, ya serian perdidos
    await conn.execute("DELETE FROM ratio_posiciones_grandes WHERE symbol = 'BTCUSDT_PERP.A' AND ts = ANY($1)",
                       [hueco, raro])
    borde = {"symbol": "BTCUSDT", "longAccount": "0.5000", "longShortRatio": "1.0100", "shortAccount": "0.5000",
             "timestamp": _ms(hueco)}
    rara = {**_fila_buena("BTCUSDT", _ms(raro)), "longAccount": "NaN"}

    def responde(peticion):
        ini, fin = int(peticion.url.params["startTime"]), int(peticion.url.params["endTime"])
        return httpx.Response(200, json=[x for x in (rara, borde) if ini <= x["timestamp"] <= fin])

    caplog.set_level(logging.INFO, logger="app.ratio_posiciones")
    res = await _vuelta(conn, _Anota(responde))
    fila = await conn.fetchrow("SELECT pct_largo, pct_corto, ratio FROM ratio_posiciones_grandes "
                               "WHERE symbol = 'BTCUSDT_PERP.A' AND ts = $1", hueco)
    assert fila is not None and tuple(fila) == (50.0, 50.0, 1.01)
    assert res["llamadas"] == 2 and res["filas"] == 1 and res["descartadas"] == 1 and res["perdidos"] == 0
    assert "ratio_posiciones_descartadas n=1 reintento=1" in caplog.text
    otra = _Anota(_fuente_completa)
    res = await _vuelta(conn, otra)
    assert otra.tramos() == [("BTCUSDT", _ms(raro), _ms(raro))] and res["filas"] == 1


@pytest.mark.parametrize("rara", [{"longAccount": "NaN"}, {"timestamp": "x"}], ids=["nan", "sin_bucket"])
async def test_r1_c5_solo_el_reintento(conn, rara):
    """Lo mismo sin el borde del 1 %: una fila rara (con su bucket, o sin poder leerlo) no da el bucket por perdido."""
    rp = _rp()
    desde, hasta = _ventana()
    for simbolo in rp.SIMBOLOS:
        await _siembra(conn, simbolo, desde, hasta)
    raro = hasta - 30 * PASO
    await conn.execute("DELETE FROM ratio_posiciones_grandes WHERE symbol = 'SOLUSDT_PERP.A' AND ts = $1", raro)
    res = await _vuelta(conn, _Anota(lambda _p: httpx.Response(200, json=[_fila_buena("SOLUSDT", _ms(raro)) | rara])))
    assert res["perdidos"] == 0 and res["descartadas"] == 1
    otra = _Anota(_fuente_completa)
    res = await _vuelta(conn, otra)
    assert otra.tramos() == [("SOLUSDT", _ms(raro), _ms(raro))] and res["filas"] == 1


async def test_d_el_esquema_rechaza_lo_que_no_es_un_bucket_ni_un_porcentaje(conn):
    malas = [
        ("2026-12-12 15:46:00+00", 60, 40, 1.5),
        ("2026-12-12 15:45:00+00", 160, 40, 1.5),
        ("2026-12-12 15:45:00+00", 60, 40, -1),
        ("2026-12-12 15:45:00+00", float("nan"), 40, 1.5),
    ]
    for ts, largo, corto, ratio in malas:
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(
                "INSERT INTO ratio_posiciones_grandes(ts, symbol, venue, pct_largo, pct_corto, ratio) "
                "VALUES ($1::timestamptz, 'BTCUSDT_PERP.A', 'binance_usdm', $2, $3, $4)",
                datetime.fromisoformat(ts), largo, corto, ratio)


def test_la_vuelta_no_cae_en_el_minuto_5():
    rp = _rp()
    minutos = {(rp.OFFSET_S + k * rp.CADENCIA_S) // 60 % 60 for k in range(4)}
    assert 5 not in minutos and rp.CADENCIA_S == 900
