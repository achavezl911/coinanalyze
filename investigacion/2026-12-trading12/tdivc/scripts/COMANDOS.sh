#!/usr/bin/env bash
# De los datos crudos a cada cifra publicada, en orden. Tarda unos 40 minutos con 5-6 nucleos. Disco: unos 2 GB.
# F3_primera.tsv y Q5_primera.tsv son las tablas del commit 20bc6d66, de antes de tomar por hueco el OI publicado a 0: no se rehacen aqui.
#   bash COMANDOS.sh            todo
#   DESDE=5 bash COMANDOS.sh    desde el paso 5 (los pasos 1 y 2 dejan la base en /datos/investigacion/trading12/tdivc)
# Todo es determinista (semilla 32052): repetirlo deja las mismas tablas byte a byte. Lo unico que cambia es coste_vivo.tsv, que mide tiempos.
set -euo pipefail
S="$(cd "$(dirname "$0")" && pwd)"
T="$S/../tablas"
P() { echo "== $(date -u +%H:%M:%S) $*"; bash "$S/py.sh" "$@"; }
paso() { [ "${DESDE:-1}" -le "$1" ]; }

if paso 1; then P "$S/base.py"; fi                              # matrices de 1 min y resumen.json (cobertura)
if paso 2; then P "$S/universo.py"; fi                          # sigma M1 y desenlace de entrar en CADA vela
if paso 3; then P -m pytest -q -W ignore "$S/../tests"; fi      # R1, aritmetica, la vara y confirma.py
if paso 4; then P "$S/mide_f7.py"; fi                           # F7.tsv, F7_confluencia, F7_descriptivo, F7_anclas
if paso 5; then P "$S/mide.py" F3 F2 F4 F1; fi                  # F1..F4 y sus desgloses
if paso 6; then P "$S/mide_f56.py" F6 F5; fi                    # F5, F6 y sus desgloses
if paso 7; then P "$S/mide_banco.py"; fi                        # Q1..Q5, Q3_huecos, Q_holm
if paso 8; then P "$S/mide.py" --explora; P "$S/confluencia.py"; fi   # exploratorio: no decide
if paso 9; then P "$S/mide_b24.py"; P "$S/sensibles.py"; P "$S/razon_varianzas.py"; P "$S/replica.py"; fi   # B24, recorridos, F5_ultimo_pivote, Q1_literal, Q4_patron, razon_varianzas, replica
if paso 9; then P "$S/tendencia_tabla.py"; P "$S/coste_vivo.py"; fi   # retraso_pivote.tsv, los parquet para las otras tareas, coste_vivo.tsv
# Tramo ya usado. La primera mirada (usado.tsv, F7_primera.tsv) salio del codigo del commit c6e9f9b1, antes del arreglo de reflejada(), y no se
# repite aqui. La corregida se rehace en una carpeta aparte y se compara; usado.py se niega a pisar una mirada ya hecha.
if paso 10; then
  A="$(mktemp -d "$S/../tablas/rehace.XXXX")"; trap 'rm -rf "$A"' EXIT
  mkdir "$A/tablas"; cp "$T/usado.tsv" "$A/tablas/"
  P -c "import sys; sys.path.insert(0, '$S'); from pathlib import Path; import mide, usado; mide.AQUI = Path('$A'); sys.argv = ['u', '--corrige']; usado.main(); sys.argv = ['u', '--c7']; usado.main()"
  cmp "$A/tablas/usado_corregido.tsv" "$T/usado_corregido.tsv" && echo "usado_corregido.tsv: identica"
fi
if paso 11; then P "$S/confirma.py" --ensayo; rm -rf /datos/investigacion/trading12/tdivc/ensayo; fi    # confirma_ensayo.tsv
if paso 12; then P "$S/resumen.py"; P "$S/informe.py"; fi       # HIPOTESIS.tsv, POTENCIA, COBERTURA, tablas.md y las tablas de INFORME.md
if paso 13; then P "$S/huellas.py"; fi                          # HASHES.tsv
