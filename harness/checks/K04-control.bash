#!/bin/bash
# K04-control · la rama derivados_sin_muestra de K04 acepta los huecos que declara app/derivados.py y ninguno mas (L68-R).
#
# K04 corre ENTERO contra una base desechable k04_ctl_<pid> con sql/schema.sql del arbol: lo unico de mentira es el
# prodsql, que pregunta a esa base. Cada caso deja en data_gap SOLO sus filas y mira el rc y la cifra que K04 da. Las horas
# son fijas (los vencimientos del 2026-12-25 y del 2027-03-26): la tabla lleva una particion por defecto y nada de esto mira
# el reloj de hoy. Las otras ramas de K04 no se prueban aqui.
#
# K04_CTL_DSN: la base desde la que se crea la desechable (por defecto postgres, por el socket local).
# NO LLEVA .sh A PROPOSITO: bin/verify globea checks/*.sh.
set -uo pipefail
AQUI=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 2
CHK="$AQUI/K04-huecos.sh"
ESQUEMA="$AQUI/../../sql/schema.sql"
for f in "$CHK" "$ESQUEMA"; do [ -r "$f" ] || { echo "NO MEDIDO: falta $f"; exit 2; }; done
DSN=${K04_CTL_DSN:-postgresql:///postgres?host=/var/run/postgresql}
DB="k04_ctl_$$"
export K04_CTL_BASE
K04_CTL_BASE=$(printf '%s' "$DSN" | sed -E "s#^(postgres(ql)?://[^/]*/)[^?]*#\1$DB#")
T=$(mktemp -d) || exit 2
limpia() { psql -X -q -d "$DSN" -c "DROP DATABASE IF EXISTS $DB" >/dev/null 2>&1; rm -rf "$T"; }
trap limpia EXIT
trap 'exit 143' INT TERM
psql -X -q -d "$DSN" -c "CREATE DATABASE $DB" || { echo "NO MEDIDO: no pude crear $DB"; exit 2; }
sql() { psql -X -q -At -v ON_ERROR_STOP=1 -d "$K04_CTL_BASE" -c "SET timezone TO 'UTC'" -c "$1"; }
psql -X -q -v ON_ERROR_STOP=1 -d "$K04_CTL_BASE" -f "$ESQUEMA" >/dev/null 2>"$T/esquema" \
  && sql "CREATE TABLE k04_ctl_resto PARTITION OF derivados_vivo DEFAULT" \
  || { echo "NO MEDIDO: el esquema no entra: $(tail -1 "$T/esquema")"; exit 2; }
mkdir "$T/bin"
printf '#!/bin/sh\nPGOPTIONS="-c default_transaction_read_only=on -c timezone=UTC" exec psql -X -q -At -v ON_ERROR_STOP=1 -d "$K04_CTL_BASE" -c "$1"\n' > "$T/bin/prodsql"
chmod +x "$T/bin/prodsql"

pasan=0; total=0
caso() {  # nombre · rc esperado · texto esperado · [check]
  local sal rc
  sal=$(K04_HARNESS="$T" bash "${4:-$CHK}" 2>&1); rc=$?
  total=$((total + 1))
  if [ "$rc" = "$2" ] && printf '%s' "$sal" | grep -qF -- "$3"; then pasan=$((pasan + 1)); echo "  PASA  $1"
  else echo "  FALLA $1 · rc=$rc (se esperaba $2 y «$3»): $sal"; fi
}
bueno() { caso "$1" 0 "VERDE sobre $2 fila(s)"; }
malo() { caso "$1" 1 "$2 archivados cuya prueba no se sostiene"; }

lee() {  # venue simbolo hora(ts) [recibido]: una fila leida de verdad
  local f="NULL, NULL"
  case "$2" in BTC|ETH|SOL) f="0.0001, '$3'::timestamptz + interval '1 hour'" ;; esac
  sql "INSERT INTO derivados_vivo VALUES ('$3', '${4:-$3}', '$1', '$2', 10, 1000, 100, 100, $f)"
}
hueco() {  # venue simbolo desde hasta [evidencia] [mercado] [granularidad] [feed]
  sql "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
                            detection_source,status,resolved_at,resolution_reason,recovery_metadata)
       VALUES ('${8:-derivados}','event_stream','$1','${6:-trimestral}','$2','${7:-1min}','$3','$4','${5:-collector_outage}',
               'control','app.derivados','unrecoverable',now(),'control',
               '{\"method\": \"derivados_sin_muestra\", \"tabla\": \"derivados_vivo\"}')"
}
solo() { sql "TRUNCATE data_gap"; hueco "$@"; }

BI=binance_usdm; BL=bybit_linear; BV=bybit_inverse
D=2026-12-24T10
TRECE="$BI:BTCUSDT_261225 $BI:BTCUSDT_270326 $BI:ETHUSDT_261225 $BI:ETHUSDT_270326
       $BL:BTCUSDT-25DEC26 $BL:BTCUSDT-26MAR27 $BL:ETHUSDT-25DEC26 $BL:ETHUSDT-26MAR27 $BL:SOLUSDT-25DEC26
       $BV:BTCUSDZ26 $BV:BTCUSDH27 $BV:ETHUSDZ26 $BV:ETHUSDH27"
lee $BI BTC 2026-12-20T00:00:00Z; lee $BI BTC ${D}:00:00Z
for x in $TRECE; do lee "${x%%:*}" "${x#*:}" ${D}:00:31Z; done

echo "LO QUE DECLARA EL SERVICIO"
for x in $TRECE; do hueco "${x%%:*}" "${x#*:}" ${D}:00:31Z ${D}:05:31Z; done
bueno "una parada: los 13 contratos" 13
sed "s/WHEN 'derivados_sin_muestra' THEN/WHEN 'otro' THEN/" "$CHK" > "$T/sin-rama.sh"
caso "la misma parada sin la rama: los 13 sin prueba" 1 "13 archivados cuya prueba" "$T/sin-rama.sh"
solo $BI BTC ${D}:00:00Z ${D}:00:25Z source_failure perp 5s
bueno "un perpetuo" 1

echo "EL VENCIMIENTO, EN LAS TRES FORMAS DEL NOMBRE"
for x in $BI:BTCUSDT_261225 $BL:BTCUSDT-25DEC26 $BV:BTCUSDZ26; do
  solo "${x%%:*}" "${x#*:}" 2026-12-25T07:55:31Z 2026-12-25T08:00:00Z source_failure
  bueno "${x#*:} hasta su vencimiento" 1
  solo "${x%%:*}" "${x#*:}" 2026-12-25T07:55:31Z 2026-12-25T08:00:01Z source_failure
  malo "${x#*:} un segundo mas alla" 1
  solo "${x%%:*}" "${x#*:}" 2026-12-25T08:00:31Z 2026-12-25T08:05:31Z
  malo "${x#*:} ya vencido en ese minuto" 1
done
solo $BV BTCUSDH27 2027-03-26T07:55:31Z 2027-03-26T08:00:00Z
bueno "BTCUSDH27: el ultimo viernes de marzo" 1
solo $BV BTCUSDH27 2027-03-26T07:55:31Z 2027-03-26T08:00:01Z
malo "BTCUSDH27: y ni un segundo mas" 1
# junio (LR2): leido como otro mes, el vencimiento se corre a los dos lados. Los tres a la vez, en las tres formas
JUNIO="$BI:ETHUSDT_270625 $BL:ETHUSDT-25JUN27 $BV:ETHUSDM27"
for x in $JUNIO; do lee "${x%%:*}" "${x#*:}" 2027-06-25T07:55:31Z; done
sql "TRUNCATE data_gap"; for x in $JUNIO; do hueco "${x%%:*}" "${x#*:}" 2027-06-25T07:55:31Z 2027-06-25T08:00:00Z; done
bueno "los de junio hasta su vencimiento" 3
sql "TRUNCATE data_gap"; for x in $JUNIO; do hueco "${x%%:*}" "${x#*:}" 2027-06-25T07:55:31Z 2027-06-25T08:00:01Z; done
malo "los de junio: y ni un segundo mas" 3

echo "UN CONTRATO QUE NO SE CONOCE"
solo $BI BTCUSDT_270625 ${D}:00:31Z ${D}:05:31Z; malo "bien escrito y sin una sola fila en la tabla" 1
solo $BI BTCUSDT_270625 2026-12-22T10:00:31Z 2026-12-22T10:05:31Z; malo "ni entre la primera fila de la tabla y la ultima" 1
solo $BL BTCUSDT_270326 ${D}:00:31Z ${D}:05:31Z; malo "conocido, pero en otro venue" 1
for s in XRPUSDT_261225 BTCUSDT_270129 BTCUSDT_269999 BTCUSDT; do
  solo $BI $s 2026-12-01T10:00:31Z 2026-12-01T10:05:31Z; malo "$s no es el nombre de un trimestral" 1
done
solo $BI BTCUSDT_261225 ${D}:00:31Z ${D}:05:31Z collector_outage perp 5s; malo "un trimestral declarado como perpetuo" 1
solo $BI BTCUSDT_261225 ${D}:00:31Z ${D}:05:31Z collector_outage trimestral 1min orderflow; malo "de otro feed" 1

echo "LO QUE DICE LA TABLA"
lee $BI ETHUSDT_270326 ${D}:05:30.9Z ${D}:05:31Z
solo $BI ETHUSDT_270326 ${D}:00:31Z ${D}:05:31Z; bueno "una fila en cada borde" 1
solo $BI ETHUSDT_270326 ${D}:00:31Z ${D}:05:31.1Z; malo "una fila dentro" 1
lee $BL SOL ${D}:03:00Z
solo $BI SOL ${D}:00:31Z ${D}:05:31Z source_failure perp 5s; malo "un perpetuo sin una sola fila en su venue" 1
lee $BI SOL ${D}:00:31Z
solo $BI SOL ${D}:00:31Z ${D}:05:31Z source_failure perp 5s; bueno "la fila de dentro es de otro venue" 1
solo $BL SOL ${D}:00:31Z ${D}:05:31Z source_failure perp 5s; malo "y al otro venue si lo desmiente" 1
sql "TRUNCATE data_gap"; hueco $BI ETHUSDT_270326 ${D}:00:31Z ${D}:05:31Z; hueco $BI ETHUSDT_270326 ${D}:00:32Z ${D}:06:31Z
malo "uno bueno y uno falso: cuenta el falso" 1
lee $BI ETHUSDT_261225 ${D}:10:30Z ${D}:10:31Z
solo $BI ETHUSDT_261225 ${D}:10:30Z ${D}:15:31Z; bueno "la parada empieza en la ts de su ultima fila, recibida despues" 1
lee $BI BTCUSDT_270326 ${D}:20:31.2Z ${D}:20:31Z
solo $BI BTCUSDT_270326 ${D}:20:31Z ${D}:25:31Z source_failure; bueno "el corte empieza al recibir una fila con la hora del venue adelantada" 1
solo $BI ETHUSDT_270326 ${D}:01:31Z ${D}:06:31Z queue_full; bueno "cola llena: la fila siguiente llega al acabar la cadencia" 1
solo $BI ETHUSDT_270326 ${D}:01:31Z ${D}:06:31.1Z queue_full; malo "cola llena: una fila antes de la ultima cadencia" 1
solo $BI BTCUSDT_260925 2026-09-01T10:00:31Z 2026-09-01T10:05:31Z; bueno "de antes de la poda, sin filas ya de ese contrato" 1
sql "DROP TABLE derivados_vivo CASCADE"; malo "sin la tabla la rama no existe, y K04 mide igual" 1

echo "K04-control: $pasan de $total pasan"
[ "$pasan" = "$total" ]
