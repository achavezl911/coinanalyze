"""Hasta que barra de una serie ya se ha podido escribir, y cuantas hay de las que tendria que haber (LEC-1, TAB1-N19 y TAB1-N17).

Contar «los ultimos 15 minutos» hasta ahora echa en falta barras que nadie ha podido escribir todavia: la que no ha cerrado y la que esta en
camino. Sanas, las series de 5 minutos salian al 66,7 % y las velas de 1 minuto al 93 %. Aqui la cuenta acaba en la ultima barra que ya
tendria que estar, como el esfuerzo de las barreras (app/presion.py, TAB1-N1), y una barra que falta sigue faltando."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.metrics import cobertura_suficiente

# Desde que EMPIEZA la barra hasta que tiene que estar en la tabla. La de 1 min: su minuto y los dos que ya se le dan para llegar
# (PRICE_CADENCE + PRECIO_HOLGURA, app/scalp_logic.py). Las de 5 min (interes abierto y funding): su tramo, una pasada entera de la ingesta
# (300 s, CADENCIAS_S de app/db.py) y uno de escritura; lo normal llega a 618 s (OI_HOLGURA, app/scalp_logic.py). Las ata una prueba.
LLEGA = {60: timedelta(seconds=180), 300: timedelta(seconds=660)}
ORIGEN = datetime(1970, 1, 1, tzinfo=UTC)
MINUTO = timedelta(minutes=1)


def ultima_escrita(ahora: datetime, paso_s: int) -> datetime:
    """El principio de la ultima barra que ya tiene que estar; con el borde dentro."""
    t = ahora - LLEGA[paso_s]
    return t - (t - ORIGEN) % timedelta(seconds=paso_s)


async def barras(conn: asyncpg.Connection, tabla: str, filtro: str, symbol: str, paso_s: int, ventana_s: int, ahora: datetime, vistas: int) -> int:
    """Las que hay de las ventana_s // paso_s ultimas que ya tendrian que estar. Sin ninguna en los ultimos `ventana_s` (`vistas`) son cero, que
    esta parada, salvo que la ultima esperada este: una de 5 min que tarda lo normal pasa asi unos segundos. `tabla` y `filtro`, de FEED_DEFINITIONS."""
    ultima = ultima_escrita(ahora, paso_s)
    f = await conn.fetchrow(
        f"SELECT COUNT(*)::int AS hay, COALESCE(bool_or(ts = $3), false) AS al_dia FROM {tabla} "  # noqa: S608
        f"WHERE symbol=$1 AND ts > $2 AND ts <= $3 AND {filtro}",
        symbol, ultima - timedelta(seconds=ventana_s), ultima)
    return f["hay"] if vistas or f["al_dia"] else 0


def tope_minutos(corte: datetime, ahora: datetime | None = None) -> datetime:
    """El principio del ultimo minuto cerrado al corte que ya ha podido llegar."""
    return min(corte - MINUTO, ultima_escrita(ahora or datetime.now(UTC), 60))


def minutos(desde: datetime, tope: datetime, hay: int | None) -> dict[str, Any]:
    """Cuantas velas de 1 minuto hay de las que tendria que haber entre `desde` y `tope`, los dos dentro. Por debajo del 98 % (la vara de
    todos, V-12) la cifra que sale de ellas es «parcial». Recien empezado el tramo no se espera ninguna y no se juzga."""
    tendria = max(0, (tope - desde) // MINUTO + 1)
    if hay is None or not tendria:
        return {"minutes_found": hay, "minutes_expected": tendria, "coverage_status": None}
    return {"minutes_found": hay, "minutes_expected": tendria, "coverage_status": "completo" if cobertura_suficiente(hay, tendria) else "parcial"}
