#!/bin/bash
# K68  UN HUECO QUE EL DETECTOR NUNCA VIO NO ES UN HUECO SIN RESOLVER: ES PERDIDA MUDA.
#
# LO QUE PASO, y por eso existe este check. El 2026-08-28 el nodo estuvo caido 37.4 h.
# Cuando volvio, el detector de cadencia dejo 162 filas en data_gap, se recuperaron las
# 162 y todo parecia cerrado. No lo estaba: faltaban 2388 buckets de ohlcv 1min -796 por
# simbolo, de 07:46Z a 21:01Z del 28- que NO TENIAN NI UNA FILA. El detector mira 24 h
# atras y el apagon duro 37.4, asi que ese tramo nacio ya fuera de su ventana. No fue un
# hueco mal resuelto: fue un hueco que para el sistema NUNCA EXISTIO. Se descubrio a
# mano, mirando la serie, y no habia una sola cifra en todo el arnes que lo delatara.
#
# LA REGLA QUE ESTE CHECK SOSTIENE, y es K25 un piso mas abajo:
#   EL ELEGIBLE SE DERIVA DEL DATO, NUNCA DE LA TABLA DE HUECOS.
# El detector es un instrumento y un instrumento puede callarse; la serie no. Preguntarle
# a data_gap "que huecos hay" es preguntarle al instrumento por su propio punto ciego, y
# la respuesta siempre sera tranquilizadora. Aqui se recorre la serie bucket a bucket y
# se exige que TODA discontinuidad real este cubierta por alguna fila, EN CUALQUIER
# ESTADO -unresolved, recovered o unrecoverable-, porque lo que se juzga no es si se
# arreglo sino si el sistema LLEGO A VERLO. Un hueco sin fila que lo cubra es ROJO, se
# llame como se llame el detector que no lo vio, y tambien si no existe detector alguno.
#
# EL BORDE VIVO NO SE JUZGA, Y EL NUMERO NO ES INVENTADO. El ciclo de ohlcv del ingest
# pide una ventana de 40 MINUTOS -to menos from = 2399 s, medido en el journal de
# coinalyze-ingest el 2026-08-30-, asi que un bucket de hace menos de 40 min todavia
# puede rellenarse solo y contarlo seria un ROJO falso. Se deja fuera el ultimo BORDE=45,
# que da cinco minutos de margen sobre esa cifra medida. Y al reves: un bucket mas viejo
# de 40 min NO se cura nunca por si solo, luego a partir de ahi contarlo es legitimo.
#
# LOS SIMBOLOS SE DECLARAN POR PLAN Y NO SE DEDUCEN DEL FEED. Es la leccion de K66:
# deducirlos de lo que hay en la tabla devolveria el conjunto vacio cuando la tabla este
# vacia, que es justo el momento en que mas falta hace mirar, y el check pasaria a VERDE
# EN SILENCIO. Si el plan y la realidad se separan, el check saca NOMED y lo dice.
#
# TRES DIENTES DE NOMED, porque "no pude medir" no es "no hay problema":
#   1. la consulta no devuelve la forma esperada (5 numeros)
#   2. no hay ni un bucket juzgado, o no hay ni uno presente -el join esta muerto-
#   3. data_gap SI tiene filas que solapan la ventana y sin embargo el predicado de
#      cobertura no marca NI UN bucket como cubierto. Eso es una contradiccion: o el
#      predicado esta roto o los datos lo estan, y en ninguno de los dos casos se puede
#      emitir veredicto. Este es el CONTROL POSITIVO, y no es adorno: sin el, un
#      predicado muerto diria "0 cubiertos, todo mudo" o "0 mudos" segun el signo del
#      fallo, y las dos cifras son indistinguibles de la realidad.
# Si data_gap NO tiene filas que solapen la ventana no hay contradiccion que detectar:
# entonces cualquier ausencia es muda por definicion, y ROJO es la respuesta correcta.
#
# SE JUZGAN LAS DOS SERIES DE ohlcv, y la de 5min no es un anadido: el 2026-08-30 se
# midio que data_gap solo contiene dos pares feed/granularidad -long_short_ratio/5min y
# ohlcv_1min/1min-, o sea que PARA EL 5min NO EXISTE DETECTOR NINGUNO. Es la version
# extrema del mismo fallo y la que peor se ve, porque no hay nada que pueda fallar: no
# hay instrumento. Sus mudos se parten en dos porque la accion es distinta y conviene
# no confundirlas: los que tienen sus cinco 1min ya guardados se reconstruyen EN LOCAL
# sin proveedor y sin fecha limite; los demas necesitan al proveedor y caducan con su
# horizonte de 48 h.
# LA VENTANA ES LA VIDA DE LA SERIE, NO UNA VENTANA RODANTE, y esta es la decision de
# diseno que mas importa de todo el fichero. La primera version miraba 7 dias. Con eso,
# el 2026-09-04 el apagon del 28 se habria salido por detras y EL CHECK SE HABRIA PUESTO
# VERDE SOLO POR EL PASO DEL TIEMPO, sin que nadie recuperara ni declarara nada: un check
# que se cura olvidando es peor que no tenerlo, porque ademas tranquiliza. Se cambio en
# cuanto se midio que la ventana ancha cuesta 8 s, o sea que no habia nada que ahorrar.
# SOLO HAY DOS CAMINOS A VERDE, y los dos exigen que alguien haga algo: RECUPERAR el dato
# o DECLARAR la perdida con una fila de data_gap. El tiempo no es ninguno de los dos.
# Y NO ES TEORICO: al ensanchar aparecieron 570 buckets mudos de CUATRO incidentes
# anteriores que nadie sabia que existian -489 el 07-28, 36 el 07-30, 3 el 08-06 y 42 el
# 08-07-, todos ya fuera del horizonte de 48 h del proveedor y ninguno declarado. La
# version de 7 dias los habria escondido para siempre.
# El limite por detras se toma de la PROPIA SERIE -su min(ts)- y no de una constante:
# antes de que la serie exista no hay ausencia que reprochar, y contarlo daria un ROJO
# gigante y falso. Se topa en RETENCION_DIAS porque apply_retention borra por ahi y lo
# borrado por politica no es un hueco.
set -uo pipefail
B=/srv/coinanalyze/harness

RETENCION_DIAS=90
BORDE=45
SIMBOLOS="'BTCUSDT_PERP.A','ETHUSDT_PERP.A','SOLUSDT_PERP.A'"

# LAS CTE DE LAS DOS CONSULTAS (L76-B, MED-6 item 6). PRIMERO LO QUE FALTA, DESPUES SI ESTA DECLARADO.
# Antes se preguntaba a data_gap una vez POR BUCKET (un EXISTS por cada uno de los 388 575 de 1min): la consulta tocaba
# el tope de 60 s de prodsql todas las noches, este check no media, y su propia cancelacion en el log de Postgres ponia
# rojo a K133. La misma pregunta hecha en este orden, medida contra 140 el 2026-12-22 (MED-6): 1min 3 s, 5min < 1 s.
# Restas de conjuntos (EXCEPT) y no NOT EXISTS: el planificador las hace por hash o por orden, nunca bucle contra bucle.
#   todos      cada (simbolo, bucket) de la ventana        pres   los que ohlcv tiene
#   aus        todos - pres                                cub    los que cubre alguna fila de data_gap, EN CUALQUIER ESTADO,
#   mudos      aus - cub                                          falten o no en la serie (es lo que mira el control positivo)
cte() {
  local intervalo="$1" feed="$2" cadencia="$3" secs="$4"
  cat <<SQL
    WITH lim AS MATERIALIZED (
      SELECT to_timestamp(floor(extract(epoch from greatest(
               (SELECT min(ts) FROM ohlcv WHERE interval='$intervalo'),
               now() - interval '$RETENCION_DIAS days'))/$secs)*$secs) AS ini,
             to_timestamp(floor(extract(epoch from now() - interval '$BORDE minutes')/$secs)*$secs) AS fin),
         todos AS MATERIALIZED (
      SELECT s.symbol, v.ts
      FROM unnest(ARRAY[$SIMBOLOS]) AS s(symbol)
      CROSS JOIN (SELECT generate_series(ini, fin, interval '$cadencia') AS ts FROM lim) v),
         pres AS MATERIALIZED (
      SELECT o.symbol, o.ts FROM ohlcv o, lim
      WHERE o.interval='$intervalo' AND o.symbol IN ($SIMBOLOS) AND o.ts >= lim.ini AND o.ts <= lim.fin
        AND extract(epoch from o.ts)::numeric % $secs = 0),
         cub AS MATERIALIZED (
      SELECT DISTINCT g.symbol, b.ts
      FROM lim, data_gap g CROSS JOIN LATERAL generate_series(
             to_timestamp(ceil(extract(epoch from greatest(g.start_ts, lim.ini))/$secs)*$secs),
             least(lim.fin, g.end_ts - interval '1 microsecond'), interval '$cadencia') AS b(ts)
      WHERE g.feed='$feed' AND g.granularity='$intervalo' AND g.symbol IN ($SIMBOLOS)
        AND g.start_ts <= lim.fin AND g.end_ts > lim.ini),
         aus AS MATERIALIZED (SELECT symbol, ts FROM todos EXCEPT SELECT symbol, ts FROM pres),
         mudos AS MATERIALIZED (SELECT symbol, ts FROM aus EXCEPT SELECT symbol, ts FROM cub)
SQL
}

# Devuelve  juzgados|presentes|ausentes|cubiertos|mudos  para una serie de ohlcv.
# La cobertura mira data_gap en CUALQUIER estado a proposito: se juzga si el sistema
# vio el hueco, no si lo arreglo.
serie() {
  local _crudo
  _crudo=$("$B/bin/prodsql" "$(cte "$@")
    SELECT (SELECT count(*) FROM todos) ||'|'|| (SELECT count(*) FROM pres)
        ||'|'|| (SELECT count(*) FROM aus)
        ||'|'|| (SELECT count(*) FROM cub)
        ||'|'|| (SELECT count(*) FROM mudos)" 2>/dev/null)
  # EL rc DEL CANAL MORIA EN ESTE FILTRO. `... | tr | grep | head` devuelve el rc del
  # ULTIMO mandato, asi que un canal caido y un `grep` que no casa daban lo mismo: 1.
  # Se captura crudo, se mira el rc del canal, y se filtra despues. Un solo sitio
  # cubre TODAS las llamadas de este check.
  local rc=$?
  [ "$rc" = 0 ] || { echo "NO MEDIDO (CANAL): prodsql no contesto (rc=$rc). NO es una poblacion vacia: es que no se pudo preguntar." >&2; return 2; }
  printf '%s\n' "$_crudo" | tr -d ' ' | grep -E '^[0-9]+(\|[0-9]+){4}$' | head -1
}

# Filas de data_gap que solapan la ventana juzgada. Es el otro lado del control
# positivo: solo hay contradiccion si estas existen y aun asi no se cubre nada.
solapan() {
  "$B/bin/prodsql" "
    SELECT count(*) FROM data_gap
    WHERE feed='$2' AND granularity='$1' AND symbol IN ($SIMBOLOS)
      AND start_ts < now() - interval '$BORDE minutes'
      AND end_ts   > greatest((SELECT min(ts) FROM ohlcv WHERE interval='$1'),
                              now() - interval '$RETENCION_DIAS days')" 2>/dev/null \
    | tr -d ' ' | grep -E '^[0-9]+$' | head -1
}

juzga() {
  local intervalo="$1" feed="$2" cadencia="$3" secs="$4" fila n_solapan
  fila=$(serie "$intervalo" "$feed" "$cadencia" "$secs")
  [ -n "$fila" ] || { echo "NO MEDIDO: la consulta de ohlcv $intervalo no devolvio cinco numeros" >&2; return 2; }
  IFS='|' read -r juzgados presentes ausentes cubiertos mudos <<<"$fila"

  [ "$juzgados" -gt 0 ] || { echo "NO MEDIDO: cero buckets juzgados en ohlcv $intervalo" >&2; return 2; }
  [ "$presentes" -gt 0 ] || { echo "NO MEDIDO: ni un bucket presente en ohlcv $intervalo; el join no mide" >&2; return 2; }
  # LO QUE FALTA SALE DE UNA RESTA, y una resta rota puede dar cero sin que falte nada por mirar: seria un VERDE sin
  # sujeto. Los presentes se cuentan aparte, en ohlcv, y presentes + ausentes tiene que dar los juzgados.
  [ "$((presentes + ausentes))" -eq "$juzgados" ] || {
    echo "NO MEDIDO: en ohlcv $intervalo hay $presentes presentes y $ausentes ausentes, que no suman los $juzgados juzgados: la resta que busca lo que falta esta rota" >&2
    return 2
  }

  n_solapan=$(solapan "$intervalo" "$feed")
  [ -n "$n_solapan" ] || { echo "NO MEDIDO: no pude contar las filas de data_gap que solapan" >&2; return 2; }
  if [ "$n_solapan" -gt 0 ] && [ "$cubiertos" -eq 0 ]; then
    echo "NO MEDIDO: $n_solapan filas de data_gap solapan la ventana de ohlcv $intervalo y aun asi 0 buckets salen cubiertos; el predicado o los datos estan rotos" >&2
    return 2
  fi

  printf '%s %s %s %s\n' "$juzgados" "$ausentes" "$cubiertos" "$mudos"
}

r1=$(juzga 1min ohlcv_1min '1 min' 60) || exit 2
r5=$(juzga 5min ohlcv_5min '5 min' 300) || exit 2
read -r j1 a1 c1 m1 <<<"$r1"
read -r j5 a5 c5 m5 <<<"$r5"

total=$((m1 + m5))
if [ "$total" -eq 0 ]; then
  # SE DICE CUAL DE LOS DOS VERDES ES. "No habia ni un hueco" y "los huecos que habia
  # estaban todos declarados" son estados distintos y el segundo es el unico que prueba
  # algo sobre el detector. Fundirlos en una frase es como se lee de mas en un VERDE.
  if [ "$((a1 + a5))" -eq 0 ]; then
    echo "VERDE: ohlcv 1min y 5min SIN NI UNA discontinuidad en $((j1 + j5)) buckets juzgados -toda la serie retenida-, luego no hay nada que declarar"
  else
    echo "VERDE: $((a1 + a5)) discontinuidades de ohlcv 1min y 5min en $((j1 + j5)) buckets juzgados -toda la serie retenida-, y las $((a1 + a5)) tienen fila de data_gap que las cubre; 0 mudas"
  fi
  exit 0
fi

# El desglose del 5min solo se paga cuando hay algo que desglosar, y cambia la accion:
# lo reconstruible no necesita proveedor ni tiene fecha; lo demas caduca a las 48 h.
local_5=0
if [ "$m5" -gt 0 ]; then
  local_5=$("$B/bin/prodsql" "$(cte 5min ohlcv_5min '5 min' 300)
    SELECT count(*) FROM mudos v
    WHERE (SELECT count(*) FROM ohlcv m WHERE m.symbol=v.symbol AND m.interval='1min'
             AND m.ts >= v.ts AND m.ts < v.ts + interval '5 min') = 5" 2>/dev/null \
    | tr -d ' ' | grep -E '^[0-9]+$' | head -1)
  [ -n "$local_5" ] || { echo "NO MEDIDO: no pude partir los mudos de 5min" >&2; exit 2; }
fi

echo "$total buckets MUDOS -discontinuidad real sin ninguna fila de data_gap que la cubra-: $m1 de ohlcv 1min y $m5 de ohlcv 5min, de $((j1 + j5)) juzgados; de los de 5min, $local_5 se reconstruyen en local porque sus cinco 1min ya estan guardados y $((m5 - local_5)) necesitan al proveedor"
exit 1
