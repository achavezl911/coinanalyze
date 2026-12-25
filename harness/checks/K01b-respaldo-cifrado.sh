#!/bin/bash
# K01b  el respaldo CIFRADO diario tiene que restaurar de verdad, y lo restaurado
# tiene que cuadrar contra 140. Es lo unico irreversible de la cola: si esto no vale,
# no hay vuelta atras de nada.
#
# La prueba de verdad NO se corre en cada verify: la corre cada domingo a las 19:30Z
# coinalyze-k01b.timer (deploy/143) con K01B_RESTAURA=1, o el operador a mano, y deja el
# resultado en estado/k01b.tsv; el check normal solo mira ese registro y ROJEA si el
# respaldo probado es viejo. Cuanto tarda NO esta medido a tamano de produccion (P17): la
# cifra de «~2 min» era de un volcado de 242 MB; la base de 140 pesa hoy 32 GB y el .enc
# 4,26 GB (operador, 2026-12-07). La da la primera corrida real, en seg_* del registro.
#
# T1 (fase 1, PR 6) · SE RESTAURA LA COPIA DEL ARCHIVO, LA QUE SOBREVIVE A 140 (P11), Y SOBRE
# EL DISCO DEL ARCHIVO: el 2026-11-29 fallo por espacio en el disco de 143 («could not extend
# file», y tambien los temporales de base/pgsql_tmp). CONTRATO DEL MONTAJE (lo hace el dueno):
#   /mnt/k01b          root 751, el directorio /mnt/archivo/k01b-143 del nodo
#   /mnt/k01b/copias   root 750: enlace duro a la ultima coinalyze-full-*.tar.gz.enc y su
#                      .enc.sha256 (640, grupo = root de 143). 143 NO ve el resto del archivo.
#   /mnt/k01b/ts       postgres 700: un TABLESPACE de Postgres (lo crea deploy/143/instala.sh)
#   /mnt/k01b/tmp      root 700: aqui se extrae el volcado, NUNCA en /tmp (es tmpfs en RAM)
# MANDOS: K01B_ORIGEN (copias), K01B_TABLESPACE (ts: la base y sus temporales van al TABLESPACE
# cuya LOCATION es este directorio), K01B_TMP (tmp), K01B_DESCIFRA (orden que lee el .enc por
# stdin y escribe el tar.gz por stdout; solo pruebas, y entonces exige K01B_REG), K01B_SHA140
# (orden que, con el nombre, imprime el .sha256 de 140; solo pruebas), K01B_MEMINFO,
# K01B_LOCK, K01B_MD5_MAX_BYTES (1 GiB), K01B_TABLAS (la lista de K104), K01B_REINTENTO_S (5). K01B_SOLO_VENTANA=<epoch> imprime cuantos segundos
# esperaria una consulta a 140 en ese instante y sale (prueba de la ventana).
# REGISTRO: <ts>\tOK|FALLO|SIN JUZGAR\t<fecha del .enc o ->\t<detalle> · origen=archivo
# enc=<nombre> seg_sha= seg_descifra= seg_restaura= seg_compara= tam_gb= base_gb=. Un SIN
# JUZGAR (falta el montaje, la copia, el TABLESPACE, memoria, o 140 no contesta) lleva la
# orden que falta y NO decide el veredicto: este sale de la ultima linea OK o FALLO.
#
# La clave NO sale de 140 y nadie la lee: el .enc del archivo entra por STDIN a
# `ssh 140 openssl enc -d ... -pass file:/etc/coinalyze/backup.key` y el tar.gz vuelve por
# stdout a `tar x` en /mnt/k01b/tmp. Antes de descifrar, el sha256 del .enc tiene que cuadrar
# con su .sha256 del archivo y, si 140 aun guarda uno con ese nombre, tambien con el.
#
# La referencia NO puede ser el propio respaldo -un volcado truncado tambien restaura
# y tambien cuenta-, asi que se compara md5 fila a fila de las particiones diarias YA
# CERRADAS contra las mismas particiones en 140. Todas las que haya en comun, no una
# elegida a dedo: la primera vez que corrio, la elegida a mano cuadraba y la de al
# lado no.
#
# EL rc DE pg_restore NO DICE QUE FALLO, Y DURANTE DOCE DIAS ESO FUE TODO LO QUE ESTE
# CHECK PUBLICO. El registro decia «rc=1» sobre un respaldo cuyo unico defecto eran 128
# filas hijas huerfanas: la restauracion crea las tablas y los datos y DESPUES falla al
# crear las 4 FK que esas filas violan. Asi que ahora el stderr NO se tira (era el
# `2>&1` de esta misma linea): se leen los nombres de lo que no se pudo crear, con su
# tabla, y se comprueba que la FK esta de verdad AUSENTE en lo restaurado. Es A71: un
# ROJO de restauracion se lee en el stderr, no en el rc.
#
# Y la cifra que pg_restore SI da no sirve. Medido en 143 el 2026-10-02 con 12 corridas
# (x1-tmp/c131/09-ensayo-cuenta.sh), con 0/1/2/3 FK rotas y --jobs 1/2/4:
#     FK rotas   1   2   3        "errors ignored on restore" con --jobs=1   1  2  3
#                                 "errors ignored on restore" con --jobs=2   2  4  6
#                                 "errors ignored on restore" con --jobs=4   2  4  6
# o sea que en paralelo -y este check usa --jobs=2- la cifra sale DOBLE. Las lineas
# `violates foreign key constraint "<fk>"` dieron el numero exacto en las 12. Por eso se
# cuenta por nombre y la cifra de pg_restore se cita entre parentesis, dicha inflada.
#
# LO QUE FALTA EN LA COPIA TAMBIEN SE MIRA (CTL1 F2, 2026-12-25). Se comparaba la INTERSECCION de las particiones diarias: un dia
# o una tabla entera que no estuviera en la copia no salia en ningun sitio, y un «140 no contesto» iba en la cola de un OK.
#   · una particion cerrada de 140 que no esta en la copia: FALLO;
#   · las demas tablas, por su cuenta de filas: si 140 tiene filas y la copia no la trae o la trae vacia, FALLO; con menos filas que
#     140, FALLO salvo las que crecen por el final (en K104-tablas.tsv, las que tienen columna de tiempo; y CRECEN). Con mas filas,
#     nada: la retencion borra en 140 despues de copiar. Las particiones del dia de la copia y las de despues no se miran;
#   · la que en 140 no tiene NI UNA fila de antes del dia de la copia (por su columna de tiempo de K104-tablas.tsv) nacio o se estreno
#     despues: se nombra y no falla. Entre la copia (09:19Z) y su prueba (19:30Z) cabe un despliegue. Y una particion cerrada que en 140
#     esta vacia no tiene nada que faltar;
#   · de una tabla solo se pide su count(*), nunca su contenido, y solo si el rol de lectura ya puede (has_table_privilege): la que
#     no puede leer se nombra y se mira solo si esta;
#   · lo que 140 no contesto, a la segunda, deja la corrida en SIN JUZGAR con su cuenta: ni OK ni FALLO.
set -uo pipefail
B=/srv/coinanalyze/harness; . "$B/env"
# EL REGISTRO ES ESTADO COMPARTIDO: un OK escrito aqui pone VERDE a K01b para todo el mundo.
# `K01B_REG` existe SOLO para poder demostrar el comparador sin tocar el registro de verdad, y
# cuando se usa la salida lo DICE. Una prueba que escribe en el registro de todos desde una
# rama sin auditar es exactamente la puerta que este check no puede tener.
REG=${K01B_REG:-$B/estado/k01b.tsv}
MARCA_REG=""
[ -n "${K01B_REG:-}" ] && MARCA_REG=" [registro DESVIADO a $REG por K01B_REG, no es el compartido]"
DIAS_MAX=${K01B_DIAS_MAX:-8}
# La base local donde aterriza el respaldo. Se parametriza para que el CONTROL pueda montar
# escenarios pequenos -una particion vaciada, una que no cuadra- sin bajar 242 MB cada vez.
BASE=${K01B_BASE:-coinalyze_k01b}
ORIGEN=${K01B_ORIGEN:-/mnt/k01b/copias}
TSDIR=${K01B_TABLESPACE:-/mnt/k01b/ts}
TMPD=${K01B_TMP:-/mnt/k01b/tmp}
MEMINFO=${K01B_MEMINFO:-/proc/meminfo}
MEM_MIN_KB=1572864                                    # 1,5 GiB: 143 comparte 6 GB con la CI
LOCK=${K01B_LOCK:-/run/lock/coinalyze-k01b.lock}
MD5_MAX=${K01B_MD5_MAX_BYTES:-1073741824}             # md5 fila a fila solo por debajo de 1 GiB en 140
MONTAJE="el dueno, en el nodo: pct set 143 -mp<N> /mnt/archivo/k01b-143,mp=/mnt/k01b (con copias/ root 750, ts/ postgres 700, tmp/ root 700)"

# NI 23:00Z-23:50Z NI EL MINUTO :01 PARA LAS CONSULTAS A 140 (C5): si toca, se espera. $1 = epoch UTC.
ventana_espera() {
  local hms h m s
  hms=$(date -u -d "@$1" +%H:%M:%S); h=$((10#${hms:0:2})); m=$((10#${hms:3:2})); s=$((10#${hms:6:2}))
  if [ "$h" -eq 23 ] && [ "$m" -lt 50 ]; then echo $(( (50 - m) * 60 - s ))
  elif [ "$m" -eq 1 ]; then echo $(( 60 - s ))
  else echo 0; fi
}
if [ -n "${K01B_SOLO_VENTANA:-}" ]; then ventana_espera "$K01B_SOLO_VENTANA"; exit 0; fi
# Dos intentos, y de uno que falla no se imprime nada: una respuesta a medias no es una respuesta.
p140() {
  local w o
  w=$(ventana_espera "$(date -u +%s)"); [ "$w" -gt 0 ] && sleep "$w"
  o=$("$B/bin/prodsql" "$1") || { sleep "${K01B_REINTENTO_S:-5}"; o=$("$B/bin/prodsql" "$1") || return; }
  [ -z "$o" ] || printf '%s\n' "$o"
}
TABLAS=${K01B_TABLAS:-$B/checks/K104-tablas.tsv}
# las que crecen sin tener en esa lista una columna de tiempo: marcas de hora hecha, sucesos y migraciones
CRECEN="orderflow_hora_hecha orderflow_minuto_hecha orderflow_orden_hecha external_api_rate_event schema_migration"
cuando() { awk -F'\t' -v t="$1" '$1 == t && $2 != "-" {print $2; exit}' "$TABLAS" 2>/dev/null; }
crece() { case " $CRECEN " in *" $1 "*) return 0 ;; esac; awk -F'\t' -v t="$1" '$1 == t && $2 != "-" {s=1} END {exit !s}' "$TABLAS"; }

if [ "${K01B_RESTAURA:-0}" = "1" ]; then
  # SALTAR LA RESTAURACION NO PUEDE ESCRIBIR EN EL REGISTRO DE TODOS. Sin descifrar ni
  # restaurar, esta corrida NO sabe si el respaldo restaura: solo ejercita el comparador. Que
  # pudiera dejar un OK compartido convertiria el mando de pruebas en una puerta para poner
  # VERDE a K01b sin respaldo ninguno.
  if [ "${K01B_SALTA_RESTAURA:-0}" = "1" ] && [ -z "${K01B_REG:-}" ]; then
    echo "NO MEDIDO: K01B_SALTA_RESTAURA solo se puede usar con K01B_REG apuntando a un" \
         "registro propio. Sin restaurar, esta corrida no sabe si el respaldo restaura y no" \
         "puede dejar un OK en el registro compartido."
    exit 2
  fi
  # LO MISMO PARA UN VOLCADO LOCAL. `K01B_DUMP` existe para que el control pueda ejercitar el
  # lector del stderr con un volcado de pocos KB en vez de bajar 242 MB de 140, y un volcado
  # que fabrica el control NO es el respaldo de produccion: su veredicto no puede tocar el
  # registro de todos.
  if [ -n "${K01B_DUMP:-}" ] && [ -z "${K01B_REG:-}" ]; then
    echo "NO MEDIDO: K01B_DUMP solo se puede usar con K01B_REG apuntando a un registro propio." \
         "Un volcado local no es el respaldo cifrado de 140 y no puede dejar su veredicto en el" \
         "registro compartido."
    exit 2
  fi
  # LAS COSTURAS DE PRUEBA, LO MISMO: un descifrador o un sha de 140 de mentira no prueban la
  # copia de produccion, y su veredicto no puede tocar el registro de todos.
  if { [ -n "${K01B_DESCIFRA:-}" ] || [ -n "${K01B_SHA140:-}" ]; } && [ -z "${K01B_REG:-}" ]; then
    echo "NO MEDIDO: K01B_DESCIFRA y K01B_SHA140 solo se pueden usar con K01B_REG apuntando a un registro" \
         "propio. Una costura de prueba no es la copia del archivo descifrada en 140."
    exit 2
  fi
  [ -n "${K01B_DESCIFRA:-}" ] && MARCA_REG="$MARCA_REG [DESCIFRADOR DE PRUEBA K01B_DESCIFRA, no la clave de 140]"
  # LA LIMPIEZA CORRE PASE, FALLE O LO MATEN. Lo largo va en segundo plano con `wait`: bash no
  # atiende un TERM mientras espera a un hijo en primer plano, y un pg_restore de horas dejaria
  # la base y el volcado en el disco del archivo hasta acabar.
  SP=""; HIJO=""; BORRA_BASE=no; MODO=local; COLA_T=""
  limpia() {
    if [ -n "$HIJO" ]; then pkill -TERM -P "$HIJO" 2>/dev/null; kill -TERM "$HIJO" 2>/dev/null; wait "$HIJO" 2>/dev/null; fi
    [ "$BORRA_BASE" = si ] && psql -X -q -d postgres -c "DROP DATABASE IF EXISTS $BASE WITH (FORCE)" >/dev/null 2>&1
    [ -n "$SP" ] && rm -rf -- "$SP"
  }
  trap limpia EXIT
  trap 'exit 143' TERM; trap 'exit 130' INT; trap 'exit 129' HUP
  fondo() { "$@" & HIJO=$!; wait "$HIJO"; local r=$?; HIJO=""; return "$r"; }
  restauro=si
  if [ "${K01B_SALTA_RESTAURA:-0}" = "1" ] || [ -n "${K01B_DUMP:-}" ]; then
    SP=$(mktemp -d /tmp/k01b.XXXXXX)
    RERR="$SP/pg_restore.err"; : > "$RERR"
  fi
  if [ "${K01B_SALTA_RESTAURA:-0}" = "1" ]; then
    fecha=${K01B_FECHA:-$(date -u +%Y%m%d)}
    rc=0
    restauro=no
    MARCA_REG="$MARCA_REG [RESTAURACION SALTADA: se reusa la base $BASE, esta corrida NO prueba que el respaldo restaure]"
    echo "comparador sobre la base $BASE, sin restaurar"
  elif [ -n "${K01B_DUMP:-}" ]; then
    [ -r "$K01B_DUMP" ] || { echo "NO MEDIDO: no puedo leer el volcado $K01B_DUMP"; exit 2; }
    fecha=${K01B_FECHA:-$(date -u +%Y%m%d)}
    MARCA_REG="$MARCA_REG [VOLCADO LOCAL $K01B_DUMP, no es el respaldo cifrado de 140]"
    echo "restaurando el volcado local $K01B_DUMP en $BASE" >&2
    BORRA_BASE=si
    psql -X -q -d postgres -c "DROP DATABASE IF EXISTS $BASE WITH (FORCE)" -c "CREATE DATABASE $BASE" >/dev/null 2>&1
    fondo pg_restore --no-owner --no-privileges --jobs=2 -d "$BASE" "$K01B_DUMP" >/dev/null 2>"$RERR"
    rc=$?
  else
    # --- LA COPIA DEL ARCHIVO (T1) ----------------------------------------------------------
    MODO=archivo; fecha=-; ENC_N=-; T_SHA=-; T_DES=-; T_RES=-; T_CMP=-; TAM=-; BGB=-
    cola_t() { printf 'origen=archivo enc=%s seg_sha=%s seg_descifra=%s seg_restaura=%s seg_compara=%s tam_gb=%s base_gb=%s' \
                 "$ENC_N" "$T_SHA" "$T_DES" "$T_RES" "$T_CMP" "$TAM" "$BGB"; }
    # SIN JUZGAR va al registro con la orden que falta y sale 2; no decide el veredicto (P2).
    sin_juzgar() { printf '%s\tSIN JUZGAR\t%s\t%s · %s\n' "$(date -u +%FT%TZ)" "$fecha" "$1" "$(cola_t)" >> "$REG"
                   echo "SIN JUZGAR: $1$MARCA_REG"; exit 2; }
    fallo() { printf '%s\tFALLO\t%s\t%s · %s\n' "$(date -u +%FT%TZ)" "$fecha" "$1" "$(cola_t)" >> "$REG"
              echo "FALLO: $1 · $(cola_t)$MARCA_REG"; exit 1; }
    hex64() { grep -oE '[0-9a-f]{64}' | sed -n 1p; }
    # DOS CORRIDAS NO: comparten la base y el directorio de trabajo. La que llega tarde no escribe.
    if ! { exec 9>>"$LOCK"; } 2>/dev/null || ! flock -n 9; then
      echo "SIN JUZGAR: otra corrida de K01b tiene el cerrojo $LOCK (o no puedo abrirlo); esta no hace nada$MARCA_REG"
      exit 2
    fi
    # CON EL CERROJO, LA BASE ES MIA: si quedo una de una corrida anterior (matada sin trap), fuera.
    BORRA_BASE=si
    psql -X -q -d postgres -c "DROP DATABASE IF EXISTS $BASE WITH (FORCE)" >/dev/null 2>&1
    mem=$(awk '/^MemAvailable:/ {print $2}' "$MEMINFO" 2>/dev/null)
    [ -n "$mem" ] || sin_juzgar "no puedo leer MemAvailable de $MEMINFO"
    [ "$mem" -ge "$MEM_MIN_KB" ] || sin_juzgar "MemAvailable $((mem / 1024)) MB, por debajo de 1,5 GB (143 la comparte con la CI): se repite a mano con K01B_RESTAURA=1 $0"
    for d in "$ORIGEN" "$TSDIR" "$TMPD"; do
      [ -d "$d" ] || sin_juzgar "falta el montaje del archivo: no existe $d. Lo monta $MONTAJE"
    done
    { [ -r "$ORIGEN" ] && [ -x "$ORIGEN" ] && [ -w "$TMPD" ]; } || sin_juzgar "no puedo leer $ORIGEN o escribir en $TMPD (soy $(id -un)): el montaje no tiene los duenos del contrato. Lo arregla $MONTAJE"
    enc=$(ls -1 "$ORIGEN"/coinalyze-full-*.tar.gz.enc 2>/dev/null | sort | sed -n '$p')
    [ -n "$enc" ] || sin_juzgar "no hay copia en $ORIGEN: la tarea de copias del nodo (dueno) deja ahi un enlace duro a la ultima coinalyze-full-*.tar.gz.enc y su .sha256"
    ENC_N=$(basename "$enc")
    fecha=$(printf '%s' "$ENC_N" | sed 's/coinalyze-full-\([0-9]\{8\}\)T.*/\1/')
    TAM=$(awk -v b="$(stat -c %s "$enc")" 'BEGIN { printf "%.2f", b / 1073741824 }')
    [ -r "$enc.sha256" ] || sin_juzgar "falta $ENC_N.sha256 en $ORIGEN: la tarea del nodo (dueno) lo deja junto al .enc"
    TS=$(psql -X -A -t -d postgres -c "SELECT spcname FROM pg_tablespace WHERE pg_tablespace_location(oid)='$TSDIR'" 2>/dev/null | sed -n 1p)
    [ -n "$TS" ] || sin_juzgar "no hay TABLESPACE sobre $TSDIR: el operador, como root, bash /srv/coinanalyze/repo/deploy/143/instala.sh (lo crea si $TSDIR existe)"
    echo "probando $ENC_N del archivo ($ORIGEN, $TAM GB), base $BASE en el TABLESPACE $TS ($TSDIR)" >&2
    # --- EL SHA256, ANTES DE DESCIFRAR (C4) ---
    t0=$(date +%s)
    s_enc=$(sha256sum "$enc" | hex64)
    T_SHA=$(( $(date +%s) - t0 ))
    s_arch=$(hex64 < "$enc.sha256")
    { [ -n "$s_enc" ] && [ "$s_enc" = "$s_arch" ]; } || fallo "sha256 del .enc (${s_enc:-ilegible}) distinto del de su .sha256 del archivo (${s_arch:-ilegible}): no se descifra"
    SSH="ssh -n -o BatchMode=yes -o ConnectTimeout=8 -i $PROD_SSH_KEY -o UserKnownHostsFile=$PROD_KNOWN_HOSTS $PROD_SSH_USER@$PROD_HOST"
    if [ -n "${K01B_SHA140:-}" ]; then s140=$("$K01B_SHA140" "$ENC_N" 2>/dev/null); r=$?
    elif [ -n "${K01B_DESCIFRA:-}" ]; then s140=""; r=0
    else s140=$($SSH "cat /var/backups/coinalyze/$ENC_N.sha256 2>/dev/null; true" 2>/dev/null); r=$?; fi
    [ "$r" -eq 0 ] || sin_juzgar "140 no contesta por ssh (rc=$r) y sin 140 no se descifra: se repite a mano con K01B_RESTAURA=1 $0"
    s140=$(printf '%s\n' "$s140" | hex64)
    if [ -n "$s140" ] && [ "$s140" != "$s_enc" ]; then
      fallo "sha256 del .enc del archivo ($s_enc) distinto del .sha256 de 140 ($s140): no se descifra"
    fi
    # --- DESCIFRAR EN 140, EN FLUJO (C3): el .enc entra por stdin, el tar.gz sale por stdout ---
    DESCIFRA=${K01B_DESCIFRA:-"ssh -o BatchMode=yes -o ConnectTimeout=8 -i $PROD_SSH_KEY -o UserKnownHostsFile=$PROD_KNOWN_HOSTS $PROD_SSH_USER@$PROD_HOST openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass file:/etc/coinalyze/backup.key"}
    SP=$(mktemp -d "$TMPD/k01b.XXXXXX") || sin_juzgar "no puedo crear un directorio en $TMPD"
    RERR="$SP/pg_restore.err"; : > "$RERR"
    # El volcado va en trozos numerados desde la NV-2 (database/coinalyze.dump.000001...) y entero en los respaldos de
    # antes; los dos conviven meses. `tar -O` los escribe seguidos, en el orden en que se guardaron: sale el volcado en
    # los dos casos, sin otra copia en el disco. Que no falte ninguno lo dice el sha256 del .enc, comprobado arriba.
    # De paso, y descomprimiendo una sola vez, se apuntan los nombres de TODO lo que hay dentro ($SP/dentro) y se saca
    # metadata/piezas.txt: de ahi sale si estan las piezas de la maquina y cuales no se dejaron copiar.
    mkdir "$SP/database" "$SP/piezas"
    descifra() {
      mkfifo "$SP/uno" "$SP/dos"
      tar tf - < "$SP/uno" > "$SP/dentro" 2>/dev/null & local uno=$!
      tar xf - -C "$SP/piezas" metadata/piezas.txt < "$SP/dos" 2>/dev/null & local dos=$!
      bash -c "$DESCIFRA" < "$enc" 2>"$SP/descifra.err" | gzip -dc 2>"$SP/gzip.err" | tee -p "$SP/uno" "$SP/dos" \
        | tar xOf - --wildcards 'database/coinalyze.dump*' > "$SP/database/coinalyze.dump" 2>"$SP/tar.err"
      local r=("${PIPESTATUS[@]}")
      [ "${r[1]}" = 0 ] || r[3]=${r[1]}
      echo "${r[0]} ${r[3]}" > "$SP/descifra.rc"
      wait "$uno" "$dos"
    }
    t0=$(date +%s)
    fondo descifra
    T_DES=$(( $(date +%s) - t0 ))
    read -r rd rt < "$SP/descifra.rc" 2>/dev/null || { rd=?; rt=?; }
    if [ "$rd" != 0 ] || [ "$rt" != 0 ] || [ ! -s "$SP/database/coinalyze.dump" ]; then
      [ -z "${K01B_DESCIFRA:-}" ] && [ "$rd" = 255 ] && sin_juzgar "el ssh a 140 cayo durante el descifrado (rc=255): se repite a mano con K01B_RESTAURA=1 $0"
      motivo=$(cat "$SP/descifra.err" "$SP/gzip.err" "$SP/tar.err" 2>/dev/null | grep -v '^\*\*\*' | tr '\n' ' ' | cut -c1-240)
      grep -qs 'No space left' "$SP/tar.err" && fallo "sin espacio en $TMPD al extraer el volcado (tar rc=$rt): $motivo"
      fallo "el descifrado o la extraccion del .enc fallo (descifrado rc=$rd, tar rc=$rt): $motivo"
    fi
    # --- RESTAURAR EN UNA BASE DEL TABLESPACE, Y SUS TEMPORALES TAMBIEN (C2) ---
    if ! psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "CREATE DATABASE $BASE TABLESPACE $TS" >/dev/null 2>"$SP/create.err"; then
      e=$(tr '\n' ' ' < "$SP/create.err" | cut -c1-240)
      case "$e" in *"No space left"*) fallo "sin espacio en el TABLESPACE $TS ($TSDIR) al crear la base: $e" ;; esac
      fallo "no pude crear la base $BASE en el TABLESPACE $TS: $e"
    fi
    export PGOPTIONS="${PGOPTIONS:-} -c temp_tablespaces=$TS"
    t0=$(date +%s)
    # EL STDERR NO SE TIRA: es lo unico que dice QUE no se pudo crear (cabecera de este fichero).
    fondo pg_restore --no-owner --no-privileges --jobs=2 -d "$BASE" "$SP/database/coinalyze.dump" >/dev/null 2>"$RERR"
    rc=$?
    T_RES=$(( $(date +%s) - t0 ))
    rm -rf -- "$SP/database"          # el volcado ya no hace falta: fuera de tmp/ antes de comparar
    BGB=$(psql -X -A -t -d postgres -c "SELECT round(pg_database_size('$BASE') / 1073741824.0, 2)" 2>/dev/null | sed -n 1p)
    if grep -qs 'No space left' "$RERR"; then
      fallo "sin espacio en el TABLESPACE $TS ($TSDIR): pg_restore rc=$rc con $(grep -c '^pg_restore: error:' "$RERR") error(es), el primero: $(grep -m1 'No space left' "$RERR" | cut -c1-200)"
    fi
    t_cmp0=$(date +%s)
  fi

  # --- QUE NO PUDO CREAR LA RESTAURACION, POR SU NOMBRE Y SU TABLA ------------------------
  # Una FK con hijas huerfanas no impide restaurar los datos: impide crear LA FK. El respaldo
  # queda «restaurado» con una promesa menos, y eso es exactamente lo que un rc=1 no dice.
  # SIN_CREAR sale de las lineas `violates foreign key constraint "<fk>"` ... `on table "<t>"`,
  # y de cada una se comprueba ADEMAS que la FK esta AUSENTE en lo restaurado: si estuviera,
  # la linea del stderr seria de otra cosa y no se puede afirmar que no se creo.
  SIN_CREAR=""; N_SIN_CREAR=0; OTROS=""; N_OTROS=0; DICE=""
  if [ "$restauro" = si ]; then
    DICE=$(grep -o 'errors ignored on restore: [0-9]*' "$RERR" | tail -1 | grep -o '[0-9]*$')
    pares=$(sed -n 's/.*on table "\([^"]*\)" violates foreign key constraint "\([^"]*\)".*/\1|\2/p' "$RERR" | sort -u)
    N_OTROS=$(grep -c '^pg_restore: error:' "$RERR")
    nfk=$(printf '%s' "$pares" | grep -c '|' )
    N_OTROS=$((N_OTROS - nfk)); [ "$N_OTROS" -ge 0 ] || N_OTROS=0
    # `awk 'n<3'` Y NO `head -3`, Y NO ES ESTILO. `head -3` sale tras la tercera linea y cierra
    # la tuberia; el `grep` de la izquierda se come un EPIPE y, si SIGPIPE esta IGNORADO -asi
    # corre lo que el operador lanza por `pct exec`-, escribe «write error: Broken pipe» por
    # STDERR. `verify:66` junta stderr con stdout y cita la PRIMERA linea, asi que un respaldo
    # con un stderr grande (mas de 64 KB de errores) dejaria el marcador de K01b con un «Broken
    # pipe» donde va el veredicto. Le paso a K104 con 85 KB y 31 recuentas; aqui el estado de la
    # tuberia no decide nada -va dentro de una asignacion- pero el MENSAJE si contamina.
    # `awk` lee toda su entrada: no hay cierre prematuro y no hay EPIPE posible.
    [ "$N_OTROS" -gt 0 ] && OTROS=$(grep '^pg_restore: error:' "$RERR" | grep -v 'violates foreign key constraint' \
                                    | awk 'n<3 {print substr($0,1,120); n++}' | tr '\n' ' ')
    for par in $pares; do
      [ -n "$par" ] || continue
      t=${par%%|*}; fk=${par##*|}
      cual=$(psql -X -A -t -d "$BASE" -c \
        "SELECT coalesce((SELECT n.nspname||'.'||c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relname='$t' AND c.relkind IN ('r','p') LIMIT 1),'?.$t')
                ||'|'||(SELECT count(*) FROM pg_constraint k WHERE k.conname='$fk' AND k.contype='f')" 2>/dev/null | grep '|' | head -1)
      tabla=${cual%%|*}; hay=${cual##*|}
      [ -n "$tabla" ] || tabla="?.$t"
      if [ "${hay:-0}" = "0" ]; then
        SIN_CREAR="$SIN_CREAR $tabla/$fk(AUSENTE)"
      else
        SIN_CREAR="$SIN_CREAR $tabla/$fk(pero EXISTE en lo restaurado: la linea no era esto)"
      fi
      N_SIN_CREAR=$((N_SIN_CREAR+1))
    done
  fi
  COLA_FK=" · $N_SIN_CREAR FK sin crear"
  [ -n "${SIN_CREAR// /}" ] && COLA_FK="$COLA_FK:$SIN_CREAR"
  [ "$N_OTROS" -gt 0 ] && COLA_FK="$COLA_FK · $N_OTROS error(es) de otra clase: $OTROS"
  [ -n "$DICE" ] && COLA_FK="$COLA_FK · pg_restore dijo \"errors ignored on restore: $DICE\", cifra INFLADA por --jobs=2 (medido: sale el doble)"
  [ "$restauro" = no ] && COLA_FK=" · FK sin crear: NO MEDIDO (no se restauro nada)"
  # Particiones diarias YA CERRADAS (fecha anterior a la del respaldo) presentes en
  # LAS DOS. Se comparan todas las que haya, no una elegida a dedo.
  # La lista de 140 trae el TAMANO de cada particion (decide md5 o count/min/max, abajo) y va con
  # TODO=1 porque con ~500 particiones pasa de los 8 KB a los que prodsql corta.
  declare -A TAM140=()
  lista140=$(TODO=1 p140 "SELECT tablename||'|'||pg_total_relation_size(format('%I.%I',schemaname,tablename)::regclass) FROM pg_tables WHERE schemaname='public' AND tablename ~ '_p[0-9]{8}\$' AND substring(tablename from '[0-9]{8}\$') < '$fecha' ORDER BY 1" 2>/dev/null)
  while IFS='|' read -r n z; do TAM140[$n]=$z; done < <(printf '%s\n' "$lista140" | grep -E '^[a-z][a-z0-9_]*\|[0-9]+$')
  # las tablas de la copia, todas: las que no son particiones diarias se miran al final, por su cuenta
  copia=$(psql -X -A -t -d "$BASE" -c "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1" 2>/dev/null) || copia=""
  copia=$(printf '%s\n' "$copia" | grep -E '^[a-z]' | sort)
  de140=$(printf '%s\n' "${!TAM140[@]}" | grep -E '^[a-z]' | sort)
  comunes=$(comm -12 <(printf '%s\n' "$copia") <(printf '%s\n' "$de140") | grep -E '^[a-z]')
  if [ -z "$de140" ] || [ -z "$copia" ]; then
    [ "$MODO" = archivo ] && sin_juzgar "ninguna particion cerrada en comun con 140 (o 140 no contesto a prodsql)"
    echo "NO MEDIDO: ninguna particion cerrada en comun con 140"; exit 2
  fi
  # Se compara SOLO el tramo que SIGUE VIVO en 140, no la particion entera. Motivo
  # medido el 2026-08-25: scalp_signal_snapshot_p20260822 tenia 6456 filas en el
  # respaldo y 5472 en 140, y no era un respaldo malo: la retencion habia borrado el
  # prefijo MAS VIEJO despues de hacerlo (min(ts) 18:00 en el respaldo, 21:41 en
  # 140; el max(ts) identico al microsegundo). Un respaldo tiene que ser un
  # SUPERCONJUNTO de lo que hoy queda; exigir igualdad exacta convierte la retencion
  # normal en un falso rojo. El tramo vivo si tiene que cuadrar byte a byte, y eso
  # sigue cazando un respaldo truncado: si a 140 le sobran filas ahi, no cuadra.
  # LO QUE LA RETENCION YA BORRO NO CONDENA AL RESPALDO. Medido el 2026-09-14 (COLA 123,
  # decision 2): la prueba dio FALLO sobre un respaldo que restaura bien, por DOS particiones
  # -futures_trades_realtime_p20260913 y liquidations_realtime_p20260913- que en 140 tenian CERO
  # filas porque la retencion de 12 h las habia vaciado esa manana. El defecto era de este
  # comparador: con 0 filas vivas `min(ts)` sale VACIO, el filtro del tramo vivo se apagaba solo
  # y se comparaba la PARTICION ENTERA -21693 filas contra 0-.
  #
  # Y no se arregla comparando igual: sobre una particion vacia en 140 el criterio
  # «el respaldo es SUPERCONJUNTO de lo que queda» se cumple SIEMPRE, asi que compararla no
  # dice nada ni a favor ni en contra. Se declara NO JUZGADA, CON SU NOMBRE, y no se cuenta.
  # Eso incluye el caso que antes «pasaba» por casualidad -orderbook_snapshot_p20260913, 0
  # filas en los dos lados-: dos vacios que coinciden no son una prueba de nada.
  # SIN RECORRER LA CINTA (T1): md5 fila a fila SOLO si la particion pesa menos de
  # K01B_MD5_MAX_BYTES (1 GiB) en 140. Por encima -orderflow_cinta_p*, decenas de GB- un
  # string_agg la leeria entera con 60 s de techo y la memoria de 140; ahi se compara
  # count(*) y min/max(ts) del tramo vivo, que caza un respaldo truncado o con filas de menos.
  fallos=""; probadas=0; vacias=""; sinvivas=0; n_md5=0; n_gr=0; mudas=""; n_mudas=0
  calla() { mudas="$mudas $1"; n_mudas=$((n_mudas+1)); }
  for t in $(comm -13 <(printf '%s\n' "$copia") <(printf '%s\n' "$de140")); do
    h=$(p140 "SELECT count(*) FROM $t" 2>/dev/null </dev/null | grep -E '^[0-9]+$' | head -1)
    if [ -z "$h" ]; then calla "$t(no esta en la copia, y si tiene filas no se sabe)"
    elif [ "$h" -eq 0 ]; then vacias="$vacias $t(no esta en la copia, y en 140 no tiene filas)"; sinvivas=$((sinvivas+1))
    else fallos="$fallos $t(particion cerrada de 140 que no esta en la copia, con $h filas)"; fi
  done
  for t in $comunes; do
    col=$(psql -X -A -t -d "$BASE" -c "SELECT column_name FROM information_schema.columns WHERE table_name='$t' AND column_name='ts'" 2>/dev/null | grep -E '^ts$' | head -1)
    if [ "${TAM140[$t]:-0}" -ge "$MD5_MAX" ]; then
      # GRANDE: una sola lectura en 140 -count, min y max a la vez- y la misma en la copia,
      # limitada al tramo que 140 conserva (la retencion borra por el principio).
      if [ -n "$col" ]; then
        b=$(p140 "SELECT count(*)||'|'||coalesce(min(ts)::text,'')||'|'||coalesce(max(ts)::text,'') FROM $t" 2>/dev/null | grep -E '^[0-9]+\|' | head -1)
      else
        b=$(p140 "SELECT count(*)||'||' FROM $t" 2>/dev/null | grep -E '^[0-9]+\|' | head -1)
      fi
      vivas=${b%%|*}
      [ -z "$b" ] && { calla "$t"; continue; }
      [ "$vivas" -eq 0 ] && { vacias="$vacias $t(0 filas vivas en 140: la retencion la vacio)"; sinvivas=$((sinvivas+1)); continue; }
      filtro=""; desde=${b#*|}; desde=${desde%%|*}
      [ -n "$col" ] && filtro="WHERE ts >= '$desde'"
      if [ -n "$col" ]; then
        a=$(psql -X -A -t -d "$BASE" -c "SET timezone='UTC'" -c "SELECT count(*)||'|'||coalesce(min(ts)::text,'')||'|'||coalesce(max(ts)::text,'') FROM $t $filtro" 2>/dev/null | grep -E '^[0-9]+\|' | head -1)
      else
        a=$(psql -X -A -t -d "$BASE" -c "SELECT count(*)||'||' FROM $t" 2>/dev/null | grep -E '^[0-9]+\|' | head -1)
      fi
      probadas=$((probadas+1)); n_gr=$((n_gr+1))
      [ -n "$a" ] && [ "$a" = "$b" ] || fallos="$fallos $t(count|min|max del tramo vivo: $a vs $b)"
      continue
    fi
    # CUANTAS FILAS TIENE 140 HOY. Es lo que decide si hay algo que comparar, y se pregunta
    # SIEMPRE -con columna ts o sin ella-: una particion sin `ts` y vacia tenia el mismo
    # agujero por otro camino, porque su filtro tambien quedaba en nada.
    vivas=$(p140 "SELECT count(*) FROM $t" 2>/dev/null | grep -E '^[0-9]+$' | head -1)
    if [ -z "$vivas" ]; then
      calla "$t"; continue
    fi
    if [ "$vivas" -eq 0 ]; then
      vacias="$vacias $t(0 filas vivas en 140: la retencion la vacio)"; sinvivas=$((sinvivas+1)); continue
    fi
    if [ -n "$col" ]; then
      desde=$(p140 "SELECT min(ts)::text FROM $t" 2>/dev/null | grep -E '^[0-9]{4}-' | head -1)
      if [ -z "$desde" ]; then
        calla "$t($vivas filas y sin min(ts) legible)"; continue
      fi
      filtro="WHERE ts >= '$desde'"
    else
      filtro=""
    fi
    # SET timezone='UTC' EN LOS DOS LADOS, junto al extra_float_digits. Sin el, este lado
    # hereda el timezone del SERVIDOR de 143 -America/Mexico_City- mientras prodsql fuerza
    # UTC desde K77, y md5(x::text) sobre filas con timestamptz da hashes distintos PARA LA
    # MISMA FILA. Eso es lo que hacia FALLAR a scalp_signal_snapshot_p20260831 y _p20260901
    # sin que hubiera nada roto. Medido: SELECT md5(now()::timestamptz::text) da
    # 52043ad7a8f53acff983b1b50bc8cd39 en America/Mexico_City y 83d0a377e7f763b94950e0f82e7be523
    # en UTC. Un comparador que depende de la zona de la sesion no compara datos, compara sesiones.
    a=$(psql -X -A -t -d "$BASE" -c "SET timezone='UTC'" -c "SET extra_float_digits=0" -c "SELECT count(*)||':'||coalesce(md5(string_agg(x::text,E'\n' ORDER BY x::text)),'vacia') FROM $t x $filtro" 2>/dev/null | grep -E '^[0-9]' | head -1)
    b=$(p140 "SET timezone='UTC'; SET extra_float_digits=0; SELECT count(*)||':'||coalesce(md5(string_agg(x::text,E'\n' ORDER BY x::text)),'vacia') FROM $t x $filtro" 2>/dev/null | grep -E '^[0-9]' | head -1)
    [ -n "$b" ] || { calla "$t(sus $vivas filas, a su md5 no)"; continue; }
    probadas=$((probadas+1)); n_md5=$((n_md5+1))
    [ -n "$a" ] && [ "$a" = "$b" ] || fallos="$fallos $t($a vs $b)"
  done
  # LAS QUE NO SON PARTICIONES DIARIAS (planes, sesiones, resultados, las del bot): por su cuenta de filas. La lista trae si el rol
  # de lectura puede contarlas y cuanto pesan; las madres particionadas (relkind p) no: sus filas son las de sus hijas.
  resto=$(TODO=1 p140 "SELECT c.relname||'|'||pg_relation_size(c.oid)||'|'||CASE WHEN has_table_privilege(c.oid,'SELECT') THEN 'si' ELSE 'no' END FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r' AND c.relname !~ '_p[0-9]{8}\$' ORDER BY 1" 2>/dev/null) || calla "(la lista de sus tablas)"
  n_tab=0; vedadas=""; n_ved=0; nuevas=""; n_nue=0
  while IFS='|' read -r t z puede; do
    [ -n "$puede" ] || continue
    esta=no; printf '%s\n' "$copia" | grep -xF -- "$t" >/dev/null && esta=si
    if [ "$puede" != si ]; then
      n_ved=$((n_ved+1)); vedadas="$vedadas $t"
      [ "$esta" = si ] || [ "$z" -eq 0 ] || fallos="$fallos $t(pesa $z B en 140 y no esta en la copia)"
      continue
    fi
    h=$(p140 "SELECT count(*) FROM \"$t\"" 2>/dev/null </dev/null | grep -E '^[0-9]+$' | head -1)
    [ -n "$h" ] || { calla "$t"; continue; }
    n_tab=$((n_tab+1))
    [ "$h" -gt 0 ] || continue
    a=0
    [ "$esta" = no ] || a=$(psql -X -A -t -d "$BASE" -c "SELECT count(*) FROM \"$t\"" 2>/dev/null </dev/null | grep -E '^[0-9]+$' | head -1)
    c=$(cuando "$t")
    if [ "$a" = 0 ] && [ -n "$c" ]; then
      v=$(p140 "SELECT count(*) FROM \"$t\" WHERE \"$c\" < '$fecha'" 2>/dev/null </dev/null | grep -E '^[0-9]+$' | head -1)
      [ -n "$v" ] || { calla "$t($h filas en 140 y ninguna en la copia; si son de antes, no se sabe)"; continue; }
      [ "$v" -gt 0 ] || { nuevas="$nuevas $t"; n_nue=$((n_nue+1)); continue; }
    fi
    [ "$esta" = si ] || { fallos="$fallos $t($h filas en 140 y no esta en la copia)"; continue; }
    if [ "${a:-0}" -eq 0 ]; then fallos="$fallos $t(${a:-ilegible} filas en la copia y $h en 140)"
    elif [ "$a" -lt "$h" ]; then
      [ -r "$TABLAS" ] || { calla "$t($a filas en la copia y $h en 140, y sin $TABLAS no se sabe si crece)"; continue; }
      crece "$t" || fallos="$fallos $t($a filas en la copia y $h en 140, y no crece por el final)"
    fi
  done < <(printf '%s\n' "$resto" | grep -E '^[a-z][a-z0-9_]*\|[0-9]+\|(si|no)$')
  # LAS PIEZAS DE LA MAQUINA (CER-2): con la base sola no se rehace 140. Cada una con algo dentro, no solo su carpeta, y sin un
  # fichero de /etc que no se dejara copiar. Las copias para deshacer que se quedaron fuera se dicen y no fallan. Una copia de
  # antes no trae metadata/piezas.txt: se dice y no falla.
  COLA_P=""
  if [ "$MODO" = archivo ]; then
    if grep -qx 'metadata/piezas.txt' "$SP/dentro"; then
      base_mal=$fallos
      for pz in 'etc/postgresql' 'etc/sudoers.d' 'etc/systemd/system/postgresql[^/]*[.]d' 'etc/systemd/system/nginx[^/]*[.]d' 'var/lib/coinalyze'; do
        grep -qE "^rootfs/$pz/.*[^/]\$" "$SP/dentro" || fallos="$fallos FALTA-EN-LA-COPIA:/${pz//'[^/]*[.]d'/*.d}"
      done
      fallos="$fallos$(awk -F'\t' '$1 ~ "^/etc/" && ($2 ~ /^no vale/ || $2 ~ /^fuera: no se pudo/) && n++ < 5 {printf " NO-SE-COPIO:%s", $1}' "$SP/piezas/metadata/piezas.txt")"
      sin=$(awk -F'\t' '$1 ~ "^/var/lib/coinalyze/" && $2 != "va" {n++} END {print n+0}' "$SP/piezas/metadata/piezas.txt")
      COLA_P=" · estan las piezas de la maquina"
      [ "$fallos" = "$base_mal" ] || COLA_P=" · NO estan todas las piezas de la maquina"
      [ "$fallos" = "$base_mal" ] || [ -n "${base_mal// /}" ] || COLA_P="$COLA_P; la base, si: cuadra"
      [ "$sin" -eq 0 ] || COLA_P="$COLA_P · $sin copia(s) para deshacer fuera o a medias (metadata/piezas.txt)"
    else
      COLA_P=" · copia anterior a CER-2, sin las piezas de la maquina (/etc/postgresql, /etc/sudoers.d...)"
    fi
  fi
  COLA_V=""
  COLA_V="$COLA_V · $n_tab tabla(s) mas, por su cuenta de filas"
  [ "$n_nue" -eq 0 ] || COLA_V="$COLA_V · $n_nue sin una fila de antes de la copia:$nuevas"
  [ "$n_ved" -eq 0 ] || COLA_V="$COLA_V · $n_ved que el rol de lectura no puede contar, solo si estan:$vedadas"
  [ -n "${vacias// /}" ] && COLA_V="$COLA_V · $sinvivas NO JUZGADA(S), con su nombre y su motivo:$vacias"
  COLA_V="$COLA_V$COLA_P"

  # UNA PRUEBA QUE NO COMPARO NADA NO ES UN OK. Si ninguna particion tenia dato vivo, este
  # brazo no ha ejercitado el respaldo: escribir OK ahi pondria VERDE a K01b durante ocho dias
  # citando una prueba que no probo nada, que es peor que no tenerla. NO se escribe en el
  # registro -ni OK ni FALLO-: no hay hecho sobre el respaldo que registrar.
  if [ "$MODO" = archivo ]; then T_CMP=$(( $(date +%s) - t_cmp0 )); COLA_T=" · $(cola_t)"; fi
  if [ "$probadas" -eq 0 ] && [ -z "${fallos// /}" ]; then
    [ "$MODO" = archivo ] && sin_juzgar "pg_restore rc=$rc, pero CERO particiones tenian dato vivo con el que comparar: esta prueba no ejercito el respaldo$COLA_FK$COLA_V"
    echo "NO MEDIDO: pg_restore rc=$rc, pero CERO particiones tenian dato vivo con el que" \
         "comparar, asi que esta prueba no ha ejercitado el respaldo y no puede decir ni que" \
         "vale ni que no. No se escribe en el registro.$COLA_FK$COLA_V$MARCA_REG"
    exit 2
  fi
  # UNA FK QUE NO SE PUDO CREAR CONDENA AUNQUE EL rc SALGA 0. El rc de pg_restore es un
  # agregado de otro programa; lo que este check afirma es que el respaldo restaura COMPLETO,
  # y un respaldo al que le falta una promesa no restaura completo. Si algun dia pg_restore
  # cambiara de criterio y devolviera 0 ignorando errores, el nombre sigue estando en el
  # stderr y aqui sigue condenando.
  # Y LO QUE 140 NO CONTESTO NO ES UN OK (CTL1 F2): sin su cifra, de esa tabla la copia no ha probado nada.
  if [ "$rc" -eq 0 ] && [ "$N_SIN_CREAR" -eq 0 ] && [ -z "${fallos// /}" ] && [ "$n_mudas" -gt 0 ]; then
    DET="140 no contesto por $n_mudas tabla(s) y el resto cuadra ($probadas particiones):$mudas"
    printf '%s\tSIN JUZGAR\t%s\t%s%s%s%s\n' "$(date -u +%FT%TZ)" "$fecha" "$DET" "$COLA_FK" "$COLA_V" "$COLA_T" >> "$REG"
    echo "SIN JUZGAR: $DET$COLA_FK$COLA_V$COLA_T$MARCA_REG"
    exit 2
  fi
  [ "$n_mudas" -eq 0 ] || COLA_V="$COLA_V · y 140 no contesto por $n_mudas:$mudas"
  if [ "$rc" -eq 0 ] && [ "$N_SIN_CREAR" -eq 0 ] && [ -z "${fallos// /}" ]; then
    if [ "$n_gr" -gt 0 ]; then
      DET="$probadas particiones CON DATO cuadran ($n_md5 fila a fila por md5, $n_gr grande(s) por count/min/max del tramo vivo)"
    else
      DET="$probadas particiones CON DATO cuadran fila a fila"
    fi
    printf '%s\tOK\t%s\t%s%s%s%s\n' "$(date -u +%FT%TZ)" "$fecha" "$DET" "$COLA_FK" "$COLA_V" "$COLA_T" >> "$REG"
    echo "OK: $DET con 140$COLA_FK$COLA_V$COLA_T$MARCA_REG"
  else
    printf '%s\tFALLO\t%s\trc=%d%s%s%s%s\n' "$(date -u +%FT%TZ)" "$fecha" "$rc" "$COLA_FK" "$fallos" "$COLA_V" "$COLA_T" >> "$REG"
    echo "FALLO: rc=$rc$COLA_FK$fallos · sobre $probadas particiones CON DATO$COLA_V$COLA_T$MARCA_REG"
  fi
fi

[ -s "$REG" ] || { echo "nunca se ha restaurado un .enc: lanza K01B_RESTAURA=1 $0"; exit 1; }
# EL VEREDICTO SALE DE LA ULTIMA LINEA, NO DEL ULTIMO OK. Antes se grepeaban solo los OK,
# asi que un OK ANTIGUO tapaba un FALLO RECIENTE y el check publicaba "restaurado y cuadrado"
# citando una prueba vieja mientras la ultima habia fallado. Una prueba de respaldo que
# ignora su propio fallo mas reciente es peor que no tenerla: afirma justo lo que no sabe.
# Las lineas SIN JUZGAR (sin montaje, sin copia, sin memoria) NO deciden: el veredicto sale de la
# ultima OK|FALLO, y si despues hubo un SIN JUZGAR se dice al final, para que nadie lo pierda.
reciente=$(grep -P '\t(OK|FALLO)\t' "$REG" | tail -1)
COLA_SJ=""
case "$(tail -1 "$REG")" in
  *"$(printf '\t')SIN JUZGAR$(printf '\t')"*) COLA_SJ=" · la ultima corrida quedo SIN JUZGAR: $(tail -1 "$REG" | cut -f4 | cut -c1-300)" ;;
esac
[ -n "$reciente" ] || { echo "nunca se ha restaurado un .enc con veredicto: lanza K01B_RESTAURA=1 $0$COLA_SJ"; exit 1; }
case "$reciente" in
  *"$(printf '\t')FALLO$(printf '\t')"*)
    echo "la prueba de restauracion MAS RECIENTE fallo: $reciente$COLA_SJ"; exit 1 ;;
esac
ultima=$(grep -P '\tOK\t' "$REG" | tail -1)
[ -n "$ultima" ] || { echo "la ultima prueba de restauracion FALLO: $(tail -1 "$REG")"; exit 1; }
probado=$(printf '%s' "$ultima" | cut -f3)
edad=$(( ( $(date -u +%s) - $(date -u -d "$probado" +%s) ) / 86400 ))
[ "$edad" -le "$DIAS_MAX" ] || {
  echo "el ultimo .enc probado es del $probado, hace $edad dias (limite $DIAS_MAX)$COLA_SJ"; exit 1; }
# las que no se compararon ese dia, tambien aqui: es la linea que se lee los otros seis
nj=$(printf '%s' "$ultima" | grep -oE '[0-9]+ NO JUZGADA\(S\)' | head -1)
echo "respaldo cifrado del $probado restaurado y cuadrado contra 140 hace $edad dias${nj:+ · $nj}$COLA_SJ"
