"""Fase 2 PR 1 (C2/C3) · el canal de liquidaciones MUDO: el websocket sigue abierto y no trae ni un evento.

En 140, del 11-16 15:30 al 11-18 02:05 el colector estuvo arriba 20 h 49 min con el canal mudo: el latido seguia
«ok» (la conexion estaba abierta) y el registro de huecos no vio nada. Un reloj de silencio no sirve (los silencios
naturales llegan a 47 min en binance y 104 en bybit): la prueba es OTRA fuente. El agregado de 5 min de Coinalyze
(tabla `liquidations`, app/ingest.py upsert_liquidations) dice cuanto se liquido en la hora; si fue mucho y el tiempo
real de un venue no tiene ni un evento, esa hora se perdio en ese venue.

Con la hora cerrada, la mentira podia durar 2 h 10 min. En binance basta un cubo de 5 min (LR5, UMBRAL_CUBO_USD): el
mismo hueco, el mismo aviso y la misma reconexion, antes. En bybit no: se queda con la hora.

Lo juzga el colector en monitor() (app/scalp_collector.py, CANAL_MUDO_CADA_S) sobre las ultimas MIRA_ATRAS horas, y a
mano el historico (C3):
    python -m app.liq_canal_mudo --desde 2026-11-13 --hasta 2026-12-14            # solo muestra
    python -m app.liq_canal_mudo --desde 2026-11-13 --hasta 2026-12-14 --escribe  # escribe en data_gap
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from app.data_gaps import record_event_stream_loss
from app.metrics import barrido_de_liquidaciones

LOGGER = logging.getLogger(__name__)

# EL UMBRAL. Medido en 140 (operador, 12-13, 30 d) por hora cerrada y venue contra la suma de los 3 simbolos del
# agregado: fuera de caidas binance nunca tuvo una hora con 0 eventos, y bybit 4, con un agregado maximo de 63.586 USD.
# Dentro de las dos caidas reales el agregado por hora llega a 23 MUSD con 0 eventos. 250.000 deja ~4x de margen sobre
# la hora tranquila mas cargada de bybit.
UMBRAL_AGREGADO_USD = 250_000.0
# «0 eventos», no «pocos»: un solo evento en la hora prueba que el canal trae datos. Una perdida parcial (el canal
# que trae uno de cada diez) no se juzga aqui.
EVENTOS_MUDO = 0
VENUES = ("binance", "bybit")
# EL CUBO (LR5). 25.000 USD de liquidaciones de binance en un cubo de 5 min del proveedor, los tres simbolos juntos, y ni
# un evento en directo de binance en el cubo ni en el minuto de cada lado. Medido en 140 (AUD-LR3, 12-22): 0 falsas
# alarmas en los 4.789 cubos desde el 11-19, y los 17 que salen antes, todos dentro de las caidas reales del 11-13 al 11-18.
# SOLO BINANCE: es lo que mide la tabla `liquidations`, y en bybit un reloj no sirve. Tuvo 41 silencios naturales de mas
# de 45 min, el mas largo de 104: con un cubo se declararia mudo un canal que no tenia nada que traer.
UMBRAL_CUBO_USD = 25_000.0
VENUE_CUBO = "binance"
CUBO = timedelta(minutes=5)
MARGEN_CUBO = timedelta(minutes=1)
# La hora solo se juzga cuando su agregado esta completo. NO se cuentan sus 12 filas de 5 min: Coinalyze no publica
# el cubo sin liquidaciones (en 140, de las 35 horas >= 250 k dentro de las dos caidas solo 9 tienen los 12 cubos).
# La completitud la certifica el barrido de la ingesta: su latido, `ok`, con source_cutoff_ts >= el fin de la hora. Y solo la de las
# monedas que pidio (REV2-N6): la regla es la de todos, metrics.barrido_de_liquidaciones. Lo de las demas no entra en el agregado de la hora.
LATIDO_AGREGADO = "ingest:liquidations_history"
FUENTE = "liq_canal_mudo"
HORA = timedelta(hours=1)
# Lo que el colector vuelve a mirar en cada vuelta: la ventana que la ingesta re-barre (LIQUIDATION_HISTORY_LOOKBACK_HOURS).
# Una hora aun sin certificar se juzga en una vuelta siguiente; nada se marca como «juzgado».
MIRA_ATRAS = timedelta(hours=74)
ORIGEN = datetime(2000, 1, 1, tzinfo=UTC)

# Solo el corte, para scripts/recupera_huecos.py; quien juzga una hora usa `certificado`, que ademas dice de que monedas es.
CORTE_SQL = """
SELECT CASE WHEN status = 'ok' THEN to_timestamp((detail::jsonb ->> 'source_cutoff_ts')::bigint) END
  FROM pipeline_heartbeat WHERE service = $1"""
BARRIDO_SQL = "SELECT updated_at, status, detail FROM pipeline_heartbeat WHERE service = $1"

PARTICIONES_SQL = """
SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
 WHERE i.inhparent = to_regclass(format('%I.%I', current_schema(), 'liquidations_realtime'))
 ORDER BY c.relname"""

# date_bin con origen UTC y no date_trunc: date_trunc('hour', timestamptz) depende de la zona de la sesion.
HORAS_SQL = """
WITH agg AS (
  SELECT date_bin('1 hour', ts, $7) AS hora, sum(long_liq + short_liq) AS usd
    FROM liquidations
   WHERE interval = '5min' AND symbol = ANY($8::text[]) AND ts >= $1 AND ts < $2
   GROUP BY 1
), ev AS (
  SELECT exchange, date_bin('1 hour', ts, $7) AS hora, count(*) AS n
    FROM liquidations_realtime
   WHERE symbol = ANY($3::text[]) AND ts >= $1 AND ts < $2
   GROUP BY 1, 2
)
SELECT a.hora, v.exchange, a.usd, coalesce(e.n, 0) AS eventos
  FROM agg a CROSS JOIN unnest($4::text[]) AS v(exchange)
  LEFT JOIN ev e ON e.exchange = v.exchange AND e.hora = a.hora
 WHERE a.usd >= $5 AND coalesce(e.n, 0) <= $6
   -- OJO3-03: solo se salta la hora que los huecos cubren ENTERA, moneda a moneda. Un corte de 2 min, el hueco de una sola moneda
   -- o un cubo mudo (abajo) no dicen nada del resto: con ellos la hora contaba como oida, y nadie reabria el canal.
   AND EXISTS (
         SELECT 1 FROM unnest($3::text[]) AS s(symbol)
          WHERE NOT coalesce((
                SELECT range_agg(tstzrange(d.start_ts, d.end_ts)) @> tstzrange(a.hora, a.hora + interval '1 hour')
                  FROM data_gap d
                 WHERE d.feed = 'liquidations' AND d.exchange = v.exchange AND d.symbol = s.symbol
                   AND d.start_ts < a.hora + interval '1 hour' AND d.end_ts > a.hora), false))
 ORDER BY a.hora, v.exchange"""

# Sin mirar el latido del barrido: una suma a la que le falta una fila solo puede quedarse corta, asi que lo que ya llega al
# umbral es cierto aunque el barrido acabara mal (un null del proveedor lo deja «degraded» mientras siga en su ventana).
# Con el venue desconectado no se juzga: ese silencio lo declara su reconexion, y la vuelta siguiente vuelve a mirar.
CUBOS_SQL = """
WITH agg AS (
  SELECT ts AS cubo, sum(long_liq + short_liq) AS usd
    FROM liquidations
   WHERE interval = '5min' AND symbol = ANY($3::text[]) AND ts >= $1 AND ts + $5 + $6 <= $2
   GROUP BY 1 HAVING sum(long_liq + short_liq) >= $7
)
SELECT a.cubo, a.usd,
       NOT EXISTS (SELECT 1 FROM liquidations_realtime r
                    WHERE r.symbol = ANY($3::text[]) AND r.exchange = $4 AND r.ts >= a.cubo + $5 + $6) AS sigue
  FROM agg a
 WHERE NOT EXISTS (SELECT 1 FROM liquidations_realtime r
                    WHERE r.symbol = ANY($3::text[]) AND r.exchange = $4
                      AND r.ts >= a.cubo - $6 AND r.ts < a.cubo + $5 + $6)
   AND NOT EXISTS (SELECT 1 FROM data_gap d
                    WHERE d.feed = 'liquidations' AND d.exchange = $4 AND d.symbol = ANY($3::text[])
                      AND d.start_ts < a.cubo + $5 AND d.end_ts > a.cubo)
   AND NOT EXISTS (SELECT 1 FROM market_feed_health h
                    WHERE h.feed = 'liquidations' AND h.exchange = $4 AND h.status <> 'ok')
 ORDER BY a.cubo"""


@dataclass(frozen=True)
class HoraMuda:
    hora: datetime
    exchange: str
    usd: float
    eventos: int
    monedas: int | None = None  # de cuantas es el agregado; None, de todas las que se juzgan


@dataclass(frozen=True)
class CuboMudo:
    cubo: datetime
    usd: float
    sigue: bool  # tampoco ha llegado nada despues: el canal sigue mudo ahora

    exchange = VENUE_CUBO


def _hora(t: datetime) -> datetime:
    return t - (t - ORIGEN) % HORA


async def certificado(conn: asyncpg.Connection, symbols: Sequence[str]) -> tuple[datetime | None, list[str]]:
    """Hasta cuando certifica el ultimo barrido, y cuales de `symbols` pidio. Sin ninguna, el barrido no dice nada de ellas."""
    fila = await conn.fetchrow(BARRIDO_SQL, LATIDO_AGREGADO)
    barrido = barrido_de_liquidaciones(fila) if fila else None
    suyas = [s for s in symbols if barrido and s in barrido[1]]
    return (barrido[0].source_cutoff_at if barrido and suyas else None), suyas


async def primer_evento(conn: asyncpg.Connection) -> datetime | None:
    """El evento mas antiguo que queda: antes no hay dato (la poda o el arranque), y eso no es un canal mudo.

    Particion a particion desde la mas antigua: min(ts) sobre la madre leeria la tabla entera (no hay indice con ts
    en cabeza) y las particiones vacias (las que crea ensure_temporal_partitions) se saltan."""
    for fila in await conn.fetch(PARTICIONES_SQL):
        nombre = '"' + fila["relname"].replace('"', '""') + '"'
        primero = await conn.fetchval(f"SELECT min(ts) FROM {nombre}")  # noqa: S608 -- nombre del catalogo
        if primero is not None:
            return primero
    return None


async def horas_mudas(
    conn: asyncpg.Connection,
    *,
    desde: datetime,
    hasta: datetime,
    ahora: datetime,
    symbols: Sequence[str],
) -> list[HoraMuda]:
    """Las horas CERRADAS de [desde, hasta) que se escribirian: agregado >= UMBRAL, 0 eventos en el venue y alguna moneda a la
    que los huecos de ese venue (el collector_outage del latido, o esta misma fila) no le cubren la hora entera (OJO3-03).

    Las tres cosas, sobre los mismos `symbols` (Z2-13): con varios colectores, el hueco de uno no dice nada del canal
    de otro, y con el filtro por venue a secas el segundo ni declaraba su hora ni reconectaba."""
    corte, suyas = await certificado(conn, symbols)
    primero = await primer_evento(conn)
    if corte is None or primero is None:
        return []
    ini = max(_hora(desde) + (HORA if desde != _hora(desde) else timedelta(0)), _hora(primero))
    fin = min(_hora(hasta), _hora(corte), _hora(ahora))
    if ini >= fin:
        return []
    filas = await conn.fetch(HORAS_SQL, ini, fin, list(symbols), list(VENUES), UMBRAL_AGREGADO_USD, EVENTOS_MUDO,
                             ORIGEN, suyas)
    return [HoraMuda(f["hora"], f["exchange"], float(f["usd"]), int(f["eventos"]), len(suyas)) for f in filas]


async def cubos_mudos(
    conn: asyncpg.Connection, *, desde: datetime, ahora: datetime, symbols: Sequence[str]
) -> list[CuboMudo]:
    """Los cubos de 5 min de [desde, ahora) en que el canal de binance estuvo mudo y ningun hueco suyo lo dice ya.

    Un cubo se juzga cuando ha pasado tambien su minuto de despues. Si el proveedor no trae su fila, no se sabe nada; si
    llega tarde, lo juzga la vuelta que la encuentre. Como la hora, sobre los `symbols` de este proceso: con todo en uno,
    los tres juntos."""
    primero = await primer_evento(conn)
    if primero is None or not symbols:
        return []
    filas = await conn.fetch(CUBOS_SQL, max(desde, primero), ahora, list(symbols), VENUE_CUBO, CUBO, MARGEN_CUBO,
                             UMBRAL_CUBO_USD)
    return [CuboMudo(f["cubo"], float(f["usd"]), f["sigue"]) for f in filas]


async def _escribe(conn: asyncpg.Connection, exchange: str, inicio: datetime, fin: datetime, motivo: str,
                   symbols: Sequence[str]) -> int:
    """Una fila source_failure por simbolo activo, [inicio, fin). Idempotente: la clave unica de data_gap."""
    for symbol in symbols:
        await record_event_stream_loss(
            conn, feed="liquidations", exchange=exchange, market="perpetual", symbol=symbol,
            start=inicio, end=fin, evidence_type="source_failure",
            detection_reason=motivo, detection_source=FUENTE,
        )
    return len(symbols)


async def escribe_hora(conn: asyncpg.Connection, h: HoraMuda, symbols: Sequence[str]) -> int:
    motivo = (
        f"liquidation channel mute: 5min aggregate {h.usd:.0f} USD in the hour ({h.monedas or len(symbols)} symbols, long+short) "
        f">= {UMBRAL_AGREGADO_USD:.0f} with {h.eventos} {h.exchange} realtime events"
    )
    return await _escribe(conn, h.exchange, h.hora, h.hora + HORA, motivo, symbols)


async def escribe_cubo(conn: asyncpg.Connection, c: CuboMudo, symbols: Sequence[str]) -> int:
    motivo = (
        f"liquidation channel mute: 5min aggregate {c.usd:.0f} USD in the bucket ({len(symbols)} symbols, long+short) "
        f">= {UMBRAL_CUBO_USD:.0f} with 0 {c.exchange} realtime events in it and 1 min around"
    )
    return await _escribe(conn, c.exchange, c.cubo, c.cubo + CUBO, motivo, symbols)


async def vuelta(
    conn: asyncpg.Connection,
    *,
    ahora: datetime,
    symbols: Sequence[str],
    transaccion: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> set[str]:
    """La vuelta del colector: escribe las horas y los cubos mudos de las ultimas MIRA_ATRAS y devuelve los venues a
    reconectar: los de la hora RECIEN cerrada (una hora vieja ya no dice nada del canal de ahora) y binance si despues de
    su cubo mudo tampoco ha llegado nada. Las horas van antes: su fila ya cubre los cubos que tiene dentro."""
    tx = transaccion or conn.transaction
    recien = _hora(ahora) - HORA
    reconectar: set[str] = set()
    for h in await horas_mudas(conn, desde=ahora - MIRA_ATRAS, hasta=ahora, ahora=ahora, symbols=symbols):
        async with tx():
            await escribe_hora(conn, h, symbols)
        LOGGER.warning("liq_canal_mudo exchange=%s hora=%s agregado_usd=%.0f eventos=%d", h.exchange,
                       h.hora.isoformat(), h.usd, h.eventos)
        if h.hora == recien:
            reconectar.add(h.exchange)
    for c in await cubos_mudos(conn, desde=ahora - MIRA_ATRAS, ahora=ahora, symbols=symbols):
        async with tx():
            await escribe_cubo(conn, c, symbols)
        LOGGER.warning("liq_canal_mudo exchange=%s cubo=%s agregado_usd=%.0f eventos=0", c.exchange,
                       c.cubo.isoformat(), c.usd)
        if c.sigue:
            reconectar.add(c.exchange)
    return reconectar


def _dia(texto: str) -> datetime:
    t = datetime.fromisoformat(texto)
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


async def historico(conn: asyncpg.Connection, desde: datetime, hasta: datetime, symbols: Sequence[str], *,
                    escribe: bool) -> list[HoraMuda]:
    ahora = await conn.fetchval("SELECT now()")
    horas = await horas_mudas(conn, desde=desde, hasta=hasta, ahora=ahora, symbols=symbols)
    if escribe:
        for h in horas:
            async with conn.transaction():
                await escribe_hora(conn, h, symbols)
    return horas


async def _main(args: argparse.Namespace) -> int:
    from app.config import get_settings

    settings = get_settings()
    conn = await asyncpg.connect(args.dsn or settings.pg_dsn, server_settings={
        "timezone": "UTC", "statement_timeout": "120s", "lock_timeout": "3s",
        "application_name": "liq_canal_mudo"})
    try:
        symbols = tuple(settings.SYMBOLS)
        corte, suyas = await certificado(conn, symbols)
        primero = await primer_evento(conn)
        horas = await historico(conn, _dia(args.desde), _dia(args.hasta), symbols, escribe=args.escribe)
    finally:
        await conn.close()
    print(json.dumps({"agregado_certificado_hasta": corte and corte.isoformat(), "certificadas": suyas,
                      "primer_evento": primero and primero.isoformat(), "simbolos": list(symbols),
                      "umbral_usd": UMBRAL_AGREGADO_USD, "escribe": args.escribe}))
    for h in horas:
        print(f"{h.hora.isoformat()}\t{h.exchange}\tagregado_usd={h.usd:.0f}\teventos={h.eventos}")
    accion = "escritas" if args.escribe else "se escribirian (sin --escribe no se escribe nada)"
    print(f"horas={len(horas)} filas={len(horas) * len(symbols)} {accion}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--desde", required=True, help="AAAA-MM-DD[THH:MM] (UTC)")
    p.add_argument("--hasta", required=True, help="AAAA-MM-DD[THH:MM] (UTC), exclusivo")
    p.add_argument("--escribe", action="store_true", help="escribir en data_gap; sin el, solo muestra")
    p.add_argument("--dsn", default=None, help="por omision, la base de la configuracion (PG_*)")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
