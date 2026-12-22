#!/bin/bash
# restaura.sh · UNA HORA (O UN MES DE signal_*) DEL ARCHIVO DE VUELTA A UNA BASE: zcat | COPY FROM STDIN, en una transaccion.
#   restaura.sh <fichero .tsv.gz del archivo> <dsn de la base destino> [MANIFIESTO.tsv]
#   restaura.sh --mes <fichero de cualquier version de un mes de signal_*> <dsn> [MANIFIESTO.tsv]
# --mes: todas las versiones del mes (v1..vN, en la carpeta del fichero), de la mas nueva a la mas vieja; de cada una entra
# solo la fila cuya clave no esta ya: cada fila queda con el valor de su version mas nueva y no se pierde ninguna.
# La tabla, la hora y la version salen del nombre (<tabla>-AAAAMMDDTHHZ[.vN].tsv.gz, como lo escribe archiva.sh); la
# columna de tiempo y el tramo (hora o mes), de `archiva.sh tramo` (junto a este guion). Con el manifiesto, antes de
# cargar: su linea N de esa tabla y hora existe, el sha256 del fichero es el suyo y sus filas las del fichero.
# Las signal_* se restauran en orden de dependencia: signal_observation y signal_outcome antes que sus hijas.
# LA BASE DESTINO tiene que traer la tabla con las columnas EN EL ORDEN EN QUE 140 LAS TENIA AL ARCHIVAR: el fichero es
# COPY de `SELECT *`, sin cabecera. Una base nueva sale de sql/schema.sql del commit que 140 tenia desplegado ese dia
# (el sha esta en el deploy.log de 140); el guion compara el numero de columnas y para si no cuadra, pero un ORDEN
# distinto con el mismo numero solo lo caza un tipo que no casa. Si la tabla es particionada y falta la particion del
# dia, la crea ensure_temporal_partitions() de esa misma base. No borra nada: si la hora ya estaba, la clave primaria
# rechaza la carga entera y no entra ni una fila.
# TODO O NADA (Z5-01): una sola transaccion, tambien con --mes y sus N versiones. DENTRO de ella se comprueba que el tramo
# crece justo en las filas cargadas, o sea que la fecha de cada fila es del tramo; si algo no cuadra, sale con error y el
# destino queda como estaba. Va en REPEATABLE READ: lo que otro escriba a la vez no entra en ese recuento. El COMMIT es la
# ultima linea que recibe psql: si algo muere antes (zcat, psql o este guion), no se confirma.
# SECUENCIAS (Z5-02): los ids vienen del fichero y no gastan la secuencia de su columna. Antes del COMMIT, la de cada columna
# de identidad de la tabla (las que diga el catalogo) sigue por encima del mayor id; nunca retrocede. Es ALTER SEQUENCE y
# no setval porque se deshace con la transaccion. En esas tablas, y solo en ellas, los demas escritores esperan a que acabe
# la carga (LOCK ... SHARE ROW EXCLUSIVE); leer se puede.
set -euo pipefail
mes=; [ "${1:-}" = --mes ] && { mes=1; shift; }
[ $# -ge 2 ] || { echo "uso: restaura.sh [--mes] <fichero.tsv.gz> <dsn> [MANIFIESTO.tsv]" >&2; exit 2; }
dsn=$2; m=${3:-}
n=$(basename "$1" .tsv.gz); v=1
if [[ $n =~ \.v([0-9]+)$ ]]; then v=${BASH_REMATCH[1]}; n=${n%.v*}; fi
tabla=${n%-*}; s=${n##*-}
[[ $s =~ ^[0-9]{8}T[0-9]{2}Z$ ]] || { echo "el nombre no es <tabla>-AAAAMMDDTHHZ[.vN].tsv.gz: $1" >&2; exit 2; }
hora="${s:0:4}-${s:4:2}-${s:6:2}T${s:9:2}:00:00Z"
IFS=$'\t' read -r fuente ts periodo filtro clave <<< "$(bash "$(dirname "$0")/archiva.sh" tramo "$tabla" "$hora")"
[[ ($periodo = '1 hour' && $v = 1 && -z $mes) || ($periodo = '1 month' && ${hora:8} = 01T00:00:00Z) ]] \
  || { echo "el nombre no casa con el tramo de $tabla ($periodo): $1" >&2; exit 2; }
sql() { psql "$dsn" -X -A -t -q -v ON_ERROR_STOP=1 -c "SET TIME ZONE 'UTC'" -c "$1"; }
cols=$(sql "SELECT count(*) FROM pg_attribute WHERE attrelid = '$tabla'::regclass AND attnum > 0 AND NOT attisdropped")
versiones=$v
if [ -n "$mes" ]; then  # v1..vN en la carpeta, sin huecos; con el manifiesto, N = sus lineas de esa tabla y mes
  versiones=$(ls "$(dirname "$1")" | grep -c -P "^$tabla-${s}(\.v[0-9]+)?\.tsv\.gz$") || true
  [ -n "$m" ] || [ "$versiones" -gt 0 ] || { echo "ningun fichero de ${hora:0:7} en $(dirname "$1")" >&2; exit 1; }
  [ -z "$m" ] || [ "$(grep -c -P "^$tabla\t$hora\t" "$m")" = "$versiones" ] \
    || { echo "$tabla $hora: $versiones versiones en la carpeta y $(grep -c -P "^$tabla\t$hora\t" "$m") en $m" >&2; exit 1; }
fi
hasta=$((${mes:-0} ? 1 : versiones))
fichero() { echo "$(dirname "$1")/$tabla-$s$([ "$2" = 1 ] || echo ".v$2").tsv.gz"; }
filas_de=()
for ((v = versiones; v >= hasta; v--)); do  # el control de todas las versiones antes de cargar ninguna
  f=$(fichero "$1" $v)
  gzip -t "$f"
  filas=$(zcat "$f" | wc -l); filas_de[v]=$filas
  if [ -n "$m" ]; then
    linea=$(grep -P "^$tabla\t$hora\t" "$m" | sed -n "${v}p") || true
    [ -n "$linea" ] || { echo "$tabla $hora (version $v) no esta en $m" >&2; exit 1; }
    [ "$(cut -f5 <<< "$linea")" = "$(sha256sum < "$f" | cut -c1-64)" ] || { echo "el sha256 no es el del manifiesto: $f" >&2; exit 1; }
    [ "$(cut -f3 <<< "$linea")" = "$filas" ] || { echo "$f trae $filas filas y el manifiesto $(cut -f3 <<< "$linea")" >&2; exit 1; }
  fi
  [ "$filas" = 0 ] || [ "$(zcat "$f" | head -1 | awk -F'\t' '{print NF}')" = "$cols" ] \
    || { echo "el fichero no trae las $cols columnas de $tabla en la base destino" >&2; exit 1; }
done
con_secuencia="attrelid = '$tabla'::regclass AND attnum > 0 AND NOT attisdropped
               AND pg_get_serial_sequence(attrelid::regclass::text, attname) IS NOT NULL"
identidades=$(sql "SELECT count(*) FROM pg_attribute WHERE $con_secuencia")
carga() {  # $1 = el fichero pedido: el guion entero de psql, con los datos dentro; solo acaba en COMMIT si todo se pudo leer
  local v
  echo "SET TIME ZONE 'UTC'; BEGIN ISOLATION LEVEL REPEATABLE READ;"
  echo '\o /dev/null'
  # antes de la primera consulta: la foto de REPEATABLE READ se toma con los escritores ya fuera
  [ "$identidades" = 0 ] || echo "LOCK TABLE $tabla IN SHARE ROW EXCLUSIVE MODE;"
  [ -n "$mes" ] || echo "SELECT ensure_temporal_partitions('$hora', 0, 0) FROM pg_class WHERE oid = '$tabla'::regclass AND relkind = 'p';"
  for ((v = versiones; v >= hasta; v--)); do
    echo "SELECT set_config('restaura.antes', count(*)::text, true), set_config('restaura.nuevas', '${filas_de[v]}', true)
          FROM $fuente WHERE $filtro;"
    if [ -z "$mes" ]; then
      echo "COPY $tabla FROM STDIN;"
      zcat "$(fichero "$1" "$v")" || exit 1
      echo '\.'
    else  # por una tabla temporal: entra la fila cuya clave no esta (la de una version mas nueva gana)
      echo "CREATE TEMP TABLE r (LIKE $tabla) ON COMMIT DROP;"
      echo "COPY r FROM STDIN;"
      zcat "$(fichero "$1" "$v")" || exit 1
      echo '\.'
      echo "WITH i AS (INSERT INTO $tabla OVERRIDING SYSTEM VALUE SELECT * FROM r ON CONFLICT ($clave) DO NOTHING RETURNING 1)
            SELECT set_config('restaura.nuevas', count(*)::text, true) FROM i;"
      # la fecha de TODAS las filas del fichero, tambien la de las que no entran porque su clave ya estaba
      echo "DO \$x\$ DECLARE n bigint; BEGIN
              SELECT count(*) INTO n FROM ${fuente/#$tabla a/r a} WHERE $filtro;
              IF n <> ${filas_de[v]} THEN RAISE EXCEPTION 'v$v: % de ${filas_de[v]} filas son del tramo', n; END IF;
            END \$x\$;
            DISCARD TEMP;"  # quita r: la version siguiente trae la suya
    fi
    echo "DO \$x\$ DECLARE n bigint; BEGIN
            SELECT count(*) - current_setting('restaura.antes')::bigint INTO n FROM $fuente WHERE $filtro;
            IF n <> current_setting('restaura.nuevas')::bigint THEN
              RAISE EXCEPTION 'v$v: entraron % filas en el tramo y se esperaban %', n, current_setting('restaura.nuevas');
            END IF;
          END \$x\$;"
    echo '\o'
    echo "SELECT $v, current_setting('restaura.nuevas'), current_setting('restaura.antes'), count(*) FROM $fuente WHERE $filtro;"
    echo '\o /dev/null'
  done
  [ "$identidades" = 0 ] || echo "DO \$x\$ DECLARE c record; mayor bigint; sigue bigint; BEGIN
          FOR c IN SELECT a.attname, s.seqrelid::regclass AS sec, s.seqincrement AS paso FROM pg_attribute a JOIN pg_sequence s
                   ON s.seqrelid = pg_get_serial_sequence(a.attrelid::regclass::text, a.attname)::regclass WHERE $con_secuencia LOOP
            EXECUTE format('SELECT max(%I) FROM %s', c.attname, '$tabla'::regclass) INTO mayor;
            EXECUTE format('SELECT CASE WHEN is_called THEN last_value + %s ELSE last_value END FROM %s', c.paso, c.sec) INTO sigue;
            IF mayor >= sigue THEN EXECUTE format('ALTER SEQUENCE %s RESTART WITH %s', c.sec, mayor + 1); END IF;
          END LOOP;
        END \$x\$;"
  echo "COMMIT;"
}
hechas=$(carga "$1" | psql "$dsn" -X -A -t -q -v ON_ERROR_STOP=1 -f -) \
  || { [ $? = 2 ] && q="se perdio la conexion con la base: comprobar en ella si entro" || q="no se confirmo nada, la base destino queda como estaba"
       echo "$tabla $hora: $q" >&2; exit 1; }
while IFS='|' read -r v nuevas antes despues; do
  echo "restaurada $tabla $hora v$v: ${filas_de[v]} filas, $nuevas nuevas (el tramo de $periodo tenia $antes en la base y ahora $despues)"
done <<< "$hechas"
