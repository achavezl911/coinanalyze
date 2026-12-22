"""La poda de la cinta y la vuelta de retencion del order-flow. Salio de app/orderflow.py tal cual (K132: aquel no
puede pasar de 2000 lineas). Lo que una prueba o una herramienta planta en app.orderflow (su reloj _ahora, CINTA_VENCE,
tira_hija, el manifiesto...) se busca alli en cada llamada, asi que plantarlo sigue valiendo; CINTA_VENCE vive alli
porque K108 y K115 leen su linea. Los nombres se importan tambien desde app.orderflow."""

from __future__ import annotations

import logging
import re
import shutil
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg

from app.db import ServiceOwnership  # noqa: F401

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
