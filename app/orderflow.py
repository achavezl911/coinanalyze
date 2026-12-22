"""OF-1 · EL DATO DEL ORDER-FLOW (campana 140): `python -m app.orderflow`.

Cada operacion de nueve mercados -spot y perpetuos de Binance, Bybit y OKX, Coinbase spot, Bitget USDT y Deribit-
para BTC, ETH y SOL, guardada de cuatro formas:

  orderflow_celda      por minuto (hora de la OPERACION), venue, activo y nivel de precio: volumen del agresor
                       comprador y del vendedor, en base y en USD, y sus conteos. El dato base del footprint.
  orderflow_cinta      cada operacion: hoy y ayer (UTC) enteros; anteayer hasta que el archivo la tenga.
  orderflow_grande     las operaciones de al menos un umbral en USD por activo (config/orderflow.json), 365 dias.
  orderflow_cobertura  por minuto, venue y activo: segundos que la conexion ESTUVO entregando, operaciones,
                       tardias, fuera de plazo y reconexiones. Un minuto con menos de 60 s se declara en data_gap;
                       solo lo rellena scripts/orderflow_repone.py, desde el historico publico del venue, con
                       contraste previo y marca de origen en su fila de data_gap (recovery_metadata.repone).

Es un servicio APARTE de ws_collector y scalp_collector, de los que dependen las senales, DECIDE y el registro de
entradas: si este cae, aquellos no se enteran.

EL NIVEL SE CALCULA CON ARITMETICA DECIMAL EXACTA desde el TEXTO del precio: floor(precio/paso)*paso con Decimal.
En float, 2400.1 / 0.1 da 24000.999999999996 y la operacion cae en el nivel de abajo; medido el 2026-10-17, le pasa
a 400 de los 1000 precios de ETH entre 2400.0 y 2499.9 a paso 0.1, y a 3 de los 1000 de SOL entre 100.00 y 109.99
a paso 0.01 (109.32). Por eso el JSON se lee con parse_float=Decimal: Deribit manda los precios como numero.

UN MINUTO SE ESCRIBE a los ESCRIBE_S de cerrarse y se REESCRIBE (DELETE + INSERT: sustituye, no suma) a los
REESCRIBE_S si llegaron tardias; despues, una tardia solo se cuenta (`fuera`) y no entra ni en las celdas ni en la
cinta. Asi, las celdas de un minuto COMPLETO (60 s cubiertos) son exactamente la agregacion de su cinta. En el
minuto de una parada ordenada tampoco falta nada de lo oido (LG1): el proceso que se va lo escribe con sus segundos de
verdad, sin cerrar, y el que arranca en ese mismo minuto sigue sobre el; sale incompleto y declarado. Si el proceso muere
sin despedirse, la cinta -que va a la base cada segundo- puede guardar operaciones cuyas celdas se perdieron con el.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import random
import re
import shutil
import signal
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any

import asyncpg
from websockets.asyncio.client import connect

from app.config import _PROJECT_ROOT, ORDERFLOW_HORA_MARGEN_S, SIMBOLO_POR_NOMBRE, get_settings
from app.datos import data_gap as DG
from app.db import (
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat_owned,
    monitor_service_lock,
    wait_for_stop_or_lock_loss,
)
from app.guardian import SALIDA_SIN_PROGRESO, Guardian, vivo_s
from app.logging_setup import configure_logging
from app.partitioning import apply_temporal_retention, hijas_diarias, tira_hija

LOGGER = logging.getLogger(__name__)
SERVICIO = "orderflow"
ACTIVOS = ("BTC", "ETH", "SOL")
CONFIG_PATH = _PROJECT_ROOT / "config" / "orderflow.json"

ESCRIBE_S = 10.0  # primera escritura de un minuto, desde su cierre
REESCRIBE_S = 70.0  # reescritura (si llegaron tardias) y cierre definitivo
SILENCIO_S = 60.0  # sin una sola operacion en la conexion (3 activos) durante esto: se da por muerta
FUTURO_MAX_S = 3600  # una operacion fechada mas alla de esto es basura, no un reloj adelantado
# OF-1 ROBUSTO (140, 2026-12-04 17:07-17:20 CST): con la base atascada la cinta llego a 300000 filas y 162 minutos,
# vuelca() lo mandaba TODO en una transaccion, el statement_timeout de 20 s la cancelaba y se reencolaba entera
# (espiral), el OOM a 256M la reinicio y Pool.close() la dejo 16 h 30 min callada. Los topes, medidos en el repo
# (c903dcc, tracemalloc): 517 B por fila de cinta y 111 B por operacion en las celdas del minuto. Una grande es la
# fila de cinta con un campo mas (comparte sus objetos): se cuenta como una fila entera, ~600 B, no medido aparte.
LOTE_FILAS = 2000  # filas por sentencia y por transaccion: ninguna crece con el atasco
CINTA_TOPE = 60_000  # ~31 MB; lo que no cabe se cuenta (perdidas_cinta) y su minuto se declara queue_full
GRANDES_TOPE = 10_000  # ~6 MB; idem (perdidas_grandes)
MINUTOS_TOPE = 6  # minutos distintos en memoria (lo normal son 3); el mas viejo se tira entero y se declara
VIVO_S = vivo_s(SERVICIO)  # 180 s sin una escritura confirmada: sale (70) y systemd lo rearranca (app/guardian.py)
VIGILA_CADA_S = 5.0
SALIDA_VIGIA = SALIDA_SIN_PROGRESO
# El apagado, acotado por pasos; la suma (25 s) cabe en el TimeoutStopSec=30s de la unidad.
APAGA_TAREAS_S = 3.0
APAGA_VUELCA_S = 12.0
APAGA_POOL_S = 8.0
APAGA_CERROJO_S = 2.0
ZERO = Decimal(0)
BASE_INVERSO = Decimal("1e-12")  # base derivada de un inverso (amount en USD / precio)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# OF-1b (campana 149) · las celdas sumadas por hora (orderflow_celda_hora) y su marca (orderflow_hora_hecha).
VENUES_CELDA = ("binance_spot", "binance_usdm", "bybit_spot", "bybit_linear", "okx_spot", "okx_swap",
                "coinbase_spot", "bitget_usdt", "deribit_perp")  # los nueve del CHECK de orderflow_celda
# 10 min (app/config.py, para que Settings le ate ORDERFLOW_VUELTA_MARGEN_S). P3: la ultima escritura de un minuto
# llega <= 234 s despues de su inicio.
HORA_MARGEN = timedelta(seconds=ORDERFLOW_HORA_MARGEN_S)
# (activo, hora) por vuelta horaria. P1 (muestra 143): 0.307 s el p99 de una hora de BTC y 0.495 s el max; 720
# (10 dias de los 3 activos) son <= 360 s de los 3540 de la vuelta. El relleno de 30 dias (2160) entra en 3 vueltas.
HORAS_POR_VUELTA = 720
HORA_CERROJO = "SELECT pg_advisory_xact_lock(hashtextextended('orderflow_celda_hora', 0))"
HORA_ORIGEN = "timestamptz '2000-01-01 00:00:00+00'"
# N1: la misma sentencia le quita tambien la marca de minuto (orderflow_minuto_hecha) a la hora: quien reescribe un
# minuto (vuelca, scripts/orderflow_repone.py) ya la llama bajo HORA_CERROJO.
DESMARCA_SQL = f"""
WITH b AS (SELECT * FROM unnest($1::text[], $2::timestamptz[], $3::text[]) AS b(symbol, ts, venue)),
     m AS (DELETE FROM orderflow_minuto_hecha d USING b
            WHERE d.symbol = b.symbol AND d.ts = date_bin(interval '1 hour', b.ts, {HORA_ORIGEN}))
DELETE FROM orderflow_hora_hecha d USING b
 WHERE d.symbol = b.symbol AND d.venue = b.venue AND d.ts = date_bin(interval '1 hour', b.ts, {HORA_ORIGEN})"""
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
SUMA_HORA_SQL = """
INSERT INTO orderflow_celda_hora(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,compras,ventas)
SELECT $2::timestamptz, venue, symbol, nivel, sum(compra_base), sum(venta_base), sum(compra_usd), sum(venta_usd),
       sum(compras), sum(ventas)
  FROM orderflow_celda
 WHERE symbol = $1 AND ts >= $2::timestamptz AND ts < $2::timestamptz + interval '1 hour'
 GROUP BY venue, symbol, nivel"""
MARCA_SQL = """
INSERT INTO orderflow_hora_hecha(ts, venue, symbol, lo, hi)
SELECT $2, v.venue, $1, r.lo, r.hi
  FROM unnest($3::text[]) AS v(venue)
  LEFT JOIN (SELECT venue, min(nivel) AS lo, max(nivel) AS hi FROM orderflow_celda_hora
              WHERE symbol = $1 AND ts = $2 GROUP BY venue) r USING (venue)
ON CONFLICT (symbol, ts, venue) DO UPDATE SET hecha = now(), lo = EXCLUDED.lo, hi = EXCLUDED.hi"""

# N1 (fase 2) · el flujo por minuto con historia larga (orderflow_minuto) y su marca por activo y hora
# (orderflow_minuto_hecha), PROPIA: el relleno cubre toda la retencion de las celdas, tambien lo que celda_hora ya marco.
# La transaccion toma HORA_CERROJO, el de quien reescribe celdas (DESMARCA_SQL): con un cerrojo aparte, una reescritura
# entre la lectura y la marca dejaria la hora vieja y marcada para siempre.
# (activo, hora) por vuelta horaria. P1 (muestra 143, 3 dias de BTC y ETH): 0.109 s el p99 de una hora de BTC y 0.111 s
# el max (ETH 0.061/0.072); las 2157 horas de 30 dias, en 34.6 s. 2160 (los 30 dias de celdas de los 3 activos) son
# <= 240 s de los 3540 de la vuelta: el relleno entra en UNA y la guarda de la poda retiene como mucho una hora.
MINUTOS_POR_VUELTA = 2160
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
SUMA_MINUTO_SQL = f"""
INSERT INTO orderflow_minuto(ts, venue, symbol, compra_usd, venta_usd, compra_base, venta_base, compras, ventas,
                             compra_grande_usd, venta_grande_usd, compras_grandes, ventas_grandes, umbral_grande_usd)
SELECT ts, venue, $1, c.cu, c.vu, c.cb, c.vb, c.nc, c.nv,
       coalesce(g.cu, 0), coalesce(g.vu, 0), coalesce(g.nc, 0), coalesce(g.nv, 0), g.umbral
  FROM (SELECT ts, venue, sum(compra_usd) AS cu, sum(venta_usd) AS vu, sum(compra_base) AS cb,
               sum(venta_base) AS vb, sum(compras) AS nc, sum(ventas) AS nv
          FROM orderflow_celda
         WHERE symbol = $1 AND ts >= $2::timestamptz AND ts < $2::timestamptz + interval '1 hour'
         GROUP BY ts, venue) c
  LEFT JOIN (SELECT date_bin(interval '1 minute', ts, {HORA_ORIGEN}) AS ts, venue,
                    coalesce(sum(usd) FILTER (WHERE compra), 0) AS cu,
                    coalesce(sum(usd) FILTER (WHERE NOT compra), 0) AS vu,
                    count(*) FILTER (WHERE compra) AS nc, count(*) FILTER (WHERE NOT compra) AS nv,
                    max(umbral_usd) AS umbral
               FROM orderflow_grande
              WHERE symbol = $1 AND ts >= $2::timestamptz AND ts < $2::timestamptz + interval '1 hour'
              GROUP BY 1, venue) g USING (ts, venue)"""
MARCA_MINUTO_SQL = """
INSERT INTO orderflow_minuto_hecha(ts, symbol, filas) VALUES ($2, $1, $3)
ON CONFLICT (symbol, ts) DO UPDATE SET hecha = now(), filas = EXCLUDED.filas"""

# T41 PR-1 (fase 2) · las ORDENES grandes reconstruidas desde la cinta (orderflow_orden) y su marca por activo y hora
# (orderflow_orden_hecha). Una orden es la suma de las ejecuciones de un venue, activo y lado en el MISMO milisegundo;
# se guarda si llega al suelo de su activo y tipo. Suelos fijos y provisionales (PR-2 los hara semanales), en USD.
SUELOS_ORDEN = {("BTC", "perp"): 250_000, ("ETH", "perp"): 100_000, ("SOL", "perp"): 37_500,
                ("BTC", "spot"): 32_000, ("ETH", "spot"): 23_000, ("SOL", "spot"): 11_000}
VENUES_SPOT = frozenset({"binance_spot", "okx_spot", "bybit_spot", "coinbase_spot"})  # el resto de VENUES_CELDA, perp
# Cerrojo PROPIO: el escritor solo anade a la cinta (y una hora cerrada hace HORA_MARGEN ya no cambia), asi que sumar
# no lo espera nunca; el cerrojo solo ordena dos sumas de la misma hora.
ORDEN_CERROJO = "SELECT pg_advisory_xact_lock(hashtextextended('orderflow_orden', 0))"
ORDEN_TIMEOUT_S = 120
ORDEN_TIMEOUT = f"SET LOCAL statement_timeout = '{ORDEN_TIMEOUT_S}s'"  # el pool pone 20 s
# T41-R1 C2: y asyncpg corta a los 30 s (command_timeout del pool, app/db.py): las consultas largas llevan su timeout
# por llamada, por encima del statement_timeout, para que mande el de Postgres.
LLAMADA_TIMEOUT_S = ORDEN_TIMEOUT_S + 30
# (activo, hora) por vuelta horaria. P1 (tests/p1_orderflow_orden.py, Postgres de 143, horas sinteticas de 400/250/100
# mil filas de BTC/ETH/SOL): 2.28 s el max de una hora de BTC (media 2.16), ETH 2.02, SOL 0.76. 150 cubre en UNA vuelta
# las <= 144 (activo, hora) de las 48 h de cinta del despliegue: ~5.7 min aqui y <= 45 min con las 6-18 s por hora de
# los tres activos medidas en 140, por debajo de los 3540 s de la vuelta.
ORDENES_POR_VUELTA = 150
# Las horas de la cinta de un activo: desde la primera ENTERA que aun tiene y dentro de la retencion de las ordenes
# ($3), hasta la ultima cerrada hace HORA_MARGEN. T41-R1 C4: la hora que contiene min(ts) NUNCA es entera, aunque
# min(ts) caiga en su borde (la poda por ctid y por presupuesto puede dejar a medias la hora mas vieja con una fila
# superviviente justo en el borde); la siguiente si. Sin cinta del activo no hay nada que sumar ni que dar por perdido.
CINTA_MIN = "LATERAL (SELECT min(ts) AS m FROM orderflow_cinta WHERE symbol = s.symbol) c"
PRIMERA_ORDEN = f"""LATERAL (SELECT greatest(
    date_bin(interval '1 hour', t.ahora - make_interval(days => $3), {HORA_ORIGEN}) + interval '1 hour',
    date_bin(interval '1 hour', c.m, {HORA_ORIGEN}) + interval '1 hour') AS p) p"""
PENDIENTES_ORDEN_SQL = f"""
WITH t AS (SELECT coalesce($1::timestamptz, now()) AS ahora)
SELECT h.ts, s.symbol
  FROM t, unnest($2::text[]) AS s(symbol), {CINTA_MIN}, {PRIMERA_ORDEN},
       generate_series(p.p, date_bin(interval '1 hour', t.ahora - $4::interval, {HORA_ORIGEN}) - interval '1 hour',
                       interval '1 hour') AS h(ts)
 WHERE c.m IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM orderflow_orden_hecha d WHERE d.symbol = s.symbol AND d.ts = h.ts)
 ORDER BY h.ts DESC, s.symbol
 LIMIT $5"""
# C4: la cinta no se retiene por una hora sin sumar. T41-R1 C3: TODA hora sin marca entre la primera marca del activo
# (dentro de la retencion de las ordenes) y la primera hora entera de la cinta caduco sin sumarse, tambien la que cae
# ENTRE dos marcas: se marca perdida (una vez) y se dice en el log. Sin ninguna marca anterior (el primer despliegue)
# no hay nada que dar por perdido.
PERDIDAS_ORDEN_SQL = f"""
WITH t AS (SELECT coalesce($1::timestamptz, now()) AS ahora)
INSERT INTO orderflow_orden_hecha(ts, symbol, filas, perdida)
SELECT h.ts, s.symbol, NULL, true
  FROM t, unnest($2::text[]) AS s(symbol), {CINTA_MIN}, {PRIMERA_ORDEN},
       LATERAL (SELECT min(d.ts) AS u FROM orderflow_orden_hecha d
                 WHERE d.symbol = s.symbol AND d.ts < p.p
                   AND d.ts > date_bin(interval '1 hour', t.ahora - make_interval(days => $3), {HORA_ORIGEN})) u,
       generate_series(u.u + interval '1 hour', p.p - interval '1 hour', interval '1 hour') AS h(ts)
 WHERE c.m IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM orderflow_orden_hecha d WHERE d.symbol = s.symbol AND d.ts = h.ts)
ON CONFLICT (symbol, ts) DO NOTHING
RETURNING symbol, ts"""
# date_bin de 1 ms = date_trunc('milliseconds') e INMUTABLE (el CHECK de orderflow_orden). El suelo va por venue:
# $3 los venues, $4 su tipo, $5 su suelo para este activo.
# T9 (PR 19): se agrupa minuto a minuto ($2 es una hora entera: ningun milisegundo cae entre dos minutos, mismas filas).
# Agrupar la hora de BTC de golpe ordenaba ~645 mil filas en disco (42 MB con work_mem 32MB en la muestra de 12-14):
# era el mayor escritor de temporales de 140 (592.893 bloques en 162 llamadas).
SUMA_ORDEN_SQL = f"""
INSERT INTO orderflow_orden(ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo, suelo_usd)
SELECT o.* FROM generate_series($2::timestamptz, $2::timestamptz + interval '59 minutes', interval '1 minute') AS m(desde),
LATERAL (
SELECT date_bin(interval '1 millisecond', c.ts, {HORA_ORIGEN}), c.venue, $1, c.compra, u.tipo, sum(c.usd),
       sum(c.base), count(*), sum(c.usd) / sum(c.base), max(c.ts), u.suelo
  FROM orderflow_cinta c
  JOIN unnest($3::text[], $4::text[], $5::numeric[]) AS u(venue, tipo, suelo) ON u.venue = c.venue
 WHERE c.symbol = $1 AND c.ts >= m.desde AND c.ts < m.desde + interval '1 minute'
 GROUP BY 1, c.venue, c.compra, u.tipo, u.suelo
HAVING sum(c.usd) >= u.suelo) o"""
MARCA_ORDEN_SQL = """
INSERT INTO orderflow_orden_hecha(ts, symbol, filas, perdida) VALUES ($2, $1, $3, false)
ON CONFLICT (symbol, ts) DO UPDATE SET hecha = now(), filas = EXCLUDED.filas, perdida = false"""
# C5 de PR-2: el suelo de cada vuelta es min(SUELOS_ORDEN, U grande vigente / 4); nunca sube por encima de la constante.
UMBRAL_GRANDE_SQL = "SELECT symbol, tipo, usd FROM orderflow_umbral WHERE nivel = 'grande' AND hasta IS NULL"
# T41-R1 C1: con un U nuevo que cambia el suelo, se quitan las marcas buenas de las horas del activo desde `desde` ($2)
# que la cinta aun tiene enteras (PRIMERA_ORDEN): suma_ordenes las vuelve a sumar con el suelo nuevo.
RESUMA_ORDEN_SQL = f"""
DELETE FROM orderflow_orden_hecha d
 WHERE d.symbol = $1 AND d.ts >= $2 AND NOT d.perdida
   AND d.ts >= (SELECT date_bin(interval '1 hour', min(c.ts), {HORA_ORIGEN}) + interval '1 hour'
                  FROM orderflow_cinta c WHERE c.symbol = $1)"""

# T41 PR-2 (fase 2) · el histograma DIARIO de tamanos de orden (orderflow_tamano), su marca por activo y dia
# (orderflow_tamano_hecha) y el umbral semanal con vigencia (orderflow_umbral). La orden M es la de PR-1 SIN suelo; su
# escalon k: 2^(k/2) <= usd < 2^((k+1)/2), es decir k = floor(log2(usd^2)). El float da k salvo a 1e-9 de un borde;
# ahi decide la comparacion EXACTA en numeric de usd^2 con 2^r (r entero: los bordes de k par son potencias de 2).
TAMANO_CERROJO = "SELECT pg_advisory_xact_lock(hashtextextended('orderflow_tamano', 0))"
UMBRAL_CERROJO = "SELECT pg_advisory_xact_lock(hashtextextended('orderflow_umbral', 0))"
# (activo, dia) por vuelta. P1 (tests/p1_orderflow_tamano.py) en la entrega; lo normal es 1 dia x 3 activos.
TAMANOS_POR_VUELTA = 6
NIVELES = {"grande": Decimal("0.10"), "muy_grande": Decimal("0.02")}
DIAS_SEMANA = 7
# Dias UTC cerrados sin marca. Desde la primera marca se detectan tambien los huecos entre marcas.
# Al arrancar, una hija creada de antemano no acredita que el activo ya se escuchara ese dia.
PENDIENTES_TAMANO_SQL = """
WITH activos AS (
    SELECT a.symbol, min(d.dia) + 1 AS desde
      FROM unnest($1::text[]) a(symbol)
      LEFT JOIN orderflow_tamano_hecha d ON d.symbol = a.symbol AND d.dia < $3::date
     GROUP BY a.symbol
)
SELECT a.symbol, h.ts
  FROM activos a,
       generate_series(least(a.desde, $2::date)::timestamp AT TIME ZONE 'UTC',
                       ($3::date - 1)::timestamp AT TIME ZONE 'UTC', interval '24 hours') h(ts)
 WHERE NOT EXISTS (SELECT 1 FROM orderflow_tamano_hecha d
                    WHERE d.symbol = a.symbol AND d.dia = (h.ts AT TIME ZONE 'UTC')::date)
   AND ((h.ts AT TIME ZONE 'UTC')::date >= a.desde
        OR EXISTS (SELECT 1 FROM orderflow_cinta c
                    WHERE c.symbol = a.symbol AND c.ts >= h.ts AND c.ts < h.ts + interval '24 hours')
        OR EXISTS (SELECT 1 FROM orderflow_cobertura c
                    WHERE c.symbol = a.symbol AND c.ts >= h.ts AND c.ts < h.ts + interval '24 hours')
        OR EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'orderflow' AND g.symbol = a.symbol
                      AND g.status IN ('unresolved','unrecoverable')
                      AND g.start_ts < h.ts + interval '24 hours' AND g.end_ts > h.ts))
 ORDER BY h.ts DESC, a.symbol"""
# tableoid identifica la hija leida antes y despues de sumar; sin una fila del activo no hay nada que juzgar.
HIJA_TAMANO_SQL = """
SELECT c.tableoid FROM orderflow_cinta c
 WHERE c.symbol = $1 AND c.ts >= $2::timestamptz AND c.ts < $2::timestamptz + interval '24 hours'
 LIMIT 1"""
# L3b · lo que un dia necesita para poder juzgarse: sus 24 horas sumadas en orderflow_minuto y alguna vela con volumen.
FALTA_TAMANO_SQL = """
SELECT ARRAY(SELECT to_char(h.ts AT TIME ZONE 'UTC', 'HH24')
               FROM generate_series($2::timestamptz, $2::timestamptz + interval '23 hours', interval '1 hour') h(ts)
              WHERE NOT EXISTS (SELECT 1 FROM orderflow_minuto_hecha d WHERE d.symbol = $1 AND d.ts = h.ts)
              ORDER BY h.ts) AS horas,
       EXISTS (SELECT 1 FROM ohlcv v WHERE v.symbol = $3 AND v.interval = '1min' AND v.ts >= $2
                  AND v.ts < $2 + interval '24 hours' AND v.volume > 0) AS velas"""
# L3b · los datos del juicio, por venue: los segundos perdidos de cada minuto pesados con el volumen de la vela de 1 min
# del perpetuo de Binance (`con_vela`), los de los minutos sin vela sin pesar (`sin_vela`: juzga_dia les da el peso medio
# del dia), el volumen y el numero de velas, y los USD de las celdas. Un minuto sin fila de cobertura definitiva se
# perdio entero. El producto en numeric: el limite se compara exacto.
JUICIO_TAMANO_SQL = """
WITH velas AS MATERIALIZED (
    SELECT ts, volume::numeric * close::numeric AS usd FROM ohlcv
     WHERE symbol = $3 AND interval = '1min' AND ts >= $2::timestamptz AND ts < $2::timestamptz + interval '24 hours'
), oido AS MATERIALIZED (
    SELECT venue, ts, segundos FROM orderflow_cobertura
     WHERE symbol = $1 AND ts >= $2 AND ts < $2 + interval '24 hours' AND definitivo
), celdas AS MATERIALIZED (
    SELECT venue, sum(compra_usd + venta_usd) AS usd FROM orderflow_minuto
     WHERE symbol = $1 AND ts >= $2 AND ts < $2 + interval '24 hours' GROUP BY venue
)
SELECT v.venue, coalesce(sum((60 - coalesce(o.segundos, 0)) * w.usd), 0) AS con_vela,
       coalesce(sum(60 - coalesce(o.segundos, 0)) FILTER (WHERE w.usd IS NULL), 0) AS sin_vela,
       coalesce(sum(w.usd), 0) AS volumen, count(w.usd) AS velas,
       coalesce((SELECT c.usd FROM celdas c WHERE c.venue = v.venue), 0) AS celdas
  FROM unnest($4::text[]) AS v(venue)
 CROSS JOIN generate_series($2, $2 + interval '1439 minutes', interval '1 minute') AS m(ts)
  LEFT JOIN velas w ON w.ts = m.ts
  LEFT JOIN oido o ON o.venue = v.venue AND o.ts = m.ts
 GROUP BY v.venue"""
PERDIDOS_TAMANO_SQL = """
INSERT INTO orderflow_tamano_hecha(symbol, dia, filas, perdida) VALUES ($1, $2, NULL, true)
ON CONFLICT (symbol, dia) DO NOTHING"""
TAMANO_HORA_SQL = f"""
SELECT o.venue, o.compra, CASE WHEN abs(x.x - round(x.x)) > 1e-9 THEN floor(x.x)::int
                               WHEN round(x.x) >= 0 THEN round(x.x)::int
                                    - (o.m * o.m < 2::numeric ^ round(x.x)::int)::int
                               ELSE round(x.x)::int - (o.m * o.m * 2::numeric ^ (-round(x.x))::int < 1)::int END AS k,
       count(*) AS n, sum(o.m) AS usd
  FROM (SELECT c.venue, c.compra, sum(c.usd) AS m
          FROM orderflow_cinta c
         WHERE c.symbol = $1 AND c.ts >= $2::timestamptz AND c.ts < $2::timestamptz + interval '1 hour'
         GROUP BY date_bin(interval '1 millisecond', c.ts, {HORA_ORIGEN}), c.venue, c.compra
        HAVING sum(c.usd) > 0) o,
       LATERAL (SELECT 2 * ln(o.m::float8) / ln(2::float8) AS x) x
 GROUP BY 1, 2, 3"""
INSERTA_TAMANO_SQL = """
INSERT INTO orderflow_tamano(dia, venue, symbol, compra, escalon, n, usd)
SELECT $1, venue, $2, compra, escalon, n, usd
  FROM unnest($3::text[], $4::boolean[], $5::int[], $6::bigint[], $7::numeric[]) AS u(venue, compra, escalon, n, usd)"""
MARCA_TAMANO_SQL = """
INSERT INTO orderflow_tamano_hecha(dia, symbol, filas, perdida) VALUES ($2, $1, $3, false)
ON CONFLICT (symbol, dia) DO UPDATE SET hecha = now(), filas = EXCLUDED.filas, perdida = false"""
# Los escalones de una semana [$2, $2 + 7 d) de un activo, por tipo; y cuantos de esos dias estan completos.
SEMANA_SQL = """
SELECT t.venue, t.escalon, sum(t.usd) AS usd
  FROM orderflow_tamano t
 WHERE t.symbol = $1 AND t.dia >= $2::date AND t.dia < $2::date + 7
 GROUP BY 1, 2"""
DIAS_COMPLETOS_SQL = """
SELECT count(*) FROM orderflow_tamano_hecha
 WHERE symbol = $1 AND dia >= $2::date AND dia < $2::date + 7 AND NOT perdida"""


def tipo_venue(venue: str) -> str:
    return "spot" if venue in VENUES_SPOT else "perp"


# --------------------------------------------------------------------------------------------- mercados
@dataclass(frozen=True)
class Mercado:
    """Un venue: como se conecta y que significa cada campo. Todo lo de unidades, tick y agresor se midio el
    2026-10-17 contra el endpoint publico de instrumentos de cada venue y contra 15 min de flujo real
    (entregas/<sello>-orderflow-dato.md, P1)."""

    venue: str
    mercado: str  # spot | perp
    url: str
    instrumentos: dict[str, str]  # activo -> instrumento como lo nombra el venue
    cotiza: str
    unidad: str
    agresor: str
    suscribir: str | None = None
    vida: str | None = None  # otra suscripcion, por activo, que dice que el venue lo sirve aunque nadie opere (LG1)
    ping: str | None = None
    cada: float = 20.0
    multiplicador: dict[str, Decimal] = field(default_factory=dict)  # contratos -> base


def _streams_binance(base: str) -> str:
    return base + "/".join(f"{a.lower()}usdt@aggTrade" for a in ACTIVOS)


MERCADOS: dict[str, Mercado] = {
    m.venue: m
    for m in (
        Mercado(
            "binance_spot", "spot", _streams_binance("wss://stream.binance.com:9443/stream?streams="),
            {a: f"{a}USDT" for a in ACTIVOS}, "USDT", "q en base",
            "aggTrade m=true: el comprador es el MAKER, luego el agresor VENDE",
        ),
        Mercado(
            # SOLO por /market/stream: por /stream conecta y no entrega aggTrade (medido por el operador 10-17).
            "binance_usdm", "perp", _streams_binance("wss://fstream.binance.com/market/stream?streams="),
            {a: f"{a}USDT" for a in ACTIVOS}, "USDT", "q en base",
            "aggTrade m=true: el comprador es el MAKER, luego el agresor VENDE",
        ),
        Mercado(
            "bybit_spot", "spot", "wss://stream.bybit.com/v5/public/spot", {a: f"{a}USDT" for a in ACTIVOS},
            "USDT", "v en base", "publicTrade S = lado del TAKER",
            suscribir=json.dumps({"op": "subscribe", "args": [f"publicTrade.{a}USDT" for a in ACTIVOS]}),
            ping='{"op":"ping"}', cada=20,
        ),
        Mercado(
            "bybit_linear", "perp", "wss://stream.bybit.com/v5/public/linear", {a: f"{a}USDT" for a in ACTIVOS},
            "USDT", "v en base", "publicTrade S = lado del TAKER",
            suscribir=json.dumps({"op": "subscribe", "args": [f"publicTrade.{a}USDT" for a in ACTIVOS]}),
            ping='{"op":"ping"}', cada=20,
        ),
        Mercado(
            "okx_spot", "spot", "wss://ws.okx.com:8443/ws/v5/public", {a: f"{a}-USDT" for a in ACTIVOS},
            "USDT", "sz en base", "trades side = lado del TAKER",
            suscribir=json.dumps({"op": "subscribe", "args": [
                {"channel": "trades", "instId": f"{a}-USDT"} for a in ACTIVOS]}),
            ping="ping", cada=20,
        ),
        Mercado(
            # ponytail: ctVal fijo, leido de /api/v5/public/instruments el 2026-10-17; si OKX lo cambiara, el
            # volumen de okx_swap saldria multiplicado. Leerlo al arrancar si algun dia se mueve.
            "okx_swap", "perp", "wss://ws.okx.com:8443/ws/v5/public", {a: f"{a}-USDT-SWAP" for a in ACTIVOS},
            "USDT", "sz en CONTRATOS x ctVal (BTC 0.01, ETH 0.1, SOL 1)", "trades side = lado del TAKER",
            suscribir=json.dumps({"op": "subscribe", "args": [
                {"channel": "trades", "instId": f"{a}-USDT-SWAP"} for a in ACTIVOS]}),
            ping="ping", cada=20,
            multiplicador={"BTC": Decimal("0.01"), "ETH": Decimal("0.1"), "SOL": Decimal("1")},
        ),
        Mercado(
            "coinbase_spot", "spot", "wss://ws-feed.exchange.coinbase.com", {a: f"{a}-USD" for a in ACTIVOS},
            "USD", "size en base", "match side = lado del MAKER, luego el agresor es el CONTRARIO",
            suscribir=json.dumps({"type": "subscribe", "product_ids": [f"{a}-USD" for a in ACTIVOS],
                                  "channels": ["matches"]}),
        ),
        Mercado(
            "bitget_usdt", "perp", "wss://ws.bitget.com/v2/ws/public", {a: f"{a}USDT" for a in ACTIVOS},
            "USDT", "size en base", "trade side = lado del TAKER",
            suscribir=json.dumps({"op": "subscribe", "args": [
                {"instType": "USDT-FUTURES", "channel": "trade", "instId": f"{a}USDT"} for a in ACTIVOS]}),
            ping="ping", cada=25,
        ),
        Mercado(
            "deribit_perp", "perp", "wss://www.deribit.com/ws/api/v2",
            {"BTC": "BTC-PERPETUAL", "ETH": "ETH-PERPETUAL", "SOL": "SOL_USDC-PERPETUAL"},
            "USD (BTC, ETH) / USDC (SOL)",
            "amount en USD en los inversos BTC-PERPETUAL y ETH-PERPETUAL (base = amount / precio); en base en "
            "SOL_USDC-PERPETUAL",
            "trades direction = lado del TAKER",
            suscribir=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "public/subscribe", "params": {
                "channels": [f"trades.{i}.100ms" for i in
                             ("BTC-PERPETUAL", "ETH-PERPETUAL", "SOL_USDC-PERPETUAL")]}}),
            # ticker.agg2: uno por segundo y activo, ~0,9 KB (medido el 2026-12-22). Aparte, para que un canal que el
            # venue retirase no se llevara las operaciones.
            vida=json.dumps({"jsonrpc": "2.0", "id": 3, "method": "public/subscribe", "params": {
                "channels": [f"ticker.{i}.agg2" for i in ("BTC-PERPETUAL", "ETH-PERPETUAL", "SOL_USDC-PERPETUAL")]}}),
            ping='{"jsonrpc":"2.0","id":9,"method":"public/test","params":{}}', cada=25,
        ),
    )
}
INVERSOS = {"BTC-PERPETUAL", "ETH-PERPETUAL"}


@dataclass(frozen=True, slots=True)
class Op:
    activo: str
    ts_ms: int
    precio: Decimal
    base: Decimal
    usd: Decimal
    compra: bool  # True = el agresor compro
    id: str


def _d(valor: object) -> Decimal:
    """Decimal desde el TEXTO (o desde el Decimal que ya dejo json con parse_float). Nunca desde un float."""
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, (str, int)) and not isinstance(valor, bool):
        return Decimal(valor)
    raise InvalidOperation(f"cantidad sin texto exacto: {valor!r}")


def _ms_iso(texto: str) -> int:
    momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return (momento - EPOCH) // timedelta(milliseconds=1)


def interpreta(venue: str, raw: str | bytes) -> list[Op]:
    """Un mensaje crudo -> sus operaciones. Lo que no es una operacion (acks, pongs, la foto de Bitget al
    suscribirse, el last_match de Coinbase) devuelve []."""
    if raw in ("pong", b"pong"):
        return []
    m = MERCADOS[venue]
    msg = json.loads(raw, parse_float=Decimal)
    if not isinstance(msg, dict):
        return []
    activo_de = {inst: a for a, inst in m.instrumentos.items()}
    out: list[Op] = []
    if venue in ("binance_spot", "binance_usdm"):
        x = msg.get("data")
        if not isinstance(x, dict) or x.get("e") != "aggTrade" or x.get("s") not in activo_de:
            return []
        precio, base = _d(x["p"]), _d(x["q"])
        out.append(Op(activo_de[x["s"]], int(x["T"]), precio, base, precio * base, not x["m"], str(x["a"])))
    elif venue in ("bybit_spot", "bybit_linear"):
        if not str(msg.get("topic", "")).startswith("publicTrade."):
            return []
        for x in msg.get("data") or []:
            if x.get("s") not in activo_de:
                continue
            precio, base = _d(x["p"]), _d(x["v"])
            out.append(Op(activo_de[x["s"]], int(x["T"]), precio, base, precio * base, x["S"] == "Buy", str(x["i"])))
    elif venue in ("okx_spot", "okx_swap"):
        if (msg.get("arg") or {}).get("channel") != "trades":
            return []
        for x in msg.get("data") or []:
            activo = activo_de.get(x.get("instId"))
            if activo is None:
                continue
            precio = _d(x["px"])
            base = _d(x["sz"]) * m.multiplicador.get(activo, Decimal(1))
            out.append(Op(activo, int(x["ts"]), precio, base, precio * base, x["side"] == "buy", str(x["tradeId"])))
    elif venue == "coinbase_spot":
        # last_match es la ultima operacion ANTERIOR a la suscripcion: no es de esta conexion.
        if msg.get("type") != "match" or msg.get("product_id") not in activo_de:
            return []
        precio, base = _d(msg["price"]), _d(msg["size"])
        # side es el lado del MAKER: un maker que vende es un agresor que compra.
        out.append(Op(activo_de[msg["product_id"]], _ms_iso(msg["time"]), precio, base, precio * base,
                      msg["side"] == "sell", str(msg["trade_id"])))
    elif venue == "bitget_usdt":
        # La foto ("snapshot") al suscribirse trae operaciones de ANTES de esta conexion: se ignora.
        if msg.get("action") != "update":
            return []
        activo = activo_de.get((msg.get("arg") or {}).get("instId"))
        if activo is None:
            return []
        for x in msg.get("data") or []:
            precio, base = _d(x["price"]), _d(x["size"])
            out.append(Op(activo, int(x["ts"]), precio, base, precio * base, x["side"] == "buy", str(x["tradeId"])))
    elif venue == "deribit_perp":
        if msg.get("method") != "subscription":
            return []
        datos = (msg.get("params") or {}).get("data") or []
        if isinstance(datos, dict):  # ticker (senal_de_vida): uno, y no una lista de operaciones
            return []
        for x in datos:
            inst = x.get("instrument_name")
            activo = activo_de.get(inst)
            if activo is None:
                continue
            precio, cantidad = _d(x["price"]), _d(x["amount"])
            if inst in INVERSOS:
                usd, base = cantidad, (cantidad / precio).quantize(BASE_INVERSO)
            else:
                base, usd = cantidad, cantidad * precio
            out.append(Op(activo, int(x["timestamp"]), precio, base, usd, x["direction"] == "buy",
                          str(x["trade_id"])))
    return out


def senal_de_vida(m: Mercado, raw: str | bytes) -> tuple[str, Decimal] | None:
    """(activo, precio de su ultima operacion segun el venue) si el mensaje es del canal `vida`; None si no."""
    if not isinstance(raw, str) or raw.find('"channel":"ticker.', 0, 120) < 0:
        return None
    x = json.loads(raw, parse_float=Decimal)["params"]["data"]
    activo = next((a for a, i in m.instrumentos.items() if i == x.get("instrument_name")), None)
    return None if activo is None or x.get("last_price") is None else (activo, _d(x["last_price"]))


def nivel_de(precio: Decimal, paso: Decimal) -> Decimal:
    """Borde inferior del nivel que contiene `precio`: floor(precio/paso)*paso, exacto en Decimal."""
    return (precio / paso).to_integral_value(rounding=ROUND_FLOOR) * paso


def carga_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    datos = json.loads(path.read_text(encoding="utf-8"))
    umbral = {a: Decimal(str(datos["grandes_usd"][a])) for a in ACTIVOS}
    if any(v <= 0 for v in umbral.values()):
        raise ValueError("config/orderflow.json: un umbral de grandes no es positivo")
    return {"grandes_usd": umbral, "fuente": datos.get("fuente", "")}


# --------------------------------------------------------------------------------------------- cobertura
def _sin_pisarse(tramos: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Los mismos segundos en tramos que no se pisan, en orden (los que solo se tocan se dejan como estan)."""
    out: list[tuple[float, float]] = []
    for a, b in sorted(tramos):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


class Cobertura:
    """Los tramos en que la conexion de UN venue estuvo entregando. Un minuto esta completo (60) solo si un tramo
    lo cubre entero; si no, son los segundos enteros cubiertos (0-59). A diferencia de segundos_cubiertos() de
    ws_collector/scalp_collector, aqui una reconexion a mitad de minuto SI descuenta."""

    def __init__(self) -> None:
        self.tramos: list[list[float | None]] = []  # [desde, hasta|None]
        self.aperturas: list[float] = []
        self.primera = True

    def abre(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            return
        self.tramos.append([t, None])
        if not self.primera:
            self.aperturas.append(t)
        self.primera = False

    def cierra(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            desde = self.tramos[-1][0]
            self.tramos[-1][1] = max(t, desde)  # type: ignore[type-var]

    def corta(self, t: float) -> None:
        """La conexion dejo de entregar en `t` y se sabe ahora: lo cubierto acaba ahi, tambien lo de los tramos que se
        cerraron o abrieron entre medias (LG1)."""
        for tramo in reversed(self.tramos):
            desde, hasta = tramo
            tramo[1] = max(desde, t if hasta is None else min(hasta, t))  # type: ignore[type-var]
            if desde <= t:  # type: ignore[operator]
                break

    def cubre(self, t: float, ahora: float) -> bool:
        """¿El segundo en punto `t` cae en un tramo? El que se abre dentro de ese mismo segundo vale."""
        return any(desde - 1 < t <= (ahora if hasta is None else hasta)  # type: ignore[operator]
                   for desde, hasta in self.tramos)

    def abierta(self) -> bool:
        return bool(self.tramos) and self.tramos[-1][1] is None

    def segundos(self, minuto: int, ahora: float, menos: Any = ()) -> int:
        """`menos`: tramos [desde, hasta) en que UN activo estuvo mudo con la conexion abierta (A3); se restan. Si el reloj
        de pared retrocede, dos de esos tramos se pisan: cada segundo mudo se resta UNA vez (L32-P; restado dos veces, el
        minuto salia negativo y el CHECK de la tabla tiraba ese volcado y todos los siguientes)."""
        fin = minuto + 60
        menos = _sin_pisarse([(a, b) for a, b in menos if b > minuto and a < fin])
        total = 0.0
        for desde, hasta in self.tramos:
            h = ahora if hasta is None else hasta
            if not menos and desde <= minuto and h >= fin:  # type: ignore[operator]
                return 60
            a, b = max(desde, minuto), min(h, fin)  # type: ignore[type-var]
            if b > a:  # type: ignore[operator]
                total += b - a - sum(max(0.0, min(b, y) - max(a, x)) for x, y in menos)  # type: ignore[operator]
        return min(59, int(total))

    def reconexiones(self, minuto: int) -> int:
        return sum(1 for t in self.aperturas if minuto <= t < minuto + 60)

    def poda(self, antes_de: float) -> None:
        self.tramos = [t for t in self.tramos if t[1] is None or t[1] >= antes_de]  # type: ignore[operator]
        self.aperturas = [t for t in self.aperturas if t >= antes_de]


# --------------------------------------------------------------------------------------------- almacen
@dataclass
class Minuto:
    celdas: dict[Decimal, list[Any]] = field(default_factory=dict)  # nivel -> [cb, vb, cu, vu, nc, nv]
    ids: set[str] = field(default_factory=set)
    ops: int = 0
    tardias: int = 0
    escrito: bool = False
    sucio: bool = False
    segundos: int | None = None
    revision: int = 0  # sube con cada operacion que entra
    enviada: tuple[int, int] | None = None  # (revision, segundos) de la ultima copia mandada a la base, confirmada o no


class Almacen:
    """Solo los minutos ABIERTOS (hasta REESCRIBE_S tras su cierre) viven en memoria; la cinta, hasta su lote."""

    def __init__(self, pasos: dict[str, Decimal], umbral: dict[str, Decimal], inicio: float) -> None:
        self.pasos = pasos
        self.umbral = umbral
        self.minutos: dict[tuple[str, str, int], Minuto] = {}
        self.cinta: list[tuple[Any, ...]] = []
        self.grandes: list[tuple[Any, ...]] = []
        self.fuera: dict[tuple[str, str, int], int] = defaultdict(int)
        self.coberturas = {v: Cobertura() for v in MERCADOS}
        # El primer minuto con fila de cobertura es el del arranque (sale incompleto y se declara).
        self.primer_minuto = int(inicio) // 60 * 60
        self.proximo_primera = self.primer_minuto
        self.proximo_final = self.primer_minuto
        self.duplicadas = 0
        self.descartadas = 0
        self.perdidas_cinta = 0
        self.perdidas_grandes = 0
        self.perdidos_minutos = 0
        self.perdidos: set[int] = set()  # minutos tirados por MINUTOS_TOPE: se escriben con 0 s y queue_full
        self.cerrados: set[int] = set()  # cierre confirmado que hay que repetir (cambio entretanto); huecos ya declarados
        self.rota: dict[tuple[str, str, int], int] = defaultdict(int)  # cinta/grandes que no cupieron, por minuto
        # A3 (DATOS A, F3-F2): la cobertura de arriba es de la CONEXION. Si el venue deja de servir UN activo y
        # los otros siguen, ese activo salia «60 s, 0 operaciones» para siempre. Un activo sin una operacion en
        # SILENCIO_S con la conexion abierta -la misma regla que tumba la conexion entera- se da por mudo desde
        # su ultima operacion (o desde que abrio la conexion) hasta la siguiente, y esos segundos no cuentan.
        # Medido en produccion (api /api/orderflow/cobertura, 2026-11-14, sabado): el par mas lento, SOL en
        # okx_spot, da 164276 operaciones al dia, 0.53 s de media entre ellas.
        # LG1: ETH de Deribit si pasa minutos sin una operacion (47 de los 48 mudos de 12-08..12-22 eran falsos). Oir de
        # ese activo otra cosa por la misma conexion (Mercado.vida) tambien es oirlo.
        self.oido: dict[tuple[str, str], float] = {}
        self.visto = 0.0  # cuando llego lo ultimo, de cualquier venue: si lo siguiente llega antes, el reloj retrocedio
        self.retro: dict[str, float] = {}  # venue -> lo que retrocedio el reloj con su conexion de ahora abierta
        self.mudos: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
        # LG1: venue -> cuando llego el ultimo mensaje de su conexion, sea de lo que sea. Un corte empieza ahi, no cuando se
        # detecta: un socket muerto tarda hasta 45 s en verse y esos segundos salian como oidos.
        self.recibido: dict[str, float] = {}
        # LG1: (venue, activo, minuto) -> (segundos, reconexiones) que el proceso anterior dejo escritos del minuto en que
        # arranca este (hereda_minuto). Se suman a los de aqui: los dos procesos no escucharon a la vez.
        self.heredado: dict[tuple[str, str, int], tuple[int, int]] = {}

    def hasta(self, venue: str, ahora: float) -> float:
        """Hasta cuando se sabe que la conexion de `venue` entregaba: su ultimo mensaje (sin apuntar, `ahora`)."""
        return min(ahora, self.recibido.get(venue, ahora))

    def _desde(self, venue: str, activo: str) -> float | None:
        """Desde cuando no se oye `activo` en la conexion abierta de `venue` (None si esta cerrada)."""
        cob = self.coberturas[venue]
        if not cob.abierta():
            return None
        apertura = cob.tramos[-1][0] - self.retro.get(venue, 0)  # type: ignore[operator]
        ultimo = self.oido.get((venue, activo))
        return apertura if ultimo is None else max(ultimo, apertura)  # type: ignore[type-var,return-value]

    def reloj(self, ahora: float) -> None:
        """L32-P · el silencio se mide con el reloj de pared. Si retrocede, lo que un activo llevaba callado pasa al reloj
        nuevo: sin esto su ultima operacion quedaba en el futuro, no se le daba por mudo hasta volver a alcanzarla y los
        minutos repetidos salian con 60 s oidos. El que ya estaba mudo lo queda tambien en los del reloj viejo. Los
        tramos de la conexion no se mueven: no se cuenta como oido nada de antes de abrirla."""
        atras = self.visto - ahora
        if atras > 0:
            for venue, cob in self.coberturas.items():
                for activo in ACTIVOS:
                    clave, desde = (venue, activo), self._desde(venue, activo)
                    if desde is None:
                        if clave in self.oido:
                            self.oido[clave] = min(self.oido[clave], ahora)
                        continue
                    if self.visto - desde > SILENCIO_S:
                        self.mudos[clave].append((desde, self.visto))
                    self.oido[clave] = desde - atras
                if cob.abierta():
                    self.retro[venue] = self.retro.get(venue, 0) + atras
        self.visto = ahora

    def _oye(self, venue: str, activo: str, ahora: float) -> None:
        desde = self._desde(venue, activo)
        if desde is not None and ahora - desde > SILENCIO_S:
            self.mudos[(venue, activo)].append((desde, ahora))
        self.oido[(venue, activo)] = ahora

    def vive(self, venue: str, activo: str, ahora: float) -> None:
        """El venue sirve `activo` por esta conexion aunque nadie opere (LG1)."""
        self.reloj(ahora)
        self._oye(venue, activo, ahora)

    def cierra(self, venue: str, t: float) -> None:
        """Cierra la conexion de `venue` y apunta el silencio final de cada activo que llevaba mudo."""
        cob = self.coberturas[venue]
        if cob.abierta():
            fin = max(t, cob.tramos[-1][0])  # type: ignore[type-var]
            for activo in ACTIVOS:
                desde = self._desde(venue, activo)
                if desde is not None and fin - desde > SILENCIO_S:
                    self.mudos[(venue, activo)].append((desde, fin))
        cob.cierra(t)
        self.retro.pop(venue, None)

    def mudos_de(self, venue: str, activo: str, ahora: float) -> list[tuple[float, float]]:
        mudos = list(self.mudos.get((venue, activo), ()))
        desde = self._desde(venue, activo)
        if desde is not None and ahora - desde > SILENCIO_S:
            mudos.append((desde, ahora))
        return mudos

    def segundos(self, venue: str, activo: str, minuto: int, ahora: float) -> int:
        # LG1: la conexion abierta cuenta hasta su ultimo mensaje. Con un corte sin detectar, la primera escritura del minuto
        # ya sale corta, y si la conexion solo estaba quieta la definitiva, un minuto despues, lo da entero.
        seg = self.coberturas[venue].segundos(minuto, self.hasta(venue, ahora), self.mudos_de(venue, activo, ahora))
        antes = self.heredado.get((venue, activo, minuto), (0, 0))[0]
        return 60 if antes == 60 else min(59, antes + seg) if antes else seg  # entre los dos hubo un hueco: nunca 60

    def poda_mudos(self, antes_de: float) -> None:
        for clave in list(self.mudos):
            self.mudos[clave] = [m for m in self.mudos[clave] if m[1] >= antes_de]
            if not self.mudos[clave]:
                del self.mudos[clave]

    def anade(self, venue: str, ops: list[Op], ahora: float) -> None:
        self.reloj(ahora)
        for activo in {op.activo for op in ops}:
            if activo in ACTIVOS:
                self._oye(venue, activo, ahora)
        for op in ops:
            if op.precio <= 0 or op.base <= 0 or op.usd <= 0 or not op.precio.is_finite():
                self.descartadas += 1
                continue
            minuto = op.ts_ms // 60_000 * 60
            if minuto > ahora + FUTURO_MAX_S or minuto < ahora - 86_400:
                self.descartadas += 1
                continue
            clave = (venue, op.activo, minuto)
            if minuto < self.primer_minuto:
                self.descartadas += 1  # es de antes de este proceso: su minuto lo declara el arranque
                continue
            if minuto < self.proximo_final or ahora >= minuto + 60 + REESCRIBE_S or minuto in self.perdidos:
                # Su minuto ya se cerro: no entra en las celdas ni en la cinta, solo se cuenta.
                self.fuera[clave] += 1
                continue
            mi = self.minutos.get(clave)
            if mi is None:
                mi = self.minutos[clave] = Minuto()
            if op.id in mi.ids:
                self.duplicadas += 1
                continue
            mi.ids.add(op.id)
            nivel = nivel_de(op.precio, self.pasos[op.activo])
            c = mi.celdas.get(nivel)
            if c is None:
                c = mi.celdas[nivel] = [ZERO, ZERO, ZERO, ZERO, 0, 0]
            if op.compra:
                c[0] += op.base
                c[2] += op.usd
                c[4] += 1
            else:
                c[1] += op.base
                c[3] += op.usd
                c[5] += 1
            mi.ops += 1
            mi.revision += 1
            if mi.escrito:
                mi.tardias += 1
                mi.sucio = True
            fila = (EPOCH + timedelta(milliseconds=op.ts_ms), venue, op.activo, op.precio, op.base, op.usd,
                    op.compra, op.id)
            if len(self.cinta) < CINTA_TOPE:
                self.cinta.append(fila)
            else:
                self.perdidas_cinta += 1
                self.rota[clave] += 1
            if op.usd >= self.umbral[op.activo]:
                if len(self.grandes) < GRANDES_TOPE:
                    self.grandes.append((*fila, self.umbral[op.activo]))
                else:
                    self.perdidas_grandes += 1
                    self.rota[clave] += 1

    def recorta(self) -> None:
        """MINUTOS_TOPE: con la base caida ningun minuto se cierra y se acumulan. Los mas viejos se tiran enteros
        (celdas e ids) y quedan en `perdidos`: se escriben con 0 segundos y data_gap queue_full. No se rellenan."""
        distintos = sorted({k[2] for k in self.minutos})
        if len(distintos) <= MINUTOS_TOPE:
            return
        tirados = set(distintos[:-MINUTOS_TOPE])
        for clave in [k for k in self.minutos if k[2] in tirados]:
            del self.minutos[clave]
            self.perdidos_minutos += 1
        self.perdidos |= tirados
        self.cerrados -= tirados


# --------------------------------------------------------------------------------------------- escritura


def _ts(segundos: int) -> datetime:
    return datetime.fromtimestamp(segundos, UTC)


async def declara_hueco(conn: asyncpg.Connection, venue: str, activo: str, desde: int, hasta: int,
                        evidencia: str, motivo: str) -> None:
    """[desde, hasta) en segundos de epoch, alineado a minuto. Un hueco contiguo al anterior del mismo tipo lo
    alarga en vez de abrir otra fila: un venue caido un dia es UNA fila por activo, no 1440."""
    await DG.declara_hueco(conn, "orderflow", venue, MERCADOS[venue].mercado, activo, evidencia, _ts(desde),
                           _ts(hasta), motivo[:500])


async def escribe_minutos(conn: asyncpg.Connection, alm: Almacen, minutos: list[int], ahora: float,
                          final: bool, inicio: float, parcial: bool = False) -> list[tuple[str, str, int, int]]:
    """Celdas (DELETE + INSERT) y cobertura (upsert) de cada (venue, activo) en esos minutos. Devuelve los que
    hay que declarar como huecos: (venue, activo, minuto, segundos). Cada sentencia lleva como mucho LOTE_FILAS
    filas; el llamante pone la transaccion (un grupo de minutos enteros: cada minuto, con sus celdas y su cobertura).
    Un minuto tirado por MINUTOS_TOPE sale con 0 segundos, sin celdas y declarado queue_full; uno al que le falto
    cinta o grandes por su tope conserva sus celdas (estan enteras) y se declara queue_full.
    La copia de cada minuto se hace entera antes de la primera espera y deja en `enviada` que revision lleva: lo que
    entre mientras la base escribe o confirma sube la revision, y _escritos no lo da por guardado (L32, Z2-09).
    `parcial`: el minuto en curso de una parada. Va sin cerrar, y lo que no cupo en la cinta se declara aqui porque el
    proceso que siga no lo sabe."""
    borrar, celdas, cobertura, huecos, llenos = [], [], [], [], []
    for minuto in minutos:
        perdido = minuto in alm.perdidos
        for venue, cob in alm.coberturas.items():
            rec = cob.reconexiones(minuto)
            for activo in ACTIVOS:
                seg = 0 if perdido else alm.segundos(venue, activo, minuto, ahora)
                mi = alm.minutos.get((venue, activo, minuto))
                if mi is not None:
                    mi.enviada = (mi.revision, seg)
                ts = _ts(minuto)
                if perdido:
                    borrar.append((activo, ts, venue))
                elif mi is not None and (not final or not mi.escrito or mi.sucio or mi.segundos != seg):
                    borrar.append((activo, ts, venue))
                    for nivel, (cb, vb, cu, vu, nc, nv) in mi.celdas.items():
                        celdas.append((ts, venue, activo, nivel, cb, vb, cu, vu, nc, nv))
                cobertura.append((ts, venue, activo, seg, mi.ops if mi else 0, mi.tardias if mi else 0,
                                  rec + alm.heredado.get((venue, activo, minuto), (0, 0))[1], final))
                if minuto in alm.cerrados:
                    continue
                if final and perdido:
                    llenos.append((venue, activo, minuto, "el minuto no cupo en la memoria (MINUTOS_TOPE)"))
                    continue
                if final and seg < 60:
                    huecos.append((venue, activo, minuto, seg))
                rotas = alm.rota.get((venue, activo, minuto), 0)
                if (final or parcial) and rotas:
                    llenos.append((venue, activo, minuto,
                                   f"{rotas} operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras"))
    if borrar:
        # OF-1b: reescribir un minuto deja vieja la suma de su hora; se le quita la marca en esta misma transaccion,
        # y la suma no se cruza con ella (HORA_CERROJO): sin marca, el footprint lee esa hora de minutos.
        await conn.execute(HORA_CERROJO)
        for trozo in _trozos(borrar):
            await conn.execute(DESMARCA_SQL, *map(list, zip(*trozo, strict=True)))
            await conn.executemany(
                "DELETE FROM orderflow_celda WHERE symbol=$1 AND ts=$2 AND venue=$3", trozo)
    for trozo in _trozos(celdas):
        await conn.execute(
            """INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,
                                           compras,ventas)
               SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],$5::numeric[],
                                    $6::numeric[],$7::numeric[],$8::numeric[],$9::int[],$10::int[])""",
            *map(list, zip(*trozo, strict=True)))
    for trozo in _trozos(cobertura):
        await conn.execute(
            """INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,tardias,reconexiones,definitivo)
               SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::smallint[],$5::int[],$6::int[],
                                    $7::smallint[],$8::bool[])
               ON CONFLICT (symbol,ts,venue) DO UPDATE SET
                 segundos=EXCLUDED.segundos, operaciones=EXCLUDED.operaciones, tardias=EXCLUDED.tardias,
                 reconexiones=EXCLUDED.reconexiones, definitivo=EXCLUDED.definitivo, escrito=now()""",
            *map(list, zip(*trozo, strict=True)))
    for venue, activo, minuto, seg in huecos:
        evidencia = "collector_outage" if minuto < inicio else "disconnect"
        await declara_hueco(conn, venue, activo, minuto, minuto + 60, evidencia,
                            f"orderflow: minuto con {seg} s de 60 cubiertos por la conexion de {venue}")
    for venue, activo, minuto, motivo in llenos:
        await declara_hueco(conn, venue, activo, minuto, minuto + 60, "queue_full", f"orderflow: {motivo}")
    return huecos


def _trozos(filas: list) -> list[list]:
    return [filas[i:i + LOTE_FILAS] for i in range(0, len(filas), LOTE_FILAS)]


@contextlib.asynccontextmanager
async def _conexion(pool: asyncpg.Pool) -> Any:
    """Una conexion del pool que, si algo falla con ella en uso, se TERMINA en vez de volver al pool. El 2026-12-04
    (17:17:20) una operacion abandonada a medias (timeout o cancelacion) dejo la conexion en ERROR_CONSUME y la
    siguiente sentencia cayo con «cannot switch to state 12; another operation (2) is in progress»
    (asyncpg/protocol/coreproto.pyx:868-871); despues, Pool.close() espero a una conexion que no volvia."""
    async with pool.acquire() as conn:
        try:
            yield conn
        except BaseException:
            with contextlib.suppress(Exception):
                conn.terminate()
            raise


async def vuelca(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen, ahora: float, inicio: float,
                 *, apagando: bool = False) -> bool:
    """Lo pendiente, por bloques acotados y cada uno en su transaccion: los minutos que tocan (primera escritura a
    ESCRIBE_S, final a REESCRIBE_S; al apagar, todos los cerrados) en grupos de minutos enteros -cada minuto con sus
    celdas y su cobertura, atomico-, despues las grandes y la cinta en lotes de LOTE_FILAS y las tardias fuera de
    plazo. Al apagar, lo ultimo es el minuto en curso, sin cerrar (LG1): tras su cinta, para que nunca haya celdas sin
    ella. Al primer fallo para: lo confirmado no se repite y lo demas lo reintenta la siguiente llamada. Ninguna
    sentencia crece con el atasco (antes era UNA transaccion con todo, que el statement_timeout cancelaba entera).
    Devuelve True si la base confirmo una escritura (o, sin nada pendiente, contesto)."""
    if not apagando:
        alm.recorta()
    limite_primera = int(ahora - ESCRIBE_S - 60) // 60 * 60
    limite_final = int(ahora - REESCRIBE_S - 60) // 60 * 60
    if apagando:
        limite_primera = limite_final = int(ahora - 60) // 60 * 60
    primeras = list(range(alm.proximo_primera, limite_primera + 60, 60))
    finales = list(range(alm.proximo_final, limite_final + 60, 60))
    solo_primera = sorted(set(primeras) - set(finales))
    nada = not (primeras or finales or alm.cinta or alm.grandes or alm.fuera)
    try:
        if nada:
            async with _conexion(pool) as conn:
                await conn.fetchval("SELECT 1")
        for grupo, final in [*((g, True) for g in _grupos(alm, finales)),
                             *((g, False) for g in _grupos(alm, solo_primera))]:
            if final and grupo[0] > alm.proximo_final:
                continue  # el grupo anterior se quedo en un minuto que cambio: los cierres van en orden
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await escribe_minutos(conn, alm, grupo, ahora, final=final, inicio=inicio)
            _escritos(alm, grupo, final)
        await _lotes(pool, own, alm.grandes, GRANDES_SQL, reintenta_ambiguo=True)
        await _lotes(pool, own, alm.cinta, CINTA_SQL, reintenta_ambiguo=False)
        while alm.fuera:
            trozo = list(alm.fuera.items())[:LOTE_FILAS]
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await conn.executemany(
                    "UPDATE orderflow_cobertura SET fuera=fuera+$4 WHERE symbol=$2 AND ts=$3 AND venue=$1",
                    [(v, a, _ts(m), n) for (v, a, m), n in trozo])
            for clave, n in trozo:
                alm.fuera[clave] -= n
                if alm.fuera[clave] <= 0:
                    del alm.fuera[clave]
        en_curso = int(ahora) // 60 * 60
        if apagando and en_curso >= alm.proximo_final:  # si el reloj retrocedio, ese minuto ya esta cerrado
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await escribe_minutos(conn, alm, [en_curso], ahora, final=False, inicio=inicio, parcial=True)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_flush_failed cinta=%d grandes=%d minutos=%d", len(alm.cinta), len(alm.grandes),
                         len(alm.minutos))
        return False
    return True


GRANDES_SQL = """INSERT INTO orderflow_grande(ts,venue,symbol,precio,base,usd,compra,id,umbral_usd)
   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],
                        $5::numeric[],$6::numeric[],$7::bool[],$8::text[],$9::numeric[])
   ON CONFLICT DO NOTHING"""
CINTA_SQL = """INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id)
   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],
                        $5::numeric[],$6::numeric[],$7::bool[],$8::text[])"""
# scripts/orderflow_repone.py: el minuto repuesto desde el historico publico del venue (repone_minuto)
REPONE_BORRA_SQL = "DELETE FROM orderflow_celda WHERE symbol = $1 AND ts = $2 AND venue = $3"
REPONE_CELDAS_SQL = """INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,
                                            compras,ventas)
   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],$5::numeric[],
                        $6::numeric[],$7::numeric[],$8::numeric[],$9::int[],$10::int[])"""
REPONE_COBERTURA_SQL = """
INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,$3,60,$4,true)
ON CONFLICT (symbol,ts,venue) DO UPDATE SET segundos = 60, operaciones = EXCLUDED.operaciones, definitivo = true,
                                            escrito = now()"""


async def repone_minuto(conn: asyncpg.Connection, activo: str, minuto: datetime, venue: str,
                        celdas: dict[Decimal, list], operaciones: int, grandes: list[tuple]) -> None:
    """Las escrituras de un minuto repuesto, en este orden y dentro de la transaccion del llamador: el cerrojo de la
    suma horaria, quitar la marca de su hora, sus celdas (DELETE + INSERT), su cobertura a 60 s definitiva y las
    grandes (ON CONFLICT DO NOTHING). `celdas`: nivel -> los seis valores; `grandes`: filas de GRANDES_SQL."""
    await conn.execute(HORA_CERROJO)
    await conn.execute(DESMARCA_SQL, [activo], [minuto], [venue])
    await conn.execute(REPONE_BORRA_SQL, activo, minuto, venue)
    if celdas:
        await conn.execute(REPONE_CELDAS_SQL, *map(list, zip(*[(minuto, venue, activo, n, *c) for n, c in celdas.items()],
                                                           strict=True)))
    await conn.execute(REPONE_COBERTURA_SQL, minuto, venue, activo, operaciones)
    if grandes:
        await conn.execute(GRANDES_SQL, *map(list, zip(*grandes, strict=True)))


async def deshace_minutos(conn: asyncpg.Connection, venue: str, dia: datetime, minutos: list[dict],
                            grandes: list[tuple[str, str]]) -> int:
    """scripts/orderflow_repone.py --deshace: las celdas y la cobertura de la copia en lugar
    de las repuestas, y fuera las grandes que anadio la corrida. De la cobertura solo lo que la reposicion cambia.
    Devuelve cuantas grandes ha quitado."""
    activos, ts = [x["activo"] for x in minutos], [datetime.fromisoformat(x["ts"]) for x in minutos]
    await conn.execute(DESMARCA_SQL, activos, ts, [venue] * len(ts))
    await conn.execute("""
        DELETE FROM orderflow_celda d USING unnest($1::text[], $2::timestamptz[]) AS m(symbol, ts)
         WHERE d.symbol = m.symbol AND d.ts = m.ts AND d.venue = $3 AND d.ts >= $4 AND d.ts < $4 + interval '1 day'""",
                       activos, ts, venue, dia)
    for i in range(0, len(minutos), 60):
        celdas = [c for x in minutos[i:i + 60] if (c := x["celdas"][1:-1].strip())]
        await conn.execute("INSERT INTO orderflow_celda SELECT * FROM json_populate_recordset(NULL::orderflow_celda, $1::json)",
                           f"[{','.join(celdas)}]")
    await conn.execute("""
        UPDATE orderflow_cobertura c SET segundos = v.segundos, operaciones = v.operaciones, definitivo = v.definitivo,
                                           escrito = v.escrito
          FROM json_populate_recordset(NULL::orderflow_cobertura, $1::json) v
         WHERE c.symbol = v.symbol AND c.ts = v.ts AND c.venue = v.venue""",
                       f"[{','.join(x['cobertura'] for x in minutos if x['cobertura'])}]")
    nuevos = [i for i, x in enumerate(minutos) if not x["cobertura"]]
    await conn.execute("""
        DELETE FROM orderflow_cobertura c USING unnest($1::text[], $2::timestamptz[]) AS m(symbol, ts)
         WHERE c.symbol = m.symbol AND c.ts = m.ts AND c.venue = $3""",
                       [activos[i] for i in nuevos], [ts[i] for i in nuevos], venue)
    quitadas = await conn.execute("""
        DELETE FROM orderflow_grande g USING unnest($1::text[], $2::text[]) AS m(symbol, id)
         WHERE g.venue = $3 AND g.symbol = m.symbol AND g.id = m.id""",
                       [a for a, _ in grandes], [i for _, i in grandes], venue)
    return int(quitadas.split()[-1])


def _grupos(alm: Almacen, minutos: list[int]) -> list[list[int]]:
    """Minutos enteros, seguidos, hasta ~LOTE_FILAS filas (celdas + cobertura) por grupo."""
    celdas: dict[int, int] = defaultdict(int)
    for (_v, _a, m), mi in alm.minutos.items():
        celdas[m] += len(mi.celdas)
    fijas = len(alm.coberturas) * len(ACTIVOS)
    grupos: list[list[int]] = []
    filas = 0
    for m in minutos:
        n = fijas + celdas.get(m, 0)
        if grupos and filas + n <= LOTE_FILAS:
            grupos[-1].append(m)
            filas += n
        else:
            grupos.append([m])
            filas = n
    return grupos


def _escritos(alm: Almacen, grupo: list[int], final: bool) -> None:
    """El grupo se confirmo: queda escrito lo que se MANDO (`enviada`), no lo que haya ahora en memoria. Un minuto que
    cambio mientras la base escribia queda sucio (o sin escribir, si nacio entonces) y su cierre reescribe celdas y
    cobertura juntas. El cierre (`final`) saca de la memoria los minutos confirmados hasta el primero que cambio: ese y
    los que le siguen se vuelven a cerrar en la llamada siguiente."""
    hechos = set(grupo)
    cambiados = set()
    for (_v, _a, m), mi in alm.minutos.items():
        if m not in hechos:
            continue
        if mi.enviada is None:  # nacio despues de la copia: en la base no hay nada suyo
            cambiados.add(m)
            continue
        revision, segundos = mi.enviada
        if not mi.escrito:
            mi.tardias += mi.revision - revision  # llegaron con su primera escritura ya mandada
        mi.escrito, mi.sucio, mi.segundos = True, mi.revision != revision, segundos
        if mi.sucio:
            cambiados.add(m)
    alm.proximo_primera = max(alm.proximo_primera, grupo[-1] + 60)
    if not final:
        return
    alm.proximo_final = min(cambiados, default=grupo[-1] + 60)
    hechos = {m for m in hechos if m < alm.proximo_final}
    alm.minutos = {k: v for k, v in alm.minutos.items() if k[2] not in hechos}
    alm.perdidos -= hechos
    alm.cerrados = {m for m in (alm.cerrados | set(grupo)) if m >= alm.proximo_final}
    for clave in [k for k in alm.rota if k[2] in hechos]:
        del alm.rota[clave]
    for clave in [k for k in alm.heredado if k[2] in hechos]:
        del alm.heredado[clave]
    for cob in alm.coberturas.values():
        cob.poda(alm.proximo_final - 120)
    alm.poda_mudos(alm.proximo_final - 120)


async def _lotes(pool: asyncpg.Pool, own: ServiceOwnership | None, cola: list[tuple[Any, ...]], sql: str, *,
                 reintenta_ambiguo: bool) -> None:
    """Saca `cola` por delante en lotes de LOTE_FILAS, cada uno en su transaccion; un lote sale de la cola cuando la
    base lo confirma. Si lo que falla es el COMMIT (la sentencia ya paso: conexion cortada al confirmar), no se sabe
    si entro: la cinta no tiene clave con la que descartar el duplicado, asi que ese lote NO se reintenta y se cuenta;
    las grandes (ON CONFLICT DO NOTHING) si."""
    while cola:
        lote = cola[:LOTE_FILAS]
        pasada = False
        try:
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await conn.execute(sql, *map(list, zip(*lote, strict=True)))
                pasada = True
        except ServiceOwnershipLost:
            raise
        except Exception:
            if not pasada or reintenta_ambiguo:
                raise
            LOGGER.exception("orderflow_commit_ambiguo filas=%d: no se reintenta (podria duplicar)", len(lote))
        del cola[:len(lote)]


async def declara_parada_anterior(pool: asyncpg.Pool, own: ServiceOwnership | None, inicio: float) -> int:
    """Al arrancar, dos cosas que el proceso anterior no pudo cerrar:
    - los minutos que llego a escribir una vez (definitivo=false) pero no a cerrar: ya nadie los va a
      reescribir; se cierran tal como estan y, si estaban incompletos, se declaran. El minuto de este arranque no:
      lo sigue y lo cierra este proceso (hereda_minuto);
    - lo que va de su ultimo minuto escrito hasta este arranque no lo escucho nadie: se declara
      (collector_outage), no se rellena. Sin filas previas no hay nada que declarar."""
    primero = int(inicio) // 60 * 60
    declarados = 0
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            pendientes = await conn.fetch(
                "UPDATE orderflow_cobertura SET definitivo=true WHERE NOT definitivo AND ts <> $1 "
                "RETURNING venue, symbol, ts, segundos", _ts(primero))
            # En orden: un hueco contiguo al anterior del mismo tipo lo alarga.
            for fila in sorted(pendientes, key=lambda f: (f["venue"], f["symbol"], f["ts"])):
                if fila["segundos"] < 60 and fila["venue"] in MERCADOS:
                    desde = int(fila["ts"].timestamp())
                    await declara_hueco(conn, fila["venue"], fila["symbol"], desde, desde + 60, "collector_outage",
                                        f"orderflow: minuto con {fila['segundos']} s de 60 que el proceso anterior "
                                        "no llego a cerrar")
                    declarados += 1
        ultimos = await conn.fetch(
            "SELECT venue, symbol, max(ts) AS ultimo FROM orderflow_cobertura GROUP BY 1, 2")
        async with fenced_transaction(conn, own):
            for fila in ultimos:
                if fila["venue"] not in MERCADOS:
                    continue
                desde = int(fila["ultimo"].timestamp()) + 60
                if desde < primero:
                    await declara_hueco(conn, fila["venue"], fila["symbol"], desde, primero, "collector_outage",
                                        "orderflow: el servicio no corria; nadie escucho esos minutos")
                    declarados += 1
    return declarados


async def hereda_minuto(pool: asyncpg.Pool, alm: Almacen) -> int:
    """LG1: lo que el proceso anterior dejo escrito del minuto en que arranca este pasa a su memoria: celdas, operaciones,
    segundos y reconexiones. A partir de ahi el minuto se escribe como todos (DELETE + INSERT), entero y una vez. Los id
    salen de la cinta: una operacion que ya conto el anterior y vuelve a llegar es una duplicada. Devuelve cuantos
    (venue, activo) traian algo."""
    minuto = alm.primer_minuto
    ts = _ts(minuto)
    async with pool.acquire() as conn:
        filas = await conn.fetch(
            "SELECT venue, symbol, segundos, operaciones, tardias, reconexiones FROM orderflow_cobertura "
            "WHERE symbol = ANY($1::text[]) AND ts = $2", list(ACTIVOS), ts)
        if not filas:
            return 0
        celdas = await conn.fetch(
            "SELECT venue, symbol, nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas "
            "FROM orderflow_celda WHERE symbol = ANY($1::text[]) AND ts = $2", list(ACTIVOS), ts)
        ids = await conn.fetch(
            "SELECT venue, symbol, id FROM orderflow_cinta WHERE symbol = ANY($1::text[]) AND ts >= $2 "
            "AND ts < $2 + interval '1 minute'", list(ACTIVOS), ts)
    for f in filas:
        if f["venue"] in MERCADOS:
            alm.heredado[f["venue"], f["symbol"], minuto] = (f["segundos"], f["reconexiones"])
            if f["operaciones"]:
                alm.minutos[f["venue"], f["symbol"], minuto] = Minuto(ops=f["operaciones"], tardias=f["tardias"])
    for c in celdas:
        mi = alm.minutos.get((c["venue"], c["symbol"], minuto))
        if mi is not None:
            mi.celdas[c["nivel"]] = [c["compra_base"], c["venta_base"], c["compra_usd"], c["venta_usd"], c["compras"],
                                     c["ventas"]]
    for i in ids:
        mi = alm.minutos.get((i["venue"], i["symbol"], minuto))
        if mi is not None:
            mi.ids.add(i["id"])
    return len(alm.heredado)


# --------------------------------------------------------------------------------------------- conexiones
class Silencio(Exception):
    pass


async def _pinga(ws: Any, texto: str, cada: float) -> None:
    with contextlib.suppress(Exception):  # si la conexion muere, la cierra el bucle de lectura, no este
        while True:
            await asyncio.sleep(cada)
            await ws.send(texto)


async def escucha(venue: str, alm: Almacen, salud: dict[str, Any]) -> None:
    """Una conexion por venue con sus tres activos. Reconecta con espera exponencial y jitter. La cobertura
    empieza con el primer mensaje tras suscribirse y termina en el ultimo que llego antes de cerrarse la conexion, o -si
    se queda muda SILENCIO_S- en la ultima operacion recibida: una conexion abierta que no entrega no cubre nada.
    Donde el venue tiene canal `vida`, su aviso de un activo vale como oirlo (LG1), salvo que diga que la ultima operacion
    fue a otro precio que la ultima que llego aqui: entonces hay operaciones que no estan llegando, y eso es estar mudo."""
    m = MERCADOS[venue]
    cob, recibido, con_vida = alm.coberturas[venue], alm.recibido, m.vida is not None
    intento = 0
    while True:
        conectado = time.time()
        ultimo = conectado
        try:
            async with connect(m.url, open_timeout=30, close_timeout=5, ping_interval=20, ping_timeout=20,
                               max_size=4_000_000, max_queue=1024) as ws:
                for peticion in (m.suscribir, m.vida):
                    if peticion:
                        await ws.send(peticion)
                precios: dict[str, Decimal] = {}  # activo -> el de su ultima operacion en esta conexion
                pinger = asyncio.create_task(_pinga(ws, m.ping, m.cada)) if m.ping else None
                LOGGER.info("orderflow_connected venue=%s", venue)
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        except TimeoutError:
                            raw = None
                        ahora = time.time()
                        if ahora < ultimo:  # el reloj retrocedio: lo que lleva callada se cuenta en el nuevo
                            ultimo = ahora
                        if raw is None:
                            recibido[venue] = alm.hasta(venue, ahora)
                        else:
                            recibido[venue] = ahora
                            cob.abre(ahora)
                            ops: list[Op] = []
                            try:
                                if con_vida and (vida := senal_de_vida(m, raw)):
                                    if precios.get(vida[0], vida[1]) == vida[1]:
                                        ultimo = ahora
                                        alm.vive(venue, vida[0], ahora)
                                else:
                                    ops = interpreta(venue, raw)
                            except Exception:  # noqa: BLE001
                                salud["mal_formados"][venue] += 1
                            if ops:
                                ultimo = ahora
                                if con_vida:  # un mensaje de operaciones es de un solo activo
                                    op = ops[-1]
                                    precios[op.activo] = op.precio
                                alm.anade(venue, ops, ahora)
                                salud["ultimo"][venue] = ahora
                        if ahora - ultimo > SILENCIO_S:
                            raise Silencio(f"{venue} sin una operacion en {SILENCIO_S:.0f} s")
                finally:
                    if pinger is not None:
                        pinger.cancel()
        except asyncio.CancelledError:
            alm.cierra(venue, alm.hasta(venue, time.time()))
            raise
        except Silencio as exc:
            alm.cierra(venue, ultimo)
            LOGGER.warning("orderflow_silencio venue=%s %s", venue, exc)
        except Exception as exc:  # noqa: BLE001
            alm.cierra(venue, alm.hasta(venue, time.time()))
            LOGGER.warning("orderflow_disconnected venue=%s error=%s code=%s", venue, type(exc).__name__,
                           getattr(exc, "code", None))
        salud["caidas"][venue] += 1
        intento = 0 if time.time() - conectado > 60 else intento + 1
        await asyncio.sleep(min(60.0, 2.0 ** intento) * random.uniform(0.5, 1.0))


# --------------------------------------------------------------------------------------------- bucles
async def escritor(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen, inicio: float,
                   salud: dict[str, Any], guardia: Guardian) -> None:
    while True:
        await asyncio.sleep(1.0)
        # vuelca da True con la base contestando, haya filas o no (sin nada pendiente hace SELECT 1): el progreso del
        # guardian. Una tabla bloqueada da False (lock_timeout) y no lo marca.
        if await vuelca(pool, own, alm, time.time(), inicio):
            salud["escrito"] = time.time()
            guardia.progreso()


def _salir(codigo: int) -> None:
    os._exit(codigo)


def estado(alm: Almacen, salud: dict[str, Any], ahora: float) -> tuple[str, str]:
    abajo = [v for v, c in alm.coberturas.items() if not c.abierta()]
    viejo = ahora - salud.get("escrito", 0.0) > 30
    vencida = salud.get("cinta_vencida", 0)  # PR 6b: un dia pasado CINTA_VENCE sin archivar degrada el latido
    status = "ok" if not abajo and not viejo and not vencida else "degraded"
    detail = (
        f"venues={len(MERCADOS) - len(abajo)}/{len(MERCADOS)}"
        f"{' abajo=' + ','.join(abajo) if abajo else ''} escritor={'parado' if viejo else 'ok'} "
        f"{f'cinta_vencida={vencida} ' if vencida else ''}"
        f"minutos_abiertos={len(alm.minutos)} cinta_pendiente={len(alm.cinta)} duplicadas={alm.duplicadas} "
        f"descartadas={alm.descartadas} perdidas_cinta={alm.perdidas_cinta} perdidas_grandes={alm.perdidas_grandes} "
        f"perdidos_minutos={alm.perdidos_minutos} "
        f"caidas={sum(salud['caidas'].values())} mal_formados={sum(salud['mal_formados'].values())}"
        f"{' cinta_sin_archivar=' + salud['sin_archivar'] if salud.get('sin_archivar') else ''}"
    )
    return status, detail[:500]


async def latido(pool: asyncpg.Pool, own: ServiceOwnership, alm: Almacen, salud: dict[str, Any]) -> None:
    while True:
        await asyncio.sleep(20)
        try:
            status, detail = estado(alm, salud, time.time())
            async with _conexion(pool) as conn:
                await heartbeat_owned(conn, own, SERVICIO, status=status, detail=detail)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("orderflow_heartbeat_failed")


async def poda(pool: asyncpg.Pool, own: ServiceOwnership, salud: dict[str, Any] | None = None) -> None:
    """La retencion, cada hora: la cinta solo tirando hijas enteras (_poda_cinta), las demas particionadas por
    apply_temporal_retention (tira las particiones enteras en su transaccion y recorta la del borde por tramos
    acotados: CINTA R1) y las planas con DELETE. Cada paso en su transaccion y con su propio fallo: uno que cae no
    deshace ni para a los otros (V-02).
    La cobertura INCOMPLETA no se poda: es la prueba que K04 re-deriva para los huecos declarados.
    La primera vuelta va a los 60 s del arranque; las demas, a la hora en punto + ORDERFLOW_VUELTA_MARGEN_S siguiente,
    con el reloj de pared en cada vuelta: lo que dure una no corre la fase de la siguiente."""
    # Lo ya dicho: «el umbral no cambia», una vez por semana, activo, tipo y nivel; «el dia espera», una vez por dia.
    avisados: set[tuple[Any, ...]] = set()
    margen = get_settings().ORDERFLOW_VUELTA_MARGEN_S
    await asyncio.sleep(60)
    while True:
        await vuelta_horaria(pool, own, avisados, salud)
        await asyncio.sleep(espera_vuelta(time.time(), margen))


def espera_vuelta(ahora: float, margen: float) -> float:
    """Segundos hasta la primera hora en punto + margen estrictamente posterior a ahora (siempre > 0: una vuelta que
    acaba pasada su hora + margen espera a la siguiente, nunca dos seguidas)."""
    siguiente = ahora // 3600 * 3600 + margen
    if siguiente <= ahora:
        siguiente += 3600
    return siguiente - ahora


async def vuelta_horaria(pool: asyncpg.Pool, own: ServiceOwnership | None, avisados: set[tuple[Any, ...]],
                         salud: dict[str, Any] | None = None) -> None:
    """Una vuelta de poda(). T41-R1 C1: tamanos y umbral van ANTES que las ordenes, para que el lunes las horas de la
    semana nueva se sumen ya con el suelo del U nuevo (y recalcula_umbrales quita las marcas que se sumaron con el
    viejo)."""
    s = get_settings()
    try:
        async with pool.acquire() as conn:
            await _poda_vuelta(conn, own, s, salud=salud)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_retention_failed")
    try:
        hechas = await suma_horas(pool, own, HORAS_POR_VUELTA)
        if hechas:
            LOGGER.info("orderflow_horas_sumadas n=%d max_s=%.2f", len(hechas), max(h[2] for h in hechas))
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_horas_failed")
    try:
        hechas = await suma_minutos(pool, own, MINUTOS_POR_VUELTA)
        if hechas:
            LOGGER.info("orderflow_minutos_sumados n=%d max_s=%.2f", len(hechas), max(h[2] for h in hechas))
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_minutos_failed")
    try:
        hechos = await suma_tamanos(pool, own, TAMANOS_POR_VUELTA, avisados=avisados)
        for activo, dia, segundos, filas in hechos:
            LOGGER.info("orderflow_tamanos symbol=%s dia=%s filas=%d s=%.1f", activo, dia.isoformat(), filas,
                        segundos)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_tamanos_failed")
    try:
        semana = datetime.now(UTC).isocalendar()[:2]
        for activo, tipo, nivel, accion, k, dias in await recalcula_umbrales(pool, own):
            if accion == "nuevo":
                LOGGER.warning("orderflow_umbral_nuevo symbol=%s tipo=%s nivel=%s escalon=%d usd=%s dias=%d",
                               activo, tipo, nivel, k, borde_usd(k), dias)
            elif accion in ("pocos_dias", "sin_volumen") and (semana, activo, tipo, nivel) not in avisados:
                LOGGER.info("orderflow_umbral_sin_cambio symbol=%s tipo=%s nivel=%s motivo=%s dias=%d", activo,
                            tipo, nivel, accion, dias)
                avisados.add((semana, activo, tipo, nivel))
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_umbral_failed")
    try:
        hechas = await suma_ordenes(pool, own, ORDENES_POR_VUELTA)
        if hechas:
            LOGGER.info("orderflow_ordenes n=%d filas=%d max_s=%.2f", len(hechas), sum(h[3] for h in hechas),
                        max(h[2] for h in hechas))
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("orderflow_ordenes_failed")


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


# F2 PR 6 (T7a) · LA CINTA SE PODA SOLO TIRANDO HIJAS ENTERAS (decision D5 del dueno, 12-09). Hoy y ayer (UTC) se
# guardan enteros; una hija anterior se tira (DROP) si el MANIFIESTO del archivo lista sus 24 horas de orderflow_cinta
# con lineas enteras y ninguna hora de la base tiene mas filas que su linea (PR 6b: una fila tardia no se tira sin
# copia); si no, se conserva y se declara sin_archivar (journal y latido). Pasado CINTA_VENCE desde el final de su dia
# es vencida: se conserva igual (LOGGER.error, latido degraded, K108 ROJO) y solo se tira sin copia con el disco de la
# base por debajo de ORDERFLOW_CINTA_DISCO_MIN_GB libres. Nunca el recorte del borde (podar_temporal_tramo): borraba
# cada dia fila a fila (39 M filas en p20261207) para tirarlo igual al dia siguiente, y el DELETE no devuelve el disco.
# K108 y K115 leen el numero de ESTA linea del release (con esta forma) y los textos de app/orderflow_lectura.py lo
# importan.
CINTA_VENCE = timedelta(hours=72)
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_ENTERO = re.compile(r"[0-9]+")
# las filas de cada hora UTC de una hija (C2): un recorrido de la hija, solo para la que se va a tirar. date_bin y la
# hora sobre las 24 filas: con extract por fila tardaba el doble (2,27 M filas: 1,9 s frente a 0,95 s)
FILAS_HORA_SQL = """SELECT extract(hour FROM b AT TIME ZONE 'UTC')::int AS h, n
  FROM (SELECT date_bin(interval '1 hour', ts, timestamptz '2000-01-01 00:00:00+00') AS b, count(*) AS n
          FROM {hija} GROUP BY 1) x"""


def _ahora() -> datetime:
    """El reloj de la poda de la cinta (las pruebas lo plantan)."""
    return datetime.now(UTC)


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
    ayer = ahora.astimezone(UTC).date() - timedelta(days=1)
    viejas = [d for d in await hijas_diarias(conn, "orderflow_cinta") if d < ayer]
    archivadas: dict[str, int] = {}
    if viejas:
        try:
            archivadas = horas_archivadas(s.ORDERFLOW_TAPE_MANIFEST_PATH)
        except OSError as exc:
            LOGGER.warning("orderflow_cinta_manifiesto_ilegible ruta=%s error=%s", s.ORDERFLOW_TAPE_MANIFEST_PATH, exc)
    tiradas, conserva = 0, []
    for dia in viejas:
        horas = {h: f"{dia.isoformat()}T{h:02d}:00:00Z" for h in range(24)}
        faltan = [h for h in range(24) if horas[h] not in archivadas]
        vencida = ahora - datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - timedelta(days=1) > CINTA_VENCE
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
                    await tira_hija(conn, "orderflow_cinta", dia, transaccion=conn.transaction)
                    tiradas += 1
                    continue
        if not vencida:
            LOGGER.warning("orderflow_cinta_sin_archivar dia=%s horas_sin_archivar=%d", dia.isoformat(), len(faltan))
            conserva.append((dia, len(faltan), False))
            continue
        libres, minimo = _disco_libre_gb(s.ORDERFLOW_CINTA_DISCO_RUTA), s.ORDERFLOW_CINTA_DISCO_MIN_GB
        sin_copia = ",".join(f"{h:02d}" for h in faltan)
        if libres is None or libres >= minimo:
            LOGGER.error("orderflow_cinta_vencida dia=%s horas_sin_archivar=%d horas=%s disco_libre_gb=%s min_gb=%d: "
                         "pasadas %d h sin copia, se conserva", dia.isoformat(), len(faltan), sin_copia,
                         "?" if libres is None else f"{libres:.1f}", minimo, CINTA_VENCE // timedelta(hours=1))
            conserva.append((dia, len(faltan), True))
            continue
        LOGGER.error("orderflow_cinta_vencida_tirada dia=%s horas_sin_copia=%d horas=%s disco_libre_gb=%.1f min_gb=%d: "
                     "se tira SIN COPIA por el disco", dia.isoformat(), len(faltan), sin_copia, libres, minimo)
        await tira_hija(conn, "orderflow_cinta", dia, transaccion=tx)
        tiradas += 1
    LOGGER.info("orderflow_retention table=orderflow_cinta tiradas=%d borradas=0 sin_archivar=%d", tiradas,
                len(conserva))
    return conserva


async def _poda_vuelta(conn: asyncpg.Connection, own: ServiceOwnership | None, s: Any, *,
                       salud: dict[str, Any] | None = None) -> None:
    def tx() -> Any:
        return fenced_transaction(conn, own)

    async def particionada(tabla: str, horas: int, tope: datetime | None = None) -> None:
        r = await apply_temporal_retention(conn, tabla, horas, tope=tope, transaccion=tx)
        LOGGER.info("orderflow_retention table=%s tiradas=%d borradas=%d completa=%s", tabla, r.tiradas,
                    r.borradas, r.completa)

    async def plana(sql: str, dias: int) -> None:
        async with tx():
            await conn.execute(sql, dias)

    async def celda() -> None:
        topes = [await conn.fetchval(SIN_SUMAR_SQL, s.ORDERFLOW_CELL_RETENTION_DAYS * 24,
                                     s.ORDERFLOW_CELL_HOUR_RETENTION_DAYS, list(ACTIVOS), len(VENUES_CELDA)),
                 await conn.fetchval(SIN_MINUTO_SQL, s.ORDERFLOW_CELL_RETENTION_DAYS,
                                     s.ORDERFLOW_MINUTE_RETENTION_DAYS, list(ACTIVOS))]
        tope = min((t for t in topes if t is not None), default=None)
        await particionada("orderflow_celda", s.ORDERFLOW_CELL_RETENTION_DAYS * 24, tope)

    async def cinta() -> None:
        conserva = await _poda_cinta(conn, tx, s, _ahora())
        if salud is not None:
            salud["sin_archivar"] = ",".join(f"{d:%Y%m%d}:{n}h" for d, n, _ in conserva)
            salud["cinta_vencida"] = sum(v for _, _, v in conserva)

    pasos = (
        ("orderflow_cinta", cinta),
        ("orderflow_celda", celda),
        ("orderflow_grande", lambda: plana("DELETE FROM orderflow_grande WHERE ts < now() - make_interval(days => $1)",
                                           s.ORDERFLOW_LARGE_RETENTION_DAYS)),
        ("orderflow_cobertura", lambda: plana(
            "DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < now() - make_interval(days => $1)",
            s.ORDERFLOW_CELL_RETENTION_DAYS)),
        ("orderflow_celda_hora", lambda: particionada("orderflow_celda_hora",
                                                      s.ORDERFLOW_CELL_HOUR_RETENTION_DAYS * 24)),
        ("orderflow_hora_hecha", lambda: plana(
            "DELETE FROM orderflow_hora_hecha WHERE ts < now() - make_interval(days => $1)",
            s.ORDERFLOW_CELL_HOUR_RETENTION_DAYS)),
        ("orderflow_minuto", lambda: particionada("orderflow_minuto", s.ORDERFLOW_MINUTE_RETENTION_DAYS * 24)),
        ("orderflow_minuto_hecha", lambda: plana(
            "DELETE FROM orderflow_minuto_hecha WHERE ts < now() - make_interval(days => $1)",
            s.ORDERFLOW_MINUTE_RETENTION_DAYS)),
        ("orderflow_orden", lambda: particionada("orderflow_orden", s.ORDERFLOW_ORDER_RETENTION_DAYS * 24)),
        ("orderflow_orden_hecha", lambda: plana(
            "DELETE FROM orderflow_orden_hecha WHERE ts < now() - make_interval(days => $1)",
            s.ORDERFLOW_ORDER_RETENTION_DAYS)),
    )
    for nombre, paso in pasos:
        try:
            await paso()
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("orderflow_retention_failed paso=%s", nombre)


async def suma_horas(pool: asyncpg.Pool, own: ServiceOwnership | None, tope: int,
                     ahora: datetime | None = None) -> list[tuple[str, datetime, float]]:
    """Suma en orderflow_celda_hora hasta `tope` horas (activo, hora) sin marca, cada una en su transaccion:
    DELETE + INSERT...SELECT desde los minutos y la marca de los nueve venues (idempotente). Devuelve
    (activo, hora, segundos) de cada una. `ahora` es para los tests y el relleno medido."""
    s = get_settings()
    dias = s.ORDERFLOW_CELL_HOUR_RETENTION_DAYS
    hechas: list[tuple[str, datetime, float]] = []
    async with pool.acquire() as conn:
        pendientes = await conn.fetch(PENDIENTES_SQL, ahora, list(ACTIVOS), dias, HORA_MARGEN,
                                      len(VENUES_CELDA), tope)
        for fila in pendientes:
            activo, hora = fila["symbol"], fila["ts"]
            await _particion_hora(conn, own, hora.astimezone(UTC).date())
            t = time.perf_counter()
            async with fenced_transaction(conn, own):
                await conn.execute(HORA_CERROJO)
                await conn.execute("DELETE FROM orderflow_celda_hora WHERE symbol=$1 AND ts=$2", activo, hora)
                await conn.execute(SUMA_HORA_SQL, activo, hora)
                await conn.execute(MARCA_SQL, activo, hora, list(VENUES_CELDA))
            hechas.append((activo, hora, time.perf_counter() - t))
    return hechas


async def suma_minutos(pool: asyncpg.Pool, own: ServiceOwnership | None, tope: int,
                       ahora: datetime | None = None) -> list[tuple[str, datetime, float]]:
    """N1: suma en orderflow_minuto hasta `tope` horas (activo, hora) sin marca de minuto, la mas reciente primero,
    cada una en su transaccion: DELETE + INSERT...SELECT desde las celdas (los niveles sumados) con las grandes de cada
    minuto, venue y lado, y la marca (idempotente). Devuelve (activo, hora, segundos); `ahora`, como en suma_horas."""
    s = get_settings()
    hechas: list[tuple[str, datetime, float]] = []
    async with pool.acquire() as conn:
        pendientes = await conn.fetch(PENDIENTES_MINUTO_SQL, ahora, list(ACTIVOS), s.ORDERFLOW_CELL_RETENTION_DAYS,
                                      s.ORDERFLOW_MINUTE_RETENTION_DAYS, HORA_MARGEN, tope)
        for fila in pendientes:
            activo, hora = fila["symbol"], fila["ts"]
            await _particion_hora(conn, own, hora.astimezone(UTC).date(), "orderflow_minuto")
            t = time.perf_counter()
            async with fenced_transaction(conn, own):
                await conn.execute(HORA_CERROJO)
                await conn.execute("DELETE FROM orderflow_minuto WHERE symbol=$1 AND ts >= $2 "
                                   "AND ts < $2 + interval '1 hour'", activo, hora)
                filas = int((await conn.execute(SUMA_MINUTO_SQL, activo, hora)).split()[-1])
                await conn.execute(MARCA_MINUTO_SQL, activo, hora, filas)
            hechas.append((activo, hora, time.perf_counter() - t))
    return hechas


async def suma_ordenes(pool: asyncpg.Pool, own: ServiceOwnership | None, tope: int,
                       ahora: datetime | None = None) -> list[tuple[str, datetime, float, int]]:
    """T41 PR-1: primero marca perdidas (y lo dice) las horas que caducaron en la cinta sin sumarse; despues suma en
    orderflow_orden hasta `tope` horas (activo, hora) sin marca, la mas reciente primero, cada una en su transaccion:
    DELETE + INSERT...SELECT desde la cinta agrupada por milisegundo y la marca (idempotente). Devuelve
    (activo, hora, segundos, filas); `ahora`, como en suma_horas."""
    s = get_settings()
    hechas: list[tuple[str, datetime, float, int]] = []
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            await conn.execute(ORDEN_CERROJO)
            perdidas = await conn.fetch(PERDIDAS_ORDEN_SQL, ahora, list(ACTIVOS), s.ORDERFLOW_ORDER_RETENTION_DAYS)
        por_activo: dict[str, list[datetime]] = defaultdict(list)
        for fila in perdidas:
            por_activo[fila["symbol"]].append(fila["ts"])
        for activo, horas in sorted(por_activo.items()):
            LOGGER.warning("orderflow_orden_perdida symbol=%s hora=%s hasta=%s n=%d", activo,
                           min(horas).isoformat(), max(horas).isoformat(), len(horas))
        pendientes = await conn.fetch(PENDIENTES_ORDEN_SQL, ahora, list(ACTIVOS), s.ORDERFLOW_ORDER_RETENTION_DAYS,
                                      HORA_MARGEN, tope)
        suelos = suelos_efectivos({(r["symbol"], r["tipo"]): r["usd"] for r in await conn.fetch(UMBRAL_GRANDE_SQL)})
        caidos: set[str] = set()  # T41-R1 C2: un activo que falla se deja para la vuelta siguiente; los otros siguen
        for fila in pendientes:
            activo, hora = fila["symbol"], fila["ts"]
            if activo in caidos:
                continue
            t = time.perf_counter()
            try:
                await _particion_hora(conn, own, hora.astimezone(UTC).date(), "orderflow_orden")
                async with fenced_transaction(conn, own):
                    await conn.execute(ORDEN_CERROJO)
                    await conn.execute(ORDEN_TIMEOUT)
                    await conn.execute("DELETE FROM orderflow_orden WHERE symbol=$1 AND ts >= $2 "
                                       "AND ts < $2 + interval '1 hour'", activo, hora, timeout=LLAMADA_TIMEOUT_S)
                    filas = int((await conn.execute(
                        SUMA_ORDEN_SQL, activo, hora, list(VENUES_CELDA), [tipo_venue(v) for v in VENUES_CELDA],
                        [suelos[(activo, tipo_venue(v))] for v in VENUES_CELDA],
                        timeout=LLAMADA_TIMEOUT_S)).split()[-1])
                    await conn.execute(MARCA_ORDEN_SQL, activo, hora, filas)
            except ServiceOwnershipLost:
                raise
            except Exception:
                LOGGER.exception("orderflow_orden_failed symbol=%s hora=%s s=%.1f", activo, hora.isoformat(),
                                 time.perf_counter() - t)
                caidos.add(activo)
                continue
            hechas.append((activo, hora, time.perf_counter() - t, filas))
    return hechas


def suelos_efectivos(umbrales: dict[tuple[str, str], Decimal]) -> dict[tuple[str, str], Decimal]:
    """T41 PR-2 C5: el suelo de captura de cada (activo, tipo) es min(SUELOS_ORDEN, U grande vigente / 4): baja con
    U y nunca sube por encima de la constante. Sin U vigente, la constante."""
    return {clave: min(Decimal(suelo), umbrales[clave] / 4) if clave in umbrales else Decimal(suelo)
            for clave, suelo in SUELOS_ORDEN.items()}


def escalon(usd: Decimal) -> int:
    """El escalon k de una orden de `usd` dolares, exacto: 2^(k/2) <= usd < 2^((k+1)/2), o sea 2^k <= usd^2 < 2^(k+1).
    Es la referencia en Python de TAMANO_HORA_SQL."""
    cuadrado = Fraction(usd) ** 2
    k = math.floor(2 * math.log2(usd))
    while Fraction(2) ** k > cuadrado:
        k -= 1
    while Fraction(2) ** (k + 1) <= cuadrado:
        k += 1
    return k


def borde_usd(k: int) -> Decimal:
    """El borde inferior del escalon k redondeado al dolar (el CHECK de orderflow_umbral)."""
    return Decimal(round(2 ** (k / 2)))


def umbral_de(escalones: dict[int, Decimal], fraccion: Decimal) -> int | None:
    """El escalon mas ALTO tal que el volumen de ese escalon y los de encima llega a `fraccion` del total."""
    total = sum(escalones.values(), ZERO)
    if total <= 0:
        return None
    acumulado = ZERO
    for k in sorted(escalones, reverse=True):
        acumulado += escalones[k]
        if acumulado >= fraccion * total:
            return k
    return None  # inalcanzable: con todos los escalones el acumulado es el total


@dataclass(frozen=True)
class Falta:
    """Lo que le falta a un tipo o a un venue en un dia, en partes de 1 de su volumen estimado y por causa."""

    segundos: Fraction  # lo que paso sin que nadie escuchara
    cinta: Fraction  # lo que se oyo (esta en las celdas) y no llego a la cinta
    sin: tuple[str, ...] = ()  # venues mudos el dia entero, fuera de la cuenta de su tipo

    @property
    def total(self) -> Fraction:
        return self.segundos + self.cinta

    def __str__(self) -> str:
        return (f"{float(self.total) * 100:.3f}%(segundos={float(self.segundos) * 100:.3f},"
                f"cinta={float(self.cinta) * 100:.3f},pesa={'segundos' if self.segundos >= self.cinta else 'cinta'}"
                + (f",sin={'+'.join(self.sin)}" if self.sin else "") + ")")


def juzga_dia(filas: Iterable[Mapping[str, Any]], cinta: Mapping[str, Decimal], max_tipo: Decimal,
              max_venue: Decimal) -> tuple[dict[str, Falta | None], list[str]]:
    """L3b · Lo que le falta a un dia por tipo y por venue, y quien pasa de su limite (vacio: el dia cuenta).

    `filas` son las de JUICIO_TAMANO_SQL y `cinta`, los USD de la cinta por venue (el total del histograma). De cada venue:
      s      parte de su volumen perdida en los segundos sin escucha, pesados con el volumen de cada minuto;
      oido   el mayor de celdas y cinta: una cinta que pasa de las celdas no es una falta ni un credito;
      real   oido / (1 - s), lo que se habria oido con el dia entero.
    Le falta real * s + (celdas - cinta): asi lo que nadie oyo no se cuenta dos veces. Un tipo suma los USD de sus venues.
    Un venue mudo el dia entero (s = 1) no dice cuanto habria movido: le falta todo y su tipo se da sin el. None: nadie de
    ese tipo oyo una sola operacion, y entonces solo lo juzgan los segundos de sus venues."""
    por: dict[str, Falta | None] = {}
    usd: dict[str, list[Fraction]] = {"perp": [Fraction(0)] * 3, "spot": [Fraction(0)] * 3}
    mudos: dict[str, list[str]] = {"perp": [], "spot": []}
    venues: dict[str, Falta] = {}
    for f in filas:
        venue, tipo, dia = f["venue"], tipo_venue(f["venue"]), Fraction(f["volumen"])
        # Un minuto sin vela pesa la media de los que la tienen: dia / velas. El dia entero pesa entonces 1440 medias.
        s = (f["velas"] * Fraction(f["con_vela"]) + dia * f["sin_vela"]) / (86400 * dia)
        if s >= 1:
            mudos[tipo].append(venue)
            venues[venue] = Falta(Fraction(1), Fraction(0))
            continue
        celdas, en_cinta = Fraction(f["celdas"]), Fraction(cinta.get(venue, ZERO))
        real = max(celdas, en_cinta) / (1 - s)
        falta = max(celdas - en_cinta, Fraction(0))
        venues[venue] = Falta(s, falta / real if real else Fraction(0))
        usd[tipo] = [a + b for a, b in zip(usd[tipo], (real, real * s, falta), strict=True)]
    for tipo, (real, sin_oir, falta) in usd.items():
        por[tipo] = Falta(sin_oir / real, falta / real, tuple(sorted(mudos[tipo]))) if real else None
    por.update(sorted(venues.items(), key=lambda v: (-v[1].total, v[0])))
    fallan = [k for k, v in por.items()
              if v is not None and v.total > Fraction(max_venue if k in venues else max_tipo)]
    return por, fallan


def _texto_falta(por: dict[str, Falta | None], fallan: list[str]) -> str:
    """Los dos tipos siempre; de los venues, los que pasan de su limite o, si no pasa ninguno, el peor."""
    peores = [k for k in por if k not in ("perp", "spot")]
    venues = [k for k in peores if k in fallan] or peores[:1]
    return " ".join(f"{k}={por[k] or 'sin_volumen'}" for k in ("perp", "spot", *venues))


async def _hija_con_cinta(conn: asyncpg.Connection, activo: str, inicio: datetime) -> int | None:
    """Identificador de la hija de ese dia si tiene cinta del activo."""
    return await conn.fetchval(HIJA_TAMANO_SQL, activo, inicio)


async def _falta_para_juzgar(conn: asyncpg.Connection, activo: str, inicio: datetime) -> str:
    """Lo que el dia espera todavia, para el log; vacio si ya se puede juzgar."""
    f = await conn.fetchrow(FALTA_TAMANO_SQL, activo, inicio, SIMBOLO_POR_NOMBRE.get(activo, activo))
    horas = f["horas"]
    cuales = "todas" if len(horas) == 24 else ",".join(horas)
    return "+".join(([f"horas_sin_sumar:{len(horas)}({cuales})"] if horas else [])
                    + ([] if f["velas"] else ["velas_del_dia"]))


async def _guarda_tamano(conn: asyncpg.Connection, activo: str, dia: date,
                         suma: dict[tuple[str, bool, int], list] | None) -> int | None:
    """Sustituye el histograma y su marca juntos, bajo TAMANO_CERROJO. None indica un dia perdido."""
    await conn.execute("DELETE FROM orderflow_tamano WHERE symbol=$1 AND dia=$2", activo, dia)
    if suma is None:
        await conn.execute(PERDIDOS_TAMANO_SQL, activo, dia)
        return None
    claves = sorted(suma)
    await conn.execute(INSERTA_TAMANO_SQL, dia, activo, [c[0] for c in claves], [c[1] for c in claves],
                       [c[2] for c in claves], [suma[c][0] for c in claves], [suma[c][1] for c in claves])
    await conn.execute(MARCA_TAMANO_SQL, activo, dia, len(claves))
    return len(claves)


async def _dias_tamano(
    conn: asyncpg.Connection, ahora: datetime, retencion: timedelta, espera: timedelta,
) -> tuple[list[tuple[str, datetime, int]], dict[tuple[str, str], list[date]], list[tuple[str, date, str, datetime]]]:
    """Bajo TAMANO_CERROJO. Marca las perdidas una sola vez y devuelve los dias que se pueden sumar, los perdidos por
    (activo, motivo) y los que esperan: (activo, dia, lo que falta, hasta cuando).

    L3b · Un dia sin sus 24 horas sumadas o sin una vela espera y se vuelve a mirar en cada vuelta. La espera acaba a las
    ORDERFLOW_DIA_ESPERA_H del final del dia, medidas con el reloj y no con lo que lleve el proceso (un reinicio no la
    alarga), o antes: en la ultima vuelta que aun tiene su cobertura y sus celdas, o en la primera que ya no encuentra su
    cinta. La cinta vive hoy y ayer: con el archivo al dia, _poda_cinta la tira en la vuelta de las 00:11 UTC de dos dias
    despues, a las 24 h 11 min del final del dia; sin archivar, se queda y manda el ajuste."""
    hasta = (ahora - HORA_MARGEN).date()
    hijas = set(await hijas_diarias(conn, "orderflow_cinta"))
    # Hasta donde llega una espera, aunque su hija ya no este: el primer dia de la captura no tiene marca anterior.
    desde = min(hijas | {hasta - timedelta(days=2) - espera})
    pendientes, esperan = [], []
    perdidos: dict[tuple[str, str], list[date]] = defaultdict(list)
    for fila in await conn.fetch(PENDIENTES_TAMANO_SQL, list(ACTIVOS), desde, hasta):
        activo, inicio = fila["symbol"], fila["ts"]
        dia = inicio.astimezone(UTC).date()
        hija, falta = None, await _falta_para_juzgar(conn, activo, inicio)
        if dia in hijas:
            # Pasada la retencion se borran los minutos de 60 s. Ya no se puede juzgar la escucha.
            if inicio < ahora - retencion:
                LOGGER.error("orderflow_tamano_fuera_retencion symbol=%s dia=%s cobertura_desde=%s",
                             activo, dia, (ahora - retencion).isoformat())
                continue
            hija = await _hija_con_cinta(conn, activo, inicio)
        if hija is not None:
            vence = min(inicio + timedelta(days=1) + espera, inicio + retencion - timedelta(hours=1))
            if not falta:
                pendientes.append((activo, inicio, hija))
                continue
            if ahora < vence:
                esperan.append((activo, dia, falta, vence))
                continue
        await _guarda_tamano(conn, activo, dia, None)
        perdidos[activo, "+".join((["sin_cinta"] if hija is None else []) + ([falta] if falta else []))].append(dia)
    return pendientes, perdidos, esperan


async def suma_tamanos(pool: asyncpg.Pool, own: ServiceOwnership | None, tope: int, ahora: datetime | None = None,
                       avisados: set[tuple[Any, ...]] | None = None) -> list[tuple[str, date, float, int]]:
    """Juzga hasta `tope` pares (activo, dia cerrado) con cinta, sus 24 horas sumadas y velas, el mas reciente primero.
    Lee 24 trozos de una hora, decide con lo leido (juzga_dia) y escribe el histograma y su marca, o solo la marca de
    perdido, en una transaccion corta. `avisados` recuerda entre vueltas que dias se dijo ya que esperan; el final lo
    dice la linea de su juicio o la de perdido. Devuelve (activo, dia, segundos, filas) de los que cuentan."""
    hechas: list[tuple[str, date, float, int]] = []
    avisados = set() if avisados is None else avisados
    s = get_settings()
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            await conn.execute(TAMANO_CERROJO)
            corte = (ahora or await conn.fetchval("SELECT now()")).astimezone(UTC)
            pendientes, perdidos, esperan = await _dias_tamano(
                conn, corte, timedelta(days=s.ORDERFLOW_CELL_RETENTION_DAYS), timedelta(hours=s.ORDERFLOW_DIA_ESPERA_H))
        for (activo, motivo), dias in sorted(perdidos.items()):
            LOGGER.warning("orderflow_tamano_perdido symbol=%s dia=%s hasta=%s n=%d motivo=%s", activo,
                           min(dias).isoformat(), max(dias).isoformat(), len(dias), motivo)
        for activo, dia, falta, vence in esperan:
            if ("tamano_espera", activo, dia) not in avisados:
                avisados.add(("tamano_espera", activo, dia))
                LOGGER.warning("orderflow_tamano_espera symbol=%s dia=%s falta=%s hasta=%s", activo, dia.isoformat(),
                               falta, vence.isoformat())
        caidos: set[str] = set()  # T41-R1 C2: como en suma_ordenes
        for activo, inicio, hija in pendientes[:tope]:
            if activo in caidos:
                continue
            dia = inicio.astimezone(UTC).date()
            t = time.perf_counter()
            try:
                claves = await _tamano_dia(conn, own, activo, inicio, dia, hija, s)
            except ServiceOwnershipLost:
                raise
            except Exception:
                LOGGER.exception("orderflow_tamano_failed symbol=%s dia=%s s=%.1f", activo, dia.isoformat(),
                                 time.perf_counter() - t)
                caidos.add(activo)
                continue
            if claves is not None:
                hechas.append((activo, dia, time.perf_counter() - t, claves))
    return hechas


async def _tamano_dia(conn: asyncpg.Connection, own: ServiceOwnership | None, activo: str, inicio: datetime,
                      dia: date, hija: int, s: Any) -> int | None:
    """Devuelve las claves escritas o None: el dia no cuenta, otra vuelta ya lo marco o sus datos cambiaron."""
    suma: dict[tuple[str, bool, int], list] = defaultdict(lambda: [0, ZERO])
    for h in range(24):
        async with conn.transaction():
            await conn.execute(ORDEN_TIMEOUT)
            for r in await conn.fetch(TAMANO_HORA_SQL, activo, inicio + h * timedelta(hours=1),
                                      timeout=LLAMADA_TIMEOUT_S):
                celda = suma[r["venue"], r["compra"], r["k"]]
                celda[0] += r["n"]
                celda[1] += r["usd"]
    async with fenced_transaction(conn, own):
        await conn.execute(TAMANO_CERROJO)
        if await conn.fetchval("SELECT 1 FROM orderflow_tamano_hecha WHERE symbol=$1 AND dia=$2", activo, dia):
            return None
        filas = await conn.fetch(JUICIO_TAMANO_SQL, activo, inicio, SIMBOLO_POR_NOMBRE.get(activo, activo),
                                 list(VENUES_CELDA))
        # Si la poda retiro la hija durante las 24 lecturas, o alguien reescribio un minuto y le quito la marca a su hora
        # (DESMARCA_SQL), la siguiente vuelta resolvera el dia. Las marcas se miran DESPUES de leer los datos: la
        # reescritura las quita en su misma transaccion, asi que si siguen ahi lo leido es de antes.
        if await _hija_con_cinta(conn, activo, inicio) != hija or await _falta_para_juzgar(conn, activo, inicio):
            LOGGER.warning("orderflow_tamano_dia_cambiado symbol=%s dia=%s", activo, dia.isoformat())
            return None
        cinta: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for (venue, _compra, _k), (_n, usd) in suma.items():
            cinta[venue] += usd
        por, fallan = juzga_dia(filas, cinta, s.ORDERFLOW_DIA_FALTA_TIPO_MAX, s.ORDERFLOW_DIA_FALTA_VENUE_MAX)
        claves = await _guarda_tamano(conn, activo, dia, None if fallan else suma)
    if fallan:
        LOGGER.warning("orderflow_tamano_perdido symbol=%s dia=%s hasta=%s n=1 motivo=volumen falla=%s max_tipo=%s "
                       "max_venue=%s %s", activo, dia.isoformat(), dia.isoformat(), ",".join(fallan),
                       s.ORDERFLOW_DIA_FALTA_TIPO_MAX, s.ORDERFLOW_DIA_FALTA_VENUE_MAX, _texto_falta(por, fallan))
    else:
        LOGGER.info("orderflow_tamano_dia symbol=%s dia=%s cuenta=si %s", activo, dia.isoformat(),
                    _texto_falta(por, fallan))
    return claves


async def recalcula_umbrales(pool: asyncpg.Pool, own: ServiceOwnership | None,
                             ahora: datetime | None = None) -> list[tuple[str, str, str, str, int | None, int]]:
    """T41 PR-2 C4: el umbral de la semana del lunes 00:00Z de `ahora`, por (activo, tipo, nivel), con los 7 dias
    completos de la semana anterior en el histograma (todos los venues del tipo, los dos lados). Con menos de 7, nada.
    Si la semana ya tiene su valor (vigente desde ese lunes), nada. Si sale el escalon del vigente calibrado, no se
    escribe; si no, se cierra el vigente (hasta = el lunes) y se abre el nuevo (desde = el lunes): el de arranque se
    sustituye aunque coincida, para que conste calibrado. Idempotente por semana; cada vuelta lo vuelve a mirar, asi
    que un domingo que se suma tarde o un arranque despues del lunes no pierden la semana.
    Devuelve (activo, tipo, nivel, accion, escalon, dias), accion in nuevo|igual|hecha|pocos_dias|sin_volumen."""
    hoy = (ahora or datetime.now(UTC)).astimezone(UTC).date()
    lunes = hoy - timedelta(days=hoy.weekday())
    desde = datetime(lunes.year, lunes.month, lunes.day, tzinfo=UTC)
    semana = lunes - timedelta(days=DIAS_SEMANA)
    out: list[tuple[str, str, str, str, int | None, int]] = []

    async def suelos(conn: asyncpg.Connection, activo: str) -> dict[tuple[str, str], Decimal]:
        umbrales = {(r["symbol"], r["tipo"]): r["usd"] for r in await conn.fetch(UMBRAL_GRANDE_SQL)}
        return {k: v for k, v in suelos_efectivos(umbrales).items() if k[0] == activo}

    async with pool.acquire() as conn:
        for activo in ACTIVOS:
            async with fenced_transaction(conn, own):
                await conn.execute(UMBRAL_CERROJO)
                antes = await suelos(conn, activo)
                await _umbrales_activo(conn, activo, semana, desde, out)
                if await suelos(conn, activo) != antes:
                    # T41-R1 C1: las horas desde `desde` ya sumadas con el suelo viejo se vuelven a sumar con el nuevo
                    # (la cinta aun las tiene; las que ya no, se quedan como estan)
                    await conn.execute(ORDEN_CERROJO)
                    n = int((await conn.execute(RESUMA_ORDEN_SQL, activo, desde)).split()[-1])
                    LOGGER.warning("orderflow_orden_resuma symbol=%s desde=%s horas=%d", activo, desde.isoformat(), n)
    return out


async def _umbrales_activo(conn: asyncpg.Connection, activo: str, semana: date, desde: datetime,
                           out: list[tuple[str, str, str, str, int | None, int]]) -> None:
    """recalcula_umbrales de un activo, dentro de su transaccion y su cerrojo."""
    dias = int(await conn.fetchval(DIAS_COMPLETOS_SQL, activo, semana))
    if dias < DIAS_SEMANA:
        out.append((activo, "-", "-", "pocos_dias", None, dias))
        return
    por_tipo: dict[str, dict[int, Decimal]] = {"perp": defaultdict(lambda: ZERO),
                                               "spot": defaultdict(lambda: ZERO)}
    for r in await conn.fetch(SEMANA_SQL, activo, semana):
        por_tipo[tipo_venue(r["venue"])][r["escalon"]] += r["usd"]
    for tipo, escalones in por_tipo.items():
        for nivel, fraccion in NIVELES.items():
            k = umbral_de(escalones, fraccion)
            if k is None:
                out.append((activo, tipo, nivel, "sin_volumen", None, dias))
                continue
            vigente = await conn.fetchrow(
                "SELECT escalon, desde, calibrada FROM orderflow_umbral "
                "WHERE symbol=$1 AND tipo=$2 AND nivel=$3 AND hasta IS NULL", activo, tipo, nivel)
            if vigente is not None and vigente["desde"] >= desde:
                out.append((activo, tipo, nivel, "hecha", vigente["escalon"], dias))
                continue
            if vigente is not None and vigente["escalon"] == k and vigente["calibrada"]:
                out.append((activo, tipo, nivel, "igual", k, dias))
                continue
            if vigente is not None:
                await conn.execute("UPDATE orderflow_umbral SET hasta=$4 WHERE symbol=$1 AND tipo=$2 "
                                   "AND nivel=$3 AND hasta IS NULL", activo, tipo, nivel, desde)
            await conn.execute(
                "INSERT INTO orderflow_umbral(symbol, tipo, nivel, usd, escalon, desde, origen, dias, "
                "calibrada) VALUES ($1, $2, $3, $4, $5, $6, 'semanal', $7, true)",
                activo, tipo, nivel, borde_usd(k), k, desde, dias)
            out.append((activo, tipo, nivel, "nuevo", k, dias))


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    LOGGER.info("orderflow_cell_hour_retention_days=%d", settings.ORDERFLOW_CELL_HOUR_RETENTION_DAYS)
    if "ORDERFLOW_TAPE_RETENTION_HOURS" in os.environ:
        LOGGER.warning("orderflow_config_ignorada ORDERFLOW_TAPE_RETENTION_HOURS: la cinta guarda hoy y ayer (UTC) "
                       "enteros y tira anteayer cuando el manifiesto la tiene o a las 72 h (F2 PR 6)")
    if "ORDERFLOW_DIA_COBERTURA_MIN" in os.environ:
        LOGGER.warning("orderflow_config_ignorada ORDERFLOW_DIA_COBERTURA_MIN: un dia cuenta por el volumen que le falta "
                       "(ORDERFLOW_DIA_FALTA_TIPO_MAX, ORDERFLOW_DIA_FALTA_VENUE_MAX) y no por sus segundos (L3b)")
    # T4 B: el guardian comun, ANTES del cerrojo y del pool (un arranque colgado tambien se ve). El 2026-12-04 la unidad
    # siguio «running» 16 h 30 min sin escribir una fila; el guardian propio que nacio de eso es hoy app/guardian.py.
    guardia = Guardian(SERVICIO, vivos={SERVICIO: VIVO_S}, cada=VIGILA_CADA_S, salir=_salir).arranca()
    try:
        await _corre(settings, guardia)
    finally:
        guardia.cierra()


async def _corre(settings: Any, guardia: Guardian) -> None:
    config = carga_config()
    own = await acquire_service_lock(settings, SERVICIO)
    pool = await create_pool(settings, application_name="coinalyze-orderflow", ownership=own)
    inicio = time.time()
    try:
        async with pool.acquire() as conn:
            pasos = {r["symbol"]: Decimal(r["paso"]) for r in await conn.fetch(
                "SELECT symbol, paso::text AS paso FROM orderflow_paso")}
        faltan = set(ACTIVOS) - set(pasos)
        if faltan:
            raise RuntimeError(f"orderflow_paso no tiene paso para {sorted(faltan)}: falta aplicar el esquema")
        alm = Almacen(pasos, config["grandes_usd"], inicio)
        declarados = await declara_parada_anterior(pool, own, inicio)
        heredados = await hereda_minuto(pool, alm)
        LOGGER.info("orderflow_start pasos=%s umbrales=%s parada_anterior_declarada=%d minuto_heredado=%d",
                    {k: str(v) for k, v in pasos.items()}, {k: str(v) for k, v in config["grandes_usd"].items()},
                    declarados, heredados)
    except BaseException:
        await _cierra(pool, own)
        raise
    salud: dict[str, Any] = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int),
                             "escrito": inicio}
    guardia.progreso()  # el arranque contesto la base: VIVO_S cuenta desde aqui, como antes del guardian comun
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    lock_monitor = asyncio.create_task(monitor_service_lock(own), name="service-lock")
    tareas = [
        asyncio.create_task(escritor(pool, own, alm, inicio, salud, guardia), name="escritor"),
        asyncio.create_task(latido(pool, own, alm, salud), name="latido"),
        asyncio.create_task(poda(pool, own, salud), name="poda"),
        *(asyncio.create_task(escucha(v, alm, salud), name=v) for v in MERCADOS),
    ]
    try:
        await wait_for_stop_or_lock_loss(stop, lock_monitor, critical_tasks=tuple(tareas))
        LOGGER.info("orderflow_parada por senal")
    except BaseException:
        # Por que se para, ANTES de limpiar: el 2026-12-04 run() entro en su finally (cerrojo perdido o una tarea
        # critica caida) y la causa nunca llego al journal porque el finally se colgo en Pool.close().
        LOGGER.exception("orderflow_parada")
        raise
    finally:
        # El instante en que se deja de escuchar, ANTES de cancelar nada: la cobertura acaba aqui.
        parando = salud["parando"] = time.time()
        # Un apagado que pasa de su presupuesto sale con 1 (el mismo presupuesto y el mismo codigo que antes).
        guardia.para(APAGA_TAREAS_S + APAGA_VUELCA_S + APAGA_POOL_S + APAGA_CERROJO_S + 2 * VIGILA_CADA_S)
        try:
            for venue in alm.coberturas:
                alm.cierra(venue, alm.hasta(venue, parando))  # un corte sin detectar acaba en su ultimo mensaje
            for tarea in tareas:
                tarea.cancel()
            lock_monitor.cancel()
            await _acota(asyncio.gather(*tareas, lock_monitor, return_exceptions=True), APAGA_TAREAS_S, "tareas")
            # Los minutos CERRADOS se escriben con su cobertura final. El que estaba en curso, con los segundos que de
            # verdad se oyeron y sin cerrar (LG1): lo completa el proceso que arranque en ese mismo minuto o, si arranca
            # despues, lo cierra como esta y lo declara.
            await _acota(vuelca(pool, own, alm, parando, inicio, apagando=True), APAGA_VUELCA_S, "vuelca")
            await _cierra(pool, own)
        finally:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)


async def _acota(aw: Any, segundos: float, que: str) -> bool:
    try:
        await asyncio.wait_for(aw, segundos)
        return True
    except TimeoutError:
        LOGGER.error("orderflow_apagado %s no acabo en %.1f s", que, segundos)
    except Exception:
        LOGGER.exception("orderflow_apagado %s fallo", que)
    return False


async def _cierra(pool: asyncpg.Pool, own: ServiceOwnership) -> None:
    """Pool.close() espera a cada conexion prestada sin limite (17:20:38: «Pool.close() is taking over 60 seconds» y
    16 h 30 min callado): se le da APAGA_POOL_S y despues se terminan; igual la del cerrojo."""
    if not await _acota(pool.close(), APAGA_POOL_S, "pool"):
        pool.terminate()
    if not await _acota(own.close(), APAGA_CERROJO_S, "cerrojo"):
        with contextlib.suppress(Exception):
            own.connection.terminate()


if __name__ == "__main__":
    asyncio.run(run())
