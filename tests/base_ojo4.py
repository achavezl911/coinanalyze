"""Lo comun de test_ojo4_*: los ayudantes de tests/, el minuto cerrado de ahora y las siembras con los escritores reales."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from sla_base import CONTADO, FUTUROS, cubos, minutos, perdida  # noqa: E402,F401
from slc_base import DIA, HORA, MIN, SEG, S, de_la_definicion_de_hoy, mercado, vela  # noqa: E402,F401

from app.datos import liquidations_realtime, market_feed_health  # noqa: E402

W = "BTC"


def ahora() -> datetime:
    return datetime.now(UTC)


def minuto() -> datetime:
    return ahora().replace(second=0, microsecond=0)


async def liquida(c, *filas) -> None:
    """(hace, venue, lado, usd, precio): por el INSERT del colector."""
    await liquidations_realtime.inserta(c, [
        (ahora() - hace, S, venue, lado, usd, precio, usd / precio, f"{venue}-{i}", precio)
        for i, (hace, venue, lado, usd, precio) in enumerate(filas)])


async def salud(c, venue: str, estado: str = "ok", hace: timedelta = SEG) -> None:
    """La salud del canal de liquidaciones de un venue por las sentencias del colector; `hace`: cuanto lleva asi."""
    await market_feed_health.conectado(c, "liquidations", venue, "prueba")
    await c.execute("UPDATE market_feed_health SET healthy_since = now() - interval '2 days' WHERE exchange=$1", venue)
    if estado != "ok":
        await market_feed_health.no_sano(c, "liquidations", venue, estado, "canal caido", True)
        await c.execute("UPDATE market_feed_health SET updated_at = now() - $2::interval, last_loss_at = now() - $2::interval"
                        " WHERE exchange=$1", venue, hace)
