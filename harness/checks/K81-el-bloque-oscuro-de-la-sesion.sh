#!/bin/bash
# K81  EL BLOQUE DE LIQUIDACIONES DE LA SESION DIARIA NO PUEDE ESTAR OSCURO EN SILENCIO,
#      NI DESAPARECER DESPUES DE HABERSE ESCRITO.
#
# LA VIA, REPRODUCIDA ANTES QUE LA CIFRA. Es la quinta vez seguida y las cuatro anteriores
# decidieron donde gatea el check.
#   · long_liq_usd/short_liq_usd NO llegan a la pantalla -- grep en static/app.js: 0 hits --
#     pero SI llegan a ai_context.py:332, o sea al contexto que lee la IA. No es solo dato.
#   · El bloque es FAIL-CLOSED POR DISENO y no un fallo de escritura: daily_agg.py:198-202
#     escribe las sumas y las cuatro columnas de procedencia SOLO si
#     liquidation_history_observation (metrics.py:252) devuelve algo.
#
# LA CAUSA ES UNA SOLA Y ESTA EN GIT, no dos como parecia, y son TRES COMMITS EN SECUENCIA en
# 24 h -- medido con git y corregido dos veces, porque la primera version de esta cabecera
# fechaba la migracion por el NOMBRE del fichero, que es un error de instrumento de manual:
#   0df80b2  2026-08-11  introduce liquidation_history_observation
#   610f27b  2026-08-11 23:51 -0600 (= 08-12 05:51Z)  anade sql/migrations/20260814_pr24_*.sql
#            -el 20260814 es el NOMBRE, no la fecha- y un complete_liquidations con OTRA
#            definicion: liquidation_start is not None and liquidation_end is not None
#   4e61265  2026-08-12  lo cambia a "liquidation_observation is not None", QUE ES LA FORMA
#            QUE CORRE HOY
# La ultima sesion con dato es la 2026-08-10: UN DIA antes, no cuatro.
#   Y LO QUE PARECIA UN SEGUNDO FALLO NO LO ES: las cuatro columnas de procedencia
#   -liquidation_coverage_version, _observed_at, _source_start_at, _source_cutoff_at- estan
#   CONECTADAS y se escriben en el mismo INSERT (daily_agg.py:214-215 y 280-283). Llegaron con
#   610f27b, o sea UN DIA despues de que el dato parara y en el MISMO endurecimiento que puso
#   el gate. Nunca tuvieron ocasion. "NUNCA escrito" y "dejo de escribirse" son aqui EL MISMO
#   suceso visto por columnas de distinta edad, y no hacen falta dos causas.
#
# EL REPARTO QUE MANDA, y es el que este check habia leido MAL hasta el 2026-09-01T17:xxZ.
# daily_agg.py:302-308, medido en el release de 140:
#       for offset in range(lookback):            # lookback = DAILY_LOOKBACK_DAYS = 13
#           ...
#           if exists and offset >= 2: continue
# O sea: de las trece sesiones del backfill, SOLO LAS DOS MAS RECIENTES -offset 0 y 1- se
# REESCRIBEN cuando ya existen; de la tercera hacia atras la fila EXISTENTE se salta y queda
# CONGELADA con el valor que tuviera. La version anterior de esta cabecera afirmaba que "las
# otras DOCE se reescriben a NULL en cada pasada, para siempre", y es FALSO. La consecuencia
# es mas dura, no mas blanda: lo que una sesion tenga en su ULTIMA reescritura es lo que
# tendra PARA SIEMPRE, porque nadie la vuelve a mirar.
#   Comprobado con: bin/prod "sed -n '299,313p' /opt/coinalyze/current/app/daily_agg.py"
#   Y EN LOS DATOS, que es donde se ve el reparto sin leer codigo: cada sesion lleva como
#   ultima escritura la ultima pasada horaria antes de su tercer dia --
#     08-30 -> updated_at 2026-09-01 13:00:49Z      08-29 -> updated_at 2026-08-31 13:00:49Z
#   que son las 13:00:45 de la pasada horaria justo antes de las 13:30Z en que cambia el
#   cierre de sesion. Comprobado con: prodsql sobre daily_session_agg agrupando por updated_at
#
# LA ARITMETICA COMPLETA, que es lo que hacia falta y no estaba escrito en ningun sitio.
#   session_bounds (metrics.py) va de 09:30 Nueva York a 09:30 NY: la sesion D ocupa
#   [D-1 13:30Z, D 13:30Z] en verano. NO es de medianoche a medianoche, y suponerlo es el
#   error de instrumento que ya esta escrito en el BLOQUE 19.
#   La pasada de daily es HORARIA y alineada: daily_agg.py:975-978,
#   seconds_until_aligned_run(now, 3600, 45) -> corre a HH:00:45. Los updated_at a HH:00:49
#   son esa pasada con ~4 s de trabajo.
#   El gate exige source_start <= inicio_de_sesion Y source_cutoff >= fin_de_sesion, y el
#   latido publica source_start = cutoff - LIQUIDATION_HISTORY_LOOKBACK_HOURS (ingest.py:450;
#   ingest.py:827). La anchura que este check informa NO se lee de ahi: se lee de lo que el
#   pipeline declaro en produccion, en liquidation_source_start_at/_cutoff_at.
#   ENTONCES, para que la sesion D sobreviva a su ULTIMA reescritura -- la pasada de las
#   (D+2) 13:00:45, justo antes de que caiga a offset 2 y se congele -- hace falta
#       W >= (D+2) 13:00:45 - (D-1) 13:30:00 = 71 h 30 min 45 s
#   y en la sesion de 25 h del cambio de hora de otono -- la que empieza en EDT y acaba en
#   EST, 2026-11-01 -- el mismo calculo da 72 h 30 min 45 s, que es el peor caso del ano.
#   CON W = 50 h NO SE LLEGA: la sesion D se escribe con bloque mientras la pasada cae en
#   [D 13:30Z, (D+1) 15:30Z], y la PRIMERA pasada posterior -- las (D+1) 16:00:45 -- la
#   reescribe a NULL con el mismo ON CONFLICT DO UPDATE. Cuando a las (D+2) 13:30Z se congela,
#   se congela en NULL. Por eso el corpus NO CRECE: en todo momento hay exactamente UNA sesion
#   con bloque, la de offset 0, y ninguna historia detras.
#   El 74 que arreglaria esto no es prudencia: es el primer numero redondo por encima de las
#   72 h 30 min del peor caso, con 1 h 29 min de margen para que un desplazamiento del
#   planificador no devuelva el fallo.
#
# LO QUE NO ES, medido para no arreglar donde no duele:
#   · NO es el colector. liquidations(5min) esta viva y al dia y el latido sale 'ok' cada
#     ciclo. Lo que murio es el CONTRATO, no el dato.
#   · NO comparte causa con cvd_swing_90d, aunque comparta fecha. Las dos series se cruzan el
#     2026-08-10 EN DIRECCIONES OPUESTAS: long_liq_usd deja de escribirse ese dia y
#     session_coverage_version EMPIEZA ese dia; eran 22 sesiones y 66 filas cuando se escribio
#     esta linea. Disparador comun -el mismo endurecimiento- y DOS mecanismos. Ademas
#     cvd_swing_90d se cura SOLO: exige CVD_LOOKBACK_SESSIONS+CVD_SIGNAL_WINDOW = 93 sesiones
#     completas, y esa cuenta SUBE SOLA, asi que cualquier numero escrito aqui nace caducado.
#     Medido el 2026-09-09 en 140, que es el unico sitio donde vale mirarlo:
#       SELECT count(DISTINCT session_date), count(*) FROM daily_session_agg
#        WHERE session_coverage_version IS NOT NULL   ->  30 | 90   (del 2026-08-10 al 2026-09-08)
#     30 sesiones en 30 dias: una por dia, sin huecos. Faltan 63, o sea que se enciende hacia el
#     2026-11-11 -la MISMA fecha que daba esta linea contando 22-: subio la cuenta y no la
#     conclusion. Escribirle codigo seria trabajar contra el calendario.
#
# LOS BRAZOS, Y POR QUE EL SUJETO YA NO ES UNA FECHA. Las dos versiones anteriores de este
# check se corrigieron a si mismas y esta es la tercera correccion, la que mas importa:
#   1a  exigia el bloque a las 30 sesiones de los ultimos 30 dias -> ROJO INARREGLABLE, porque
#       rellenar filas viejas es mutar produccion (PUERTA 1). Un rojo que no se puede apagar
#       ensena a ignorar los que si.
#   2a  exigia el bloque a "la sesion elegible MAS RECIENTE" derivada de la tabla cruda. Eso
#       la dejaba UNA SESION POR DETRAS de la que daily_agg alcanza a llenar, asi que el
#       veredicto CAMBIABA CON LA HORA DEL DIA: VERDE de 00:00Z a 15:30Z y ROJO despues, sin
#       que nada del sistema hubiera cambiado. Un rojo que va y viene con el reloj es la misma
#       enfermedad que el rojo inapagable: ensena a ignorar los rojos.
#   3a  EL SUJETO SALE DEL REPARTO DE daily_agg, NO DE UNA FECHA NI DEL RELOJ. Las dos
#       preguntas se hacen sobre posiciones -- offset 0 y offset 2 del cierre de sesion -- que
#       se mueven CON el sistema, no contra el. El veredicto no puede oscilar porque el sujeto
#       y el que lo llena avanzan al mismo paso.
#
#   A1 · EL MECANISMO VIVO (offset 0, la sesion que acaba de cerrar). Si daily ya la visito
#        desde que cerro -- updated_at >= fin de sesion -- tiene que traer el bloque en TODAS
#        sus filas. Si aun no la ha visitado, se DECLARA y no se juzga: no hay nada que
#        exigirle todavia. Este brazo es el CONTROL POSITIVO: con el diseno actual la sesion
#        de offset 0 SIEMPRE esta cubierta, asi que si se pone rojo es que el ingest se rompio
#        de verdad.
#   A2 · LA PERMANENCIA (offset 2, la primera que daily_agg YA NO REESCRIBE). Es la pregunta
#        de producto y la que hoy esta roja: si la sesion que acaba de congelarse no lleva su
#        bloque, el corpus la perdio PARA SIEMPRE y no habra historia diaria de liquidaciones.
#        No se juzga si es anterior al 2026-08-14 -- ahi no habia contrato -- ni si la tabla
#        CRUDA no cubre su arco entero.
#   B  · PROCEDENCIA, y solo donde hubo contrato. Una fila con sumas y sin las cuatro columnas
#        afirma un total sin decir de donde salio ni que arco cubre. Se exige del 2026-08-14
#        en adelante. Las 30 filas de 08-01..08-10 se INFORMAN como deuda parada y no gatean.
#   C  · CASO VACIO. Si la tabla cruda no cubre entera ninguna de las dos sesiones del foco, no
#        hay inventario externo con el que exigir nada y esto sale NOMED, no VERDE ni ROJO.
#
# EL INVENTARIO SALE DE UN INSTRUMENTO EXTERNO -leccion de K25-: la tabla CRUDA liquidations,
# que este check no audita, y NO de daily_session_agg, que es el sujeto.
#
# LO QUE NO SE TOCA Y VA A LA MESA DE ALEJANDRO: la constraint
# daily_session_agg_pr24_liquidation_coverage_check sigue NOT VALID, y validarla es ALTER
# TABLE sobre la base viva -PUERTA 1- y ADEMAS FALLARIA HOY, porque esas 30 filas viejas la
# incumplen. El orden correcto es arreglar las filas primero y validar despues; las dos
# mitades juntas, como en K75. Aqui solo se MIDE y se declara.
#
# DE QUE ARBOL: todo lo que gatea sale de 140 por prodsql. La anchura de ventana que se
# informa NO se lee del arbol: se lee de lo que el propio pipeline DECLARO en
# liquidation_source_start_at/_cutoff_at, o sea de produccion.
#
# SES-1 · Y LA FILA ENTERA TIENE QUE SER DE UNA SOLA DEFINICION. Dos brazos mas, que se juzgan antes y sin depender de los otros:
#   D · DOS DEFINICIONES EN LA MISMA COLUMNA. Hasta la sesion del 2026-06-28 una fila sin session_coverage_version es del dia UTC, con
#       otra cuenta de fr_avg y de oi_open (app/metrics.py, ULTIMA_SESION_DIA_UTC). Mientras convivan con las de session_bounds,
#       ROJO. Se apaga con coin-op repone-sesiones, que las rehace y les pone la version 1.
#   E · LA CIFRA SALE DE LO QUE AUN GUARDAMOS. Cada sesion comparable, menos las dos que daily todavia reescribe, contra ohlcv 1min,
#       open_interest y funding_rate de su ventana. Solo donde quedan al menos las filas que la sesion conto y el 95 % de las
#       suyas: lo que la poda se llevo no se juzga. Margenes, los de scripts/sesiones_repone.py: precio 0,05 %, volumen 1 %, CVD 1 %
#       del volumen, interes abierto 0,5 %; funding, 0,00001 puntos. Si repone-sesiones arreglo la sesion y sus velas siguen cortas,
#       sale aqui hasta que se reparen las velas: es verdad que no sale de ellas.
#       CAP-6 · Y cvd_fut_2v_usd, que no sale de ninguna vela: contra la suma de los minutos de la OTRA captura (orderflow_minuto, Binance y
#       Bybit), en las siete ultimas de esas sesiones y con margen del 1 % de lo que negociaron las dos. La cuenta de segundos no lo ve: el
#       2026-12-19 tenia el 99,5 % de los suyos y le faltaba el 5 % del volumen de Binance. Por lo mismo no se juzga por segundos la suma de
#       orderflow: solo si sus horas estan sumadas y los minutos que no prueba enteros llevan como mucho el 1 % del volumen (por las velas),
#       que es la regla de repone-sesiones --flujo. La prueba es la de app/minuto_entero.py (oido_sql), la misma con la que se suma y se
#       repone: un 60 con el minuto siguiente cortado no vale. Las que no juzga las DICE. Se apaga con coin-op
#       repone-sesiones --flujo.
#
# Se comprueba con: bash harness/checks/K81-el-bloque-oscuro-de-la-sesion.sh

set -u
B=/srv/coinanalyze/harness
. "$B/env"

REPO=/srv/coinanalyze/repo
PY="$REPO/.venv/bin/python"
OIDO=$(cd "$REPO" && "$PY" -c 'from app.minuto_entero import FUTUROS, oido_sql
print(oido_sql("left(j.symbol, 3)", FUTUROS, "j.ini", "j.fin"))') && [ -n "$OIDO" ] || {
  echo "NO MEDIDO: sin la prueba de orderflow de $REPO/app/minuto_entero.py ($PY) no se juzga cvd_fut_2v_usd"; exit 2; }

SERIE=$("$B/bin/prodsql" "
WITH s AS (
  SELECT d.*, (session_date - 1 + time '09:30') AT TIME ZONE 'America/New_York' AS ini,
         (session_date + time '09:30') AT TIME ZONE 'America/New_York' AS fin,
         session_coverage_version IS NULL AND session_date <= date '2026-06-28' AS vieja
  FROM daily_session_agg d
), j AS (
  SELECT *, extract(epoch FROM fin - ini) / 60 AS minutos FROM s
  WHERE NOT vieja AND session_date < (now() AT TIME ZONE 'America/New_York' - interval '9 hours 30 minutes')::date - 1
), v AS (
  SELECT j.symbol, j.session_date, count(*) AS n, (array_agg(k.open ORDER BY k.ts))[1] AS o, (array_agg(k.close ORDER BY k.ts DESC))[1] AS c,
         max(k.high) AS h, min(k.low) AS l, sum(k.volume * k.close) AS vol, sum(k.delta * k.close) AS cvd
  FROM j JOIN ohlcv k ON k.symbol=j.symbol AND k.interval='1min' AND k.ts >= j.ini AND k.ts < j.fin GROUP BY 1, 2
), i AS (
  SELECT j.symbol, j.session_date, count(*) AS n, (array_agg(k.oi_open ORDER BY k.ts))[1] AS o, (array_agg(k.oi_close ORDER BY k.ts DESC))[1] AS c
  FROM j JOIN open_interest k ON k.symbol=j.symbol AND k.interval='5min' AND k.ts >= j.ini AND k.ts < j.fin GROUP BY 1, 2
), f AS (
  SELECT j.symbol, j.session_date, count(*) AS n, avg(k.fr_close) AS media
  FROM j JOIN funding_rate k ON k.symbol=j.symbol AND k.interval='5min' AND k.ts >= j.ini AND k.ts < j.fin GROUP BY 1, 2
), x AS (
  SELECT j.symbol, j.session_date, coalesce(o.n = 2 * j.minutos AND (o.sin = 0 OR o.sin <= 0.01 * o.velas), false) AS entera, o.cvd, o.vol
  FROM j, LATERAL (SELECT sum(q.n) AS n, sum(q.cvd) AS cvd, sum(q.vol) AS vol, sum(k.volume * k.close) AS velas,
                          sum(CASE WHEN q.seg = 60 THEN 0 ELSE coalesce(k.volume * k.close, 'infinity') END) AS sin
                     FROM (SELECT ts, min(seg) AS seg, count(*) AS n, sum(compra - venta) AS cvd, sum(compra + venta) AS vol FROM ($OIDO) q0 GROUP BY ts) q
                     LEFT JOIN ohlcv k ON k.symbol = j.symbol AND k.interval = '1min' AND k.ts = q.ts AND k.ts >= j.ini AND k.ts < j.fin) o
  WHERE j.session_date >= (now() AT TIME ZONE 'America/New_York' - interval '9 hours 30 minutes')::date - 8
), malas AS (
  SELECT j.session_date, left(j.symbol, 3) AS activo, concat_ws(',',
    CASE WHEN v.n >= greatest(j.futures_ohlcv_minutes, 0.95 * j.minutos) THEN nullif(concat_ws(',',
      CASE WHEN abs(j.price_open - v.o) > 0.0005 * v.o THEN 'price_open' END,
      CASE WHEN abs(j.price_close - v.c) > 0.0005 * v.c THEN 'price_close' END,
      CASE WHEN abs(j.price_high - v.h) > 0.0005 * v.h THEN 'price_high' END,
      CASE WHEN abs(j.price_low - v.l) > 0.0005 * v.l THEN 'price_low' END,
      CASE WHEN abs(j.volume_usd - v.vol) > 0.01 * v.vol THEN 'volume_usd' END,
      CASE WHEN abs(j.cvd_fut_usd - v.cvd) > 0.01 * v.vol THEN 'cvd_fut_usd' END), '') END,
    CASE WHEN i.n >= greatest(j.oi_5m_samples, 0.95 * j.minutos / 5) THEN nullif(concat_ws(',',
      CASE WHEN abs(j.oi_open - i.o) > 0.005 * i.o THEN 'oi_open' END,
      CASE WHEN abs(j.oi_close - i.c) > 0.005 * i.c THEN 'oi_close' END), '') END,
    CASE WHEN f.n >= greatest(j.funding_5m_samples, 0.95 * j.minutos / 5) AND abs(j.fr_avg - f.media) > 0.00001 THEN 'fr_avg' END,
    CASE WHEN x.entera AND abs(j.cvd_fut_2v_usd - x.cvd) > 0.01 * x.vol THEN 'cvd_fut_2v_usd' END) AS campos
  FROM j LEFT JOIN v USING (symbol, session_date) LEFT JOIN i USING (symbol, session_date) LEFT JOIN f USING (symbol, session_date)
         LEFT JOIN x USING (symbol, session_date)
)
SELECT (SELECT count(*) FROM s WHERE vieja), (SELECT count(*) FROM s WHERE NOT vieja), (SELECT max(session_date) FROM s WHERE vieja),
       (SELECT count(*) FROM malas WHERE campos <> ''),
       (SELECT string_agg(session_date || '/' || activo || ':' || campos, ';' ORDER BY session_date, activo)
          FROM (SELECT * FROM malas WHERE campos <> '' ORDER BY session_date, activo LIMIT 6) x),
       (SELECT string_agg(x.session_date || '/' || left(x.symbol, 3) || CASE WHEN x.entera THEN ':sin_cifra' ELSE '' END, ',' ORDER BY x.session_date, x.symbol)
          FROM x JOIN j USING (symbol, session_date) WHERE NOT x.entera OR j.cvd_fut_2v_usd IS NULL)
" 2>/dev/null) || { rc=$?; echo "NO MEDIDO (CANAL): prodsql no contesto a la serie de sesiones (rc=$rc). NO es una poblacion vacia: es que no se pudo preguntar."; exit 2; }
SERIE=$(printf '%s\n' "$SERIE" | tr -d ' ' | head -1)
[ "$(printf '%s' "$SERIE" | tr -cd '|' | wc -c)" = "5" ] || {
  echo "NO MEDIDO: 140 no contesto a la serie de sesiones: $(printf '%s' "$SERIE" | head -c 120)"
  exit 2
}
IFS='|' read -r VIEJAS NUEVAS HASTA_VIEJA N_MALAS MALAS SIN_JUZGAR <<EOF
$SERIE
EOF
F_SERIE=""
[ "$VIEJAS" -gt 0 ] && [ "$NUEVAS" -gt 0 ] &&
  F_SERIE="daily_session_agg junta DOS definiciones: $VIEJAS filas del dia UTC -hasta la sesion $HASTA_VIEJA, sin version- con $NUEVAS de la sesion de Nueva York; se rehacen con coin-op repone-sesiones"
[ "$N_MALAS" -gt 0 ] &&
  F_SERIE="${F_SERIE:+$F_SERIE · }$N_MALAS sesiones con cifras que no salen de las velas, el interes abierto, el funding o el order flow que aun guardamos; las primeras: $MALAS"

F_SIN=""
[ -n "$SIN_JUZGAR" ] && F_SIN=" · cvd_fut_2v_usd SIN JUZGAR contra el order flow (no lo prueba entero, o no hay cifra guardada): $SIN_JUZGAR"

# EL FOCO son las posiciones del reparto de daily_agg.py:302-308 respecto del cierre de sesion
# (latest_closed_session_date, daily_agg.py:45-49): offset 0 se reescribe, offset 2 ya no.
# LAS TRES MONEDAS DEL PLAN, por su nombre (CTL1 F7): «el bloque esta en todas las filas que hay» es verdad aunque falte la de SOL, y
# aunque no haya ninguna. La que falta en la congelada ya no la escribe nadie; en la viva se le dan DOS HORAS desde que cerro, que
# es la pasada siguiente de daily (la misma espera que harness/bin/puerta72, VEZ_DIA_S).
MONEDAS="('BTCUSDT_PERP.A'),('ETHUSDT_PERP.A'),('SOLUSDT_PERP.A')"
N_MONEDAS=3
SALIDA=$("$B/bin/prodsql" "
WITH cierre AS (
  SELECT CASE WHEN (now() AT TIME ZONE 'America/New_York')::time >= time '09:30'
              THEN (now() AT TIME ZONE 'America/New_York')::date
              ELSE (now() AT TIME ZONE 'America/New_York')::date - 1 END AS l
), crudo AS (
  SELECT min(ts) AS desde, max(ts) AS hasta FROM liquidations WHERE interval='5min'
), foco AS (
  SELECT off, (SELECT l FROM cierre) - off AS sd FROM generate_series(0,2) off
), arcos AS (
  SELECT f.off, f.sd,
         (f.sd - 1 + time '09:30') AT TIME ZONE 'America/New_York' AS ini,
         (f.sd     + time '09:30') AT TIME ZONE 'America/New_York' AS fin
  FROM foco f
), plan(symbol) AS (VALUES $MONEDAS
), juicio AS (
  SELECT a.off, a.sd, a.fin,
         (SELECT string_agg(left(p.symbol, 3), ',' ORDER BY p.symbol) FROM plan p WHERE NOT EXISTS (
            SELECT 1 FROM daily_session_agg d WHERE d.session_date=a.sd AND d.symbol=p.symbol)) AS faltan,
         (c.desde <= a.ini AND c.hasta >= a.fin)::int AS cubre,
         (SELECT count(*) FROM daily_session_agg d JOIN plan USING (symbol) WHERE d.session_date=a.sd) AS filas,
         (SELECT count(d.long_liq_usd) FROM daily_session_agg d JOIN plan USING (symbol) WHERE d.session_date=a.sd) AS bloque,
         coalesce((SELECT (max(d.updated_at) >= a.fin)::int FROM daily_session_agg d
                   WHERE d.session_date=a.sd), 0) AS visto
  FROM arcos a, crudo c
)
SELECT (SELECT l FROM cierre),
       (SELECT cubre FROM juicio WHERE off=0), (SELECT filas FROM juicio WHERE off=0),
       (SELECT bloque FROM juicio WHERE off=0), (SELECT visto FROM juicio WHERE off=0),
       (SELECT sd FROM juicio WHERE off=2), (SELECT cubre FROM juicio WHERE off=2),
       (SELECT filas FROM juicio WHERE off=2), (SELECT bloque FROM juicio WHERE off=2),
       (SELECT count(*) FROM daily_session_agg
          WHERE session_date >= date '2026-08-14'
            AND long_liq_usd IS NOT NULL AND liquidation_coverage_version IS NULL),
       (SELECT count(*) FROM daily_session_agg
          WHERE session_date < date '2026-08-14'
            AND long_liq_usd IS NOT NULL AND liquidation_coverage_version IS NULL),
       coalesce((SELECT round((extract(epoch FROM max(liquidation_source_cutoff_at
                   - liquidation_source_start_at))/3600)::numeric, 2)::text
                 FROM daily_session_agg WHERE liquidation_source_start_at IS NOT NULL), '-'),
       (SELECT count(DISTINCT session_date) FROM daily_session_agg
          WHERE long_liq_usd IS NOT NULL
            AND session_date > (SELECT l FROM cierre) - 13),
       (SELECT coalesce(faltan, '-') FROM juicio WHERE off=0), (SELECT coalesce(faltan, '-') FROM juicio WHERE off=2),
       (SELECT (now() - fin > interval '2 hours')::int FROM juicio WHERE off=0)
" 2>/dev/null) || { rc=$?; echo "NO MEDIDO (CANAL): prodsql no contesto (rc=$rc). NO es una poblacion vacia: es que no se pudo preguntar."; exit 2; }
# El rc del canal moria en la tuberia; ahora se captura crudo y se filtra sobre la variable.
SALIDA=$(printf '%s\n' "$SALIDA" | tr -d ' ' | head -1)

[ "$(printf '%s' "$SALIDA" | tr -cd '|' | wc -c)" = "15" ] || {
  echo "NO MEDIDO: 140 no contesto al foco de sesiones: $(printf '%s' "$SALIDA" | head -c 120)"
  exit 2
}
IFS='|' read -r L S0_CUBRE S0_FILAS S0_BLOQUE S0_VISTO S2 S2_CUBRE S2_FILAS S2_BLOQUE \
                SIN_PROC_VIVAS DEUDA_PARADA VENTANA CORPUS S0_FALTAN S2_FALTAN S0_TARDE <<EOF
$SALIDA
EOF
# INFORMATIVO Y NO GATEADO: cuantas de las 13 sesiones que daily_agg mira -- las 12 congeladas
# mas la viva -- conservan su bloque. Este check muestrea UNA congelada por pasada, la de
# offset 2, asi que este contador es lo que hace visible si el corpus crece o solo desliza.
CORPUS=" · CORPUS: $CORPUS de las 13 sesiones del backfill conservan su bloque"

# --- C · sin inventario externo no hay nada que exigir.
[ "$S0_CUBRE" = 1 ] || [ "$S2_CUBRE" = 1 ] || {
  [ -n "$F_SERIE" ] && { echo "ROJO: $F_SERIE$F_SIN"; exit 1; }
  echo "NO MEDIDO: la tabla cruda liquidations no cubre entero el arco -09:30 NY a 09:30 NY- ni de la sesion viva ($L) ni de la recien congelada ($S2). Sin inventario externo no hay nada que exigir, y contar sobre el conjunto que sobrevive seria medir el sujeto contra si mismo$F_SIN"
  exit 2
}

# El texto del VERDE se compone SOLO con los brazos que de verdad se juzgaron. Un brazo que
# no tuvo sujeto se DECLARA; afirmar de el que paso seria decir algo que no se midio.
FALLOS=""; DECLARA="$F_SIN"; VERDES=""; JUZGADO=0

# --- A1 · el mecanismo vivo. Control positivo: con el diseno actual esto SIEMPRE esta cubierto.
if [ "$S0_CUBRE" = 1 ]; then
  if [ "$S0_FALTAN" != - ] && { [ "$S0_TARDE" = 1 ] || [ "$S0_VISTO" = 1 ]; }; then
    JUZGADO=1
    FALLOS="la sesion VIVA ($L, offset 0) tiene fila de $S0_FILAS de las $N_MONEDAS monedas: falta $S0_FALTAN, y daily ya la visito o lleva mas de 2 h sin hacerlo"
  elif [ "$S0_FILAS" = 0 ] || [ "$S0_VISTO" = 0 ]; then
    DECLARA="${DECLARA} · A1 NO JUZGADO: la pasada horaria de daily aun no ha visitado la sesion viva ($L) desde que cerro"
  else
    JUZGADO=1
    if [ "$S0_BLOQUE" = "$S0_FILAS" ]; then
      VERDES="la sesion viva ($L) trae su bloque en $S0_BLOQUE de $S0_FILAS filas"
    else
      FALLOS="la sesion VIVA ($L, offset 0, la que daily reescribe cada hora) trae el bloque en $S0_BLOQUE de $S0_FILAS filas: el contexto de la IA recibe NULL donde hubo liquidaciones medidas"
    fi
  fi
fi

# LA VENTANA DECLARADA NO SIEMPRE ES LA CULPABLE, y decirlo importa: una sesion se congela con
# lo que tuviera en su ULTIMA reescritura, o sea con la ventana que hubiera ENTONCES. Cuando la
# de hoy ya basta, el rojo es una perdida ANTERIOR al ensanchamiento y lo que queda es esperar
# a que llegue a offset 2 una sesion escrita con la ventana nueva. Culpar a la ventana de hoy
# seria mandar a arreglar lo que ya esta arreglado.
case "$VENTANA" in
  [0-9]*.[0-9]*|[0-9]*)
    if awk "BEGIN{exit !($VENTANA >= 72.51)}"; then
      DIAG="La ventana que el pipeline declara HOY -$VENTANA h- YA basta -hacen falta 71.51 h, y 72.51 h en la sesion de 25 h del cambio de hora-, asi que esta perdida es ANTERIOR al ensanchamiento: lo que queda es esperar a que llegue a offset 2 una sesion escrita con la ventana nueva"
    else
      DIAG="La ventana que el pipeline DECLARA haber cubierto es de $VENTANA h y para sobrevivir a su ultima reescritura hacian falta 71.51 h -72.51 h en la sesion de 25 h del cambio de hora-"
    fi ;;
  *) DIAG="Ninguna fila declara ventana, asi que no se puede decir si la anchura llega: hacen falta 71.51 h, y 72.51 h en la sesion de 25 h del cambio de hora" ;;
esac

# --- A2 · la permanencia. Lo que esta sesion tenga ya no lo cambia nadie.
if [ "$S2_CUBRE" = 1 ] && [[ "$S2" > "2026-08-13" ]]; then
  if [ "$S2_FALTAN" != - ]; then
    JUZGADO=1
    FALLOS="${FALLOS:+$FALLOS · }la sesion recien congelada ($S2) tiene fila de $S2_FILAS de las $N_MONEDAS monedas: falta $S2_FALTAN, y ya no la escribe nadie"
  else
    JUZGADO=1
    if [ "$S2_BLOQUE" = "$S2_FILAS" ]; then
      VERDES="${VERDES:+$VERDES y }la recien congelada ($S2) lo conserva en $S2_BLOQUE de $S2_FILAS"
    else
      FALLOS="${FALLOS:+$FALLOS · }la sesion $S2 acaba de salir de la ventana de reescritura de daily_agg -offset 2, daily_agg.py:307- con el bloque en $S2_BLOQUE de $S2_FILAS filas: NADIE la volvera a calcular, o sea que el corpus la perdio PARA SIEMPRE. $DIAG"
    fi
  fi
elif [ "$S2_CUBRE" = 1 ]; then
  DECLARA="${DECLARA} · A2 NO JUZGADO: la sesion congelada ($S2) es anterior al 2026-08-14 y no tuvo contrato"
fi

[ "$SIN_PROC_VIVAS" -gt 0 ] &&
  FALLOS="${FALLOS:+$FALLOS · }$SIN_PROC_VIVAS filas del 2026-08-14 en adelante tienen sumas SIN procedencia: afirman un total sin decir de donde salio ni que arco cubre"

DEUDA=""
[ "$DEUDA_PARADA" -gt 0 ] && DEUDA=" · DEUDA PARADA, informada y NO gateada: $DEUDA_PARADA filas anteriores al 2026-08-14 tienen sumas sin procedencia porque las columnas aun no existian. Son las que impiden validar daily_session_agg_pr24_liquidation_coverage_check, que sigue NOT VALID; arreglarlas es escribir en produccion, o sea PUERTA de Alejandro"

[ -n "$F_SERIE" ] && FALLOS="$F_SERIE${FALLOS:+ · $FALLOS}"
[ -n "$FALLOS" ] && { echo "ROJO: $FALLOS$CORPUS$DECLARA$DEUDA"; exit 1; }
[ "$JUZGADO" = 1 ] || { echo "NO MEDIDO: ningun brazo tuvo sujeto que juzgar$DECLARA"; exit 2; }

echo "$VERDES, con la tabla CRUDA cubriendo el arco entero y una ventana declarada de $VENTANA h; ninguna fila con contrato vigente afirma un total sin procedencia$CORPUS$DECLARA$DEUDA"
