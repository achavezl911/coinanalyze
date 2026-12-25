"""La poda de la cinta y la vuelta de retencion del order-flow. Salio de app/orderflow.py tal cual (K132: aquel no
puede pasar de 2000 lineas). Lo que una prueba o una herramienta planta en app.orderflow (su reloj _ahora, CINTA_VENCE,
tira_hija, el manifiesto...) se busca alli en cada llamada, asi que plantarlo sigue valiendo; CINTA_VENCE vive alli
porque K108 y K115 leen su linea. Los nombres se importan tambien desde app.orderflow.

Lo ultimo (CIN1-R) es el minuto que se repone cuando la poda ya se llevo las celdas de su hora."""

from __future__ import annotations

import logging
import re
import shutil
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg

from app.db import ServiceOwnership, fenced_transaction

LOGGER = logging.getLogger("app.orderflow")  # el mismo registrador que antes de salir de app/orderflow.py

_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_ENTERO = re.compile(r"[0-9]+")
# las filas de cada hora UTC de una hija (C2): un recorrido de la hija, solo para la que se va a tirar. date_bin y la
# hora sobre las 24 filas: con extract por fila tardaba el doble (2,27 M filas: 1,9 s frente a 0,95 s)
FILAS_HORA_SQL = """SELECT extract(hour FROM b AT TIME ZONE 'UTC')::int AS h, n
  FROM (SELECT date_bin(interval '1 hour', ts, timestamptz '2000-01-01 00:00:00+00') AS b, count(*) AS n
          FROM {hija} GROUP BY 1) x"""


def horas_archivadas(ruta: str, tabla: str = "orderflow_cinta") -> dict[str, int]:
    """hora (AAAA-MM-DDTHH:00:00Z) -> filas de `tabla` en el MANIFIESTO (tabla, hora, filas, bytes, sha256, escrito; con
    cabecera). Solo cuenta una linea con sus 6 columnas, filas y bytes enteros >= 0 y sha256 de 64 hex; una mala no
    cuenta y se dice con su numero. Un fichero que falta o no se lee sale como OSError."""
    horas: dict[str, int] = {}
    with open(ruta, encoding="utf-8", errors="replace") as fh:
        for n, linea in enumerate(fh, 1):
            c = linea.rstrip("\r\n").split("\t")
            if c[0] != tabla:
                continue
            if len(c) == 6 and _ENTERO.fullmatch(c[2]) and _ENTERO.fullmatch(c[3]) and _SHA256.fullmatch(c[4]):
                horas[c[1]] = int(c[2])
            else:
                LOGGER.warning("orderflow_cinta_manifiesto_linea_mala ruta=%s linea=%d columnas=%d", ruta, n, len(c))
    return horas


def _disco_libre_gb(ruta: str) -> float | None:
    try:
        return shutil.disk_usage(ruta).free / 1e9
    except OSError as exc:
        LOGGER.error("orderflow_cinta_disco_ilegible ruta=%s error=%s", ruta, exc)
        return None


async def _poda_cinta(conn: asyncpg.Connection, tx: Any, s: Any,
                      ahora: datetime) -> list[tuple[date, int, bool]]:
    """Tira entera cada hija de antes de ayer archivada, o vencida con el disco en apuros; devuelve las que conserva:
    (dia, horas sin copia, vencida)."""
    from app import orderflow as of  # tarde: app.orderflow importa este modulo
    ayer = ahora.astimezone(UTC).date() - timedelta(days=1)
    viejas = [d for d in await of.hijas_diarias(conn, "orderflow_cinta") if d < ayer]
    archivadas: dict[str, int] = {}
    if viejas:
        try:
            archivadas = of.horas_archivadas(s.ORDERFLOW_TAPE_MANIFEST_PATH)
        except OSError as exc:
            LOGGER.warning("orderflow_cinta_manifiesto_ilegible ruta=%s error=%s", s.ORDERFLOW_TAPE_MANIFEST_PATH, exc)
    tiradas, conserva = 0, []
    for dia in viejas:
        horas = {h: f"{dia.isoformat()}T{h:02d}:00:00Z" for h in range(24)}
        faltan = [h for h in range(24) if horas[h] not in archivadas]
        vencida = ahora - datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - timedelta(days=1) > of.CINTA_VENCE
        if not faltan:
            # contar y tirar en la misma transaccion, con la hija en SHARE: nada entra entre la cuenta y el DROP. Una fila
            # tardia que llegue justo entonces espera (o choca en deadlock con el DROP): su lote sigue en la cola del
            # escritor (_lotes) o esta pasada falla y la siguiente vuelve a contar.
            async with tx():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(current_schema() || ':retention:' "
                                   "|| 'orderflow_cinta', 0))")
                hija = await conn.fetchval("SELECT format('%I.%I', current_schema(), $1::text)",
                                           f"orderflow_cinta_p{dia:%Y%m%d}")
                await conn.execute(f"LOCK TABLE {hija} IN SHARE MODE")
                t = time.perf_counter()
                base = {f["h"]: f["n"] for f in await conn.fetch(FILAS_HORA_SQL.format(hija=hija))}
                LOGGER.info("orderflow_cinta_filas_por_hora dia=%s filas=%d s=%.2f", dia.isoformat(),
                            sum(base.values()), time.perf_counter() - t)
                for h, n in sorted(base.items()):
                    if n > archivadas[horas[h]]:
                        LOGGER.warning("orderflow_cinta_filas_tardias dia=%s hora=%02d base=%d manifiesto=%d",
                                       dia.isoformat(), h, n, archivadas[horas[h]])
                        faltan.append(h)
                if not faltan:
                    await of.tira_hija(conn, "orderflow_cinta", dia, transaccion=conn.transaction)
                    tiradas += 1
                    continue
        if not vencida:
            LOGGER.warning("orderflow_cinta_sin_archivar dia=%s horas_sin_archivar=%d", dia.isoformat(), len(faltan))
            conserva.append((dia, len(faltan), False))
            continue
        libres, minimo = of._disco_libre_gb(s.ORDERFLOW_CINTA_DISCO_RUTA), s.ORDERFLOW_CINTA_DISCO_MIN_GB
        sin_copia = ",".join(f"{h:02d}" for h in faltan)
        if libres is None or libres >= minimo:
            LOGGER.error("orderflow_cinta_vencida dia=%s horas_sin_archivar=%d horas=%s disco_libre_gb=%s min_gb=%d: "
                         "pasadas %d h sin copia, se conserva", dia.isoformat(), len(faltan), sin_copia,
                         "?" if libres is None else f"{libres:.1f}", minimo, of.CINTA_VENCE // timedelta(hours=1))
            conserva.append((dia, len(faltan), True))
            continue
        LOGGER.error("orderflow_cinta_vencida_tirada dia=%s horas_sin_copia=%d horas=%s disco_libre_gb=%.1f min_gb=%d: "
                     "se tira SIN COPIA por el disco", dia.isoformat(), len(faltan), sin_copia, libres, minimo)
        await of.tira_hija(conn, "orderflow_cinta", dia, transaccion=tx)
        tiradas += 1
    LOGGER.info("orderflow_retention table=orderflow_cinta tiradas=%d borradas=0 sin_archivar=%d", tiradas,
                len(conserva))
    return conserva


def espera_vuelta(ahora: float, margen: float) -> float:
    """Segundos hasta la primera hora en punto + margen estrictamente posterior a ahora (siempre > 0: una vuelta que
    acaba pasada su hora + margen espera a la siguiente, nunca dos seguidas)."""
    siguiente = ahora // 3600 * 3600 + margen
    if siguiente <= ahora:
        siguiente += 3600
    return siguiente - ahora


# Que horas faltan por sumar y hasta donde se puede podar: solo leen. Vinieron de app/orderflow.py (CIN1-R, K132) y alli se siguen importando.
HORA_ORIGEN = "timestamptz '2000-01-01 00:00:00+00'"
# La guarda y el relleno empiezan en la primera hora entera de celdas de cada activo dentro de la retencion.
# Si la primera celda cae en punto, su hora cuenta. Si no, el resto de esa hora se poda sin sumar.
CELDA_MIN = "LATERAL (SELECT min(ts) AS m FROM orderflow_celda WHERE symbol = s.symbol) c"
PRIMERA_HORA = f"""greatest(date_bin(interval '1 hour', {{ahora}} - make_interval(days => {{dias}}), {HORA_ORIGEN})
                            + interval '1 hour',
                          date_bin(interval '1 hour', c.m - interval '1 microsecond', {HORA_ORIGEN}) + interval '1 hour')"""
# Horas cerradas hace HORA_MARGEN y sin la marca de los nueve venues. La mas reciente primero.
PENDIENTES_SQL = f"""
WITH t AS (SELECT coalesce($1::timestamptz, now()) AS ahora)
SELECT h.ts, s.symbol
  FROM t, unnest($2::text[]) AS s(symbol), {CELDA_MIN},
       generate_series({PRIMERA_HORA.format(ahora="t.ahora", dias="$3")},
                       date_bin(interval '1 hour', t.ahora - $4::interval, {HORA_ORIGEN}) - interval '1 hour',
                       interval '1 hour') AS h(ts)
 WHERE c.m IS NOT NULL
   AND (SELECT count(*) FROM orderflow_hora_hecha d WHERE d.symbol = s.symbol AND d.ts = h.ts) < $5
 ORDER BY h.ts DESC, s.symbol
 LIMIT $6"""
# La primera hora que se suma: la primera entera dentro de la retencion de los minutos y de la de las celdas ($3) o,
# si la guarda de la poda (SIN_MINUTO_SQL) retuvo celdas mas viejas, la primera hora entera que queda (el corte de la
# guarda cae en un borde de hora; el de siempre, a mitad de una hora que ya estaba sumada).
PRIMERA_MINUTO = f"""greatest(date_bin(interval '1 hour', {{ahora}} - make_interval(days => {{dias_min}}), {HORA_ORIGEN})
                     + interval '1 hour',
                   least(date_bin(interval '1 hour', {{ahora}} - make_interval(days => {{dias_celda}}), {HORA_ORIGEN})
                           + interval '1 hour',
                         date_bin(interval '1 hour', c.m - interval '1 microsecond', {HORA_ORIGEN}) + interval '1 hour'))"""
PENDIENTES_MINUTO_SQL = f"""
WITH t AS (SELECT coalesce($1::timestamptz, now()) AS ahora)
SELECT h.ts, s.symbol
  FROM t, unnest($2::text[]) AS s(symbol), {CELDA_MIN},
       generate_series({PRIMERA_MINUTO.format(ahora="t.ahora", dias_celda="$3", dias_min="$4")},
                       date_bin(interval '1 hour', t.ahora - $5::interval, {HORA_ORIGEN}) - interval '1 hour',
                       interval '1 hour') AS h(ts)
 WHERE NOT EXISTS (SELECT 1 FROM orderflow_minuto_hecha d WHERE d.symbol = s.symbol AND d.ts = h.ts)
 ORDER BY h.ts DESC, s.symbol
 LIMIT $6"""
# V-02, requisito 3: las horas de orderflow_celda (los MINUTOS de los que suma suma_horas, SUMA_HORA_SQL) que caducan
# sin la marca de los nueve venues mientras orderflow_celda_hora aun las guardaria no se tiran: el corte se adelanta a la
# primera y apply_temporal_retention lo dice en el log (temporal_retention_tope). Cuenta la hora que el corte parte
# (su inicio <= el corte): la poda corre cada hora y parte cada hora antes de que pase entera. La cinta NO lleva esta
# guarda: suma_horas no la lee, y retenerla por una hora sin sumar no salvaria nada y volveria a llenar el disco.
SIN_SUMAR_SQL = f"""
SELECT min(h.ts)
  FROM unnest($3::text[]) AS s(symbol), {CELDA_MIN},
       generate_series({PRIMERA_HORA.format(ahora="now()", dias="$2")},
                       now() - make_interval(hours => $1), interval '1 hour') AS h(ts)
 WHERE c.m IS NOT NULL
   AND (SELECT count(*) FROM orderflow_hora_hecha d WHERE d.symbol = s.symbol AND d.ts = h.ts) < $4"""
# N1 (C5): tampoco se tira una hora de orderflow_celda sin la marca de minuto mientras orderflow_minuto aun la
# guardaria. Cuenta la hora que el corte parte (su inicio <= el corte) y empieza en la primera hora entera que queda:
# suma_minutos (PENDIENTES_MINUTO_SQL) suma desde ahi, asi que lo retenido se suma y la guarda se suelta sola.
SIN_MINUTO_SQL = f"""
SELECT min(h.ts)
  FROM unnest($3::text[]) AS s(symbol), {CELDA_MIN},
       generate_series({PRIMERA_MINUTO.format(ahora="now()", dias_celda="$1", dias_min="$2")},
                       now() - make_interval(days => $1), interval '1 hour') AS h(ts)
 WHERE NOT EXISTS (SELECT 1 FROM orderflow_minuto_hecha d WHERE d.symbol = s.symbol AND d.ts = h.ts)"""

# CIN1-R · UNA HORA PODADA no se puede volver a sumar desde sus celdas: quitarle la marca (DESMARCA_SQL) para que suma_minutos y suma_horas la
# rehagan borraria de orderflow_minuto y de orderflow_celda_hora, que duran 400 dias, los minutos de los nueve venues que ya no las tienen. Y su
# particion de orderflow_celda puede no existir. Lo es si, ya sumada, algun minuto suyo tiene total y no celdas, o es anterior a la primera celda.
# La poda de las celdas espera a quien pregunta dentro de su transaccion: no puede pasar entre la respuesta y lo que se escriba con ella.
PODA_CELDA_CERROJO = "SELECT pg_advisory_xact_lock(hashtextextended(current_schema() || ':retention:orderflow_celda', 0))"
HORA_PODADA_SQL = """
WITH h AS (SELECT date_trunc('hour', $2::timestamptz, 'UTC') AS ts)
SELECT EXISTS (SELECT 1 FROM orderflow_minuto_hecha x WHERE x.symbol = $1 AND x.ts = h.ts)
   AND (EXISTS (SELECT 1 FROM orderflow_minuto m WHERE m.symbol = $1 AND m.ts >= h.ts AND m.ts < h.ts + interval '1 hour'
                   AND NOT EXISTS (SELECT 1 FROM orderflow_celda d WHERE d.symbol = m.symbol AND d.ts = m.ts AND d.venue = m.venue))
        OR NOT EXISTS (SELECT 1 FROM orderflow_celda d WHERE d.symbol = $1 AND d.ts < h.ts + interval '1 hour'))
  FROM h"""
MARCAS_SQL = """
WITH b AS (SELECT DISTINCT symbol, date_trunc('hour', ts, 'UTC') AS ts FROM unnest($1::text[], $2::timestamptz[]) AS x(symbol, ts))
SELECT (SELECT coalesce(json_agg(h), '[]') FROM orderflow_hora_hecha h JOIN b USING (symbol, ts) WHERE h.venue = $3)::text AS hora,
       (SELECT coalesce(json_agg(h), '[]') FROM orderflow_minuto_hecha h JOIN b USING (symbol, ts))::text AS minuto"""


async def hora_podada(conn: asyncpg.Connection, activo: str, minuto: datetime) -> bool:
    return (await conn.fetch(HORA_PODADA_SQL, activo, minuto))[0][0]


async def _particion_hora(conn: asyncpg.Connection, own: ServiceOwnership | None, dia: date,
                          tabla: str = "orderflow_celda_hora") -> None:
    """La particion diaria de orderflow_celda_hora (u orderflow_minuto u orderflow_orden) para un dia PASADO (el relleno).
    ensure_temporal_partitions crearia ese dia en todas las tablas gestionadas; aqui solo en esta, bajo su mismo
    cerrojo y con su mismo nombre."""
    assert tabla in ("orderflow_celda_hora", "orderflow_minuto", "orderflow_orden")
    nombre = f"{tabla}_p{dia:%Y%m%d}"
    if await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text))", nombre) is not None:
        return
    async with fenced_transaction(conn, own):
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(current_schema() || ':ensure_temporal_partitions', 0))")
        await conn.execute(
            f"CREATE TABLE IF NOT EXISTS {nombre} PARTITION OF {tabla} "
            f"FOR VALUES FROM ('{dia.isoformat()} 00:00:00+00') TO ('{(dia + timedelta(days=1)).isoformat()} 00:00:00+00')")
