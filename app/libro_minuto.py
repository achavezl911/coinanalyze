"""T35 · una escalera por minuto cerrado. Las fotos nunca salen de la base."""

from datetime import UTC, date, datetime, time, timedelta

import asyncpg

from app.db import ServiceOwnership, fenced_transaction
from app.libro import ACTIVOS

HORA = timedelta(hours=1)
DIA = timedelta(days=1)

# El indice de origen empieza por symbol. Tres busquedas al arrancar, sin barrer las fotos de tres dias.
PRIMERA = """
SELECT min((SELECT min(ts) FROM libro_foto WHERE symbol = a AND ts >= $1 AND ts < $2))
FROM unnest($3::text[]) AS a"""

COPIA = """
INSERT INTO libro_minuto
SELECT DISTINCT ON (minuto, venue, symbol) f.*, date_trunc('minute', ts, 'UTC') AS minuto
  FROM libro_foto f
 WHERE ts >= $1 AND ts < $2 AND symbol = ANY($3::text[])
 ORDER BY minuto, venue, symbol, ts DESC
ON CONFLICT (minuto, venue, symbol) DO UPDATE
   SET (ts, ts_libro, compra, venta, paso, compra_nivel, compras, venta_nivel, ventas, alcance_compra, alcance_venta)
     = (excluded.ts, excluded.ts_libro, excluded.compra, excluded.venta, excluded.paso, excluded.compra_nivel,
        excluded.compras, excluded.venta_nivel, excluded.ventas, excluded.alcance_compra, excluded.alcance_venta)
 WHERE excluded.ts > libro_minuto.ts"""


async def _particion(conn: asyncpg.Connection, dia: date) -> None:
    # El relleno puede necesitar dias anteriores a ayer. No recrear esos dias en las demas tablas.
    hija = f"libro_minuto_p{dia:%Y%m%d}"
    if await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text))", hija):
        return
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(current_schema() || ':ensure_temporal_partitions', 0))")
    await conn.execute(f"CREATE TABLE IF NOT EXISTS {hija} PARTITION OF libro_minuto "
                       f"FOR VALUES FROM ('{dia} 00:00+00') TO ('{dia + DIA} 00:00+00')")


class Copiador:
    """Al arrancar recorre el origen desde la primera foto, incluidos los huecos de una copia parcial.
    Solo avanza tras confirmar la hora, incluso si estaba vacia. La poda diaria se confirma aparte.
    """

    siguiente: datetime | None = None
    podado: date | None = None

    async def vuelta(self, conn: asyncpg.Connection, ahora: datetime, dias: int,
                     ownership: ServiceOwnership | None = None) -> int:
        cierre = ahora.astimezone(UTC).replace(second=0, microsecond=0)
        corte = cierre - dias * DIA
        filas = 0
        async with fenced_transaction(conn, ownership):
            desde = self.siguiente
            if desde is None:
                primera = await conn.fetchval(PRIMERA, corte, cierre, ACTIVOS)
                desde = primera.replace(second=0, microsecond=0) if primera else cierre
            elif cierre.minute % 30 == 0:
                # El colector puede retener 30 minutos al fallar la escritura. Repasar una hora cada media hora.
                desde = min(desde, cierre - HORA)
            desde = max(desde, corte)
            hasta = min(desde + HORA, cierre)
            if desde < hasta:
                await _particion(conn, desde.date())
                if hasta.date() != desde.date() and hasta.time() != time.min:
                    await _particion(conn, hasta.date())
                resultado = await conn.execute(COPIA, desde, hasta, ACTIVOS)
                filas = int(resultado.split()[-1])
        self.siguiente = hasta
        if self.podado != cierre.date():
            async with fenced_transaction(conn, ownership):
                await conn.fetchval("SELECT drop_expired_temporal_partitions('libro_minuto', $1)", corte)
            self.podado = cierre.date()
        return filas
