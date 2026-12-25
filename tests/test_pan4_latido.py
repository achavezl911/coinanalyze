"""PAN-4, hallazgo 8: el estado de un colector lo juzga el servidor al contestar, con la regla de healthz y ninguna otra.

`pipeline_heartbeat` guarda la ultima palabra de cada colector. Uno que muere deja un «ok» escrito para siempre: la mesa
lo pintaba en verde. Aqui se mata uno a uno cada colector y se lee lo que sirven las rutas."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app import db, liq_escucha
from app.db import (
    ai_context_required_max_ages,
    healthz_required_max_ages,
    required_heartbeat_failures,
)
from app.scalp_logic import COLLECTOR_THRESHOLDS, _feed_status, data_quality

SIM = "BTCUSDT_PERP.A"


@pytest.mark.parametrize(("escrito", "edad", "sale"), [
    (None, None, None), (None, 5, None),              # ausente
    ("ok", 419, "ok"), ("ok", 420, "ok"), ("ok", 421, "stale"),  # el borde exacto, una unidad a cada lado
    ("ok", None, "stale"),                            # sin edad no se da por vivo
    ("degraded", 5, "degraded"), ("error", 5, "error"), ("error", 9000, "stale"),
    ("ok", -3, "ok"),                                 # un reloj adelantado no lo mata
])
def test_la_regla_y_su_borde(escrito, edad, sale):
    assert db.estado_de_latido(escrito, edad, 420) == sale


def test_healthz_y_las_paginas_usan_los_mismos_limites():
    assert {s: t[1] for s, t in COLLECTOR_THRESHOLDS.items()} == {
        s: v for s, v in healthz_required_max_ages().items() if s in COLLECTOR_THRESHOLDS}
    assert set(COLLECTOR_THRESHOLDS) == {"ingest", "ws", "scalp", "daily", "api"}


def test_la_confianza_del_dato_usa_el_limite_de_healthz():
    """PAN4-N4: con ws y scalp a 180 s, de 91 a 180 el panel decia «Datos OK» al lado de «DEGRADED» y de un colector en rojo."""
    healthz = healthz_required_max_ages()
    assert ai_context_required_max_ages() == {s: healthz[s] for s in ("ws", "scalp", "ingest", "ingest:ohlcv_1m", "ingest:metrics_5m")}
    for edad, caen in ((90, []), (91, ["ws"])):
        filas = [{"service": s, "status": "ok", "lag_seconds": edad if s == "ws" else 0} for s in healthz]
        assert required_heartbeat_failures(filas, ai_context_required_max_ages()) == caen
        assert required_heartbeat_failures(filas, healthz) == caen


def test_un_ciclo_lento_de_la_ingesta_no_la_deja_rancia():
    """Late cada 300 s y llego a 297: con 300 de limite, un ciclo lento bastaba. Aguanta 420 en las dos reglas."""
    limite = COLLECTOR_THRESHOLDS["ingest"][1]
    for edad, vive in ((297, True), (301, True), (420, True), (421, False)):
        assert (db.estado_de_latido("ok", edad, limite) == "ok") is vive
        fallan = required_heartbeat_failures([{"service": "ingest", "status": "ok", "lag_seconds": edad}], {"ingest": limite})
        assert (fallan == []) is vive


def test_repetido_y_en_desorden_healthz_dice_lo_mismo():
    filas = [{"service": s, "status": "ok", "lag_seconds": e} for s, e in (("ws", 91), ("scalp", 90), ("ingest", 1))]
    edades = {"ws": 90.0, "scalp": 90.0, "ingest": 420.0}
    assert required_heartbeat_failures(filas, edades) == required_heartbeat_failures(filas[::-1] + filas, edades) == ["ws"]


def test_el_plazo_del_canal_de_liquidaciones_no_se_movio():
    """Colgaba del limite del colector scalp (120 s). Ese baja a 90 con healthz; lo que se da por medido, no."""
    assert timedelta(seconds=120) == liq_escucha.LIQ_VIGENCIA


def test_un_feed_cae_con_su_colector_en_el_mismo_segundo():
    spec = {"collector": "ws", "interval_seconds": 60, "max_latency_seconds": 60}
    limite = COLLECTOR_THRESHOLDS["ws"][1]
    vivo, muerto = (_feed_status(spec, {"ws": ("ok", limite + d, None)}, 1.0, 5, [])[0] for d in (0, 1))
    assert vivo != "DOWN" and muerto == "DOWN"


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    c = await asyncpg.connect(dsn)
    tx = c.transaction()
    await tx.start()
    try:
        await c.execute("DELETE FROM pipeline_heartbeat")
        yield c
    finally:
        await tx.rollback()
        await c.close()


async def _late(c, servicio, edad, estado="ok"):
    await c.execute(
        "INSERT INTO pipeline_heartbeat(service,updated_at,status) VALUES($1,$2,$3)"
        " ON CONFLICT (service) DO UPDATE SET updated_at=excluded.updated_at, status=excluded.status",
        servicio, datetime.now(UTC) - timedelta(seconds=edad), estado)


async def _estados(c):
    return {s: v["status"] for s, v in (await data_quality(c, SIM))["collectors"].items()}


@pytest.mark.parametrize("muerto", ["ingest", "ws", "scalp", "daily"])
async def test_el_colector_que_muere_deja_de_decir_ok(conn, muerto):
    for s in COLLECTOR_THRESHOLDS:
        await _late(conn, s, 1)
    assert set((await _estados(conn)).values()) == {"ok"}
    await _late(conn, muerto, COLLECTOR_THRESHOLDS[muerto][1] + 5)
    r = await data_quality(conn, SIM)
    assert {s for s, v in r["collectors"].items() if v["status"] != "ok"} == {muerto}
    pieza = r["collectors"][muerto]
    assert pieza["status"] == "stale" and pieza["lag_seconds"] > pieza["stale_after_seconds"]
    await _late(conn, muerto, 0)  # vuelve a latir: vuelve el ok
    assert set((await _estados(conn)).values()) == {"ok"}


async def test_sin_latido_es_null_y_la_api_no_se_juzga_por_edad(conn):
    assert set((await _estados(conn)).values()) == {None}
    await _late(conn, "api", 80_000)
    await _late(conn, "ws", 3, "degraded")
    e = await _estados(conn)
    assert (e["api"], e["ws"], e["scalp"]) == ("ok", "degraded", None)
