#!/bin/bash
# Desde 143, con el rol de lectura de prodsql.
set -euo pipefail
canal=${PRODSQL:-$(dirname "$(readlink -f "$0")")/../harness/bin/prodsql}
instalada=$("$canal" "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements')")
case $instalada in
    t) ;;
    f) echo 'Sin extensión pg_stat_statements' >&2; exit 3 ;;
    *) echo 'No se pudo medir pg_extension' >&2; exit 1 ;;
esac

for campo in total_exec_time temp_blks_written shared_blks_read; do
    echo "$campo | llamadas | sentencia"
    "$canal" "SELECT $campo, calls, left(regexp_replace(query, '[[:space:]]+', ' ', 'g'), 120)
              FROM pg_stat_statements ORDER BY $campo DESC LIMIT 10"
done
