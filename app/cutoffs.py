from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

OHLCV_1M_REFRESH_LOOKBACK_SECONDS = 40 * 60
# Un barrido no certifica los ultimos 5 min antes de su hora (LR5): el de las 14:00:19 daba por medido 13:55-14:00 antes de que
# el proveedor lo entregase, y si la ingesta se paraba ahi la vela de las 13:00 se quedaba en 11.000 USD, y no en 911.000,
# «clean» y completa para siempre. Ese cubo no se sabe hasta el barrido siguiente.
ENTREGA_TARDIA = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class ClosedCutoff:
    """Upper bounds for history whose buckets are fully closed.

    Coinalyze's ``to`` parameter is inclusive, while local SQL uses the exclusive
    boundary. Keeping both representations together prevents either caller from
    accidentally including the bucket that has just opened.
    """

    interval_seconds: int
    boundary_ts: int

    @classmethod
    def at(cls, now_utc: datetime, interval_seconds: int) -> ClosedCutoff:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        if now_utc.tzinfo is None:
            raise ValueError("now_utc must be timezone-aware")
        epoch = int(now_utc.timestamp())
        return cls(interval_seconds, epoch // interval_seconds * interval_seconds)

    @property
    def api_end_ts(self) -> int:
        """Inclusive history-API upper bound, one second before the open bucket."""
        return self.boundary_ts - 1

    @property
    def latest_bucket_ts(self) -> int:
        """Start timestamp of the newest bucket that is fully closed."""
        return self.boundary_ts - self.interval_seconds

    @property
    def exclusive_boundary(self) -> datetime:
        return datetime.fromtimestamp(self.boundary_ts, tz=UTC)


def tramo_certificado(barrido: dict[str, Any] | None) -> tuple[datetime, datetime] | None:
    """[desde, hasta) que el ultimo barrido certifica, solo si acabo ok y sin sus ultimos 5 min (ENTREGA_TARDIA). Fuera
    de ahi, sin fila no es cero."""
    if barrido and barrido.get("estado") == "ok" and barrido.get("desde") and barrido.get("hasta"):
        hasta = barrido["hasta"] - ENTREGA_TARDIA
        return (barrido["desde"], hasta) if barrido["desde"] < hasta else None
    return None
