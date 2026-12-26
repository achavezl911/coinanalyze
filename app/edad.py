"""Hasta cuando el ultimo dato de una serie se puede llamar «actual» (TAB-1, F6).

La vara es la que ya juzga cada feed (_feed_status, app/scalp_logic.py): tres veces su cadencia, contadas desde que EMPIEZA su ultima barra y
con el borde dentro. Pasado eso la cifra no es la de ahora y se calla. En el funding va ademas su hora, haya cifra o no."""

from __future__ import annotations

from datetime import datetime, timedelta

import asyncpg

from app.metrics import optional_finite

BARRAS = 3
VELA_1M, TASA_5M = timedelta(minutes=1), timedelta(minutes=5)


def es_actual(ts: datetime | None, ahora: datetime, cadencia: timedelta) -> bool:
    return ts is not None and ahora - ts <= BARRAS * cadencia


async def vela_actual(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> tuple[float | None, datetime | None]:
    """El cierre de la ultima vela de 1 minuto y a que hora empieza; sin cierre si no la hay o si empezo hace mas de tres minutos."""
    return _vela(ahora, await conn.fetchrow(
        "SELECT ts, close FROM ohlcv WHERE symbol=$1 AND interval='1min' ORDER BY ts DESC LIMIT 1", symbol))


async def vela_cerrada(conn: asyncpg.Connection, symbol: str, corte: datetime) -> tuple[float | None, datetime | None]:
    """Lo mismo para una lectura con su corte (LEC-1): la ultima vela cerrada entonces, con la misma vara contada desde el."""
    return _vela(corte, await conn.fetchrow(
        "SELECT ts, close FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts <= $2::timestamptz-interval '1 minute' ORDER BY ts DESC LIMIT 1",
        symbol, corte))


def _vela(ahora: datetime, f: asyncpg.Record | None) -> tuple[float | None, datetime | None]:
    return (optional_finite(f["close"]) if f and es_actual(f["ts"], ahora, VELA_1M) else None), f["ts"] if f else None


def sin_precio(precio: float | None, ts: datetime | None) -> str | None:
    """Por que no hay precio actual, o None si lo hay."""
    if precio is not None:
        return None
    if ts is None:
        return "sin precio actual: no hay ninguna vela de 1 minuto cerrada"
    return f"sin precio actual: la ultima vela de 1 minuto cerrada es la de las {ts:%Y-%m-%d %H:%M}Z, y pasados {BARRAS} minutos no es la de ahora"


async def precio_actual(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> float | None:
    return (await vela_actual(conn, symbol, ahora))[0]


async def funding_actual(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> tuple[float | None, str | None]:
    """(la tasa, la hora de su barra): la tasa es None pasado el limite; la hora va siempre que haya una fila."""
    return _tasa(ahora, await conn.fetchrow(
        "SELECT ts, fr_close AS tasa FROM funding_rate WHERE symbol=$1 AND interval='5min' ORDER BY ts DESC LIMIT 1", symbol))


async def funding_previsto(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> tuple[float | None, str | None]:
    """Lo mismo con la tasa prevista."""
    return _tasa(ahora, await conn.fetchrow(
        "SELECT ts, pfr_close AS tasa FROM predicted_funding_rate WHERE symbol=$1 AND interval='5min' ORDER BY ts DESC LIMIT 1", symbol))


def _tasa(ahora: datetime, f: asyncpg.Record | None) -> tuple[float | None, str | None]:
    if f is None:
        return None, None
    return optional_finite(f["tasa"]) if es_actual(f["ts"], ahora, TASA_5M) else None, f["ts"].isoformat()
