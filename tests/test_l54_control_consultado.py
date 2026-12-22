"""L54 (Z5-04) · la prueba que se archiva es la ventana de control que se CONSULTO, con su recuento.

El control se pide una vez por serie y se reutiliza. Solo se guardaba su recuento: para el segundo hueco se escribian
las fechas recalculadas a la hora de procesarlo, una ventana por la que nadie pregunto.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from scripts import archive_beyond_horizon as archivo

ROOT = Path(__file__).resolve().parents[1]
AHORA = datetime(2026, 10, 10, 14, tzinfo=UTC)


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"l54c_{uuid.uuid4().hex}"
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


async def hueco(conn, dia: int, symbol: str = "BTCUSDT_PERP.A") -> int:
    return await conn.fetchval("""
        INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, expected_cadence,
                             evidence_type, detection_reason, detection_source)
        VALUES ('ohlcv_1min','cadence','binance','perpetual',$1,'1min',$2::timestamptz,$2::timestamptz + interval '1 minute','1 minute',
                'missing_interval','prueba','detector') RETURNING id""", symbol, datetime(2026, 10, dia, 9, tzinfo=UTC))


class Escena:
    """Un proveedor sin nada en las ventanas viejas y con `filas_control(n)` en la n-esima ventana reciente que le piden."""

    def __init__(self, monkeypatch, filas_control=lambda n: 100 + n) -> None:
        escena = self
        self.ahora, self.pedidas, self.filas_control = AHORA, [], filas_control

        class Reloj(datetime):
            @classmethod
            def now(cls, tz=None):
                return escena.ahora

        monkeypatch.setattr(archivo, "datetime", Reloj)

    async def history(self, _endpoint, symbols, *, start_ts, end_ts, interval):
        if start_ts < (AHORA - timedelta(days=1)).timestamp():
            return {symbols[0]: []}
        filas = self.filas_control(len(self.pedidas))
        self.pedidas.append((symbols[0], start_ts, end_ts, filas))
        return {symbols[0]: [{"t": start_ts}] * filas}


async def pruebas(conn) -> dict[int, tuple]:
    return {r["id"]: (r["symbol"], int(r["a"].timestamp()), int(r["b"].timestamp()) - 1, r["n"], r["a"].microsecond)
            for r in await conn.fetch("""
        SELECT id, symbol, (recovery_metadata->>'control_start')::timestamptz AS a,
               (recovery_metadata->>'control_end')::timestamptz AS b,
               (recovery_metadata->>'control_returned_rows')::int AS n
          FROM data_gap WHERE status = 'unrecoverable' ORDER BY id""")}


async def test_cada_hueco_guarda_las_fechas_y_el_recuento_de_la_misma_peticion(conn, monkeypatch):
    """Tres huecos de BTC con un minuto entre ellos y uno de ETH en medio: dos peticiones de control, dos ventanas."""
    e = Escena(monkeypatch)
    ids = [await hueco(conn, 1), await hueco(conn, 2), await hueco(conn, 1, "ETHUSDT_PERP.A"), await hueco(conn, 3)]
    cache: dict = {}
    for i in ids:
        salida = await archivo._procesar(conn, e, i, cache)
        assert salida["accion"] == "archivar_horizonte" and salida["filas_archivadas"] == 1
        e.ahora += timedelta(minutes=1)
    assert [p[0] for p in e.pedidas] == ["BTCUSDT_PERP.A", "ETHUSDT_PERP.A"]
    btc, eth = ((*p, 0) for p in e.pedidas)
    assert await pruebas(conn) == {ids[0]: btc, ids[1]: btc, ids[2]: eth, ids[3]: btc}


@pytest.mark.parametrize("us", [0, 1, 999_999])
async def test_las_fechas_guardadas_son_las_pedidas_al_segundo(conn, monkeypatch, us):
    """Al proveedor se le pregunta en segundos enteros: lo guardado no puede llevar una fraccion que no se pidio."""
    e = Escena(monkeypatch)
    e.ahora = AHORA + timedelta(microseconds=us)
    i = await hueco(conn, 1)
    await archivo._procesar(conn, e, i, {})
    assert await pruebas(conn) == {i: (*e.pedidas[0], 0)}
    fin = int((AHORA - archivo.CONTROL_RETRASO).timestamp())
    assert e.pedidas[0][1:3] == (fin - int(archivo.CONTROL_SPAN.total_seconds()), fin - 1)


async def test_un_control_sin_filas_no_archiva_ni_el_primero_ni_el_que_lo_reutiliza(conn, monkeypatch):
    e = Escena(monkeypatch, lambda _n: 0)
    cache: dict = {}
    for i in [await hueco(conn, 1), await hueco(conn, 2)]:
        salida = await archivo._procesar(conn, e, i, cache)
        assert salida["accion"] == "rechazar" and salida["control"] == 0 and "callada" in salida["motivo"]
    assert len(e.pedidas) == 1 and await pruebas(conn) == {}


async def test_un_control_que_falla_no_deja_nada_en_la_cache(conn, monkeypatch):
    """La peticion cae: no se archiva, y el hueco siguiente pregunta otra vez, con SU ventana."""
    def filas(n):
        if n == 0 and not cae:
            cae.append(1)
            raise TimeoutError
        return 7

    cae: list = []
    e = Escena(monkeypatch, filas)
    uno, dos = await hueco(conn, 1), await hueco(conn, 2)
    cache: dict = {}
    with pytest.raises(TimeoutError):
        await archivo._procesar(conn, e, uno, cache)
    assert cache == {} and await pruebas(conn) == {}
    e.ahora += timedelta(minutes=1)
    await archivo._procesar(conn, e, dos, cache)
    assert await pruebas(conn) == {dos: (*e.pedidas[0], 0)}
    assert e.pedidas[0][2] == int((AHORA + timedelta(minutes=1) - archivo.CONTROL_RETRASO).timestamp()) - 1
