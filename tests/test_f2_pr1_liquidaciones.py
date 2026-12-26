"""Fase 2 PR 1 · el canal de liquidaciones mudo se declara (C2) y su historico
se puede escribir a mano (C3). C1 y C5: tests/test_f2_pr1_retencion.py.

Base desechable (TEST_DATABASE_URL con sql/schema.sql); cada prueba en su propio esquema, como
tests/test_hueco_liquidaciones_colector.py. El reloj del canal mudo se planta: `ahora` es un argumento.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from base_barrido import detalle

import app.liq_canal_mudo as mudo
import app.scalp_collector as scalp
from app.data_gaps import record_event_stream_loss

RAIZ = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
HUECOS = ("SELECT exchange, symbol, start_ts, end_ts, evidence_type, detection_source, detection_reason FROM data_gap "
          "WHERE feed='liquidations' ORDER BY exchange, start_ts, symbol")


@pytest.fixture
async def esquema(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"f2pr1_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(dsn)
    await conn.execute(f'CREATE SCHEMA "{nombre}"')
    await conn.execute(f'SET search_path TO "{nombre}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    for s in SIMBOLOS:
        await conn.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", s[:3])
        await conn.execute("INSERT INTO symbols(symbol, base_asset) VALUES($1, $2) ON CONFLICT DO NOTHING", s, s[:3])
    await conn.execute("SELECT ensure_temporal_partitions(now(), 1, 1)")
    monkeypatch.setattr(scalp, "ACTIVE_SYMBOLS", SIMBOLOS)
    monkeypatch.setattr(scalp, "LIQ_FEED_CONNECTED", {"binance": False, "bybit": False})
    monkeypatch.setattr(scalp, "LIQ_HEARTBEAT_BROKEN", {"binance": False, "bybit": False})
    monkeypatch.setattr(scalp, "LIQ_WS", {})
    try:
        yield conn, nombre, dsn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await conn.close()


@pytest.fixture
async def conn(esquema, reloj):
    """La hora que siembra la prueba y la que mira el vigia, la misma aunque cambie entre medias."""
    await reloj.en(esquema[0])
    return esquema[0]


def _hora_actual() -> datetime:
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


async def _certifica(conn: asyncpg.Connection, hasta: datetime, status: str = "ok") -> None:
    """El latido del barrido de la ingesta (app/ingest.py _liquidation_history_observation)."""
    # con las listas de monedas que escribe la ingesta: sin ellas el barrido no dice de quien es la hora (LEC-1, REV2-N6)
    _, detail = detalle(hasta - timedelta(hours=74), hasta, SIMBOLOS)
    await conn.execute(
        "INSERT INTO pipeline_heartbeat(service, updated_at, status, detail) VALUES($1, now(), $2, $3) "
        "ON CONFLICT (service) DO UPDATE SET status=EXCLUDED.status, detail=EXCLUDED.detail",
        mudo.LATIDO_AGREGADO, status, detail)


async def _agregado(conn: asyncpg.Connection, hora: datetime, usd: float, cubos: int = 12) -> None:
    """`usd` repartido en `cubos` filas de 5 min de BTC (long+short), desde el principio de la hora."""
    for i in range(cubos):
        await conn.execute(
            "INSERT INTO liquidations(ts, symbol, interval, long_liq, short_liq) VALUES($1, $2, '5min', $3, $3)",
            hora + timedelta(minutes=5 * i), SIMBOLOS[0], usd / cubos / 2)


async def _eventos(conn: asyncpg.Connection, hora: datetime, exchange: str, n: int) -> None:
    """Uno cada 7 min desde el minuto 1. Con 9 no queda en la hora ningun cubo de 5 min callado: 25.000 USD de agregado en
    un cubo sin eventos de binance ya es un canal mudo (LR5), y estas pruebas tratan de la hora."""
    for i in range(n):
        await conn.execute(
            "INSERT INTO liquidations_realtime(ts, symbol, exchange, side, notional_usd, price, qty, event_id) "
            "VALUES($1, $2, $3, 'long', 1000, 100000, 0.01, $4)",
            hora + timedelta(minutes=7 * i + 1), SIMBOLOS[i % 3], exchange, f"{exchange}:{hora.isoformat()}:{i}")


async def _huecos(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    return [dict(f) for f in await conn.fetch(HUECOS)]


# ---------------------------------------------------------------- C2


async def test_c2_agregado_300k_y_0_eventos_en_bybit_son_3_filas_de_bybit(conn) -> None:
    ahora = _hora_actual() + timedelta(minutes=10)
    recien = _hora_actual() - timedelta(hours=1)
    await _certifica(conn, _hora_actual())
    await _agregado(conn, recien, 300_000)
    await _eventos(conn, recien, "binance", 9)

    reconectar = await mudo.vuelta(conn, ahora=ahora, symbols=SIMBOLOS)

    filas = await _huecos(conn)
    assert [(f["exchange"], f["symbol"], f["start_ts"], f["end_ts"], f["evidence_type"], f["detection_source"])
            for f in filas] == [("bybit", s, recien, recien + timedelta(hours=1), "source_failure", "liq_canal_mudo")
                                for s in SIMBOLOS]
    assert "300000 USD" in filas[0]["detection_reason"] and "with 0 bybit realtime events" in filas[0]["detection_reason"]
    assert reconectar == {"bybit"}


async def test_c2_agregado_de_63586_con_0_eventos_no_escribe(conn) -> None:
    recien = _hora_actual() - timedelta(hours=1)
    await _certifica(conn, _hora_actual())
    await _eventos(conn, recien - timedelta(hours=1), "binance", 1)  # hay dato antes: la hora no es anterior al primero
    await _agregado(conn, recien, 63_586)

    assert await mudo.vuelta(conn, ahora=_hora_actual() + timedelta(minutes=10), symbols=SIMBOLOS) == set()
    assert await _huecos(conn) == []


@pytest.mark.parametrize("desde, hasta, monedas, escribe", [
    (-30, 60, 3, False),  # la hora entera, las tres: ya esta dicho
    (-30, 59, 3, True),  # le falta un minuto
    (1, 60, 3, True),
    (-30, 60, 2, True),  # a una moneda no la cubre nadie
    (-30, 20, 1, True),  # lo que fijaba esta prueba hasta OJO3-03: un corte de 20 min tapaba la hora
])
async def test_c2_hora_ya_cubierta_por_un_collector_outage_no_escribe(conn, desde, hasta, monedas, escribe) -> None:
    """Solo si la cubre ENTERA y a las tres monedas (OJO3-03). Con menos, la hora se declara y el canal se reabre."""
    recien = _hora_actual() - timedelta(hours=1)
    await _certifica(conn, _hora_actual())
    await _agregado(conn, recien, 300_000)
    await _eventos(conn, recien, "binance", 9)
    for symbol in SIMBOLOS[:monedas]:
        await record_event_stream_loss(
            conn, feed="liquidations", exchange="bybit", market="perpetual", symbol=symbol,
            start=recien + timedelta(minutes=desde), end=recien + timedelta(minutes=hasta), evidence_type="collector_outage",
            detection_reason="plantado", detection_source="scalp_collector.reconnect")

    for _ in range(2):  # y a la segunda vuelta la hora ya esta cubierta por su propia fila
        reabre = await mudo.vuelta(conn, ahora=_hora_actual() + timedelta(minutes=10), symbols=SIMBOLOS)
        assert reabre == ({"bybit"} if escribe else set())
        escribe_ya, escribe = escribe, False
        propias = [f for f in await _huecos(conn) if f["detection_source"] == mudo.FUENTE]
        assert [(f["symbol"], f["start_ts"], f["end_ts"]) for f in propias] == (
            [(s, recien, recien + timedelta(hours=1)) for s in SIMBOLOS] if propias or escribe_ya else [])


async def test_c2_hora_sin_certificar_no_se_juzga_y_se_juzga_al_completarse(conn) -> None:
    """El «11 de 12 filas» del encargo: Coinalyze no publica el cubo sin liquidaciones, asi que la completitud es el
    certificado del barrido. Sin el, nada (y no se pierde); con el, se juzga aunque falte un cubo de 5 min."""
    recien = _hora_actual() - timedelta(hours=1)
    ahora = _hora_actual() + timedelta(minutes=10)
    await _agregado(conn, recien, 300_000, cubos=11)
    await _eventos(conn, recien, "binance", 9)
    await _certifica(conn, recien + timedelta(minutes=55))  # el barrido aun no cubre el ultimo cubo de la hora
    assert await mudo.vuelta(conn, ahora=ahora, symbols=SIMBOLOS) == set()
    await _certifica(conn, _hora_actual(), status="degraded")  # cubre la hora pero el barrido no fue completo
    assert await mudo.vuelta(conn, ahora=ahora, symbols=SIMBOLOS) == set()
    assert await _huecos(conn) == []

    await _certifica(conn, _hora_actual())
    assert await mudo.vuelta(conn, ahora=ahora, symbols=SIMBOLOS) == {"bybit"}
    assert len(await _huecos(conn)) == 3


async def test_c2_dos_vueltas_dan_las_mismas_filas_y_una_sola_reconexion(conn) -> None:
    recien = _hora_actual() - timedelta(hours=1)
    await _certifica(conn, _hora_actual())
    await _agregado(conn, recien, 300_000)
    await _eventos(conn, recien, "binance", 9)
    ahora = _hora_actual() + timedelta(minutes=10)

    assert await mudo.vuelta(conn, ahora=ahora, symbols=SIMBOLOS) == {"bybit"}
    primera = await _huecos(conn)
    assert await mudo.vuelta(conn, ahora=ahora + timedelta(minutes=10), symbols=SIMBOLOS) == set()
    assert await _huecos(conn) == primera
    assert len(primera) == 3


async def test_c2_la_reconexion_se_pide_solo_para_la_hora_recien_cerrada(conn) -> None:
    vieja = _hora_actual() - timedelta(hours=3)
    await _certifica(conn, _hora_actual())
    await _eventos(conn, vieja - timedelta(hours=1), "bybit", 1)
    for h in (vieja, vieja + timedelta(hours=1), vieja + timedelta(hours=2)):
        await _eventos(conn, h, "binance", 9)
    await _agregado(conn, vieja, 300_000)  # bybit mudo hace 3 h; las dos horas siguientes sin agregado

    assert await mudo.vuelta(conn, ahora=_hora_actual() + timedelta(minutes=10), symbols=SIMBOLOS) == set()
    assert {(f["exchange"], f["start_ts"]) for f in await _huecos(conn)} == {("bybit", vieja)}


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


class _Ws:
    def __init__(self) -> None:
        self.cerrado = 0

    async def close(self) -> None:
        self.cerrado += 1


async def test_c2_el_colector_cierra_el_websocket_de_bybit_y_no_el_de_binance(conn, monkeypatch) -> None:
    recien = _hora_actual() - timedelta(hours=1)
    await _certifica(conn, _hora_actual())
    await _agregado(conn, recien, 300_000)
    await _eventos(conn, recien, "binance", 9)
    ws = {"binance": _Ws(), "bybit": _Ws()}
    monkeypatch.setattr(scalp, "LIQ_WS", dict(ws))

    assert await scalp.vigila_canal_mudo(_Pool(conn)) == {"bybit"}
    assert (ws["binance"].cerrado, ws["bybit"].cerrado) == (0, 1)


async def test_c2_si_la_vuelta_falla_el_colector_lo_dice_y_sigue(conn, monkeypatch, caplog) -> None:
    async def _rompe(*a: object, **k: object) -> set[str]:
        raise RuntimeError("plantado")

    monkeypatch.setattr(mudo, "vuelta", _rompe)
    with caplog.at_level(logging.ERROR, logger=scalp.LOGGER.name):
        assert await scalp.vigila_canal_mudo(_Pool(conn)) == set()
    assert any(r.getMessage() == "liq_canal_mudo_failed" for r in caplog.records)


async def test_c2_antes_del_primer_evento_no_hay_canal_mudo(conn) -> None:
    """Lo podado (o lo que nunca se capturo) no es un canal mudo: no se juzga antes del primer evento que queda."""
    h = _hora_actual() - timedelta(hours=4)
    await _certifica(conn, _hora_actual())
    await _agregado(conn, h, 900_000)
    await _eventos(conn, h + timedelta(hours=2), "binance", 1)
    await _eventos(conn, h + timedelta(hours=2), "bybit", 1)
    assert await mudo.vuelta(conn, ahora=_hora_actual() + timedelta(minutes=10), symbols=SIMBOLOS) == set()
    assert await _huecos(conn) == []


# ---------------------------------------------------------------- C3


async def _cli(dsn: str, nombre: str, *args: str) -> tuple[int, str]:
    sep = "&" if "?" in dsn else "?"
    # -S si la suite corre con -S: el .venv instala app editable y sin -S el hijo importaria el repo, no este arbol
    proc = await asyncio.create_subprocess_exec(
        sys.executable, *(["-S"] if sys.flags.no_site else []), "-m", "app.liq_canal_mudo", "--dsn", f"{dsn}{sep}search_path={nombre},public", *args,
        cwd=str(RAIZ), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    salida, _ = await proc.communicate()
    return proc.returncode, salida.decode()


async def test_c3_una_caida_de_2_h_se_lista_sin_escribir_y_se_escribe_una_vez(esquema) -> None:
    conn, nombre, dsn = esquema
    h0 = _hora_actual() - timedelta(hours=6)
    await _certifica(conn, _hora_actual())
    for i in range(4):
        await _agregado(conn, h0 + timedelta(hours=i), 1_000_000)
    for i in (0, 3):  # la caida: las horas 1 y 2, los dos venues
        await _eventos(conn, h0 + timedelta(hours=i), "binance", 2)
        await _eventos(conn, h0 + timedelta(hours=i), "bybit", 2)
    desde, hasta = (h0 - timedelta(hours=1)).isoformat(), _hora_actual().isoformat()

    rc, salida = await _cli(dsn, nombre, "--desde", desde, "--hasta", hasta)
    assert rc == 0, salida
    esperadas = {(h0 + timedelta(hours=i), v) for i in (1, 2) for v in ("binance", "bybit")}
    listadas = {(datetime.fromisoformat(linea.split("\t")[0]), linea.split("\t")[1])
                for linea in salida.splitlines() if "\tagregado_usd=" in linea}
    assert listadas == esperadas
    assert "horas=4 filas=12 se escribirian" in salida
    assert await _huecos(conn) == []

    for _ in range(2):
        rc, salida = await _cli(dsn, nombre, "--desde", desde, "--hasta", hasta, "--escribe")
        assert rc == 0, salida
    filas = await _huecos(conn)
    assert len(filas) == 12
    assert {(f["start_ts"], f["exchange"]) for f in filas} == esperadas
    assert "horas=0 filas=0 escritas" in salida
