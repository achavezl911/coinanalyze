#!/bin/bash
# archiva.sh · operador · EL ARCHIVO DEL HISTORIAL FINO de Coinalyze (pedido de Alejandro, 2026-10-18), en el NODO prox:
# cada HORA CERRADA de las tablas finas de 140, exportada por `pct exec 140` con COPY de SOLO LECTURA (la credencial no sale
# de 140: la lee el propio 140 de /etc/coinalyze/coinalyze.env, como bin/prodsql), comprimida con gzip -6, VERIFICADA (filas
# del fichero == count(*) de la misma hora; gzip -t) y escrita de forma ATOMICA en /mnt/archivo/coinalyze/<dir>/<dia>/, con
# su linea en el MANIFIESTO (tabla, hora, filas, bytes, sha256, escrito). IDEMPOTENTE: una hora con su linea en el manifiesto
# no se repite, salvo que la base tenga MAS filas que su linea, o las mismas reescritas despues, o menos porque una reposicion se
# deshizo (`repasa`): entonces sale entera como version nueva (<fichero>.vN.tsv.gz y una linea mas, N = linea N de esa tabla y hora). Vale la ultima. NO escribe si falta el testigo del disco (/mnt/archivo/.DISCO-ARCHIVO): escribiria en la raiz del nodo.
#   archiva.sh                 todas las horas cerradas que aun estan en 140 y no estan en el manifiesto (hasta MAX_HORAS)
#   archiva.sh <tabla> <hora>  una (hora = AAAA-MM-DDTHH:00:00Z)
#   archiva.sh senales AAAA-MM  mes UTC cerrado hace MADUREZ_DIAS o mas, por observacion (manifiestos por creacion);
#                               un mes ya listado entero se escribe como VERSION NUEVA (<fichero>.vN.tsv.gz, N = linea N
#                               de esa tabla y mes en el manifiesto; las anteriores no se tocan): cuando la noche dice
#                               «mes AAAA-MM cambiado tras el archivo: re-archivar». Cada volcado va ordenado por la clave
#                               primaria de su tabla: el mismo mes da los mismos bytes con cualquier plan de la base
#   archiva.sh tramo <tabla> <hora>  fuente, columna, periodo, filtro y clave con que se archiva (los usa restaura.sh); no escribe
# Solo lee 140; no borra nada en ningun sitio.
set -u
export TZ=UTC LC_ALL=C
D=/mnt/archivo; R=$D/coinalyze; M=$R/MANIFIESTO.tsv; MAX_HORAS=${MAX_HORAS:-400}; CT=140
SENALES=(signal_observation signal_outcome signal_outcome_final_visibility signal_replay_frame
         signal_execution_snapshot signal_research_bundle_visibility signal_walk_forward_manifest)
declare -A CLAVE=([signal_observation]=observation_id [signal_outcome]=outcome_id [signal_replay_frame]=frame_id
                  [signal_outcome_final_visibility]=final_visibility_id [signal_execution_snapshot]=execution_snapshot_id
                  [signal_research_bundle_visibility]=bundle_visibility_id [signal_walk_forward_manifest]=manifest_id)
# La clave de particion de libro_minuto es minuto. ts conserva el segundo de la foto.
declare -A TIEMPO=([libro_minuto]=minuto)
# Las que una reposicion REESCRIBE sin que cambie la cuenta (scripts/orderflow_repone.py), y donde se lee cuando fue: la cobertura
# lleva la hora de su ultima escritura; las celdas no, pero se borran y se ponen en la transaccion que escribe la de su minuto.
# De las demas que se pueden reescribir ninguna columna lo dice: liquidations, open_interest, oi_bybit, funding_rate,
# predicted_funding_rate, long_short_ratio, spot_trades_agg, metrics_snapshot. K115 lleva la misma lista (REESCRITAS).
reescrita() {  # $1 tabla -> escrito_en, la tabla cuyo `escrito` lo dice (vacio: ninguna)
  case $1 in orderflow_cobertura|libro_cobertura) escrito_en=$1 ;; orderflow_celda) escrito_en=orderflow_cobertura ;; *) escrito_en= ;; esac
}
tramo() {  # $1 tabla, $2 hora -> fuente, ts, periodo, filtro y clave: las signal_* por MES y por su observacion (manifiestos por creacion)
  fuente="$1 a"; ts=a.${TIEMPO[$1]:-ts}; periodo='1 hour'; clave=
  if [[ " ${SENALES[*]} " = *" $1 "* ]]; then
    periodo='1 month'; ts=o.observed_at; DIR[$1]=senales; clave=${CLAVE[$1]}
    case $1 in
      signal_walk_forward_manifest) ts=a.created_at ;;
      signal_observation) ts=a.observed_at ;;
      signal_outcome_final_visibility)
        fuente+=" JOIN signal_outcome r USING(outcome_id) JOIN signal_observation o USING(observation_id)" ;;
      *) fuente+=" JOIN signal_observation o USING(observation_id)" ;;
    esac
  fi
  filtro="$ts >= '$2' AND $ts < timestamptz '$2' + interval '$periodo'"
}
if [ "${1:-}" = tramo ]; then
  [ $# = 3 ] || exit 2
  declare -A DIR; tramo "$2" "$3"; printf '%s\t%s\t%s\t%s\t%s\n' "$fuente" "$ts" "$periodo" "$filtro" "$clave"; exit 0
fi
[ -f "$D/.DISCO-ARCHIVO" ] || { echo "ABORTO: no esta el testigo $D/.DISCO-ARCHIVO (el disco no esta montado): no escribo"; exit 3; }
exec 9>"$R/.archiva.lock"; flock -n 9 || { echo "ABORTO: ya hay un archiva.sh corriendo"; exit 4; }
declare -A DIR=([orderflow_cinta]=cinta [libro_foto]=libro [libro_honda]=libro-honda [libro_minuto]=libro-minuto [libro_reposicion]=libro-reposicion [orderflow_celda]=celdas [scalp_signal_snapshot]=decide
                [futures_trades_realtime]=futuros-realtime [orderbook_snapshot]=libro-l1 [libro_cobertura]=libro
                [orderflow_cobertura]=celdas [liquidations_realtime]=liquidaciones-realtime
                [liquidations]=liquidaciones-5min [open_interest]=oi [oi_bybit]=oi-bybit [funding_rate]=funding
                [predicted_funding_rate]=funding-previsto [long_short_ratio]=largos-cortos
                [spot_trades_agg]=spot-agregado [metrics_snapshot]=metricas
                [derivados_vivo]=derivados)
# libro_honda (L13): la capa honda del libro, 3 dias en 140 como libro_foto (LIBRO_RETENTION_DAYS); va junto a ella
# para que el tope MAX_HORAS de un pase no la deje la ultima
# liquidations_realtime (2026-10-20, operador, para el BOT): las liquidaciones segundo a segundo de los venues (retencion 12 h en 140)
# son la materia prima para medir las cascadas y los barridos; K115 la anota como «no juzgada» hasta que la juzgue
TABLAS=(scalp_signal_snapshot orderbook_snapshot futures_trades_realtime orderflow_cinta libro_foto libro_honda libro_minuto libro_reposicion orderflow_celda libro_cobertura orderflow_cobertura liquidations_realtime
        liquidations open_interest oi_bybit funding_rate predicted_funding_rate long_short_ratio spot_trades_agg metrics_snapshot derivados_vivo)
[ -f "$M" ] || printf 'tabla\thora\tfilas\tbytes\tsha256\tescrito\n' > "$M"

sql140() {  # $1 = SQL; salida por stdout (texto plano, sin cabeceras)
  local enc; enc=$(printf '%s' "$1" | base64 -w0)
  pct exec $CT -- sh -c "if [ -r /etc/coinalyze/coinalyze.env ]; then set -a; . /etc/coinalyze/coinalyze.env; set +a; fi
    export PGHOST=\${PG_HOST:-127.0.0.1} PGPORT=\${PG_PORT:-5432} PGUSER=coinalyze PGDATABASE=coinalyze PGPASSWORD=\${PG_PASSWORD:-}
    export PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=600000 -c timezone=UTC -c jit=off'
    printf %s '$enc' | base64 -d | psql -X -A -t -q -v ON_ERROR_STOP=1 -f -"
}

vuelca() {  # $1 tabla, $2 hora: el COPY de su tramo, comprimido, por stdout (signal_*: en el orden total de su clave)
  local fuente ts periodo filtro clave; tramo "$1" "$2"
  sql140 "COPY (SELECT a.* FROM $fuente WHERE $filtro ORDER BY ${clave:+a.}${clave:-a.ts}) TO STDOUT" | gzip -6
  [ "${PIPESTATUS[0]}${PIPESTATUS[1]}" = 00 ]
}

una() {  # $1 tabla, $2 hora (AAAA-MM-DDTHH:00:00Z) [$3 version] [$4 las filas con que `repasa` la dio por deshecha]
  local t=$1 h=$2 dia carpeta f tmp n_db n_f bytes sha
  local fuente ts periodo filtro clave v="${3:-1}" sufijo=
  tramo "$t" "$h"
  [ "$(grep -c -P "^$t\t$h\t" "$M")" -ge "$v" ] && return 0
  [ "$v" -gt 1 ] && sufijo=".v$v"
  dia=${h:0:10}; carpeta="$R/${DIR[$t]}/$dia"; mkdir -p "$carpeta"
  f="$carpeta/$t-$(echo "$h" | tr -d ':-' | cut -c1-11)Z$sufijo.tsv.gz"; tmp="$f.tmp.$$"
  # Para senales, y para lo que se reescribe, se acredita solo lo escrito antes de comenzar la copia.
  local escrito escrito_en; reescrita "$t"
  if [ "$periodo" = '1 month' ] || [ -n "$escrito_en" ]; then escrito=$(date -u +%FT%TZ); fi
  n_db=$(sql140 "SELECT count(*) FROM $fuente WHERE $filtro") || { echo "FALLO count $t $h"; return 1; }
  if [ "$v" -gt 1 ] && [ "$periodo" = '1 hour' ]; then  # otra version de una hora: con mas filas que la ultima, o las mismas reescritas
    n_f=$(grep -P "^$t\t$h\t" "$M" | tail -n 1 | cut -f3)
    [ "$n_db" -gt "$n_f" ] || { [ -n "$escrito_en" ] && [ "$n_db" = "$n_f" ]; } || [ "$n_db" = "${4:-}" ] || { echo "repaso $t $h: la base tiene ahora $n_db filas y su linea $n_f; no se archiva otra vez"; return 0; }
  fi
  if ! vuelca "$t" "$h" > "$tmp" || ! gzip -t "$tmp" 2>/dev/null; then echo "FALLO copy $t $h"; rm -f "$tmp"; return 1; fi
  n_f=$(zcat "$tmp" | wc -l)
  if [ "$n_f" != "$n_db" ]; then echo "FALLO filas $t $h: fichero $n_f, base $n_db"; rm -f "$tmp"; return 1; fi
  bytes=$(stat -c %s "$tmp"); sha=$(sha256sum "$tmp" | cut -d' ' -f1)
  mv -f "$tmp" "$f" && sync -f "$f" || return 1
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$t" "$h" "$n_f" "$bytes" "$sha" "${escrito:-$(date -u +%FT%TZ)}" >> "$M" || return 1
  echo "ok $t $h $n_f filas $bytes B"
}

# LAS HORAS SELLADAS QUE CRECIERON (L79). Llegan filas a una hora ya archivada: las que esperaban a que la base contestase, o
# una reposicion. Saber que NO crecio no lee ni una fila de las tablas grandes:
#   por dias       (cinta, celdas, libro...): Postgres lleva la cuenta de filas insertadas y borradas de cada particion. Si un
#                  dia cerrado no tiene borradas y las insertadas son las que suman sus lineas, no falta nada. Si no, se cuenta
#                  ese dia hora a hora UNA vez, y otra solo cuando la cuenta de Postgres cambie.
#   sin particion  (las de 5 min, coberturas, spot): en la primera pasada de cada dia UTC se cuentan por horas los dos dias de antes
#                  de la ultima vez y los que una reposicion dice haber tocado desde entonces (data_gap, reparacion_diaria).
#                  La primera vez de todas, la tabla entera.
# .REPASADO.tsv guarda la cuenta con que quedo visto cada dia: si se pierde, solo cuesta volver a contar. Se lee ANTES de
# contar: una fila que entre mientras tanto la cambia, y la pasada siguiente vuelve a mirar. El dia en curso espera a cerrarse.
# En las de `reescrita` tambien vale una hora con las MISMAS filas si la ultima escritura es de despues de su linea. Con un minuto de
# margen: `escrito` es el principio de su transaccion. En un dia normal quedan mas de 10 min (medido en 140: 657 s la que menos).
# CON MENOS FILAS (OPE1-N8), en el order-flow: `repone-cinta --deshace` devuelve los niveles de antes, que suelen ser menos, y deja su
# hora en `escrito`. Entra solo si la poda no ha llegado a esa hora, y lo dice el dato: la poda se lleva de una vez TODOS los minutos
# de 60 s de antes de su corte, asi que mientras quede uno de los que se escribieron al oirse, lo de despues de el esta entero. Los
# repuestos no cuentan, que se reponen tambien en horas podadas. Las celdas se podan un paso antes que la cobertura: pasada una
# semana se exige ademas un dia de distancia. Una hora podada sigue como siempre: su version larga es la que vale.
INTACTA="(SELECT min(c.ts) FROM orderflow_cobertura c WHERE c.segundos = 60 AND c.escrito < c.ts + interval '24 hours')"
repasa() {
  local deshecha hoy=${ahora:0:10} visto=$R/.REPASADO.tsv lista t dia cuenta previa filtro columna horas h n antes v bien desde= tocados= escrito_en tarde
  [ $hechas -lt "$MAX_HORAS" ] || return 0  # con atraso, primero lo que no esta archivado
  [ -f "$visto" ] || : > "$visto"
  lista=$(sql140 "SELECT t.n, d.dia, CASE WHEN c.relkind = 'p' THEN pg_stat_get_tuples_inserted(p.oid) || ':' || pg_stat_get_tuples_deleted(p.oid)
                                     ELSE '$hoy' END
      FROM unnest(string_to_array('${TABLAS[*]}', ' ')) WITH ORDINALITY t(n, i) JOIN pg_class c ON c.oid = to_regclass(t.n)
      LEFT JOIN pg_inherits x ON x.inhparent = c.oid AND c.relkind = 'p' LEFT JOIN pg_class p ON p.oid = x.inhrelid
      CROSS JOIN LATERAL (SELECT CASE WHEN c.relkind = 'p' THEN regexp_replace(p.relname, '^.*_p(\d{4})(\d\d)(\d\d)\$', '\1-\2-\3') ELSE '-' END) d(dia)
     WHERE c.relkind <> 'p' OR (d.dia ~ '^\d{4}-\d\d-\d\d\$' AND d.dia < '$hoy') ORDER BY t.i, d.dia") \
    || { echo "FALLO repaso: no pude leer las cuentas de la base"; fallos=$((fallos+1)); return; }
  lista=$(tr '|' '\t' <<< "$lista")
  # se olvidan los dias que la base ya no tiene
  awk -F'\t' 'NR == FNR { hay[$1, $2]; next } ($1, $2) in hay' - "$visto" <<< "$lista" > "$visto.tmp" && mv -f "$visto.tmp" "$visto"
  # cada bucle lee de su descriptor: `pct exec` se tragaria la entrada normal
  while IFS=$'\t' read -r -u 7 t dia cuenta previa; do
    columna=${TIEMPO[$t]:-ts}; filtro=true
    if [ "$dia" = - ] && [ -n "$previa" ]; then
      if [ "$previa" != "$desde" ]; then
        tocados=$(sql140 "SELECT string_agg(DISTINCT format('($columna >= %L AND $columna < %L)', d, d + interval '24 hours'), ' OR ')
            FROM (SELECT generate_series(date_trunc('day', start_ts), end_ts, interval '24 hours') FROM data_gap
                   WHERE recovered_at >= '$previa' OR (last_recovery_attempt_at >= '$previa' AND recovery_metadata ? 'repone')
                   UNION SELECT date_trunc('day', split_part(clave, '/', 2)::timestamptz) FROM reparacion_diaria
                   WHERE tabla IN ('open_interest', 'oi_bybit') AND greatest(escrita_en, deshecha_en) >= '$previa'
                   -- deshacer una reposicion devuelve su data_gap byte a byte, sin rastro: lo que queda es el \`escrito\` de sus minutos
                   UNION SELECT date_trunc('day', ts) FROM orderflow_cobertura WHERE escrito >= '$previa'
                   -- y hueco-libro baja los segundos de un minuto de cualquier dia, sin marca de recuperado (CRUZ1-N1)
                   UNION SELECT date_trunc('day', ts) FROM libro_cobertura WHERE escrito >= '$previa') x(d)
           WHERE d < timestamptz '$previa' - interval '48 hours'") \
          || { echo "FALLO repaso: no pude leer las reposiciones"; fallos=$((fallos+1)); continue; }
        desde=$previa
      fi
      filtro="$columna >= timestamptz '$previa' - interval '48 hours'${tocados:+ OR $tocados}"
    fi
    [ "$dia" = - ] || filtro="$columna >= '$dia 00:00:00+00' AND $columna < timestamptz '$dia 00:00:00+00' + interval '24 hours'"
    tarde=NULL; reescrita "$t"
    [ -z "$escrito_en" ] || tarde="(SELECT to_char(max(c.escrito) + interval '1 minute', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"')
        FROM $escrito_en c WHERE c.ts >= x.h AND c.ts < x.h + interval '1 hour')"
    deshecha=false
    [ "$escrito_en" != orderflow_cobertura ] || deshecha="x.h >= $INTACTA AND (x.h >= $INTACTA + interval '24 hours' OR x.h >= timestamptz '$ahora' - interval '7 days')"
    horas=$(sql140 "SELECT to_char(h, 'YYYY-MM-DD\"T\"HH24:00:00\"Z\"'), n, $tarde, $deshecha FROM (SELECT date_bin(interval '1 hour', $columna,
        timestamptz '2000-01-01 00:00:00+00') AS h, count(*) AS n FROM $t WHERE $filtro GROUP BY 1) x ORDER BY 1") \
      || { echo "FALLO repaso $t $dia"; fallos=$((fallos+1)); continue; }
    bien=1
    while IFS=$'\t' read -r -u 8 h n antes v; do
      if [ "$h" = menos ]; then
        echo "repaso $t: $n horas con menos filas en la base que en su linea ($antes): podadas o danadas, no se tocan"; continue
      fi
      [ $hechas -lt "$MAX_HORAS" ] || { bien=0; break; }
      deshecha=
      if [ "$n" -lt "$antes" ]; then deshecha=$n; echo "repaso $t $h: una reposicion o su deshacer la dejo en $n filas despues de su linea, de $antes; se archiva la version $v"
      elif [ "$n" = "$antes" ]; then echo "repaso $t $h: sus $n filas se reescribieron despues de su linea; se archiva la version $v"
      else echo "repaso $t $h: la base tiene $n filas y su linea $antes; se archiva la version $v"; fi
      if una "$t" "$h" "$v" "$deshecha"; then hechas=$((hechas+1)); else fallos=$((fallos+1)); bien=0; fi
    done 8< <(tr '|' '\t' <<< "$horas" | awk -F'\t' -v OFS='\t' -v t="$t" -v d="$dia" '
      NR == FNR { if ($1 == t && (d == "-" || substr($2, 1, 10) == d)) { filas[$2] = $3; veces[$2]++; sellada[$2] = $6 } next }
      $1 == "" { next }
      { base[$1] = $2; mirado[substr($1, 1, 10)]; if (primera == "") primera = $1 }
      ($1 in filas) && ($2 + 0 > filas[$1] + 0 || ($2 + 0 == filas[$1] + 0 || $4 == "t") && $3 > sellada[$1]) { print $1, $2, filas[$1], veces[$1] + 1; sale[$1] }
      # sin particiones, la poda quita filas sueltas: hasta la primera hora que queda, incluida, tener menos es lo normal
      END { for (h in filas) if (filas[h] + 0 > base[h] + 0 && !(h in sale) && (d != "-" || (h > primera && substr(h, 1, 10) in mirado))) {
              menos++; if (cual == "" || h < cual) cual = h }
            if (menos) print "menos", menos, "la primera, " cual ": base " base[cual] + 0 ", linea " filas[cual], 0 }' "$M" -)
    [ $bien = 1 ] || continue
    awk -F'\t' -v OFS='\t' -v t="$t" -v d="$dia" -v c="$cuenta" '!($1 == t && $2 == d) { print } END { print t, d, c }' "$visto" > "$visto.tmp" \
      && mv -f "$visto.tmp" "$visto"
  done 7< <(awk -F'\t' -v OFS='\t' '
    FILENAME == ARGV[1] { if (FNR > 1) { k = $1 SUBSEP substr($2, 1, 10); suma[k] += $3 - ultima[$1, $2]; ultima[$1, $2] = $3 } next }
    FILENAME == ARGV[2] { visto[$1, $2] = $3; next }
    $1 != "" && visto[$1, $2] != $3 && $3 != (suma[$1, $2] + 0) ":0" { print $0, visto[$1, $2] }' "$M" "$visto" - <<< "$lista")
}

if [ "${1:-}" = senales ]; then
  [[ $# = 2 && $2 =~ ^[0-9]{4}-(0[1-9]|1[0-2])$ ]] || exit 2
  h="$2-01T00:00:00Z"
  # Medido en 140: un outcome cambio hasta 7 d 5 h despues del fin de mes de su observacion y una final_visibility
  # nacio hasta 10 d 16 h despues; un mes archivado antes quedaria cambiado tras su archivo.
  MADUREZ_DIAS=20
  if [ "$(date -u -d "$2-01 00:00 UTC +1 month +$MADUREZ_DIAS days" +%s)" -gt "$(date -u +%s)" ]; then
    echo "mes $2 cerrado hace menos de $MADUREZ_DIAS dias: no se archiva"; exit 0
  fi
  v=999999   # version = 1 + las veces que esta listada la tabla menos listada (un mes a medias se completa)
  for t in "${SENALES[@]}"; do n=$(grep -c -P "^$t\t$h\t" "$M"); [ "$n" -lt "$v" ] && v=$n; done
  v=$((v+1))
  for t in "${SENALES[@]}"; do una "$t" "$h" "$v" || exit 1; done
  hechas=0; fallos=0
else
if [ $# -eq 2 ]; then una "$1" "$2"; exit $?; fi
ahora=$(date -u -d '-10 min' +%Y-%m-%dT%H:00:00Z); hechas=0; fallos=0   # solo horas cerradas hace >= 10 min (minutos escritos tarde)
for t in "${TABLAS[@]}"; do
  # min(ts) POR SIMBOLO: cinta, celdas, libro y DECIDE no tienen indice que empiece por ts y el min(ts) plano barria
  # todas sus particiones en cada pase (la cinta, 1865 MB); asi va por (symbol, ...) en ~1 ms (campana 147, P2)
  fin=$ahora
  if [ "$t" = libro_minuto ] || [ "$t" = libro_reposicion ]; then
    # Su clave empieza por el tiempo. No sellar en el manifiesto una hora que el relleno todavia no ha terminado de copiar.
    columna=${TIEMPO[$t]:-ts}
    limites=$(sql140 "SELECT to_char(min($columna), 'YYYY-MM-DD\"T\"HH24:00:00\"Z\"'),
                            to_char(max($columna), 'YYYY-MM-DD\"T\"HH24:00:00\"Z\"') FROM $t") \
      || { echo "FALLO limites $t"; fallos=$((fallos+1)); continue; }
    IFS='|' read -r primera ultima <<< "$limites"
    [[ "$ultima" < "$fin" ]] && fin=$ultima
  else
    primera=$(sql140 "WITH RECURSIVE s AS (SELECT min(symbol) AS v FROM $t UNION ALL SELECT (SELECT min(symbol) FROM $t WHERE symbol > s.v) FROM s WHERE s.v IS NOT NULL)
    SELECT to_char(date_trunc('hour', min(m)), 'YYYY-MM-DD\"T\"HH24:00:00\"Z\"') FROM (SELECT (SELECT min(ts) FROM $t WHERE symbol = s.v) AS m FROM s WHERE s.v IS NOT NULL) x") \
      || { echo "FALLO min $t"; fallos=$((fallos+1)); continue; }
  fi
  [ -n "$primera" ] || continue
  h=$primera
  while [ "$h" \< "$fin" ] && [ $hechas -lt "$MAX_HORAS" ]; do
    if ! grep -q -P "^$t\t$h\t" "$M"; then
      if una "$t" "$h"; then hechas=$((hechas+1)); else fallos=$((fallos+1)); fi
    fi
    h=$(date -u -d "${h/T/ } +1 hour" +%Y-%m-%dT%H:00:00Z)
  done
done
repasa
fi
# el MANIFIESTO, copiado DENTRO de 140 (solo lectura para el arnes, que lo lee por el canal que ya tiene: bin/prod)
pct exec $CT -- mkdir -p /var/lib/coinalyze/archivo && pct push $CT "$M" /var/lib/coinalyze/archivo/MANIFIESTO.tsv && pct exec $CT -- chmod 0644 /var/lib/coinalyze/archivo/MANIFIESTO.tsv \
  && echo "manifiesto copiado a 140:/var/lib/coinalyze/archivo/MANIFIESTO.tsv" || { echo "FALLO al copiar el manifiesto a 140"; fallos=$((fallos+1)); }
echo "fin $(date -u +%FT%TZ) · horas archivadas en esta pasada $hechas · fallos $fallos · manifiesto $(($(wc -l < "$M") - 1)) lineas · disco $(df -h $D | tail -1 | awk '{print $4}') libres"
[ $fallos -eq 0 ]
