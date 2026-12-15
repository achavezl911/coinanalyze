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
for ((v = versiones; v >= hasta; v--)); do  # el control de todas las versiones antes de cargar ninguna
  f=$(fichero "$1" $v)
  gzip -t "$f"
  filas=$(zcat "$f" | wc -l)
  if [ -n "$m" ]; then
    linea=$(grep -P "^$tabla\t$hora\t" "$m" | sed -n "${v}p") || true
    [ -n "$linea" ] || { echo "$tabla $hora (version $v) no esta en $m" >&2; exit 1; }
    [ "$(cut -f5 <<< "$linea")" = "$(sha256sum < "$f" | cut -c1-64)" ] || { echo "el sha256 no es el del manifiesto: $f" >&2; exit 1; }
    [ "$(cut -f3 <<< "$linea")" = "$filas" ] || { echo "$f trae $filas filas y el manifiesto $(cut -f3 <<< "$linea")" >&2; exit 1; }
  fi
  [ "$filas" = 0 ] || [ "$(zcat "$f" | head -1 | awk -F'\t' '{print NF}')" = "$cols" ] \
    || { echo "el fichero no trae las $cols columnas de $tabla en la base destino" >&2; exit 1; }
done
for ((v = versiones; v >= hasta; v--)); do
  f=$(fichero "$1" $v); filas=$(zcat "$f" | wc -l)
  antes=$(sql "SELECT count(*) FROM $fuente WHERE $filtro")
  if [ -z "$mes" ]; then
    zcat "$f" | psql "$dsn" -X -q -v ON_ERROR_STOP=1 -1 \
      -c "SET TIME ZONE 'UTC'" \
      -c "SELECT ensure_temporal_partitions('$hora', 0, 0) FROM pg_class WHERE oid = '$tabla'::regclass AND relkind = 'p'" \
      -c "COPY $tabla FROM STDIN" > /dev/null
    nuevas=$filas
  else  # por una tabla temporal: entra la fila cuya clave no esta (la de una version mas nueva gana)
    nuevas=$(zcat "$f" | psql "$dsn" -X -A -t -q -v ON_ERROR_STOP=1 -1 \
      -c "SET TIME ZONE 'UTC'" -c "CREATE TEMP TABLE r (LIKE $tabla) ON COMMIT DROP" -c "COPY r FROM STDIN" \
      -c "WITH i AS (INSERT INTO $tabla OVERRIDING SYSTEM VALUE SELECT * FROM r ON CONFLICT ($clave) DO NOTHING RETURNING 1)
          SELECT count(*) FROM i")
  fi
  despues=$(sql "SELECT count(*) FROM $fuente WHERE $filtro")
  [ $((despues - antes)) = "$nuevas" ] || { echo "entraron $((despues - antes)) filas y se esperaban $nuevas" >&2; exit 1; }
  echo "restaurada $tabla $hora v$v: $filas filas, $nuevas nuevas (el tramo de $periodo tenia $antes en la base y ahora $despues)"
done
