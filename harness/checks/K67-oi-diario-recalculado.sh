#!/bin/bash
# K67  EL RESUMEN DIARIO DE OI SE RECALCULA DESDE LOS 5min, O NO ES UN RESUMEN.
#
# POR QUE EXISTE ESTA TABLA, con la fecha delante. apply_retention borra open_interest y
# oi_bybit con un DELETE liso por antiguedad (daily_agg.py) y en 140
# HARD_DATA_RETENTION_DAYS=90 -leido de /etc/coinalyze/coinalyze.env, no el 14 de config.py-.
# La recoleccion de OI arranco el 2026-07-23 17:10 -min(ts) medido, no supuesto-, asi que el
# primer dia se pierde el 2026-10-21 y a partir de ahi la serie empieza un dia mas tarde
# cada dia. NINGUNA CONSULTA DARIA ERROR: el hueco aparece por el extremo VIEJO, que es el
# que nadie mira. Es la misma forma que este laboratorio lleva toda la semana cazando.
# ohlcv ya lo resolvio EXIMIENDO interval='daily' de su DELETE -"son 3 filas por dia y
# sostienen market_memory_2y"-, dos lineas mas arriba en la misma funcion. Por eso el CVD
# diario tiene dos anos y el OI cinco semanas.
#
# QUE COMPRUEBA, y es eslabon 6: no que la tabla exista, sino que su contenido SE SOSTIENE
# al rehacerlo desde la fuente que todavia vive.
#   1 · NINGUN DIA CERRADO SE QUEDA SIN RESUMIR. Por cada simbolo y fuente, todos los dias
#       UTC cerrados que siguen en los 5min tienen su fila. Un dia que se pierde aqui se
#       pierde para siempre en cuanto el purgado muerda.
#   2 · RECALCULO EXACTO, DE LOS DIAS QUE CONSERVAN SU FUENTE ENTERA. Se rehacen
#       open/high/low/close y samples desde los 5min vivos y tienen que cuadrar AL BIT. open y close son el PRIMER y el ULTIMO bucket del dia,
#       no el minimo ni el maximo: un min(oi_open) daria un numero que nunca existio, y ese
#       es justo el error que un recalculo perezoso no veria.
#   3 · EL DIA EN CURSO NO PUEDE ESTAR ESCRITO. Su oi_close todavia va a cambiar; una fila
#       que se reescribe sola no es un resumen.
#   NOMED, no VERDE, si no queda NI UN dia que juzgar -resumen y todos sus 5min-: sin
#       solapamiento no hay nada que recalcular, y un check que no pudo comparar no ha
#       comprobado nada. Es la regla de K60 aplicada a este check.
#
# «ENTERA» SE CUENTA, NO SE SUPONE (L25, L1-K67). La purga ya muerde: borra por ts cada hora, asi que
# el dia mas viejo de cada serie esta a medias casi siempre y los anteriores no tienen ni una fila.
# Recalcularlos desde lo que queda da otro open y menos samples, y el check salia ROJO con el resumen
# BIEN. La fuente de un dia esta entera si quedan vivas al menos las filas con las que se resumio
# (`samples`): ni 288 fijas -un dia con huecos de recogida se resumio con menos y sigue entero- ni la
# fecha que diga HARD_DATA_RETENTION_DAYS. Si quedan MAS que `samples`, tambien se juzga, y no cuadra:
# el resumen se quedo corto.
# Los demas dias van como SIN JUZGAR, con su numero, y no cuentan como buenos.
# LO QUE ESTO NO VE: un `samples` mayor que lo que hubo nunca se confunde con un dia purgado.
#
# Y DECLARA EL HORIZONTE aunque no lo juzgue: imprime el dia mas viejo del resumen contra el
# mas viejo de los 5min. Mientras el purgado no muerda son casi el mismo; el dia que muerda,
# esa distancia es LITERALMENTE lo que esta tabla salvo, y se lee de un vistazo.
#
# DE QUE ARBOL: datos de 140, en solo lectura. No escribe nada en ningun sitio.
set -uo pipefail
B=/srv/coinanalyze/harness
. "$B/env"

# EL rc DEL CANAL MORIA EN LA TUBERIA. `$(cmd | tr | head)` devuelve el rc de `head`, asi
# que el arreglo de bin/prodsql del 2026-09-05 -que propaga el fallo- era inalcanzable
# aqui. Se captura CRUDO con su guardia y se filtra despues sobre la variable.
_crudo=$("$B/bin/prodsql" "SELECT to_regclass('public.open_interest_daily') IS NOT NULL" 2>/dev/null) || { rc=$?; echo "NO MEDIDO (CANAL): prodsql no contesto (rc=$rc). NO es una poblacion vacia: es que no se pudo preguntar."; exit 2; }
existe=$(printf '%s\n' "$_crudo" | tr -d ' ' | head -1)
case "$existe" in
  t) : ;;
  f) echo "NO EXISTE open_interest_daily: el DELETE liso de apply_retention se llevara el 2026-07-23 el 2026-10-21 y la serie empezara un dia mas tarde cada dia, sin que ninguna consulta falle"; exit 1 ;;
  *) echo "NO MEDIDO: no se pudo preguntar por la tabla open_interest_daily"; exit 2 ;;
esac

# Un solo viaje: el recalculo entero se hace en SQL contra 140 y vuelve resumido. Comparar
# en el cliente obligaria a traerse los 5min, que es justo lo que la regla de contexto
# prohibe, y ademas el redondeo del transporte podria inventar una diferencia que no existe.
SALIDA=$("$B/bin/prodsql" "
WITH vivos AS (
  SELECT (ts AT TIME ZONE 'UTC')::date AS day, symbol, 'coinalyze' AS source,
         oi_open, oi_high, oi_low, oi_close, ts
    FROM open_interest WHERE interval='5min' AND ts = date_bin('5 minutes', ts, 'epoch')
  UNION ALL
  SELECT (ts AT TIME ZONE 'UTC')::date, symbol, 'bybit',
         oi_open, oi_high, oi_low, oi_close, ts
    FROM oi_bybit WHERE interval='5min' AND ts = date_bin('5 minutes', ts, 'epoch')
),
rehecho AS (
  SELECT day, symbol, source,
         (array_agg(oi_open  ORDER BY ts ASC))[1]  AS oi_open,
         max(oi_high)                              AS oi_high,
         min(oi_low)                               AS oi_low,
         (array_agg(oi_close ORDER BY ts DESC))[1] AS oi_close,
         count(*)::int                             AS samples
    FROM vivos
   WHERE day < (now() AT TIME ZONE 'UTC')::date
   GROUP BY 1,2,3
),
cotejo AS (
  SELECT r.day, r.symbol, r.source, d.day AS resumido, (r.samples >= d.samples) AS entero,
         (d.oi_open IS NOT DISTINCT FROM r.oi_open
          AND d.oi_high IS NOT DISTINCT FROM r.oi_high
          AND d.oi_low  IS NOT DISTINCT FROM r.oi_low
          AND d.oi_close IS NOT DISTINCT FROM r.oi_close
          AND d.samples IS NOT DISTINCT FROM r.samples) AS cuadra
    FROM rehecho r
    LEFT JOIN open_interest_daily d
      ON d.day=r.day AND d.symbol=r.symbol AND d.source=r.source
),
purgados AS (  -- el resumen de un dia cerrado del que no queda ni un 5min
  SELECT 1 FROM open_interest_daily d
   WHERE d.day < (now() AT TIME ZONE 'UTC')::date
     AND NOT EXISTS (SELECT 1 FROM rehecho r
                      WHERE r.day=d.day AND r.symbol=d.symbol AND r.source=d.source)
)
SELECT
  (SELECT count(*) FROM cotejo WHERE entero)                               AS juzgados,
  (SELECT count(*) FROM cotejo WHERE resumido IS NULL)                     AS sin_resumir,
  (SELECT count(*) FROM cotejo WHERE entero AND NOT cuadra)                AS no_cuadran,
  (SELECT count(*) FROM cotejo WHERE NOT entero)                           AS a_medias,
  (SELECT count(*) FROM purgados)                                          AS sin_fuente,
  (SELECT count(*) FROM open_interest_daily
     WHERE day >= (now() AT TIME ZONE 'UTC')::date)                        AS dia_en_curso,
  (SELECT count(*) FROM open_interest_daily)                               AS filas_resumen,
  coalesce((SELECT min(day)::text FROM open_interest_daily), 'ninguno')     AS resumen_desde,
  coalesce((SELECT min((ts AT TIME ZONE 'UTC')::date)::text FROM open_interest), 'ninguno') AS cinco_min_desde
" 2>/dev/null | head -1)

[ -n "$SALIDA" ] || { echo "NO MEDIDO: el recalculo contra 140 no devolvio nada"; exit 2; }

IFS='|' read -r juzgados sin_resumir no_cuadran a_medias sin_fuente dia_en_curso filas desde_resumen desde_5min <<< "$(printf '%s' "$SALIDA" | tr -d ' ')"
for n in "${juzgados:-}" "${sin_resumir:-}" "${no_cuadran:-}" "${a_medias:-}" "${sin_fuente:-}" "${dia_en_curso:-}"; do
  case "$n" in
    ''|*[!0-9]*) echo "NO MEDIDO: el recalculo devolvio algo que no son numeros: $(printf '%s' "$SALIDA" | head -c 120)"; exit 2 ;;
  esac
done
sin_juzgar=$((a_medias + sin_fuente))
resto="SIN JUZGAR $sin_juzgar: $a_medias con parte de sus 5min ya borrada y $sin_fuente sin ninguno"

if [ "$sin_resumir" -gt 0 ]; then
  echo "$sin_resumir dias cerrados con 5min vivos NO tienen resumen ($juzgados juzgados; $resto): lo que no se consolide antes de que el purgado muerda se pierde entero, y en silencio"
  exit 1
fi
if [ "$juzgados" -eq 0 ]; then
  echo "NO MEDIDO: no queda ningun dia cerrado con todos sus 5min vivos contra los que recalcular ($resto); sin solapamiento no hay nada que comprobar"
  exit 2
fi
if [ "$no_cuadran" -gt 0 ]; then
  echo "$no_cuadran resumenes NO cuadran al recalcularlos desde sus 5min (de $juzgados juzgados; $resto): el resumen diverge de la fuente y ninguna consulta lo notaria"
  exit 1
fi
if [ "$dia_en_curso" -gt 0 ]; then
  echo "$dia_en_curso filas del dia UTC EN CURSO ya estan escritas: su oi_close todavia va a cambiar, y una fila que se reescribe sola no es un resumen"
  exit 1
fi

# verify ensena solo los 70 primeros caracteres: las dos cifras van delante
echo "$juzgados dias-simbolo-fuente recalculados cuadran; $sin_juzgar SIN JUZGAR"
echo "  los $juzgados conservan todos los 5min con los que se resumieron y cuadran al bit -open y close por primer y ultimo bucket, no por minimo-, 0 filas del dia en curso"
echo "  $resto. El resumen tiene $filas filas desde $desde_resumen y los 5min desde $desde_5min: esa distancia es lo que esta tabla salva"
