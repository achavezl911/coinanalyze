"""T41 PR-4 · el ratio de POSICIONES de las cuentas grandes de Binance USDT-M (ratio_posiciones_grandes).

La fuente (publica, sin clave) es GET /futures/data/topLongShortPositionRatio de fapi.binance.com, period=5m. Solo
conserva 30 dias: lo que no se guarda se pierde (P22). Cohorte, segun Fable T41 (F5): el 20 % de usuarios con mas
margen, contando POSICIONES y no cuentas (long_short_ratio, del proveedor, cuenta cuentas de todos).

Medido contra la fuente el 2026-12-12 desde 143 (10 llamadas con curl; la respuesta recortada, en
tests/fixtures/binance_top_posiciones_20261212.json):
- Campos: symbol, longAccount, shortAccount, longShortRatio (los tres en texto) y timestamp (ms). longAccount y
  shortAccount son FRACCIONES (0.6039 + 0.3961 = 1) aunque se llamen «Account»; pct_largo = longAccount x 100.
  longShortRatio = longAccount / shortAccount (1.5247 contra 0.6039/0.3961 = 1.52462).
- startTime y endTime son inclusivos (30 min pedidos = 7 filas). Sin endTime, startTime no acota: da las ultimas.
- Historia: startTime 31 dias atras -> 400 «parameter 'startTime' is invalid»; 30 dias menos 10 min -> 200 con datos.
  La ventana de 29 dias (DIAS) cabe con un dia de margen.
- Retraso: la fila de timestamp T es la foto en T, no un bucket que cierra en T+5. La de 15:45Z ya estaba a las
  15:49:19Z; la de 15:55Z no estaba a las 15:56:30Z (+1:30) y si a las 15:58:00Z (+3:00). Sale entre 1,5 y 3 min
  despues de T. La vuelta pide hasta borde(ahora) - 5 min: con OFFSET_S = 120 corre en los minutos 2/17/32/47, y el
  ultimo bucket que pide (el :55 a las :02) lleva fuera >= 4 min.

Cada vuelta (CADENCIA_S, fuera del minuto 5 de la foto de opciones) calcula por activo los buckets de 5 min que FALTAN
en los ultimos DIAS dias y pide solo esos tramos, en paginas de <= PAGINA buckets. En regimen es una llamada por activo;
tras un corte rellena sola. Corre como tarea propia del servicio de ingesta (app/ingest.py), fuera de las criticas: un
fallo de la fuente es un WARNING y la vuelta siguiente lo reintenta; pipeline_heartbeat no se toca."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import asyncpg
import httpx

from app.config import Settings
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)

URL = "https://fapi.binance.com/futures/data/topLongShortPositionRatio"
USER_AGENT = "CoinalyzeOperatorDashboard/1.5.0 (top-position-ratio; contact: local-operator)"
VENUE = "binance_usdm"
# symbol de la tabla (el mismo que long_short_ratio) -> symbol de la fuente
SIMBOLOS: dict[str, str] = {"BTCUSDT_PERP.A": "BTCUSDT", "ETHUSDT_PERP.A": "ETHUSDT", "SOLUSDT_PERP.A": "SOLUSDT"}
PASO = timedelta(minutes=5)
DIAS = 29
PAGINA = 500
MAX_LLAMADAS = 60
PAUSA_S = 0.3
TIMEOUT_S = 20.0
CADENCIA_S = 900
OFFSET_S = 120  # minutos 2/17/32/47: la fuente publica T entre 1,5 y 3 min despues (docstring)
# T41-R1 C5: en Decimal, sin el borde de float (0.5/0.5 con ratio 1.0100 da 0.010000000000000009 > 0.01 en float)
SUMA_TOL = Decimal("0.5")  # pct_largo + pct_corto = 100 +- 0,5
RATIO_TOL = Decimal("0.01")  # ratio = pct_largo / pct_corto +- 1 %
# Un bucket que la fuente no da y es mas viejo que esto ya no llegara: se cuenta como perdido y no se pide mas.
PERDIDO_TRAS = timedelta(hours=1)
# OJO3-05 · una respuesta 200 sin NI UNA fila de un tramo de varios buckets no dice que la fuente no los tenga: puede contestar vacio
# estando enferma, y darlos por perdidos ahi es para siempre (solo guarda 30 dias). Se vuelve a pedir, VACIAS_MAX veces en total y cada
# vez mas tarde: a los 15 min (la vuelta siguiente), y luego tras 40 min, 2 h 40 min y 10 h 40 min; casi 15 h en total. Un bucket suelto que
# la fuente no da, o el que se salta entre otros que si da, se pierde a la primera, como siempre.
VACIAS_MAX = 5
VACIA_PAUSA = timedelta(minutes=10)

FALTAN_SQL = """
SELECT g.ts FROM generate_series($2::timestamptz, $3::timestamptz, interval '5 minutes') AS g(ts)
 WHERE NOT EXISTS (SELECT 1 FROM ratio_posiciones_grandes r WHERE r.symbol = $1 AND r.venue = $4 AND r.ts = g.ts)
 ORDER BY g.ts"""
INSERT_SQL = """
INSERT INTO ratio_posiciones_grandes(ts, symbol, venue, pct_largo, pct_corto, ratio) VALUES ($1, $2, $3, $4, $5, $6)
ON CONFLICT (symbol, venue, ts) DO NOTHING"""

# Estado del proceso: los buckets que la fuente no dio (no se piden mas) y la pausa que pidio un 429/418.
_perdidos: set[tuple[str, datetime]] = set()
# Las respuestas vacias que lleva cada bucket y desde cuando se puede volver a pedir (OJO3-05).
_vacios: dict[tuple[str, datetime], tuple[int, datetime]] = {}
_pausa_hasta = 0.0


class Frenado(Exception):
    """La fuente pidio parar (429 o 418): se corta la vuelta entera."""

    def __init__(self, status: int, retry_after: float | None) -> None:
        super().__init__(f"HTTP {status} retry_after={retry_after}")
        self.status = status
        self.retry_after = retry_after


def borde(ts: datetime) -> datetime:
    """El inicio del bucket de 5 min que contiene ts (UTC)."""
    ts = ts.astimezone(UTC)
    return ts.replace(minute=ts.minute - ts.minute % 5, second=0, microsecond=0)


def tramos(faltan: Iterable[datetime]) -> list[tuple[datetime, datetime]]:
    """Los buckets que faltan, ordenados, en tramos contiguos de como mucho PAGINA buckets: (primero, ultimo)."""
    out: list[tuple[datetime, datetime]] = []
    ini = fin = None
    n = 0
    for ts in faltan:
        if ini is not None and ts == fin + PASO and n < PAGINA:
            fin, n = ts, n + 1
            continue
        if ini is not None:
            out.append((ini, fin))
        ini = fin = ts
        n = 1
    if ini is not None:
        out.append((ini, fin))
    return out


def _dec(valor: Any) -> Decimal | None:
    if isinstance(valor, bool) or not isinstance(valor, str | int | float):
        return None
    try:
        d = Decimal(str(valor))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def filas_de(datos: Any, simbolo: str, ahora: datetime) -> tuple[list[tuple[Any, ...]], int]:
    """Las filas validas de una respuesta para el symbol de la tabla y cuantas se descartaron (C4). Nunca un dato
    ausente como 0: la fila con un campo que falta o no cuadra se descarta entera."""
    if not isinstance(datos, list):
        raise ValueError("la respuesta no es una lista")
    filas: list[tuple[Any, ...]] = []
    descartadas = 0
    for x in datos:
        fila = _fila(x, simbolo, ahora)
        if fila is None:
            descartadas += 1
        else:
            filas.append(fila)
    return filas, descartadas


def _fila(x: Any, simbolo: str, ahora: datetime) -> tuple[Any, ...] | None:
    if not isinstance(x, Mapping) or x.get("symbol") != SIMBOLOS[simbolo]:
        return None
    largo, corto, ratio = _dec(x.get("longAccount")), _dec(x.get("shortAccount")), _dec(x.get("longShortRatio"))
    ms = x.get("timestamp")
    if largo is None or corto is None or ratio is None or isinstance(ms, bool) or not isinstance(ms, int):
        return None
    pct_largo, pct_corto = largo * 100, corto * 100
    if not (0 <= pct_largo <= 100 and 0 <= pct_corto <= 100) or ratio < 0 or pct_corto == 0:
        return None
    if abs(pct_largo + pct_corto - 100) > SUMA_TOL:
        return None
    if abs(ratio - pct_largo / pct_corto) > RATIO_TOL * pct_largo / pct_corto:
        return None
    if ms % 300_000 != 0:
        return None
    try:
        ts = datetime.fromtimestamp(ms / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None
    if ts >= ahora:
        return None
    valores = (float(pct_largo), float(pct_corto), float(ratio))
    if not all(math.isfinite(v) for v in valores):
        return None
    return (ts, simbolo, VENUE, *valores)


def devueltos(datos: Any, simbolo: str) -> set[datetime] | None:
    """T41-R1 C5: los buckets que la fuente DEVOLVIO para el symbol, validos o no. None si alguna fila no deja leer su
    bucket (otra forma): entonces no se puede decir que bucket falta y ninguno del tramo se da por perdido."""
    if not isinstance(datos, list):
        return None
    out: set[datetime] = set()
    for x in datos:
        if not isinstance(x, Mapping):
            return None
        if x.get("symbol") != SIMBOLOS[simbolo]:
            continue
        ms = x.get("timestamp")
        if isinstance(ms, bool) or not isinstance(ms, int):
            return None
        try:
            out.add(datetime.fromtimestamp(ms / 1000, UTC))
        except (OverflowError, OSError, ValueError):
            return None
    return out


async def _pide(client: httpx.AsyncClient, simbolo: str, ini: datetime, fin: datetime) -> Any:
    params = {"symbol": SIMBOLOS[simbolo], "period": "5m", "limit": PAGINA,
              "startTime": int(ini.timestamp() * 1000), "endTime": int(fin.timestamp() * 1000)}
    r = await client.get(URL, params=params)
    if r.status_code in (418, 429):
        try:
            espera = float(r.headers["Retry-After"])
        except (KeyError, ValueError):
            espera = None
        raise Frenado(r.status_code, espera)
    r.raise_for_status()
    return json.loads(r.text)


async def vuelta(
    pool: asyncpg.Pool,
    settings: Settings,
    *,
    ownership: ServiceOwnership | None = None,
    ahora: datetime | None = None,
    client: httpx.AsyncClient | None = None,
    pausa_s: float = PAUSA_S,
) -> dict[str, Any]:
    """Una vuelta: por activo, los tramos que faltan y su insercion. Ninguna excepcion de la fuente sale de aqui."""
    global _pausa_hasta
    ahora = (ahora or datetime.now(UTC)).astimezone(UTC)
    res = {"n": 0, "filas": 0, "llamadas": 0, "max_s": 0.0, "descartadas": 0, "perdidos": 0, "reintento": 0,
           "frenado": False}
    if time.monotonic() < _pausa_hasta:
        LOGGER.warning("ratio_posiciones_frenado quedan_s=%.0f", _pausa_hasta - time.monotonic())
        res["frenado"] = True
        return res
    hasta = borde(ahora) - PASO  # sin el bucket en curso
    desde = borde(ahora - timedelta(days=DIAS))  # DIAS x 288 buckets
    for clave in [k for k in _perdidos if k[1] < desde]:
        _perdidos.discard(clave)
    for clave in [k for k in _vacios if k[1] < desde]:
        del _vacios[clave]
    propio = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        for simbolo in SIMBOLOS:
            async with pool.acquire() as conn:
                faltan = [r["ts"] for r in await conn.fetch(FALTAN_SQL, simbolo, desde, hasta, VENUE)]
            faltan = [ts for ts in faltan if (simbolo, ts) not in _perdidos
                      and ((simbolo, ts) not in _vacios or _vacios[simbolo, ts][1] <= ahora)]
            res["n"] += len(faltan)
            for ini, fin in tramos(faltan):
                if res["llamadas"] >= MAX_LLAMADAS:
                    break
                if res["llamadas"]:
                    await asyncio.sleep(pausa_s)
                res["llamadas"] += 1
                t0 = time.perf_counter()
                try:
                    datos = await _pide(client, simbolo, ini, fin)
                    filas, descartadas = filas_de(datos, simbolo, ahora)
                    dados = devueltos(datos, simbolo)
                except Frenado as exc:
                    if exc.retry_after is not None:
                        _pausa_hasta = time.monotonic() + exc.retry_after
                    LOGGER.warning("ratio_posiciones_frenado status=%d retry_after=%s", exc.status, exc.retry_after)
                    res["frenado"] = True
                    return res
                except Exception as exc:  # timeout, 4xx, 5xx, JSON roto: se reintenta en la vuelta siguiente
                    LOGGER.warning("ratio_posiciones_fuente_failed symbol=%s desde=%s error=%s: %s",
                                   simbolo, ini.isoformat(), type(exc).__name__, str(exc)[:160])
                    continue
                finally:
                    res["max_s"] = max(res["max_s"], time.perf_counter() - t0)
                filas = [f for f in filas if ini <= f[0] <= fin]
                res["descartadas"] += descartadas
                if filas:
                    async with pool.acquire() as conn:
                        async with fenced_transaction(conn, ownership):
                            await conn.executemany(INSERT_SQL, filas)
                    res["filas"] += len(filas)
                # T41-R1 C5: perdido es solo el bucket que la fuente NO devolvio; el que devolvio y se descarto (o
                # cualquiera del tramo, si una fila no deja leer su bucket) se vuelve a pedir en la vuelta siguiente
                vistos = {f[0] for f in filas}
                sin_nada = fin > ini and dados is not None and not any(ini <= ts <= fin for ts in dados)
                ts = ini
                while ts <= fin:
                    if ts not in vistos and ts <= ahora - PERDIDO_TRAS:
                        veces = 1 + (_vacios[simbolo, ts][0] if (simbolo, ts) in _vacios else 0)
                        if dados is None or ts in dados:
                            res["reintento"] += 1
                        elif sin_nada and veces < VACIAS_MAX:
                            _vacios[simbolo, ts] = (veces, ahora + VACIA_PAUSA * 4 ** (veces - 1))
                            res["reintento"] += 1
                        else:
                            _vacios.pop((simbolo, ts), None)
                            _perdidos.add((simbolo, ts))
                            res["perdidos"] += 1
                    ts += PASO
    finally:
        if propio:
            await client.aclose()
        if res["descartadas"]:
            LOGGER.warning("ratio_posiciones_descartadas n=%d reintento=%d", res["descartadas"], res["reintento"])
        elif res["reintento"]:
            LOGGER.warning("ratio_posiciones_vacia n=%d: la fuente contesto sin filas y se vuelve a pedir", res["reintento"])
        if res["perdidos"]:
            LOGGER.warning("ratio_posiciones_perdido n=%d", res["perdidos"])
        LOGGER.info("ratio_posiciones n=%d filas=%d llamadas=%d max_s=%.2f",
                    res["n"], res["filas"], res["llamadas"], res["max_s"])
    return res


async def vuelta_segura(pool: asyncpg.Pool, settings: Settings, *, ownership: ServiceOwnership | None = None) -> None:
    """La vuelta para run_aligned_feed: un fallo de la base se registra y se sigue (como opciones_oi.vuelta)."""
    try:
        await vuelta(pool, settings, ownership=ownership)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("ratio_posiciones_failed")
