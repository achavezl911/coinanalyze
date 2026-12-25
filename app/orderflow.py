"""OF-1 · EL DATO DEL ORDER-FLOW (campana 140): `python -m app.orderflow`.

Cada operacion de nueve mercados -spot y perpetuos de Binance, Bybit y OKX, Coinbase spot, Bitget USDT y Deribit-
para BTC, ETH y SOL, guardada de cuatro formas:

  orderflow_celda      por minuto (hora de la OPERACION), venue, activo y nivel de precio: volumen del agresor
                       comprador y del vendedor, en base y en USD, y sus conteos. El dato base del footprint.
  orderflow_cinta      cada operacion: hoy y ayer (UTC) enteros; anteayer hasta que el archivo la tenga.
  orderflow_grande     las operaciones de al menos un umbral en USD por activo (config/orderflow.json), 365 dias.
  orderflow_cobertura  por minuto, venue y activo: segundos que la conexion ESTUVO entregando, en la hora de la bolsa de lo
                       que se leyo (Lectura, LR6), operaciones, tardias, fuera de plazo y reconexiones. Un minuto con menos de
                       60 s se declara en data_gap, tambien si se sabe despues de cerrarlo (rebaja_minuto);
                       solo lo rellena scripts/orderflow_repone.py, desde el historico publico del venue, con
                       contraste previo y marca de origen en su fila de data_gap (recovery_metadata.repone).

Es un servicio APARTE de ws_collector y scalp_collector, de los que dependen las senales, DECIDE y el registro de
entradas: si este cae, aquellos no se enteran.

EL NIVEL SE CALCULA CON ARITMETICA DECIMAL EXACTA desde el TEXTO del precio: floor(precio/paso)*paso con Decimal.
En float, 2400.1 / 0.1 da 24000.999999999996 y la operacion cae en el nivel de abajo; medido el 2026-10-17, le pasa
a 400 de los 1000 precios de ETH entre 2400.0 y 2499.9 a paso 0.1, y a 3 de los 1000 de SOL entre 100.00 y 109.99
a paso 0.01 (109.32). Por eso el JSON se lee con parse_float=Decimal: Deribit manda los precios como numero.

UN MINUTO SE ESCRIBE a los ESCRIBE_S de cerrarse y se REESCRIBE (DELETE + INSERT: sustituye, no suma) a los
REESCRIBE_S si llegaron tardias; despues, una tardia solo se cuenta (`fuera`), no entra ni en las celdas ni en la
cinta y su minuto se declara (L73-R). Asi, las celdas de un minuto COMPLETO (60 s cubiertos) son exactamente la agregacion de su cinta. En el
minuto de una parada ordenada tampoco falta nada de lo oido (LG1): el proceso que se va lo escribe con sus segundos de
verdad, sin cerrar, y el que arranca en ese mismo minuto sigue sobre el; sale incompleto y declarado. Si el proceso muere
sin despedirse, la cinta -que va a la base cada segundo- puede guardar operaciones cuyas celdas se perdieron con el.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import random
import signal
import time
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import asyncpg
from websockets.asyncio.client import connect

from app import conexiones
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
from app.escucha import Cola, sondea
from app.guardian import ERRORES_DE_BASE, SALIDA_SIN_PROGRESO, Guardian, base_contesta, vivo_s
from app.logging_setup import configure_logging
from app.orderflow_cobertura import (  # noqa: F401
    AJENOS,
    DESFASE_S,
    ENTERAS,
    VENUES_CUENTA_AJENA,
    XACTO_SQL,
    Cinta,
    Lectura,
    Minuto,
    Op,
    Silencio,
    Tarde,
    _d,
    _entero,
    _escritos,
    _grupos,
    _ms_iso,
    _ts,
    ajena,
    clase_rara,
    de_las_dudosas,
    dice_salto,
    entro,
    es_pong,
    estado,
    hereda_saltos,
    hora_de_vida,
    nivel_de,
    por_piezas,
    senal_de_vida,
    sobran,
)
from app.orderflow_cobertura import Cobertura as Cobertura
from app.orderflow_juicio import (  # noqa: F401
    FALTA_TAMANO_SQL,
    JUICIO_TAMANO_SQL,
    PENDIENTES_TAMANO_SQL,
    Falta,
    _texto_falta,
    borde_usd,
    escalon,
    juzga_dia,
    umbral_de,
)
from app.orderflow_poda import (  # noqa: F401
    HORA_ORIGEN,
    MARCAS_SQL,
    PENDIENTES_MINUTO_SQL,
    PENDIENTES_SQL,
    SIN_MINUTO_SQL,
    SIN_SUMAR_SQL,
    _disco_libre_gb,
    _poda_cinta,
    espera_vuelta,
    horas_archivadas,
)
from app.partitioning import apply_temporal_retention, hijas_diarias, tira_hija  # noqa: F401 (app/orderflow_poda.py)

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
# (espiral), el OOM a 256M la reinicio y Pool.close() la dejo 16 h 30 min callada. Los topes, medidos en el repo: 133 B
# por fila de cinta (Cinta; 517 hasta L73) y ~90 por operacion de un minuto abierto (sus ids y sus celdas); una grande, ~600.
LOTE_FILAS, LOTE_CINTA = 2000, 10_000  # filas por sentencia y transaccion, tambien con atasco; la 2a, si hay tanta cinta y la base va bien (L73)
CINTA_TOPE = 200_000  # ~27 MB, como los 60.000 de antes de L73; lo que no cabe se cuenta y su minuto se declara queue_full
FRENA_DESDE = CINTA_TOPE - 20_000  # L73-R: desde aqui, si la base escribe, los lectores esperan sitio en vez de tirar
# L73-R: una operacion se guarda hasta 130 s despues de empezar su minuto. Con FRENA_S de retraso ya no se espera sitio (sin cinta,
# sus celdas aun salen enteras); con TARDE_S se pierde mas de la mitad de lo que se lee, y vale mas volver a la hora de ahora.
FRENA_S, TARDE_S = 45.0, 100.0
GRANDES_TOPE = 10_000  # ~6 MB; idem (perdidas_grandes)
# El metodo de cada hueco (recovery_metadata.method; lo re-deriva K04): faltan segundos, o el minuto tiene sus 60 y falta cinta.
SIN_COBERTURA, TOPE = "orderflow_sin_cobertura", "orderflow_tope"
MINUTOS_TOPE = 6  # minutos distintos en memoria (lo normal son 3); el mas viejo se tira entero y se declara
OPS_TOPE = 1_300_000  # operaciones en minutos abiertos (~117 MB): si se pasan, lo mismo con los que haya de mas de 3 (L73)
VIVO_S = vivo_s(SERVICIO)  # 180 s sin una escritura confirmada: sale (70) y systemd lo rearranca (app/guardian.py)
ATASCO_S = 1800.0  # salvo con la base contestando y sin dejar escribir: salir tiraria lo retenido y dejaria de escuchar (L73)
RETRASO_MAX_S = 120.0  # sin una vuelta de escritura completa: la vuelta horaria espera (< HORA_MARGEN)
VIGILA_CADA_S = 5.0
SALIDA_VIGIA = SALIDA_SIN_PROGRESO
# El apagado, acotado por pasos; la suma (25 s) cabe en el TimeoutStopSec=30s de la unidad.
APAGA_TAREAS_S = 3.0
APAGA_VUELCA_S = 12.0
APAGA_POOL_S = 8.0
APAGA_CERROJO_S = 2.0
ZERO = Decimal(0)
DESCODIFICA = json.JSONDecoder(parse_float=Decimal).decode  # json.loads lo rehace en cada mensaje: 5 us de 50 (L73)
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
# N1: la misma sentencia le quita tambien la marca de minuto (orderflow_minuto_hecha) a la hora: quien reescribe un
# minuto (vuelca, scripts/orderflow_repone.py) ya la llama bajo HORA_CERROJO.
DESMARCA_SQL = f"""
WITH b AS (SELECT * FROM unnest($1::text[], $2::timestamptz[], $3::text[]) AS b(symbol, ts, venue)),
     m AS (DELETE FROM orderflow_minuto_hecha d USING b
            WHERE d.symbol = b.symbol AND d.ts = date_bin(interval '1 hour', b.ts, {HORA_ORIGEN}))
DELETE FROM orderflow_hora_hecha d USING b
 WHERE d.symbol = b.symbol AND d.venue = b.venue AND d.ts = date_bin(interval '1 hour', b.ts, {HORA_ORIGEN})"""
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
# CAP-6: una marca que ya esta, tal cual (sin filas es perdida) y solo si sigue como se vio: scripts/orderflow_repone.py --ordenes.
CAMBIA_MARCA_ORDEN_SQL = """
UPDATE orderflow_orden_hecha SET hecha = $3, filas = $4::int, perdida = $4::int IS NULL
 WHERE symbol = $1 AND ts = $2 AND hecha = $5 AND filas IS NOT DISTINCT FROM $6::int"""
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
# tableoid identifica la hija leida antes y despues de sumar; sin una fila del activo no hay nada que juzgar.
HIJA_TAMANO_SQL = """
SELECT c.tableoid FROM orderflow_cinta c
 WHERE c.symbol = $1 AND c.ts >= $2::timestamptz AND c.ts < $2::timestamptz + interval '24 hours'
 LIMIT 1"""
VELAS_DIA = 1440
PERDIDOS_TAMANO_SQL = """
INSERT INTO orderflow_tamano_hecha(symbol, dia, filas, perdida) VALUES ($1, $2, NULL, true)
ON CONFLICT (symbol, dia) DO NOTHING"""
# NV-1: minuto a minuto, como SUMA_ORDEN_SQL: la hora de golpe se ordenaba en disco (~14 MB por llamada en 140).
TAMANO_HORA_SQL = f"""
SELECT o.venue, o.compra, CASE WHEN abs(x.x - round(x.x)) > 1e-9 THEN floor(x.x)::int
                               WHEN round(x.x) >= 0 THEN round(x.x)::int
                                    - (o.m * o.m < 2::numeric ^ round(x.x)::int)::int
                               ELSE round(x.x)::int - (o.m * o.m * 2::numeric ^ (-round(x.x))::int < 1)::int END AS k,
       count(*) AS n, sum(o.m) AS usd
  FROM generate_series($2::timestamptz, $2::timestamptz + interval '59 minutes', interval '1 minute') AS g(desde),
       LATERAL (SELECT c.venue, c.compra, sum(c.usd) AS m
          FROM orderflow_cinta c
         WHERE c.symbol = $1 AND c.ts >= g.desde AND c.ts < g.desde + interval '1 minute'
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
            "okx_spot", "spot", "wss://ws.okx.com/ws/v5/public", {a: f"{a}-USDT" for a in ACTIVOS},
            "USDT", "sz en base", "trades side = lado del TAKER",
            suscribir=json.dumps({"op": "subscribe", "args": [
                {"channel": "trades", "instId": f"{a}-USDT"} for a in ACTIVOS]}),
            ping="ping", cada=20,
        ),
        Mercado(
            # ponytail: ctVal fijo, leido de /api/v5/public/instruments el 2026-10-17; si OKX lo cambiara, el
            # volumen de okx_swap saldria multiplicado. Leerlo al arrancar si algun dia se mueve.
            "okx_swap", "perp", "wss://ws.okx.com/ws/v5/public", {a: f"{a}-USDT-SWAP" for a in ACTIVOS},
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
ACTIVO_DE = {v: {inst: a for a, inst in m.instrumentos.items()} for v, m in MERCADOS.items()}


def interpreta(venue: str, raw: str | bytes | dict[str, Any]) -> list[Op]:
    """Un mensaje crudo (o ya leido: por_piezas) -> sus operaciones. Lo que no es una operacion (acks, pongs, la foto de Bitget al
    suscribirse, el last_match de Coinbase) devuelve []."""
    if raw in ("pong", b"pong"):
        return []
    m = MERCADOS[venue]
    msg = DESCODIFICA(raw) if isinstance(raw, str) else raw if isinstance(raw, dict) else DESCODIFICA(raw.decode())
    if not isinstance(msg, dict):
        return []
    activo_de = ACTIVO_DE[venue]
    out: list[Op] = []
    if venue in ("binance_spot", "binance_usdm"):
        if not isinstance(x := msg.get("data"), dict) or x.get("e") != "aggTrade" or x.get("s") not in activo_de:
            suya = x.get("s") if isinstance(x, dict) and x.get("e") == "aggTrade" else None  # CAP-9: None en su canal es ilegible
            return [] if "@aggTrade" not in str(msg.get("stream")) or ajena(suya) else []
        precio, base = _d(x["p"]), _d(x["q"])
        out.append(Op(activo_de[x["s"]], int(x["T"]), precio, base, precio * base, not x["m"], str(x["a"]), x["a"], 1))
    elif venue in ("bybit_spot", "bybit_linear"):
        if not str(msg.get("topic", "")).startswith("publicTrade."):
            return []
        sola = venue == "bybit_spot" and msg["topic"] == "publicTrade.BTCUSDT"  # la unica con cuenta propia (_seguidas)
        for x in msg["data"]:
            if x.get("s") not in activo_de and ajena(x.get("s")):
                continue
            precio, base = _d(x["p"]), _d(x["v"])
            out.append(Op(activo_de[x["s"]], int(x["T"]), precio, base, precio * base, x["S"] == "Buy", str(x["i"]),
                          _entero(x["i"]) if sola else 0, 1 if sola else 0))
    elif venue in ("okx_spot", "okx_swap"):
        if (msg.get("arg") or {}).get("channel") != "trades":
            return []
        for x in msg.get("data") or []:  # la respuesta a la suscripcion lleva el canal y no trae datos
            activo = activo_de.get(x.get("instId"))
            if activo is None and ajena(x.get("instId")):
                continue
            precio = _d(x["px"])
            base = _d(x["sz"]) * m.multiplicador.get(activo, Decimal(1))
            out.append(Op(activo, int(x["ts"]), precio, base, precio * base, x["side"] == "buy", str(x["tradeId"]),
                          _entero(x["tradeId"]), 1 if (n := x.get("count")) == "1" else _entero(n)))
    elif venue == "coinbase_spot":
        # last_match es la ultima operacion ANTERIOR a la suscripcion: no es de esta conexion.
        if msg.get("type") != "match" or msg.get("product_id") not in activo_de and ajena(msg.get("product_id")):
            return []
        precio, base = _d(msg["price"]), _d(msg["size"])
        # side es el lado del MAKER: un maker que vende es un agresor que compra.
        out.append(Op(activo_de[msg["product_id"]], _ms_iso(msg["time"]), precio, base, precio * base,
                      msg["side"] == "sell", str(msg["trade_id"]), msg["trade_id"], 1))
    elif venue == "bitget_usdt":
        # La foto ("snapshot") al suscribirse trae operaciones de ANTES de esta conexion: se ignora.
        if msg.get("action") != "update":
            return []
        activo = activo_de.get(inst := (msg.get("arg") or {}).get("instId"))
        if activo is None and ajena(inst):
            return []
        for x in msg["data"]:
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
            if activo is None and ajena(inst):
                continue
            precio, cantidad = _d(x["price"]), _d(x["amount"])
            if inst in INVERSOS:
                usd, base = cantidad, (cantidad / precio).quantize(BASE_INVERSO)
            else:
                base, usd = cantidad, cantidad * precio
            out.append(Op(activo, int(x["timestamp"]), precio, base, usd, x["direction"] == "buy",
                          str(x["trade_id"]), _entero(x.get("trade_seq")), 1))
    return out


def carga_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    datos = json.loads(path.read_text(encoding="utf-8"))
    umbral = {a: Decimal(str(datos["grandes_usd"][a])) for a in ACTIVOS}
    if any(v <= 0 for v in umbral.values()):
        raise ValueError("config/orderflow.json: un umbral de grandes no es positivo")
    return {"grandes_usd": umbral, "fuente": datos.get("fuente", "")}


# --------------------------------------------------------------------------------------------- almacen
class Almacen(Lectura):
    """Solo los minutos ABIERTOS (hasta REESCRIBE_S tras su cierre) viven en memoria; la cinta, hasta su lote."""

    def __init__(self, pasos: dict[str, Decimal], umbral: dict[str, Decimal], inicio: float) -> None:
        super().__init__(MERCADOS)
        self.pasos = pasos
        self.umbral = umbral
        self.minutos: dict[tuple[str, str, int], Minuto] = {}
        self.cinta = Cinta()
        self.atasco = False  # lo ultimo que fallo al escribir fue la base, y no un dato
        self.grandes: list[tuple[Any, ...]] = []
        self.fuera: dict[tuple[str, str, int], int] = defaultdict(int)
        # El primer minuto con fila de cobertura es el del arranque (sale incompleto y se declara).
        self.primer_minuto = int(inicio) // 60 * 60
        self.proximo_primera = self.primer_minuto
        self.proximo_final = self.primer_minuto
        self.fuera_en: tuple[str, list[Any]] | None = None  # la ultima transaccion que las sumaba, y lo que sumaba
        self.duplicadas = 0
        self.descartadas = 0
        self.perdidas_cinta = 0
        self.perdidas_grandes = 0
        self.perdidos_minutos = 0
        self.perdidos: set[int] = set()  # minutos tirados por MINUTOS_TOPE: se escriben con 0 s y queue_full
        self.cerrados: set[int] = set()  # cierre confirmado que hay que repetir (cambio entretanto); huecos ya declarados
        self.rota: dict[tuple[str, str, int], int] = defaultdict(int)  # cinta/grandes que no cupieron, por minuto

    def reloj(self, ahora: float) -> None:
        """L32-P · el silencio se mide con el reloj de pared. Si retrocede, lo que un activo llevaba callado pasa al reloj
        nuevo: sin esto su ultima operacion quedaba en el futuro, no se le daba por mudo hasta volver a alcanzarla y los
        minutos repetidos salian con 60 s oidos. El que ya estaba mudo lo queda tambien en los del reloj viejo. Los
        tramos de la conexion no se mueven: no se cuenta como oido nada de antes de abrirla.
        LR6: el silencio de una conexion que ya trajo algo con fecha se mide en la hora de la bolsa, que no salta."""
        atras = self.visto - ahora
        if atras > 0:
            for venue, cob in self.coberturas.items():
                if venue in self.suya:
                    continue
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
        clave = (venue, activo)
        ultimo = self.oido.get(clave)
        if ultimo is None or ahora - ultimo > SILENCIO_S:  # si no, tampoco desde la apertura, que es posterior
            desde = self._desde(venue, activo)
            if desde is not None and ahora - desde > SILENCIO_S:
                self.mudos[clave].append((desde, ahora))
        if ultimo is None or ahora > ultimo:
            self.oido[clave] = ahora

    def vive(self, venue: str, activo: str, ahora: float) -> None:
        """El venue sirve `activo` por esta conexion aunque nadie opere (LG1)."""
        self.reloj(ahora)
        self._oye(venue, activo, self.hasta(venue, ahora))

    def cierra(self, venue: str, t: float) -> None:
        """Cierra la conexion de `venue` y apunta el silencio final de cada activo que llevaba mudo y, de los demas, lo que
        va de donde se sabe que se le oyo a donde se cierra (LR6)."""
        cob, t = self.coberturas[venue], self.al_cortar(venue, t)
        if cob.abierta():
            apertura, suyas = cob.tramos[-1][0], self.suya.get(venue, {})
            fin = max(t, apertura)  # type: ignore[type-var]
            for activo in ACTIVOS:
                desde, probado = self._desde(venue, activo), max(apertura, self.hasta(venue, t, activo))  # type: ignore[type-var]
                if desde is not None and fin - desde > SILENCIO_S:
                    self.mudos[(venue, activo)].append((desde, fin))
                    probado = min(desde, probado)
                elif probado < fin:
                    self.mudos[(venue, activo)].append((probado, fin))
                if activo in suyas:
                    self.antes[venue, activo] = (probado, suyas[activo][1])
        cob.cierra(t)
        self.retro.pop(venue, None)

    def mudos_de(self, venue: str, activo: str, ahora: float) -> list[tuple[float, float]]:
        mudos = [*self.mudos.get((venue, activo), ()), *self.saltos(venue, activo)]
        desde, ahora = self._desde(venue, activo), self.hasta(venue, ahora)
        if desde is not None and ahora - desde > SILENCIO_S:
            mudos.append((desde, ahora))
        return mudos

    def segundos(self, venue: str, activo: str, minuto: int, ahora: float) -> int:
        # LG1: la conexion abierta cuenta hasta lo ultimo que se leyo. Con un corte sin detectar, la primera escritura del minuto
        # ya sale corta, y si la conexion solo estaba quieta la definitiva, un minuto despues, lo da entero.
        seg = self.coberturas[venue].segundos(minuto, self.hasta(venue, ahora, activo), self.mudos_de(venue, activo, ahora),
                                              self.puentes.get((venue, activo), ()))
        antes = self.heredado.get((venue, activo, minuto), (0, 0))[0]
        return 60 if antes == 60 else min(59, antes + seg) if antes else seg  # entre los dos hubo un hueco: nunca 60

    def anade(self, venue: str, ops: list[Op], ahora: float, hora: float | None = None) -> None:
        """`hora`: la de la bolsa de lo ultimo que trae el mensaje (lee), que es cuando se oyo; sin ella, `ahora`."""
        self.reloj(ahora)
        for activo in {op.activo for op in ops}:
            if activo in ACTIVOS:
                self._oye(venue, activo, ahora if hora is None else hora)
        for op in ops:
            if not op.usd.is_finite() or op.precio <= 0 or op.base <= 0 or op.usd <= 0:
                self.descartadas += 1
                if op.usd != 0:  # a precio o cantidad 0 no falta volumen (CAP-9)
                    self.calla(venue, (op.activo,), op.ts_ms / 1000, ahora)
                continue
            minuto = op.ts_ms // 60_000 * 60
            if minuto > ahora + FUTURO_MAX_S or minuto < ahora - 86_400:
                self.descartadas += 1
                self.calla(venue, (op.activo,), 0.0, ahora)
                continue
            clave = (venue, op.activo, minuto)
            if minuto < self.primer_minuto:
                self.descartadas += 1  # es de antes de este proceso: su minuto lo declara el arranque
                continue
            if minuto < self.proximo_final or ahora >= minuto + 60 + REESCRIBE_S or minuto in self.perdidos:
                # Su minuto ya se cerro: no entra en las celdas ni en la cinta; se cuenta y, al volcar, se declara (L73-R).
                if self.se_tiene(venue, op):  # el minuto sigue en memoria y ya la tiene: repetida, no falta
                    self.duplicadas += 1
                    continue
                self.fuera[clave] += 1
                if minuto >= self.proximo_final and minuto not in self.perdidos:
                    self.fuera_de_plazo(venue, op, minuto)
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
            if len(self.cinta) < CINTA_TOPE:
                self.cinta.encola(op.ts_ms, venue, op)
            else:
                self.perdidas_cinta += 1
                self.rota[clave] += 1
            if op.usd >= self.umbral[op.activo]:
                if len(self.grandes) < GRANDES_TOPE:
                    self.grandes.append((EPOCH + timedelta(milliseconds=op.ts_ms), venue, op.activo, op.precio, op.base,
                                         op.usd, op.compra, op.id, self.umbral[op.activo]))
                else:
                    self.perdidas_grandes += 1
                    self.rota[clave] += 1

    def recorta(self) -> None:
        """MINUTOS_TOPE y OPS_TOPE: con la base caida ningun minuto se cierra y se acumulan. Los mas viejos se tiran enteros
        (celdas e ids) y quedan en `perdidos`: se escriben con 0 segundos y data_gap queue_full. No se rellenan."""
        tirados = sobran(self, MINUTOS_TOPE, OPS_TOPE)
        for clave in [k for k in self.minutos if k[2] in tirados]:
            del self.minutos[clave]
            self.perdidos_minutos += 1
        self.perdidos |= tirados
        self.cerrados -= tirados


# --------------------------------------------------------------------------------------------- escritura


async def declara_hueco(conn: asyncpg.Connection, venue: str, activo: str, desde: int, hasta: int,
                        evidencia: str, motivo: str, metodo: str = SIN_COBERTURA) -> None:
    """[desde, hasta) en segundos de epoch, alineado a minuto. Un hueco contiguo al anterior del mismo tipo lo
    alarga en vez de abrir otra fila: un venue caido un dia es UNA fila por activo, no 1440."""
    await DG.declara_hueco(conn, "orderflow", venue, MERCADOS[venue].mercado, activo, evidencia, _ts(desde),
                           _ts(hasta), motivo[:500], metodo)


async def escribe_minutos(conn: asyncpg.Connection, alm: Almacen, minutos: list[int], ahora: float,
                          final: bool, inicio: float, parcial: bool = False) -> list[tuple[str, str, int, int]]:
    """Celdas (DELETE + INSERT) y cobertura (upsert) de cada (venue, activo) en esos minutos. Devuelve los que
    hay que declarar como huecos: (venue, activo, minuto, segundos). Cada sentencia lleva como mucho LOTE_FILAS
    filas; el llamante pone la transaccion (un grupo de minutos enteros: cada minuto, con sus celdas y su cobertura).
    Un minuto tirado por MINUTOS_TOPE sale con 0 segundos, sin celdas y declarado queue_full; uno al que le falto
    cinta o grandes por su tope conserva sus celdas y se declara queue_full (Lectura.motivo_rotas); con sus 60 s, el metodo es TOPE.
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
                if final:
                    alm.cierre[venue, activo, minuto] = seg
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
                    llenos.append((venue, activo, minuto, "el minuto no cupo en la memoria (MINUTOS_TOPE)", SIN_COBERTURA))
                    continue
                if final and seg < 60:
                    huecos.append((venue, activo, minuto, seg))
                rotas = alm.rota.get((venue, activo, minuto), 0)
                if (final or parcial) and rotas:
                    llenos.append((venue, activo, minuto, alm.motivo_rotas(venue, activo, minuto, seg, rotas, ahora),
                                   TOPE if seg == 60 else SIN_COBERTURA))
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
        await declara_hueco(conn, venue, activo, minuto, minuto + 60, evidencia, alm.motivo(venue, activo, minuto, seg))
    for venue, activo, minuto, motivo, metodo in llenos:
        await declara_hueco(conn, venue, activo, minuto, minuto + 60, "queue_full", f"orderflow: {motivo}", metodo)
    return huecos


REBAJA_SQL = """
UPDATE orderflow_cobertura c SET segundos = $5, escrito = now()
 WHERE symbol = $1 AND ts = $2 AND venue = $3 AND definitivo AND segundos = $4 AND segundos > $5
   AND NOT (segundos = 60 AND EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'orderflow' AND g.exchange = $3
                      AND g.symbol = $1 AND g.start_ts <= $2 AND g.end_ts > $2 AND g.evidence_type <> 'queue_full'))
RETURNING true"""


async def rebaja_minuto(conn: asyncpg.Connection, venue: str, activo: str, minuto: int, antes: int, segundos: int,
                        evidencia: str, motivo: str) -> bool:
    """LR6: un minuto ya cerrado del que se supo despues que se oyo menos: bajan sus segundos y se declara su hueco. Nunca al
    reves, y solo si sigue con los `antes` que se le escribieron. Con 60 s y un hueco que no es de cinta (queue_full) no se toca: se
    repuso desde el historico, que la tiene (L73-R). El que perdio cinta tambien baja (LR6-N3): su hueco deja de afirmar los 60 s."""
    if not await conn.fetchval(REBAJA_SQL, activo, _ts(minuto), venue, antes, segundos):
        return False
    await declara_hueco(conn, venue, activo, minuto, minuto + 60, evidencia, motivo)
    await DG.tope_a_cobertura(conn, venue, activo, _ts(minuto))
    return True


SIN_FILA_SQL = """
INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)
SELECT $2,$3,$1,$4,$5,true
 WHERE NOT EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'orderflow' AND g.exchange = $3 AND g.symbol = $1
                      AND g.start_ts <= $2 AND g.end_ts > $2 AND g.evidence_type <> 'queue_full')
ON CONFLICT DO NOTHING RETURNING true"""


async def declara_sin_fila(conn: asyncpg.Connection, venue: str, activo: str, minuto: int, operaciones: int, segundos: int,
                           evidencia: str, motivo: str) -> bool:
    """CIN-1: un minuto corto sin fila ni hueco: los que habria dejado un corte. Si entre tanto tiene cualquiera de los dos, no se toca."""
    if not await conn.fetchval(SIN_FILA_SQL, activo, _ts(minuto), venue, segundos, operaciones):
        return False
    await declara_hueco(conn, venue, activo, minuto, minuto + 60, evidencia, motivo)
    return True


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
    nada = not (primeras or finales or alm.cinta or alm.grandes or any(k[2] < alm.proximo_final for k in alm.fuera))
    try:
        if nada:
            async with _conexion(pool) as conn:
                await conn.fetchval("SELECT 1")
        tramos, nuevos = alm.por_decir()  # antes de los cierres: el minuto que sigue al salto alarga la fila que ya lo dice
        if tramos:
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                for v, a, m, hasta in tramos:
                    await dice_salto(conn, alm, v, a, m, hasta, ahora)
        alm.dichos |= nuevos
        for grupo, final in [*((g, True) for g in _grupos(alm, finales, len(ACTIVOS), LOTE_FILAS)),
                             *((g, False) for g in _grupos(alm, solo_primera, len(ACTIVOS), LOTE_FILAS))]:
            if final and grupo[0] > alm.proximo_final:
                continue  # el grupo anterior se quedo en un minuto que cambio: los cierres van en orden
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await escribe_minutos(conn, alm, grupo, ahora, final=final, inicio=inicio)
            _escritos(alm, grupo, final)
        if menos := alm.bajan(ahora, inicio, apagando):
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                for (v, a, m), como in menos.items():
                    await rebaja_minuto(conn, v, a, m, *como)
            alm.bajados(menos)
        await _lotes(pool, own, alm.grandes, GRANDES_SQL, reintenta_ambiguo=True)
        await _lotes(pool, own, alm.cinta, CINTA_SQL, reintenta_ambiguo=False)
        # L73-R: la que llega con su minuto ya cerrado no esta ni en sus celdas ni en su cinta: el minuto no esta entero. Las de uno
        # por cerrar esperan a que se cierre: su cierre le volveria a poner los segundos.
        while trozo := alm.fuera_en[1] if alm.fuera_en else [x for x in alm.fuera.items() if apagando or x[0][2] < alm.proximo_final][:LOTE_FILAS]:
            async with _conexion(pool) as conn:  # CAP-9: lo que se mando y se quedo sin respuesta se repite igual, y solo si no entro
                if not (alm.fuera_en and await entro(conn, alm.fuera_en[0])):
                    async with fenced_transaction(conn, own):
                        await conn.executemany("UPDATE orderflow_cobertura SET fuera=fuera+$4 WHERE symbol=$2 AND ts=$3 AND venue=$1",
                                               [(v, a, _ts(m), n) for (v, a, m), n in trozo])
                        for (v, a, m), n in trozo:
                            await rebaja_minuto(conn, v, a, m, 60, 59, "collector_outage" if m < inicio else "disconnect",
                                                f"orderflow: {n} operaciones llegaron con su minuto ya cerrado y no estan en el")
                        alm.fuera_en = (await conn.fetchval(XACTO_SQL), trozo)
            alm.fuera_en = None
            for clave, n in trozo:
                if alm.firmes.get(clave) == 60:
                    alm.firmes[clave] = 59
                alm.fuera[clave] -= n
                if alm.fuera[clave] <= 0:
                    del alm.fuera[clave]
        en_curso = int(ahora) // 60 * 60
        if apagando and en_curso >= alm.proximo_final:  # si el reloj retrocedio, ese minuto ya esta cerrado
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await escribe_minutos(conn, alm, [en_curso], ahora, final=False, inicio=inicio, parcial=True)
        if dudosas := {k: n for k, n in alm.cinta.dudosas.items() if apagando or k[2] < alm.proximo_final}:
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                for v, a, m, motivo, entero in await de_las_dudosas(conn, dudosas):
                    await declara_hueco(conn, v, a, m, m + 60, "queue_full", motivo, TOPE if entero else SIN_COBERTURA)
            for k in dudosas:
                del alm.cinta.dudosas[k]
    except ServiceOwnershipLost:
        raise
    except Exception as exc:
        alm.atasco = isinstance(exc, (*ERRORES_DE_BASE, TimeoutError))
        alm.cinta.fallo = alm.cinta.parada = True
        LOGGER.exception("orderflow_flush_failed cinta=%d grandes=%d minutos=%d", len(alm.cinta), len(alm.grandes),
                         len(alm.minutos))
        return False
    return True


GRANDES_SQL = """INSERT INTO orderflow_grande(ts,venue,symbol,precio,base,usd,compra,id,umbral_usd)
   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],
                        $5::numeric[],$6::numeric[],$7::bool[],$8::text[],$9::numeric[])
   ON CONFLICT DO NOTHING"""
# L73: cada fila es UN texto (Cinta) y la parte el servidor. El id, el ultimo, puede traer lo que sea, tambien el separador.
CINTA_SQL = """INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id)
   SELECT timestamptz 'epoch' + f[1]::bigint * interval '1 millisecond', f[2], f[3], f[4]::numeric, f[5]::numeric,
          f[6]::numeric, f[7]::bool, array_to_string(f[8:], E'\\x1f')
     FROM (SELECT string_to_array(l, E'\\x1f') AS f FROM unnest($1::text[]) AS l OFFSET 0) x"""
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


async def pon_grandes(conn: asyncpg.Connection, activo: str, minuto: datetime, venue: str, grandes: list[tuple]) -> None:
    """CIN-1: solo las grandes que le faltan a un minuto con sus celdas enteras. Su hora se vuelve a sumar: orderflow_minuto las cuenta."""
    await conn.execute(DESMARCA_SQL, [activo], [minuto], [venue])
    await conn.execute(GRANDES_SQL, *map(list, zip(*grandes, strict=True)))


async def cambia_marca_orden(conn: asyncpg.Connection, activo: str, hora: datetime, hecha: datetime, filas: int | None, *vista: Any) -> bool:
    """CAP-6: la marca de esa hora, si sigue siendo la `vista` (hecha, filas). Sin `filas`, perdida."""
    return await conn.execute(CAMBIA_MARCA_ORDEN_SQL, activo, hora, hecha, filas, *vista) == "UPDATE 1"


async def pon_ordenes(conn: asyncpg.Connection, activo: str, minuto: datetime, venue: str, ordenes: str) -> None:
    """CIN-1: las ordenes de UN minuto, las de `ordenes` (JSON) por las que haya; sin precio_medio, la division de SUMA_ORDEN_SQL."""
    await conn.execute("DELETE FROM orderflow_orden WHERE symbol=$1 AND venue=$2 AND ts >= $3 AND ts < $3 + interval '1 minute'",
                       activo, venue, minuto)
    await conn.execute("""INSERT INTO orderflow_orden(ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo, suelo_usd)
        SELECT ts, venue, symbol, compra, tipo, usd, base, trozos, coalesce(precio_medio, usd / base), ts_ultimo, suelo_usd
          FROM json_populate_recordset(NULL::orderflow_orden, $1::json)""", ordenes)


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
    de las repuestas, y fuera las grandes que anadio la corrida. De la cobertura solo lo que la reposicion cambia, y `escrito`
    es la hora de deshacer, que es lo que mira el archivo del nodo (OPE1-N8). Devuelve cuantas grandes ha quitado."""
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
    nuevos = [i for i, x in enumerate(minutos) if not x["cobertura"]]
    await conn.execute("""
        DELETE FROM orderflow_cobertura c USING unnest($1::text[], $2::timestamptz[]) AS m(symbol, ts)
         WHERE c.symbol = m.symbol AND c.ts = m.ts AND c.venue = $3""",
                       [activos[i] for i in nuevos], [ts[i] for i in nuevos], venue)
    # Un minuto que antes no tenia fila no tiene donde decir que se deshizo: si en su hora no vuelve otro, lo dice la ultima, sea de quien sea.
    await conn.execute("""
        WITH v AS (SELECT symbol, ts, venue, segundos, operaciones, definitivo FROM json_populate_recordset(NULL::orderflow_cobertura, $1::json)),
             u AS (SELECT * FROM v UNION ALL (
                   SELECT DISTINCT ON (h) o.symbol, o.ts, o.venue, o.segundos, o.operaciones, o.definitivo
                     FROM (SELECT DISTINCT date_trunc('hour', t, 'UTC') AS h FROM unnest($2::timestamptz[]) t) n
                     JOIN orderflow_cobertura o ON o.ts >= h AND o.ts < h + interval '1 hour'
                    WHERE NOT EXISTS (SELECT 1 FROM v WHERE v.ts >= h AND v.ts < h + interval '1 hour')
                    ORDER BY h, o.ts DESC, o.symbol, o.venue))
        UPDATE orderflow_cobertura c SET segundos = u.segundos, operaciones = u.operaciones, definitivo = u.definitivo, escrito = now()
          FROM u WHERE c.symbol = u.symbol AND c.ts = u.ts AND c.venue = u.venue""",
                       f"[{','.join(x['cobertura'] for x in minutos if x['cobertura'])}]", [ts[i] for i in nuevos])
    quitadas = await conn.execute("""
        DELETE FROM orderflow_grande g USING unnest($1::text[], $2::text[]) AS m(symbol, id)
         WHERE g.venue = $3 AND g.symbol = m.symbol AND g.id = m.id""",
                       [a for a, _ in grandes], [i for _, i in grandes], venue)
    return int(quitadas.split()[-1])


PODADO_MINUTO_SQL = """
INSERT INTO orderflow_minuto(ts, venue, symbol, compra_base, venta_base, compra_usd, venta_usd, compras, ventas,
                             compra_grande_usd, venta_grande_usd, compras_grandes, ventas_grandes, umbral_grande_usd)
SELECT $2, $3, $1, $4, $5, $6, $7, $8, $9, coalesce(sum(usd) FILTER (WHERE compra), 0), coalesce(sum(usd) FILTER (WHERE NOT compra), 0),
       count(*) FILTER (WHERE compra), count(*) FILTER (WHERE NOT compra), max(umbral_usd)
  FROM orderflow_grande WHERE symbol = $1 AND venue = $3 AND ts >= $2 AND ts < $2::timestamptz + interval '1 minute'"""
PODADO_HORA_SQL = """
INSERT INTO orderflow_celda_hora AS c (ts, venue, symbol, nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas)
SELECT h.ts, h.venue, h.symbol, x.* FROM orderflow_hora_hecha h, unnest($4::numeric[], $5::numeric[], $6::numeric[], $7::numeric[], $8::numeric[],
                                                                        $9::bigint[], $10::bigint[]) AS x
 WHERE h.symbol = $1 AND h.ts = date_trunc('hour', $2::timestamptz, 'UTC') AND h.venue = $3
ON CONFLICT (symbol, ts, venue, nivel) DO UPDATE SET
  compra_base = c.compra_base + EXCLUDED.compra_base, venta_base = c.venta_base + EXCLUDED.venta_base,
  compra_usd = c.compra_usd + EXCLUDED.compra_usd, venta_usd = c.venta_usd + EXCLUDED.venta_usd,
  compras = c.compras + EXCLUDED.compras, ventas = c.ventas + EXCLUDED.ventas"""
PODADO_MARCA_SQL = """
UPDATE orderflow_hora_hecha h SET hecha = now(), lo = r.lo, hi = r.hi
  FROM (SELECT min(nivel) AS lo, max(nivel) AS hi FROM orderflow_celda_hora
         WHERE symbol = $1 AND ts = date_trunc('hour', $2::timestamptz, 'UTC') AND venue = $3) r
 WHERE h.symbol = $1 AND h.ts = date_trunc('hour', $2::timestamptz, 'UTC') AND h.venue = $3"""
PODADO_FILAS_SQL = """
UPDATE orderflow_minuto_hecha h SET hecha = coalesce($3, now()), filas = (
         SELECT count(*) FROM orderflow_minuto m WHERE m.symbol = $1 AND m.ts >= h.ts AND m.ts < h.ts + interval '1 hour')
 WHERE h.symbol = $1 AND h.ts = date_trunc('hour', $2::timestamptz, 'UTC')"""
PODADO_FUERA_SQL = """DELETE FROM orderflow_minuto m USING unnest($1::text[], $2::timestamptz[]) AS b(symbol, ts)
 WHERE m.symbol = b.symbol AND m.ts = b.ts AND m.venue = $3"""
PODADO_FUERA_HORA_SQL = """DELETE FROM orderflow_celda_hora c USING unnest($1::text[], $2::timestamptz[]) AS b(symbol, ts)
 WHERE c.symbol = b.symbol AND c.ts = date_trunc('hour', b.ts, 'UTC') AND c.venue = $3"""


async def repone_podado(conn: asyncpg.Connection, activo: str, minuto: datetime, venue: str, total: list[Any], operaciones: int,
                        grandes: list[tuple], faltaban: dict[Decimal, list], celdas: dict[Decimal, list] | None) -> None:
    """repone_minuto en una hora podada (app/orderflow_poda.py), bajo HORA_CERROJO y PODA_CELDA_CERROJO. En vez de quitar la marca pone aqui lo
    que saldria de volver a sumar: el `total` del minuto y, en la hora de su venue, `faltaban` (nivel -> los seis valores que la fuente tiene de
    mas). `celdas`: las del minuto, solo si aun las tenia; si no, orderflow_celda no se toca."""
    if celdas is not None:
        await conn.execute(REPONE_BORRA_SQL, activo, minuto, venue)
        await conn.execute(REPONE_CELDAS_SQL, *map(list, zip(*[(minuto, venue, activo, n, *c) for n, c in celdas.items()], strict=True)))
    if grandes:
        await conn.execute(GRANDES_SQL, *map(list, zip(*grandes, strict=True)))
    await conn.execute(PODADO_FUERA_SQL, [activo], [minuto], venue)
    if total[4] + total[5]:
        await conn.execute(PODADO_MINUTO_SQL, activo, minuto, venue, *total)
    await conn.execute(PODADO_FILAS_SQL, activo, minuto, None)
    if faltaban:
        await conn.execute(PODADO_HORA_SQL, activo, minuto, venue, *map(list, zip(*[(n, *c) for n, c in faltaban.items()], strict=True)))
        await conn.execute(PODADO_MARCA_SQL, activo, minuto, venue)
    await conn.execute(REPONE_COBERTURA_SQL, minuto, venue, activo, operaciones)


async def _devuelve_marcas(conn: asyncpg.Connection, hora: str, minuto: str) -> None:
    await conn.execute("INSERT INTO orderflow_hora_hecha SELECT * FROM json_populate_recordset(NULL::orderflow_hora_hecha, $1::json)", hora)
    await conn.execute("INSERT INTO orderflow_minuto_hecha SELECT * FROM json_populate_recordset(NULL::orderflow_minuto_hecha, $1::json)", minuto)


async def deshace_podados(conn: asyncpg.Connection, venue: str, minutos: list[dict]) -> None:
    """Lo de `repone_podado` como estaba en la copia, detras de deshace_minutos, que devuelve lo demas y le quita la marca a la hora: el total del
    minuto, la hora de su venue, las dos marcas y, si la poda se llevo ya la fila de 60 s, la de cobertura."""
    def filas(cuales: Iterable[str | None]) -> str:
        return f"[{','.join(sorted({x for x in cuales if x}))}]"

    activos, ts, suyos = [x["activo"] for x in minutos], [datetime.fromisoformat(x["ts"]) for x in minutos], [x["podado"] for x in minutos]
    await conn.execute(PODADO_FUERA_SQL, activos, ts, venue)
    await conn.execute("INSERT INTO orderflow_minuto SELECT * FROM json_populate_recordset(NULL::orderflow_minuto, $1::json)",
                       filas(x["total"] for x in suyos))
    await conn.execute(PODADO_FUERA_HORA_SQL, activos, ts, venue)
    for celdas in sorted({x["celdas_hora"] for x in suyos}):
        await conn.execute("INSERT INTO orderflow_celda_hora SELECT * FROM json_populate_recordset(NULL::orderflow_celda_hora, $1::json)", celdas)
    await _devuelve_marcas(conn, filas(x["marca_hora"] for x in suyos), filas(x["marca_minuto"] for x in suyos))
    for activo, m, x in zip(activos, ts, suyos, strict=True):       # otra corrida pudo cambiar la cuenta de la hora en otro venue
        if x["marca_minuto"]:
            await conn.execute(PODADO_FILAS_SQL, activo, m, datetime.fromisoformat(json.loads(x["marca_minuto"])["hecha"]))
    await conn.execute("""INSERT INTO orderflow_cobertura SELECT * FROM json_populate_recordset(NULL::orderflow_cobertura, $1::json)
                          ON CONFLICT DO NOTHING""", filas(x["cobertura"] for x in minutos))


async def deshace_rebaja(conn: asyncpg.Connection, venue: str, dia: datetime, minutos: list[dict]) -> int:
    """deshace_minutos de una rebaja, que solo cambio la cobertura: su hora sigue sumada, y sus dos marcas se quedan como estan. Sin ellas, los
    totales de una hora podada no los leeria nadie, y no se pueden volver a sumar."""
    marcas = await conn.fetchrow(MARCAS_SQL, [x["activo"] for x in minutos], [datetime.fromisoformat(x["ts"]) for x in minutos], venue)
    n = await deshace_minutos(conn, venue, dia, minutos, [])
    await _devuelve_marcas(conn, marcas["hora"], marcas["minuto"])
    return n


async def _lotes(pool: asyncpg.Pool, own: ServiceOwnership | None, cola: Cinta | list[tuple[Any, ...]], sql: str, *,
                 reintenta_ambiguo: bool) -> None:
    """Saca `cola` por delante en lotes de LOTE_FILAS, cada uno en su transaccion; un lote sale de la cola cuando la
    base lo confirma. Se escribe lo que habia al empezar, no lo que siga llegando: en plena rafaga no acabaria nunca y ningun
    minuto se cerraria (L73-R). Si lo que falla es el COMMIT (la sentencia ya paso: conexion cortada al confirmar), no se sabe
    si entro: la cinta no tiene clave con la que descartar el duplicado, asi que ese lote NO se reintenta y sus minutos se
    declaran (de_las_dudosas, L73-R); las grandes (ON CONFLICT DO NOTHING) si."""
    quedan = len(cola)
    while cola and quedan > 0:
        lote = cola[:LOTE_CINTA if isinstance(cola, Cinta) and not cola.fallo and len(cola) >= LOTE_CINTA else LOTE_FILAS]
        quedan -= len(lote)
        pasada = False
        try:
            async with _conexion(pool) as conn, fenced_transaction(conn, own):
                await conn.execute(sql, *([lote] if isinstance(cola, Cinta) else map(list, zip(*lote, strict=True))))
                pasada = True
        except ServiceOwnershipLost:
            raise
        except asyncio.CancelledError:  # L73: la parada corto al escritor con el COMMIT ya mandado; volver a mandarlo repetia el lote
            if pasada and not reintenta_ambiguo:
                cola.duda(lote)  # type: ignore[union-attr]
                del cola[:len(lote)]
            raise
        except Exception:
            if not pasada or reintenta_ambiguo:
                raise
            cola.fallo = True  # type: ignore[union-attr]  # solo la cinta llega aqui
            cola.duda(lote)  # type: ignore[union-attr]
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
async def _pinga(ws: Any, texto: str, cada: float, enviados: deque[float]) -> None:
    tic = asyncio.get_running_loop().time
    va = time.time() - tic()
    with contextlib.suppress(Exception):  # si la conexion muere, la cierra el bucle de lectura, no este
        while True:
            await asyncio.sleep(cada)
            iba, va = va, time.time() - tic()
            enviados.append(va + tic() if abs(va - iba) < DESFASE_S else 0.0)  # si el reloj salto, ese ping no fecha nada
            await ws.send(texto)


async def escucha(venue: str, alm: Almacen, salud: dict[str, Any]) -> None:
    """Una conexion por venue con sus tres activos. Reconecta con espera exponencial y jitter. La cobertura
    empieza con el primer mensaje tras suscribirse y termina en la hora DE LA BOLSA de lo ultimo que se leyo antes de cerrarse
    la conexion (LR6: leyendo con retraso, lo que el corte deja en el socket no se ha oido), o -si
    se queda muda SILENCIO_S- en la ultima operacion recibida: una conexion abierta que no entrega no cubre nada.
    Donde el venue tiene canal `vida`, su aviso de un activo vale como oirlo (LG1), salvo que diga que la ultima operacion
    fue a otro precio que la ultima que llego aqui: entonces hay operaciones que no estan llegando, y eso es estar mudo.
    L73-R: leer con retraso no la corta, salvo que pase de TARDE_S mas que al abrir: casi nada de lo que queda por leer cabria."""
    m = MERCADOS[venue]
    con_vida = m.vida is not None
    intento = 0
    while True:
        conectado = time.time()
        ultimo = leido = conectado  # lo ultimo que trajo una operacion o un aviso, y de ello, lo ultimo que adelanto la lectura
        try:
            async with connect(m.url, open_timeout=30, close_timeout=5, ping_interval=20, ping_timeout=None,
                               max_size=4_000_000, max_queue=1024) as ws:  # sin plazo: sondea (L73-R)
                for peticion in (m.suscribir, m.vida):
                    if peticion:
                        await ws.send(peticion)
                precios: dict[str, Decimal] = {}  # activo -> el de su ultima operacion en esta conexion
                suscrito, pings = time.time(), deque()  # y los pings que aun no se han contestado
                pinger = asyncio.create_task(_pinga(ws, m.ping, m.cada, pings)) if m.ping else None
                nueva, sonda, al_dia = True, None, float("inf")  # al_dia: lo menos que ha tardado algo en leerse
                LOGGER.info("orderflow_connected venue=%s", venue)
                cola = Cola(ws)
                try:
                    while True:
                        try:
                            raw, sonda = await cola.recibe(5), None
                        except TimeoutError:
                            raw, sonda = None, await sondea(ws, sonda)
                        ahora = time.time()
                        if ahora < ultimo:  # el reloj retrocedio: lo que lleva callada se cuenta en el nuevo
                            ultimo = ahora
                        if raw is not None:
                            if nueva:
                                nueva = False
                                alm.abre(venue, ahora, suscrito)
                            ops: list[Op] = []
                            try:
                                if con_vida and (vida := senal_de_vida(m, raw)):
                                    if precios.get(vida[0], vida[1]) == vida[1]:
                                        ultimo = ahora
                                        if (hora := hora_de_vida(raw)) and alm.avisa(venue, hora, ahora):
                                            leido = ahora
                                        alm.vive(venue, vida[0], ahora)
                                else:
                                    ops = interpreta(venue, raw)
                                    if not ops and (es_pong(raw) or alm.raro(venue, clase_rara(raw))) and pings:
                                        alm.pong(venue, pings.popleft() - leido)
                            except Exception as exc:  # noqa: BLE001
                                salud["mal_formados"][venue] += 1
                                alm.raro(venue, f"mal formado {type(exc).__name__}")
                                ops, malas = por_piezas(interpreta, venue, raw, ACTIVO_DE[venue])  # CAP-9: las demas del lote si valen
                                for activos, hora in malas:
                                    alm.calla(venue, activos, hora, ahora)
                            if ops:
                                ultimo = leido = ahora
                                if con_vida:  # un mensaje de operaciones es de un solo activo
                                    op = ops[-1]
                                    precios[op.activo] = op.precio
                                alm.anade(venue, ops, ahora, alm.lee(venue, ops, ahora))
                                salud["ultimo"][venue] = ahora
                                tarde = ahora - ops[-1].ts_ms / 1000
                                al_dia = min(al_dia, tarde)
                                if tarde - al_dia > TARDE_S:
                                    ws.transport.abort()
                                    raise Tarde
                                if len(alm.cinta) >= FRENA_DESDE and tarde - al_dia < FRENA_S:  # esperar no es silencio del venue
                                    ultimo += await alm.cinta.espera_sitio(FRENA_DESDE, FRENA_S)
                        if ahora - ultimo > SILENCIO_S:
                            raise Silencio(f"{venue} sin una operacion en {SILENCIO_S:.0f} s")
                finally:
                    if pinger is not None:
                        pinger.cancel()
        except asyncio.CancelledError:
            alm.cierra(venue, time.time())
            raise
        except Silencio as exc:
            alm.cierra(venue, ultimo)
            LOGGER.warning("orderflow_silencio venue=%s %s", venue, exc)
        except Exception as exc:  # noqa: BLE001
            alm.cierra(venue, time.time())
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
        else:
            guardia.intento(alm.atasco and await base_contesta(pool, "orderflow_flush"), True)


def _salir(codigo: int) -> None:
    os._exit(codigo)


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
        while salud and time.time() - salud["escrito"] > RETRASO_MAX_S:  # L73: sumaria horas a las que aun les falta cinta
            await asyncio.sleep(5)
        await vuelta_horaria(pool, own, avisados, salud)
        await asyncio.sleep(espera_vuelta(time.time(), margen))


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
def _ahora() -> datetime:
    """El reloj de la poda de la cinta (las pruebas lo plantan)."""
    return datetime.now(UTC)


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


async def _hija_con_cinta(conn: asyncpg.Connection, activo: str, inicio: datetime) -> int | None:
    """Identificador de la hija de ese dia si tiene cinta del activo."""
    return await conn.fetchval(HIJA_TAMANO_SQL, activo, inicio)


async def _falta_para_juzgar(conn: asyncpg.Connection, activo: str, inicio: datetime, velas_min: Decimal) -> str:
    """Lo que el dia espera todavia, para el log; vacio si ya se puede juzgar. `velas_min` es la parte de sus velas que se
    le pide; con 0 basta una, pero nunca ninguna."""
    f = await conn.fetchrow(FALTA_TAMANO_SQL, activo, inicio, SIMBOLO_POR_NOMBRE.get(activo, activo))
    horas = f["horas"]
    cuales = "todas" if len(horas) == 24 else ",".join(horas)
    return "+".join(([f"horas_sin_sumar:{len(horas)}({cuales})"] if horas else [])
                    + ([] if f["velas"] and f["velas"] >= velas_min * VELAS_DIA else
                       [f"velas_del_dia:{f['velas']}/{VELAS_DIA}" if f["velas"] else "velas_del_dia"]))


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
    conn: asyncpg.Connection, ahora: datetime, retencion: timedelta, espera: timedelta, velas_min: Decimal,
) -> tuple[list[tuple[str, datetime, int, Decimal]], dict[tuple[str, str], list[date]],
           list[tuple[str, date, str, datetime]]]:
    """Bajo TAMANO_CERROJO. Marca las perdidas una sola vez y devuelve los dias que se pueden sumar (con la parte de sus
    velas que se les pide), los perdidos por (activo, motivo) y los que esperan: (activo, dia, lo que falta, hasta cuando).

    L3b · Un dia sin sus 24 horas sumadas o sin una vela espera y se vuelve a mirar en cada vuelta. La espera acaba a las
    ORDERFLOW_DIA_ESPERA_H del final del dia, medidas con el reloj y no con lo que lleve el proceso (un reinicio no la
    alarga), o antes: en la ultima vuelta que aun tiene su cobertura y sus celdas, o en la primera que ya no encuentra su
    cinta. La cinta vive hoy y ayer: con el archivo al dia, _poda_cinta la tira en la vuelta de las 00:11 UTC de dos dias
    despues, a las 24 h 11 min del final del dia; sin archivar, se queda y manda el ajuste.
    Con velas pero menos de velas_min tambien espera, y su final es otro porque se juzga con las que haya y eso pide la
    cinta: la vuelta de las 23:11, la ultima antes de que pueda irse."""
    hasta = (ahora - HORA_MARGEN).date()
    hijas = set(await hijas_diarias(conn, "orderflow_cinta"))
    # Hasta donde llega una espera, aunque su hija ya no este: el primer dia de la captura no tiene marca anterior.
    desde = min(hijas | {hasta - timedelta(days=2) - espera})
    pendientes, esperan = [], []
    perdidos: dict[tuple[str, str], list[date]] = defaultdict(list)
    for fila in await conn.fetch(PENDIENTES_TAMANO_SQL, list(ACTIVOS), desde, hasta):
        activo, inicio = fila["symbol"], fila["ts"]
        dia = inicio.astimezone(UTC).date()
        hija, pide = None, velas_min
        if dia in hijas:
            # Pasada la retencion se borran los minutos de 60 s. Ya no se puede juzgar la escucha.
            if inicio < ahora - retencion:
                LOGGER.error("orderflow_tamano_fuera_retencion symbol=%s dia=%s cobertura_desde=%s",
                             activo, dia, (ahora - retencion).isoformat())
                continue
            hija = await _hija_con_cinta(conn, activo, inicio)
        vence = min(inicio + timedelta(days=1) + espera, inicio + retencion - timedelta(hours=1))
        ultima = min(vence, inicio + timedelta(hours=45))  # tres vueltas antes de las 48 h, cuando _poda_cinta ya la tira
        if hija is not None and ahora >= ultima:
            pide = ZERO
        falta = await _falta_para_juzgar(conn, activo, inicio, pide)
        if hija is not None:
            if not falta:
                pendientes.append((activo, inicio, hija, pide))
                continue
            if ahora < vence:
                esperan.append((activo, dia, falta, ultima if falta.startswith("velas_del_dia:") else vence))
                continue
        await _guarda_tamano(conn, activo, dia, None)
        perdidos[activo, "+".join((["sin_cinta"] if hija is None else []) + ([falta] if falta else []))].append(dia)
    return pendientes, perdidos, esperan


async def suma_tamanos(pool: asyncpg.Pool, own: ServiceOwnership | None, tope: int, ahora: datetime | None = None,
                       avisados: set[tuple[Any, ...]] | None = None) -> list[tuple[str, date, float, int]]:
    """Juzga hasta `tope` pares (activo, dia cerrado) con cinta, sus 24 horas sumadas y sus velas, el mas reciente primero.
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
                conn, corte, timedelta(days=s.ORDERFLOW_CELL_RETENTION_DAYS), timedelta(hours=s.ORDERFLOW_DIA_ESPERA_H),
                s.ORDERFLOW_DIA_VELAS_MIN)
        for (activo, motivo), dias in sorted(perdidos.items()):
            LOGGER.warning("orderflow_tamano_perdido symbol=%s dia=%s hasta=%s n=%d motivo=%s", activo,
                           min(dias).isoformat(), max(dias).isoformat(), len(dias), motivo)
        for activo, dia, falta, vence in esperan:
            if ("tamano_espera", activo, dia) not in avisados:
                avisados.add(("tamano_espera", activo, dia))
                LOGGER.warning("orderflow_tamano_espera symbol=%s dia=%s falta=%s hasta=%s", activo, dia.isoformat(),
                               falta, vence.isoformat())
        caidos: set[str] = set()  # T41-R1 C2: como en suma_ordenes
        for activo, inicio, hija, pide in pendientes[:tope]:
            if activo in caidos:
                continue
            dia = inicio.astimezone(UTC).date()
            t = time.perf_counter()
            try:
                claves = await _tamano_dia(conn, own, activo, inicio, dia, hija, pide, s)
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
                      dia: date, hija: int, pide: Decimal, s: Any) -> int | None:
    """Devuelve las claves escritas o None: el dia no cuenta, otra vuelta ya lo marco o sus datos cambiaron."""
    suma: dict[tuple[str, bool, int], list] = defaultdict(lambda: [0, ZERO])
    for h in range(24):
        async with conn.transaction():
            await conn.execute(ORDEN_TIMEOUT)
            await conn.execute("SET LOCAL jit = off")  # NV-1: en 140 compilarla costaba mas que leerla (ETH +28 %, SOL +109 %)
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
        if await _hija_con_cinta(conn, activo, inicio) != hija or await _falta_para_juzgar(
                conn, activo, inicio, pide):
            LOGGER.warning("orderflow_tamano_dia_cambiado symbol=%s dia=%s", activo, dia.isoformat())
            return None
        cinta: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for (venue, _compra, _k), (_n, usd) in suma.items():
            cinta[venue] += usd
        por, fallan = juzga_dia(filas, cinta, s.ORDERFLOW_DIA_FALTA_TIPO_MAX, s.ORDERFLOW_DIA_FALTA_VENUE_MAX)
        claves = await _guarda_tamano(conn, activo, dia, None if fallan else suma)
    velas = filas[0]["velas"]
    ajenos = sum(f["ajenos"] for f in filas)
    texto = _texto_falta(por, fallan) + (f" velas={velas}/{VELAS_DIA}" if velas < VELAS_DIA else "") + (
        f" repuestos_sin_contar={ajenos}" if ajenos else "")
    if fallan:
        LOGGER.warning("orderflow_tamano_perdido symbol=%s dia=%s hasta=%s n=1 motivo=volumen falla=%s max_tipo=%s "
                       "max_venue=%s %s", activo, dia.isoformat(), dia.isoformat(), ",".join(fallan),
                       s.ORDERFLOW_DIA_FALTA_TIPO_MAX, s.ORDERFLOW_DIA_FALTA_VENUE_MAX, texto)
    else:
        LOGGER.info("orderflow_tamano_dia symbol=%s dia=%s cuenta=si %s", activo, dia.isoformat(), texto)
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
    guardia = Guardian(SERVICIO, vivos={SERVICIO: VIVO_S}, cada=VIGILA_CADA_S, salir=_salir, topes={SERVICIO: ATASCO_S}).arranca()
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
        await hereda_saltos(pool, alm, inicio)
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
        conexiones.empieza_la_parada(pool)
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
            if not await _acota(vuelca(pool, own, alm, parando, inicio, apagando=True), APAGA_VUELCA_S, "vuelca"):
                LOGGER.error("orderflow_apagado lo pendiente NO se guardo entero")
            await _cierra(pool, own)
        finally:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)


async def _acota(aw: Any, segundos: float, que: str) -> bool:
    """True si acaba en su plazo y bien (vuelca dice False si algo no se escribio). CER-1: una tarea, el pool o el cerrojo que tardan no
    pierden nada, porque el volcado va despues de la primera y antes de los otros: es un aviso. El volcado que no acaba, un error."""
    try:
        return await asyncio.wait_for(aw, segundos) is not False
    except TimeoutError:
        LOGGER.log(logging.ERROR if que == "vuelca" else logging.WARNING, "orderflow_apagado %s no acabo en %.1f s", que, segundos)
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
