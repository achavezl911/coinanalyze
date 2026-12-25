"""El detalle del latido `ingest:liquidations_history`, escrito por quien lo escribe en produccion (app/ingest.py): con sus
listas de simbolos pedidos y respondidos, sin las que el barrido no certifica el silencio de nadie (REV-2)."""

from __future__ import annotations

from datetime import datetime

from app.ingest import _liquidation_history_observation

BTC, ETH, SOL = (f"{a}USDT_PERP.A" for a in ("BTC", "ETH", "SOL"))


def detalle(desde: datetime, hasta: datetime, pedidos: tuple[str, ...] = (BTC, ETH, SOL),
            respondidos: tuple[str, ...] | None = None) -> tuple[str, str]:
    """(estado, detalle) de un barrido que pidio `pedidos` y tuvo respuesta de `respondidos` (sin decirlo, de todos)."""
    return _liquidation_history_observation(
        {s: [] for s in (pedidos if respondidos is None else respondidos)}, pedidos, accepted_rows=0,
        source_start=desde, source_cutoff=hasta)
