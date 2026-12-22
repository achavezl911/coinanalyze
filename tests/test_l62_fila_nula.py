"""L62, punto 5 (L5-R) · una fila nula del proveedor entre dos buenas no es un bucket que la fuente no publica.

El cliente quita la fila nula y solo da su total; la ingesta veia el bucket ausente con sus dos vecinos presentes y lo
archivaba como `unrecoverable` con la prueba «la fuente lo cubrio y no lo mando», que es falsa: lo mando roto. Ahora
sigue `unresolved`, la ingesta lo vuelve a mirar 24 h y recupera lo sigue pidiendo mientras dura el horizonte. Pasado este no
se archiva sola: hace falta la herramienta a mano (tests/test_l62r_esperas.py).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import (
    BTC,
    ETH,
    FUNDING,
    OI,
    P5,
    PREVISTO,
    Proveedor,
    corre,
    esquema_nuevo,
    fila,
    hueco,
)

from app import ingest
from app.coinalyze import Historial
from app.config import Settings
from app.ingest import source_response_buckets
from scripts.recupera_huecos import HORIZONTE_METRICAS

T = datetime(2026, 12, 20, 12, tzinfo=UTC)
NULA = T - timedelta(hours=3)


@pytest.fixture
async def base():
    async with esquema_nuevo() as b:
        yield b


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class _Cede:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *_a):
                return None

        return _Cede()


async def ciclo(conn, monkeypatch, proveedor, ahora=T, simbolos=(BTC,)) -> dict:
    """ingest_metrics_cycle entero contra la base, sin publicar la foto ni el macro. Devuelve los latidos."""
    latidos: dict[str, str] = {}

    async def nada(*_a, **_k):
        return None

    async def late(_conn, _agregado, componente, _edades, *, status, detail, ownership):
        latidos[componente] = status

    for nombre in ("publish_snapshot", "refresh_external_macro"):
        monkeypatch.setattr(ingest, nombre, nada)
    monkeypatch.setattr(ingest, "heartbeat_component", late)
    monkeypatch.setattr(ingest.asyncio, "sleep", nada)
    await ingest.ingest_metrics_cycle(_Pool(conn), proveedor, Settings(SYMBOLS=simbolos), now_utc=ahora)
    return latidos


async def _huecos(conn, ini=NULA) -> list[tuple]:
    return [tuple(r) for r in await conn.fetch(
        "SELECT feed, exchange, symbol, status, recovery_metadata->>'method' FROM data_gap WHERE start_ts=$1 AND end_ts=$2"
        " ORDER BY 1,2,3", ini, ini + P5)]


async def test_l5r_la_fila_nula_degrada_el_latido_y_su_bucket_sigue_abierto(base, monkeypatch) -> None:
    conn, _ = base
    latidos = await ciclo(conn, monkeypatch, Proveedor(nulas={(FUNDING, NULA)}))
    assert latidos["metrics_5m"] == "degraded"
    assert await _huecos(conn) == [("funding_rate", "binance", BTC, "unresolved", None)]


async def test_el_salto_limpio_se_sigue_archivando_igual(base, monkeypatch) -> None:
    """Sin ninguna fila ilegible nada cambia: la fuente cubrio el tramo y no lo publico."""
    conn, _ = base
    latidos = await ciclo(conn, monkeypatch, Proveedor(salta={(FUNDING, NULA)}))
    assert latidos["metrics_5m"] == "ok"
    assert await _huecos(conn) == [("funding_rate", "binance", BTC, "unrecoverable", "source_response_absence")]


async def test_la_nula_repetida_sigue_abierta_y_se_cierra_cuando_llega_o_se_archiva_si_se_salta(base, monkeypatch) -> None:
    conn, _ = base
    nula = Proveedor(nulas={(FUNDING, NULA), (PREVISTO, NULA)})
    for i in range(3):
        await ciclo(conn, monkeypatch, nula, T + i * P5)
    assert [h[3] for h in await _huecos(conn)] == ["unresolved", "unresolved"]
    # la financiacion llega tarde; la prevista deja de venir rota y no viene: ahora si es un salto de la fuente
    await ciclo(conn, monkeypatch, Proveedor(salta={(PREVISTO, NULA)}), T + 3 * P5)
    assert [(h[0], h[3], h[4]) for h in await _huecos(conn)] == [
        ("funding_rate", "recovered", "cadence_reconciliation"),
        ("predicted_funding_rate", "unrecoverable", "source_response_absence")]


def test_que_cuenta_como_ilegible() -> None:
    t0 = int(NULA.timestamp())
    mapa = {BTC: BTC, ETH: ETH}
    buenas = [{"t": t0}, {"t": t0 + 600}]
    limpia = source_response_buckets({BTC: buenas}, mapa, t0, t0 + 900)
    assert limpia == {BTC: {NULA, NULA + 2 * P5}} and limpia[BTC].ilegibles == 0
    for rota in ({}, {"t": None}, {"t": "x"}, {"t": float("nan")}, {"t": float("inf")}):
        d = source_response_buckets({BTC: [buenas[0], rota, buenas[1]], ETH: buenas}, mapa, t0, t0 + 900)
        assert d[BTC] == limpia[BTC] and d[BTC].ilegibles == 1 and d[ETH].ilegibles == 0, rota
    # una marca legible fuera de lo pedido no es de ningun bucket nuestro: ni devuelta ni ilegible
    fuera = source_response_buckets({BTC: [*buenas, {"t": t0 - 301}, {"t": t0 + 901}]}, mapa, t0, t0 + 900)
    assert fuera == limpia and fuera[BTC].ilegibles == 0
    # las nulas las quita el cliente sin decir de quien eran: cuentan para todos los simbolos de esa respuesta
    h = Historial({BTC: buenas, ETH: []})
    h.descartadas = 2
    d = source_response_buckets(h, mapa, t0, t0 + 900)
    assert (d[BTC].ilegibles, d[ETH].ilegibles, d[ETH]) == (2, 2, set())


@pytest.mark.parametrize("feed,exchange,tabla,columna,endpoint,pedido,usd", [
    ("funding_rate", "binance", "funding_rate", "fr_close", FUNDING, BTC, None),
    ("predicted_funding_rate", "binance", "predicted_funding_rate", "pfr_close", PREVISTO, BTC, None),
    ("open_interest_5min", "binance", "open_interest", "oi_close", OI, BTC, "true"),
    ("open_interest_5min", "bybit", "oi_bybit", "oi_close", OI, "BTCUSDT.6", "true"),
])
async def test_recupera_reintenta_las_series_de_5min_con_su_simbolo_y_su_unidad(
        base, feed, exchange, tabla, columna, endpoint, pedido, usd) -> None:
    conn, _ = base
    ahora = NULA + timedelta(hours=30)  # fuera de las 24 h que vuelve a mirar la ingesta
    gid = await hueco(conn, NULA, feed=feed, exchange=exchange)
    nula = Proveedor(nulas={NULA}, valor=7.5)
    r = await corre(conn, nula, ahora)
    assert (await fila(conn, gid))["status"] == "unresolved" and r["archivados_salto"] == 0
    assert r["pendientes"] == 1 and r["saltados_por_la_fuente"] == 0
    assert r["urgente"]["vence"] == (NULA + HORIZONTE_METRICAS).isoformat()

    sano = Proveedor(valor=7.5)
    r = await corre(conn, sano, ahora)
    assert sano.pedidas == [(endpoint, pedido, NULA, NULA + P5)] and sano.unidades == [(endpoint, usd)]
    assert await conn.fetch(f"SELECT symbol, ts, {columna} AS c FROM {tabla}") == [(BTC, NULA, 7.5)]
    assert (await fila(conn, gid))["status"] == "recovered" and r["pendientes"] == 0


async def test_borde_del_horizonte_un_bucket_a_cada_lado(base) -> None:
    conn, _ = base
    ahora = NULA + HORIZONTE_METRICAS
    dentro, fuera = await hueco(conn, NULA, feed="funding_rate"), await hueco(conn, NULA - 3 * P5, feed="funding_rate")
    p = Proveedor()
    await corre(conn, p, ahora)
    assert p.pedidas == [(FUNDING, BTC, NULA, NULA + P5)]
    assert (await fila(conn, dentro))["status"] == "recovered"
    assert (await fila(conn, fuera))["status"] == "unresolved"  # sin reloj no se pide; tampoco se archiva solo
