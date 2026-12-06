#!/bin/bash
# K124 · EL ROL QUE NO PUEDE ESCRIBIR (F1 X2, sobre main@f1f6c6c)
#
# QUE JUZGA: que el arnes consulta 140 con un rol que NO PUEDE escribir y que lo privado del dueno no le es legible.
# Hasta F1 X2, prodsql entraba con el rol dueno de las 219 tablas y lo unico que impedia escribir era
# default_transaction_read_only en PGOPTIONS: un freno que un SET dentro de la misma consulta quita. Ahora la frontera
# es el privilegio: rol coinalyze_ro (deploy/140/roles.sql) con SELECT del bloque final de sql/schema.sql.
#   VERDE  por prodsql: current_user = coinalyze_ro; no es superusuario ni crea roles ni bases; 0 relaciones con
#          INSERT/UPDATE/DELETE/TRUNCATE y 0 secuencias con UPDATE; sin CREATE en public; `detalle` de bot_evento NO
#          legible y su count(*) SI; y en el arbol, prodsql sin el fichero de entorno de la aplicacion.
#   ROJO   nombrando cada criterio que falla (con el prodsql de antes: current_user = coinalyze y 219 escribibles).
#   NOMED  prodsql no contesta (ssh, o el rol sin crear: prodsql dice cual de los dos falta).
# La prueba de que es frontera y no freno (SET default_transaction_read_only = off; DELETE -> 42501, no 25006) no se
# hace en 140: va en tests/test_rol_lectura.py y en la entrega del PR, contra una base de prueba.
set -uo pipefail
B=/srv/coinanalyze/harness
REPO=${K124_REPO:-${REPO:-/srv/coinanalyze/repo}}
PRODSQL=${K124_PRODSQL:-$B/bin/prodsql}  # el banco lo apunta a un doble contra una base de prueba
FUENTE="$REPO/harness/bin/prodsql"
[ -r "$FUENTE" ] || { echo "NO MEDIDO: no encuentro $FUENTE"; exit 2; }

err=$(mktemp) || { echo "NO MEDIDO: sin mktemp"; exit 2; }
trap 'rm -f "$err"' EXIT

fila=$("$PRODSQL" "SELECT current_user, r.rolsuper, r.rolcreaterole, r.rolcreatedb,
  (SELECT count(*) FROM pg_class c WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
     AND c.relnamespace NOT IN ('pg_catalog'::regnamespace, 'information_schema'::regnamespace)
     AND has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')),
  (SELECT count(*) FROM pg_class c WHERE CASE WHEN c.relkind = 'S' THEN has_sequence_privilege(c.oid, 'UPDATE') END),
  has_schema_privilege('public', 'CREATE'),
  has_column_privilege('bot_evento', 'detalle', 'SELECT')
  FROM pg_roles r WHERE r.rolname = current_user" 2>"$err")
rc=$?
if [ "$rc" != 0 ] || [ -z "$fila" ]; then
  echo "NO MEDIDO: prodsql rc=$rc sin fila: $(tr '\n' ' ' < "$err" | cut -c1-300)"
  exit 2
fi
IFS='|' read -r quien super crearol crebase escribibles secuencias crear detalle <<< "$fila"
case "$escribibles$secuencias" in
  *[!0-9]*|'') echo "NO MEDIDO: fila ilegible de prodsql: $(printf '%s' "$fila" | cut -c1-200)"; exit 2 ;;
esac

fallos=()
[ "$quien" = coinalyze_ro ] || fallos+=("current_user = $quien, no coinalyze_ro")
[ "$super$crearol$crebase" = fff ] || fallos+=("superusuario/crea roles/crea bases = $super/$crearol/$crebase")
[ "$escribibles" = 0 ] || fallos+=("$escribibles relaciones con INSERT/UPDATE/DELETE/TRUNCATE")
[ "$secuencias" = 0 ] || fallos+=("$secuencias secuencias con UPDATE")
[ "$crear" = f ] || fallos+=("CREATE en el esquema public")
[ "$detalle" = f ] || fallos+=("bot_evento.detalle legible")

n=$("$PRODSQL" "SELECT count(*) FROM bot_evento" 2>"$err")
rcn=$?
case "$rcn:$n" in
  0:[0-9]*) ;;
  *) fallos+=("count(*) de bot_evento no se lee (rc=$rcn): $(tr '\n' ' ' < "$err" | cut -c1-160)") ;;
esac

env_en_canal=$(grep -c 'coinalyze.env' "$FUENTE")
[ "$env_en_canal" = 0 ] || fallos+=("harness/bin/prodsql nombra coinalyze.env $env_en_canal vez/veces")

if [ "${#fallos[@]}" -gt 0 ]; then
  echo "${#fallos[@]} criterio(s) del rol de lectura fallan: ${fallos[0]}"
  for f in "${fallos[@]:1}"; do echo "  $f"; done
  exit 1
fi
echo "prodsql entra como coinalyze_ro: 0 escribibles, 0 secuencias, sin CREATE, detalle de bot_evento oculto, count(*) = $n"
