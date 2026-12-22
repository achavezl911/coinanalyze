"""L54 (Z2-19) · una vela de 1 min lleva la marca de su minuto, y la de 5 min exige sus cinco INSTANTES.

La clave unica admite 12:03:00 y 12:03:30, y las dos consolidaciones contaban filas: cinco filas que cubren cuatro
minutos daban una vela. La marca a media se rechaza y se cuenta al llegar; las que ya esten guardadas ni cuentan ni suman.
"""

from __future__ import annotations

import logging
import os
import random
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest

from app import ingest
from app.datos import ohlcv as datos

ROOT = Path(__file__).resolve().parents[1]
S = "BTCUSDT_PERP.A"
T = int(datetime(2026, 12, 10, 12, 0, tzinfo=UTC).timestamp())
CINCO = [T, T + 60, T + 120, T + 180, T + 240]


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"l54_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


def vela(t, precio: float = 100.0) -> dict:
    return {"t": t, "o": precio, "h": precio + 2, "l": precio - 1, "c": precio + 1, "v": 2.5, "bv": 1.25, "tx": 3, "btx": 1}


async def planta(conn, marcas) -> None:
    """Directo a la tabla, sin el control de llegada: lo que pudo guardarse antes de L54."""
    await datos.upsert(conn, [(datetime.fromtimestamp(t, UTC), S, "1min", 100.0 + i, 110.0 + i, 90.0 - i, 101.0 + i,
                               1.0 + i, 0.5, 2, 1) for i, t in enumerate(marcas)])


async def cinco_min(conn) -> list[tuple]:
    return [tuple(r) for r in await conn.fetch(
        "SELECT extract(epoch FROM ts)::bigint, open, high, low, close, volume, tx FROM ohlcv WHERE interval='5min' ORDER BY ts")]


async def ciclo(conn, monkeypatch, marcas, ahora: datetime) -> str:
    """El ciclo vivo entero con esa respuesta. -> el detalle de su latido."""
    @asynccontextmanager
    async def adquirir():
        yield conn

    async def respuesta(*_a, **_k):
        return {S: [vela(t) for t in marcas]}

    await ingest.ingest_ohlcv_cycle(SimpleNamespace(acquire=adquirir), SimpleNamespace(history=respuesta),
                                    SimpleNamespace(SYMBOLS=(S,)), now_utc=ahora)
    return await conn.fetchval("SELECT detail FROM pipeline_heartbeat WHERE service='ingest:ohlcv_1m'")


async def test_cinco_filas_que_cubren_cuatro_minutos_no_dan_vela(conn, monkeypatch):
    """Z2-19: 12:00, 12:01, 12:02, 12:03 y 12:03:30, sin 12:04."""
    detalle = await ciclo(conn, monkeypatch, [*CINCO[:4], T + 210], datetime(2026, 12, 10, 12, 5, tzinfo=UTC))
    assert await cinco_min(conn) == []
    assert await conn.fetchval("SELECT count(*) FROM ohlcv WHERE interval='1min'") == 4
    assert detalle.endswith(",rollup_5m=0,desalineadas=1") and ",rows=4," in detalle


async def test_con_las_cinco_y_una_a_media_marca_la_vela_sale_solo_de_las_cinco(conn, monkeypatch):
    detalle = await ciclo(conn, monkeypatch, [T + 210, *CINCO], datetime(2026, 12, 10, 12, 5, tzinfo=UTC))
    assert await cinco_min(conn) == [(T, 100, 102, 99, 101, 12.5, 15)]
    assert detalle.endswith(",rollup_5m=1,desalineadas=1")


async def test_sin_ninguna_a_media_marca_el_latido_no_lo_menciona(conn, monkeypatch):
    detalle = await ciclo(conn, monkeypatch, CINCO, datetime(2026, 12, 10, 12, 5, tzinfo=UTC))
    assert detalle.endswith(",rows=5,rollup_5m=1")


@pytest.mark.parametrize(("interval", "paso"), [("1min", 60), ("5min", 300), ("4hour", 14400), ("daily", 86400)])
async def test_solo_entra_la_marca_del_inicio_del_intervalo_y_lo_demas_se_cuenta(conn, caplog, interval, paso):
    """El borde exacto: un segundo a cada lado. La misma regla para los cuatro intervalos que guarda upsert_ohlcv."""
    t = T // 86400 * 86400
    marcas = [t - 1, t, t + 1, t + paso // 2, t + 0.5]
    vistas: dict = {}
    contadas: dict = {}
    with caplog.at_level(logging.WARNING, logger="app.ingest"):
        n = await ingest.upsert_ohlcv(conn, {S: [vela(x) for x in marcas]}, {S: S}, t, t + paso, interval,
                                      observed=vistas, desalineadas=contadas)
    assert n == 1 and vistas == {S: {datetime.fromtimestamp(t, UTC)}} and contadas == {S: 4}
    assert [r["ts"] for r in await conn.fetch("SELECT ts FROM ohlcv")] == [datetime.fromtimestamp(t, UTC)]
    assert [r.getMessage() for r in caplog.records] == [
        f"ohlcv_marca_desalineada interval={interval} symbol={S} filas=4"]


async def test_una_ausente_o_ilegible_no_es_una_desalineada(conn):
    contadas: dict = {}
    sin_marca = {k: v for k, v in vela(T).items() if k != "t"}
    filas = [sin_marca, vela(None), vela("x"), vela(T + 10**6), {**vela(T + 30), "v": -1}]
    assert await ingest.upsert_ohlcv(conn, {S: filas, "OTRO": [vela(T + 30)]}, {S: S}, T, T + 300, "1min",
                                     desalineadas=contadas) == 0
    assert contadas == {}


@pytest.mark.parametrize("only_missing", [False, True], ids=["viva", "recuperacion"])
@pytest.mark.parametrize(("marcas", "sale"), [
    (CINCO, True),
    ([*CINCO[:4], T + 210], False),  # cinco filas, cuatro minutos
    ([*CINCO[:4], T + 239], False),  # falta 12:04 por un segundo
    ([*CINCO[:4], T + 241], False),
    (CINCO[:4], False),
    (CINCO[1:] + [T + 300], False),  # cinco en punto, pero la quinta es de la ranura siguiente
    ([*CINCO, T + 210], True),  # las cinco y una de mas a media marca
    ([T - 30, *CINCO, T + 299], True),
], ids=["cinco", "a_media", "un_s_antes", "un_s_despues", "cuatro", "borde_siguiente", "sobra_una", "sobran_dos"])
async def test_la_vela_de_5_min_exige_sus_cinco_instantes(conn, only_missing, marcas, sale):
    """Con las filas YA en la tabla: la guarda es de la consolidacion, no solo de la llegada."""
    await planta(conn, marcas)
    n = await ingest.rollup_ohlcv_5m(conn, (S,), T - 300, T + 299, only_missing=only_missing)
    v = await cinco_min(conn)
    assert n == len(v) == int(sale)
    if sale:
        i = [marcas.index(t) for t in CINCO]
        assert v == [(T, 100 + i[0], 110 + max(i), 90 - max(i), 101 + i[-1], sum(1.0 + k for k in i), 10)]


@pytest.mark.parametrize("only_missing", [False, True], ids=["viva", "recuperacion"])
async def test_en_cualquier_orden_y_repetidas_la_vela_es_la_misma(conn, only_missing):
    velas = [vela(t, 100.0 + k) for k, t in enumerate(CINCO)]
    salidas = set()
    for semilla in range(6):
        mezcla = velas * 2
        random.Random(semilla).shuffle(mezcla)
        await conn.execute("TRUNCATE ohlcv")
        for v in mezcla:  # de una en una: llegan en ese orden
            await ingest.upsert_ohlcv(conn, {S: [v]}, {S: S}, T, T + 299, "1min")
        await ingest.rollup_ohlcv_5m(conn, (S,), T, T + 299, only_missing=only_missing)
        salidas.add(tuple(await cinco_min(conn)))
    assert salidas == {((T, 100, 106, 99, 105, 12.5, 15),)}


async def test_la_que_llega_tarde_completa_la_vela(conn):
    await ingest.upsert_ohlcv(conn, {S: [vela(t) for t in CINCO[:4]]}, {S: S}, T, T + 299, "1min")
    assert await ingest.rollup_ohlcv_5m(conn, (S,), T, T + 299) == 0
    await ingest.upsert_ohlcv(conn, {S: [vela(CINCO[4])]}, {S: S}, T, T + 299, "1min")
    assert await ingest.rollup_ohlcv_5m(conn, (S,), T, T + 299, only_missing=True) == 1
