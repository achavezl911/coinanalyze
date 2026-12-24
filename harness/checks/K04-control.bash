#!/bin/bash
# K04-control · la rama derivados_sin_muestra de K04 acepta los huecos que declara app/derivados.py y ninguno mas (L68-R),
# las de orderflow (orderflow_sin_cobertura y orderflow_tope), los de app/orderflow.py y ninguno mas, y
# liquidaciones_sin_eventos, los que cierra scripts/recupera_huecos.py y ninguno mas (L76-A).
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
echo "LA CINTA QUE NO CUPO (L76-A)"
O=2026-12-20T10
cob() {  # minuto(HH:MM con el dia de $O, o entero) segundos operaciones [venue] [simbolo]
  sql "INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)
       VALUES ('$1','${4:-binance_usdm}','${5:-BTC}',$2,$3,true)"
}
tope() {  # metodo desde hasta motivo [evidencia]
  sql "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
                            detection_source,status,resolved_at,resolution_reason,recovery_metadata)
       VALUES ('orderflow','event_stream','binance_usdm','perp','BTC','event','$2','$3','${5:-queue_full}','$4',
               'app.orderflow','unrecoverable',now(),'control',
               jsonb_build_object('method','$1','tabla','orderflow_cobertura'))"
}
uno() { sql "TRUNCATE data_gap"; tope "$@"; }
CUENTA="orderflow: 512 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras"
TIRADO="orderflow: el minuto no cupo en la memoria (MINUTOS_TOPE)"
OT=orderflow_tope; OS=orderflow_sin_cobertura
cob ${O}:00:00Z 60 900; cob ${O}:01:00Z 60 1; cob ${O}:02:00Z 60 0; cob ${O}:03:00Z 59 700; cob ${O}:04:00Z 0 0
for m in $OT $OS; do
  uno $m ${O}:00:00Z ${O}:02:00Z "$CUENTA"; bueno "$m: dos minutos de 60 s con operaciones" 1
  uno $m ${O}:01:00Z ${O}:03:00Z "$CUENTA"; malo "$m: uno de los dos no tuvo ninguna operacion" 1
  uno $m ${O}:00:00Z ${O}:01:00Z "$TIRADO"; malo "$m: 60 s y sin cuenta" 1
  uno $m ${O}:00:00Z ${O}:01:00Z "${CUENTA/512/0}"; malo "$m: 60 s y una cuenta de cero" 1
  uno $m ${O}:00:00Z ${O}:01:00Z "$CUENTA" disconnect; malo "$m: 60 s y no es queue_full" 1
  uno $m ${O}:00:00Z ${O}:00:30Z "$CUENTA"; malo "$m: sin alinear a minuto" 1
  uno $m ${O}:05:00Z ${O}:06:00Z "$CUENTA"; malo "$m: un minuto de hoy sin fila de cobertura: no se escribio" 1
done
uno $OT ${O}:03:00Z ${O}:04:00Z "$CUENTA"; malo "$OT: con 59 s lo que falta es cobertura" 1
uno $OS ${O}:03:00Z ${O}:04:00Z "$CUENTA"; bueno "$OS: con 59 s, el metodo de siempre" 1
uno $OS ${O}:04:00Z ${O}:05:00Z "$TIRADO"; bueno "$OS: el minuto tirado entero, con 0 s y sin cuenta" 1
uno $OS ${O}:03:00Z ${O}:05:00Z "$CUENTA" disconnect; bueno "$OS: un corte, como siempre" 1
sql "DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < '${O}:02:00Z'"  # la poda: los de 60 s, y solo esos
for m in $OT $OS; do
  uno $m ${O}:00:00Z ${O}:02:00Z "$CUENTA"
  caso "$m: podada y con su cuenta, aparte" 0 "aparte: 1 fila(s) queue_full con la cobertura ya podada, juzgadas solo por la cuenta que guardan (512 "
  uno $m ${O}:00:00Z ${O}:02:00Z "$TIRADO"; malo "$m: podada y sin cuenta" 1
done
tope $OT ${O}:01:00Z ${O}:02:00Z "$CUENTA"
caso "una podada buena y otra sin cuenta: ROJO por una, y la buena aparte" 1 "1 archivados cuya prueba no se sostiene al re-derivarla · aparte: 1 fila(s)"
sed "s/WHEN 'orderflow_tope' THEN/WHEN 'otro' THEN/" "$CHK" > "$T/sin-tope.sh"
uno $OT ${O}:00:00Z ${O}:02:00Z "$CUENTA"
caso "sin la rama, el metodo nuevo no pasa" 1 "1 archivados cuya prueba" "$T/sin-tope.sh"
sql "DELETE FROM orderflow_cobertura"
malo "con la tabla vacia no se sabe que se podo" 1

echo "LAS LIQUIDACIONES EN QUE NO HUBO NADA QUE PERDER (L76-A)"
S=BTCUSDT_PERP.A
sql "INSERT INTO market_assets(base_asset) VALUES('BTC'),('ETH') ON CONFLICT DO NOTHING;
     INSERT INTO symbols(symbol,base_asset) VALUES('$S','BTC'),('ETHUSDT_PERP.A','ETH') ON CONFLICT DO NOTHING;
     CREATE TABLE IF NOT EXISTS k04_ctl_liq PARTITION OF liquidations_realtime DEFAULT"
evento() {  # hora [venue] [simbolo]
  sql "INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id)
       VALUES ('$1','${3:-$S}','${2:-binance}','long',500,100,5,'ev-$1-${2:-binance}-${3:-$S}')"
}
cubo() { sql "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES ('$1','${3:-$S}','5min',$2,0)"; }  # hora usd [simbolo]
PRUEBA='{"method":"liquidaciones_sin_eventos","eventos":0,"agregado_usd":0,"evento_antes":"2026-12-20T09:58:00Z",
         "evento_despues":"2026-12-20T10:41:00Z","agregado_antes":"2026-12-20T09:55:00Z","agregado_despues":"2026-12-20T10:40:00Z"}'
liq() {  # [prueba] [evidencia] [feed] · el hueco es siempre [10:02, 10:38)
  sql "TRUNCATE data_gap;
       INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
                            detection_source,status,resolved_at,resolution_reason,recovery_metadata)
       VALUES ('${3:-liquidations}','event_stream','binance','perpetual','$S','event','${O}:02:00Z','${O}:38:00Z',
               '${2:-collector_outage}','control','control','unrecoverable',now(),'control',\$j\$${1:-$PRUEBA}\$j\$)"
}
evento 2026-12-20T09:58:00Z; evento ${O}:41:00Z; cubo 2026-12-20T09:55:00Z 500; cubo ${O}:40:00Z 500
liq; bueno "cero eventos y cero agregado, con filas a los dos lados" 1
evento ${O}:20:00Z bybit; cubo ${O}:20:00Z 900 ETHUSDT_PERP.A
liq; bueno "lo de otro venue y el agregado de otro simbolo no lo desmienten" 1
evento ${O}:38:00Z; evento 2026-12-20T10:01:59Z; cubo ${O}:15:00Z 0
liq; bueno "el borde: un evento en el fin y otro un segundo antes del inicio; un cubo de cero" 1
sql "BEGIN; DELETE FROM liquidations_realtime WHERE ts='${O}:38:00Z'; COMMIT"
liq "$PRUEBA" queue_full; malo "un evento tirado por la cola no se cierra nunca asi" 1
liq "$PRUEBA" collector_outage orderflow; malo "otro feed" 1
liq "${PRUEBA/\"eventos\":0/\"eventos\":3}"; malo "la fila misma dice que hubo eventos" 1
liq "${PRUEBA/\"agregado_usd\":0/\"agregado_usd\":1}"; malo "la fila misma dice que hubo liquidaciones" 1
liq "${PRUEBA/evento_antes/nada}"; malo "sin la marca de antes: la tabla podia no llegar ahi" 1
liq "${PRUEBA/09:55:00/09:58:00}"; malo "el cubo de antes toca el hueco" 1
liq "${PRUEBA/10:40:00/10:35:00}"; malo "el cubo de despues empieza dentro" 1
liq '{"method":"liquidaciones_sin_eventos"}'; malo "el metodo solo, sin prueba" 1
sed "s/WHEN 'liquidaciones_sin_eventos' THEN/WHEN 'otro' THEN/" "$CHK" > "$T/sin-liq.sh"
liq; caso "sin la rama, el metodo nuevo no pasa" 1 "1 archivados cuya prueba" "$T/sin-liq.sh"
cubo ${O}:35:00Z 1; liq; malo "el agregado, 1 USD en el ultimo cubo que lo toca" 1
sql "DELETE FROM liquidations WHERE ts='${O}:35:00Z'"; cubo ${O}:00:00Z 1; liq; malo "y en el primero" 1
sql "DELETE FROM liquidations WHERE ts='${O}:00:00Z'"; liq; bueno "quitado, vuelve a sostenerse" 1
evento ${O}:02:00Z binance ETHUSDT_PERP.A; liq; malo "un evento del venue en el primer instante, de otro simbolo" 1
sql "TRUNCATE liquidations_realtime, liquidations"; liq; bueno "podadas las dos tablas, vale lo que la fila guarda" 1

echo "LAS LIQUIDACIONES CUYOS SUCESOS SE PERDIERON Y CUYO IMPORTE SE SABE (L76A-N2)"
D=${O%T*}
evento ${D}T09:58:00Z; evento ${O}:41:00Z; cubo ${D}T09:55:00Z 500; cubo ${O}:05:00Z 700.1; cubo ${O}:35:00Z 300; cubo ${O}:40:00Z 500
PERDIDO='{"method":"liquidaciones_sucesos_perdidos","eventos":0,"agregado_de":"binance","agregado_usd":1000.1,"largos_usd":1000.1,
          "cortos_usd":0,"cubos":[["'${O}':05Z",700.1,0],["'${O}':35Z",300,0]],"evento_antes":"'${D}'T09:58:00Z",
          "evento_despues":"'${O}':41:00Z","agregado_antes":"'${D}'T09:55:00Z","agregado_despues":"'${O}':40:00Z"}'
perdido() {  # [prueba] [evidencia] [cuanto despues de acabar se cerro]
  liq "${1:-$PERDIDO}" "${2:-collector_outage}"; sql "UPDATE data_gap SET resolved_at = end_ts + interval '${3:-10 days}'"
}
perdido; bueno "los cubos guardados son los de la tabla" 1
sed "s/WHEN 'liquidaciones_sucesos_perdidos' THEN/WHEN 'otro' THEN/" "$CHK" > "$T/sin-perdidos.sh"
caso "sin la rama, el metodo nuevo no pasa" 1 "1 archivados cuya prueba" "$T/sin-perdidos.sh"
perdido "$PERDIDO" queue_full; malo "un evento tirado por la cola sigue con su regla" 1
perdido "$PERDIDO" collector_outage "9 days"; malo "cerrado a los nueve dias justos" 1
perdido "$PERDIDO" collector_outage "9 days 1 second"; bueno "y un segundo despues" 1
perdido "${PERDIDO//binance/bybit}"; malo "el agregado no es de esa bolsa" 1
perdido "${PERDIDO/\"agregado_usd\":1000.1/\"agregado_usd\":1000.2}"; malo "la suma no es la de sus cubos" 1
perdido "${PERDIDO/:35Z/:45Z}"; malo "un cubo guardado que no toca el hueco" 1
perdido "$(sed 's/"cubos":.*\]\],//' <<< "$PERDIDO")"; malo "sin los cubos" 1
perdido '{"method":"liquidaciones_sucesos_perdidos"}'; malo "el metodo solo, sin prueba" 1
sql "UPDATE liquidations SET long_liq=300.01 WHERE ts='${O}:35:00Z'"; perdido; malo "el agregado cambio despues de cerrarlo" 1
sql "UPDATE liquidations SET long_liq=300 WHERE ts='${O}:35:00Z'"; cubo ${O}:20:00Z 1; perdido; malo "y un cubo que no estaba" 1
sql "DELETE FROM liquidations WHERE ts='${O}:20:00Z'"; perdido; bueno "quitado, vuelve a sostenerse" 1
evento ${O}:20:00Z; perdido; malo "un suceso que llega tarde, dentro" 1
sql "DELETE FROM liquidations_realtime WHERE ts='${O}:20:00Z'; DELETE FROM liquidations WHERE ts < '${O}:10:00Z'"
cubo ${O}:10:00Z 0
perdido; bueno "podada la tabla a mitad, se comparan los que quedan" 1
sql "DELETE FROM liquidations WHERE ts='${O}:35:00Z'"; perdido; malo "y uno de los que quedaban ya no esta" 1
sql "TRUNCATE liquidations_realtime, liquidations"; perdido; bueno "podadas las dos tablas, vale lo que la fila guarda" 1

echo "LA COLA QUE YA SE OIA, Y LA BOLSA QUE EL AGREGADO NO CUBRE (HUE1-S)"
evento ${D}T09:58:00Z; evento ${O}:41:00Z; cubo ${D}T09:55:00Z 500; cubo ${O}:05:00Z 700.1; cubo ${O}:35:00Z 300; cubo ${O}:40:00Z 500
OIDA="${PERDIDO/\"eventos\":0/\"eventos\":0,\"oido_desde\":\"$O:37:58Z\"}"
evento ${O}:37:58Z; perdido; malo "un suceso en la cola que la fila no dice" 1
perdido "$OIDA"; bueno "dicho, a dos segundos del final" 1
perdido "${OIDA/:37:58Z/:37:59Z}"; malo "dice otra hora" 1
evento ${O}:37:59Z; perdido "$OIDA"; malo "y otro en la cola" 1
sql "DELETE FROM liquidations_realtime WHERE ts IN ('${O}:37:58Z', '${O}:37:59Z')"; evento ${O}:37:57Z
perdido "${OIDA/:37:58Z/:37:57Z}"; malo "a tres segundos ya no es la cola" 1
sql "DELETE FROM liquidations_realtime WHERE ts='${O}:37:57Z'"
perdido "$OIDA"; malo "el suceso que dice no esta, y la tabla si llega ahi" 1
SIN='{"method":"liquidaciones_perdidas_sin_importe","eventos":0,"evento_antes":"'${D}'T09:58:00Z","evento_despues":"'${O}':41:00Z"}'
sin_importe() { perdido "${1:-$SIN}" "${2:-collector_outage}" "${3:-10 days}"; sql "UPDATE data_gap SET exchange='${4:-bybit}'"; }
sin_importe; bueno "de bybit: perdidos, sin importe" 1
sin_importe "$SIN" collector_outage "10 days" binance; malo "la bolsa que tiene agregado no puede usarlo" 1
sin_importe "$SIN" collector_outage "9 days"; malo "a los nueve dias justos" 1
sin_importe "$SIN" queue_full; malo "un evento tirado por la cola" 1
sin_importe "${SIN/\"eventos\":0/\"eventos\":0,\"agregado_usd\":0}"; malo "con un importe, aunque sea cero" 1
sin_importe "${SIN/evento_despues/nada}"; malo "sin la marca de despues" 1
sin_importe "$PRUEBA"; malo "cerrada «sin eventos» con el cero del agregado de otra bolsa" 1
evento ${O}:20:00Z; sin_importe; bueno "un suceso de binance no lo desmiente" 1
evento ${O}:20:00Z bybit; sin_importe; malo "uno de bybit, si" 1
sed "s/WHEN 'liquidaciones_perdidas_sin_importe' THEN/WHEN 'otro' THEN/" "$CHK" > "$T/sin-importe.sh"
sql "DELETE FROM liquidations_realtime WHERE ts='${O}:20:00Z'"; sin_importe
caso "sin la rama, el metodo nuevo no pasa" 1 "1 archivados cuya prueba" "$T/sin-importe.sh"
sql "TRUNCATE liquidations_realtime, liquidations"

sql "TRUNCATE data_gap"; hueco $BI BTCUSDT_260925 2026-09-01T10:00:31Z 2026-09-01T10:05:31Z
sql "DROP TABLE derivados_vivo CASCADE"; malo "sin la tabla la rama no existe, y K04 mide igual" 1

echo "K04-control: $pasan de $total pasan"
[ "$pasan" = "$total" ]
