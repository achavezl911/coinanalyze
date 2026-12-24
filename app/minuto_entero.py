"""El minuto cerrado que un colector de operaciones dejo corto, o no escribio, rehecho con lo que oyo orderflow (CAP-4).

Dos procesos oyen las mismas operaciones de Binance y Bybit: app/scalp_collector.py (futuros, futures_trades_agg) o app/ws_collector.py
(contado, spot_trades_agg), y app/orderflow.py. Medido en la muestra del 2026-12-07 al 14: con los dos a 60 s sus volumenes son iguales
hasta el ultimo decimal, y de los minutos cortos de futuros de Binance orderflow tenia enteros 206 de cada 215.

QUIEN ESCRIBE. El colector dueno de la tabla, en una tarea suya, con su cerrojo de servicio y en una transaccion con testigo
(fenced_transaction): cada tabla sigue teniendo un solo proceso que la escribe (K130) y dos no se disputan una fila. De orderflow solo
se lee.

CUANDO. Cada CADA_S, los minutos de hace mas de FIRME_S, que ya nadie va a tocar: el colector escribe el suyo a M+185 s y tira las
operaciones de mas de 120 s. El que sigue en su memoria (una base caida los retiene) espera. Se busca en la base y no en la memoria: un
reinicio en medio no pierde ninguno. Despues la fila dice 60, y ni una rezagada ni el proceso que arranca detras la encogen: el WHERE
de sus escrituras no deja que una con menos segundos pise a una con mas.

QUE LO PRUEBA. orderflow_cobertura en 60 s y definitivo, tambien en el minuto de despues, y que sus celdas sumen las operaciones que
dice: van en la misma transaccion. El total del minuto (orderflow_minuto) es esa misma suma, pero se escribe una vez por hora, tarde para
esto. Las celdas y las operaciones salen de la misma memoria: cuadran tambien si a orderflow le faltan. Por eso se mira el de despues. Del
2026-12-17 al 21, de 219 minutos cortos de BTC en futuros de Binance que orderflow daba por enteros, a 9 les faltaba del 17 al 92 % del
volumen de la vela, y a los 9 les seguia uno que orderflow tenia cortado; otros 8 con el siguiente corto estaban bien y se quedan cortos.
Si orderflow tampoco lo tiene entero no se toca nada, y si nosotros oimos mas que el (HOLGURA), tampoco: no se sabe cual de los dos falla.

LA CUENTA. Contado y futuros de Bybit cuentan lo mismo en los dos sitios: es la de orderflow. En los futuros de Binance nosotros contamos
operaciones y orderflow las trae juntas (aggTrade), de 2 a 6 en cada una. Ahi son las oidas mas las que faltan segun la numeracion de la
bolsa (escucha.faltaron) y, si no se sabe cuantas -un corte, un reinicio-, al menos una: es una cota por abajo, y siempre mayor que la
suma de las filas de 5 s cuando a esas les falta volumen. Con eso CAP-3 usa el total del minuto y no las filas cortas.

LAS GRANDES. En Bybit y en el contado se suman de la cinta de orderflow, operacion a operacion, con el umbral de NUESTRA columna, y solo
si la cinta las trae todas. En los futuros de Binance una grande es otra cosa en cada sitio (una operacion, o varias juntas): se queda lo
que oimos, una cota por abajo, y no se le pone la cifra de la otra. Al contado sin cinta entera no se le toca: sus tres tramos suman el
volumen, y daily_agg guarda el de las institucionales.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)
CADA_S = 20.0
FIRME_S = 190.0  # los 60 del minuto, 125 de gracia y los 5 del volcado
MIRA_S = 3600.0  # lo de antes, con coin-op
HOLGURA = 1.001  # una operacion a caballo de dos minutos cae en uno o en otro segun la junte la bolsa: menos de esto
MEDIANA_USD = 10_000.0  # el tramo medio del contado (ws_collector, Bucket.add)

Clave = tuple[str, datetime]  # (symbol de la tabla, minuto)
# Futuros: (ts, symbol, exchange, compra, venta, grandes de compra, grandes de venta, operaciones). Contado: la de spot_trades_agg.REPONE_SQL
Fila = tuple[Any, ...]


@dataclass(frozen=True)
class Mercado:
    tabla: str
    venues: dict[str, str]  # exchange de la tabla -> venue de orderflow
    juntas: frozenset[str]  # los exchanges que orderflow cuenta por operaciones juntas y nosotros de una en una


FUTUROS = Mercado("futures_trades_agg", {"binance": "binance_usdm", "bybit": "bybit_linear"}, frozenset({"binance"}))
CONTADO = Mercado("spot_trades_agg", {"binance": "binance_spot", "bybit": "bybit_spot"}, frozenset())


async def busca(conn: asyncpg.Connection, m: Mercado, activos: dict[str, str], desde: datetime, hasta: datetime) -> list[asyncpg.Record]:
    """Los minutos de [desde, hasta] que orderflow tiene enteros y aqui dicen menos de 60 s o no estan. Sin operaciones no hay fila que
    poner: esos solo salen si les falta la combinada.
    Las horas van tambien como limites de cada tabla, y las celdas se leen al final, solo las de los cortos: sin eso, con las 88.000 filas
    y las 37 particiones de produccion, leia futures_trades_agg entera y se compilaba (jit) en cada pasada, 0,3 s, o 3 s con plan generico."""
    return await conn.fetch(
        f"""
        WITH cortos AS MATERIALIZED (
          SELECT m.ts, s.symbol, s.activo, v.exchange, v.venue, c.operaciones, a.covered_seconds, a.buy_vol_usd, a.sell_vol_usd
            FROM generate_series($3::timestamptz, $4::timestamptz, interval '1 minute') AS m(ts)
           CROSS JOIN unnest($1::text[], $2::text[]) AS s(symbol, activo)
           CROSS JOIN unnest($5::text[], $6::text[]) AS v(exchange, venue)
            JOIN orderflow_cobertura c ON c.symbol = s.activo AND c.ts = m.ts AND c.venue = v.venue AND c.segundos = 60 AND c.definitivo
                                      AND c.ts >= $3 AND c.ts <= $4
            JOIN orderflow_cobertura d ON d.symbol = s.activo AND d.ts = m.ts + interval '1 minute' AND d.venue = v.venue
                                      AND d.segundos = 60 AND d.definitivo AND d.ts > $3 AND d.ts <= $4::timestamptz + interval '1 minute'
            LEFT JOIN {m.tabla} a ON a.symbol = s.symbol AND a.exchange = v.exchange AND a.interval = '1min' AND a.ts = m.ts
                                 AND a.ts >= $3 AND a.ts <= $4
            LEFT JOIN {m.tabla} t ON t.symbol = s.symbol AND t.exchange = 'combined' AND t.interval = '1min' AND t.ts = m.ts
                                 AND t.ts >= $3 AND t.ts <= $4
           WHERE (a.ts IS NULL OR a.covered_seconds < 60) AND (c.operaciones > 0 OR t.covered_seconds IS DISTINCT FROM 60))
        SELECT a.ts, a.symbol, a.activo, a.exchange, a.venue, a.operaciones, a.covered_seconds,
               coalesce(a.buy_vol_usd, 0) AS compra, coalesce(a.sell_vol_usd, 0) AS venta,
               coalesce(o.compra, 0)::float8 AS of_compra, coalesce(o.venta, 0)::float8 AS of_venta
          FROM cortos a
         CROSS JOIN LATERAL (SELECT sum(x.compra_usd) AS compra, sum(x.venta_usd) AS venta, sum(x.compras + x.ventas) AS n
                               FROM orderflow_celda x WHERE x.symbol = a.activo AND x.ts = a.ts AND x.venue = a.venue) o
         WHERE coalesce(o.n, 0) = a.operaciones
         ORDER BY a.ts, a.symbol, a.exchange
        """,
        list(activos), list(activos.values()), desde, hasta, list(m.venues), list(m.venues.values()),
    )


async def _tramos(conn: asyncpg.Connection, r: asyncpg.Record, umbral: float) -> asyncpg.Record | None:
    """Los tres tramos por tamano de la cinta de ese minuto, o None si no trae todas sus operaciones."""
    t = await conn.fetchrow(
        """
        SELECT count(*) AS n,
               coalesce(sum(usd) FILTER (WHERE compra AND usd::float8 >= $4), 0)::float8 AS grande_compra,
               coalesce(sum(usd) FILTER (WHERE NOT compra AND usd::float8 >= $4), 0)::float8 AS grande_venta,
               coalesce(sum(usd) FILTER (WHERE compra AND usd::float8 >= $5 AND usd::float8 < $4), 0)::float8 AS media_compra,
               coalesce(sum(usd) FILTER (WHERE NOT compra AND usd::float8 >= $5 AND usd::float8 < $4), 0)::float8 AS media_venta,
               coalesce(sum(usd) FILTER (WHERE compra AND usd::float8 < least($4, $5)), 0)::float8 AS menor_compra,
               coalesce(sum(usd) FILTER (WHERE NOT compra AND usd::float8 < least($4, $5)), 0)::float8 AS menor_venta
          FROM orderflow_cinta
         WHERE symbol = $1 AND venue = $2 AND ts >= $3 AND ts < $3::timestamptz + interval '1 minute'
        """,
        r["activo"], r["venue"], r["ts"], umbral, MEDIANA_USD,
    )
    return t if t["n"] == r["operaciones"] else None


async def _oido_en_futuros(conn: asyncpg.Connection, r: asyncpg.Record) -> tuple[Any, ...]:
    """(operaciones, compra, venta, grandes de compra, grandes de venta) que oimos ese minuto: lo mayor entre su fila y la suma de las
    de 5 s, que tras un reinicio guardan lo que oyeron los dos procesos."""
    return tuple(await conn.fetchrow(
        """
        SELECT greatest(a.n, r.n)::integer, greatest(a.compra, r.compra), greatest(a.venta, r.venta), greatest(a.gc, r.gc),
               greatest(a.gv, r.gv)
          FROM (SELECT coalesce(sum(trade_count), 0) AS n, coalesce(sum(buy_vol_usd), 0) AS compra, coalesce(sum(sell_vol_usd), 0) AS venta,
                       coalesce(sum(large_buy_usd), 0) AS gc, coalesce(sum(large_sell_usd), 0) AS gv
                  FROM futures_trades_agg WHERE symbol = $1 AND exchange = $2 AND interval = '1min' AND ts = $3) a,
               (SELECT coalesce(sum(trade_count), 0) AS n, coalesce(sum(buy_vol_usd), 0) AS compra, coalesce(sum(sell_vol_usd), 0) AS venta,
                       coalesce(sum(large_buy_usd), 0) AS gc, coalesce(sum(large_sell_usd), 0) AS gv
                  FROM futures_trades_realtime
                 WHERE symbol = $1 AND exchange = $2 AND ts >= $3 AND ts < $3::timestamptz + interval '1 minute') r
        """,
        r["symbol"], r["exchange"], r["ts"],
    ))


def cuenta(oidas: int, faltaron: int, falta_volumen: bool, juntas: int) -> int:
    """Las operaciones de un minuto de futuros de Binance: las oidas y las que faltan, al menos una si falta volumen. Nunca menos que las
    que orderflow trae, cada una con una o varias dentro."""
    return max(oidas + max(faltaron, int(falta_volumen)), juntas)


async def fila_de_futuros(conn: asyncpg.Connection, r: asyncpg.Record, umbral: float, faltaron: int) -> Fila | None:
    """La fila entera de ese minuto, o None si oimos mas que orderflow."""
    n, compra, venta, g_compra, g_venta = await _oido_en_futuros(conn, r)
    if compra > r["of_compra"] * HOLGURA or venta > r["of_venta"] * HOLGURA:
        return None
    if r["exchange"] in FUTUROS.juntas:
        n = cuenta(n, faltaron, r["of_compra"] + r["of_venta"] > (compra + venta) * (1 + 1e-9), r["operaciones"])
    else:
        n = r["operaciones"]
        if (t := await _tramos(conn, r, umbral)) is not None:
            g_compra, g_venta = t["grande_compra"], t["grande_venta"]
    return r["ts"], r["symbol"], r["exchange"], r["of_compra"], r["of_venta"], g_compra, g_venta, n


async def fila_de_contado(conn: asyncpg.Connection, r: asyncpg.Record, umbral: float) -> Fila | None:
    """La fila entera de ese minuto (spot_trades_agg.REPONE_SQL), o None si oimos mas que orderflow o su cinta no trae todas."""
    if r["compra"] > r["of_compra"] * HOLGURA or r["venta"] > r["of_venta"] * HOLGURA or (t := await _tramos(conn, r, umbral)) is None:
        return None
    return (r["ts"], r["symbol"], r["exchange"], r["of_compra"], r["of_venta"], t["grande_compra"], t["grande_venta"],
            t["media_compra"], t["media_venta"], t["menor_compra"], t["menor_venta"], r["operaciones"])


async def con_los_dos_enteros(conn: asyncpg.Connection, m: Mercado, activos: dict[str, str], claves: list[Clave]) -> dict[Clave, list[str]]:
    """De esos minutos, los que tienen los dos mercados enteros: cada uno con su fila de 60, o sin fila y con orderflow diciendo que lo oyo
    entero y no opero nadie. Con cada minuto, los que callaron, que es lo que piden las sentencias de la fila combinada."""
    filas = await conn.fetch(
        f"""
        SELECT k.symbol, k.ts, coalesce(array_agg(v.exchange) FILTER (WHERE a.ts IS NULL), ARRAY[]::text[]) AS callados
          FROM unnest($1::text[], $2::text[], $3::timestamptz[]) AS k(symbol, activo, ts)
         CROSS JOIN unnest($4::text[], $5::text[]) AS v(exchange, venue)
          LEFT JOIN {m.tabla} a ON a.symbol = k.symbol AND a.exchange = v.exchange AND a.interval = '1min' AND a.ts = k.ts
          LEFT JOIN orderflow_cobertura c ON c.symbol = k.activo AND c.ts = k.ts AND c.venue = v.venue
         GROUP BY k.symbol, k.ts
        HAVING bool_or(a.ts IS NOT NULL)
           AND bool_and(coalesce(CASE WHEN a.ts IS NULL THEN c.segundos = 60 AND c.definitivo AND c.operaciones = 0
                                      ELSE a.covered_seconds = 60 END, false))
        """,
        [s for s, _ in claves], [activos[s] for s, _ in claves], [t for _, t in claves], list(m.venues), list(m.venues.values()),
    )
    return {(r["symbol"], r["ts"]): r["callados"] for r in filas}


@dataclass
class Rehace:
    """La tarea de un colector. `umbral(symbol)`: el de su columna de grandes. `en_memoria()`: los minutos (symbol, segundos) que aun no ha
    escrito. `escribe(conn, filas)` y `combina(conn, callados)`: sus sentencias. `faltaron(symbol, exchange, minuto)`: los numeros de la bolsa que no llegaron."""

    mercado: Mercado
    activos: dict[str, str]
    umbral: Callable[[str], float]
    en_memoria: Callable[[], Awaitable[set[tuple[str, int]]]]
    escribe: Callable[[asyncpg.Connection, list[Fila]], Awaitable[None]]
    combina: Callable[[asyncpg.Connection, dict[Clave, list[str]]], Awaitable[None]]
    faltaron: Callable[[str, str, int], int] = lambda _symbol, _exchange, _minuto: 0
    dichos: dict[tuple[str, str, datetime], None] = field(default_factory=dict)  # los que no se pueden rehacer, dichos una vez

    async def pasada(self, pool: asyncpg.Pool, ownership: ServiceOwnership | None, ahora: datetime | None = None) -> int:
        """Mira los minutos de la ultima hora y rehace los que puede, todos en una transaccion. Cuantos."""
        ultimo = ((ahora or datetime.now(UTC)) - timedelta(seconds=FIRME_S)).replace(second=0, microsecond=0)
        filas, rehechos, tocados = [], [], set()
        async with pool.acquire() as conn, fenced_transaction(conn, ownership):
            await conn.execute("SET LOCAL statement_timeout = '5s'")
            await conn.execute("SET LOCAL lock_timeout = '2s'")
            # Antes que la base: el minuto que ya no este en la memoria esta escrito, y se lee ya escrito.
            esperan = await self.en_memoria()
            for r in await busca(conn, self.mercado, self.activos, ultimo - timedelta(seconds=MIRA_S), ultimo):
                symbol, exchange, minuto = r["symbol"], r["exchange"], int(r["ts"].timestamp())
                if (symbol, minuto) in esperan:
                    continue
                if r["operaciones"] == 0 and r["covered_seconds"] is None:
                    tocados.add((symbol, r["ts"]))
                    continue
                if self.mercado is FUTUROS:
                    fila = await fila_de_futuros(conn, r, self.umbral(symbol), self.faltaron(symbol, exchange, minuto))
                else:
                    fila = await fila_de_contado(conn, r, self.umbral(symbol))
                if fila is not None:
                    filas.append(fila)
                    rehechos.append(r)
                    tocados.add((symbol, r["ts"]))
                elif (symbol, exchange, r["ts"]) not in self.dichos:
                    self.dichos[symbol, exchange, r["ts"]] = None
                    LOGGER.warning("minuto_sin_rehacer %s", self._dice(r))
            if filas:
                await self.escribe(conn, filas)
            if tocados and (enteros := await con_los_dos_enteros(conn, self.mercado, self.activos, sorted(tocados))):
                await self.combina(conn, enteros)
        for r in rehechos:
            LOGGER.info("minuto_rehecho %s", self._dice(r))
        while len(self.dichos) > 1000:
            del self.dichos[next(iter(self.dichos))]
        return len(filas)

    def _dice(self, r: asyncpg.Record) -> str:
        teniamos = "sin fila" if r["covered_seconds"] is None else f"{r['covered_seconds']} s"
        return (f"tabla={self.mercado.tabla} {r['exchange']} {r['symbol']} {r['ts']:%m-%dT%H:%MZ}: {teniamos}, compra y venta "
                f"{r['compra']:.0f}/{r['venta']:.0f} USD; orderflow, entero, {r['of_compra']:.0f}/{r['of_venta']:.0f}")

    async def siempre(self, pool: asyncpg.Pool, ownership: ServiceOwnership | None) -> None:
        """Una pasada cada CADA_S. Lo que falle se dice y se reintenta en la siguiente: no puede parar la escucha."""
        while True:
            await asyncio.sleep(CADA_S)
            try:
                await self.pasada(pool, ownership)
            except ServiceOwnershipLost:
                raise
            except Exception:
                LOGGER.exception("minuto_rehecho_failed tabla=%s", self.mercado.tabla)
