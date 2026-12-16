#!/bin/bash
# Desde 143, con el rol de lectura de prodsql. Cada sentencia sale con su fichero:linea del arbol (tools/pg_localiza.py).
set -euo pipefail
aqui=$(dirname "$(readlink -f "$0")")
canal=${PRODSQL:-$aqui/../harness/bin/prodsql}
instalada=$("$canal" "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements')")
case $instalada in
    t) ;;
    f) echo 'Sin extensión pg_stat_statements' >&2; exit 3 ;;
    *) echo 'No se pudo medir pg_extension' >&2; exit 1 ;;
esac

for campo in total_exec_time temp_blks_written shared_blks_read; do
    echo "$campo | llamadas | sentencia | fichero:linea"
    "$canal" "SELECT $campo, calls, left(regexp_replace(query, '[[:space:]]+', ' ', 'g'), 120)
              FROM pg_stat_statements ORDER BY $campo DESC LIMIT 10" | python3 -I "$aqui/pg_localiza.py" "$aqui/.."
done
