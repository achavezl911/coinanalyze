#!/bin/bash
# Registra el preregistro de m2 (una linea por familia) en m2/PREREGISTROS.tsv. uso: bash registra_m2.sh [sufijo de familia]
set -eu
M2=/home/impl/wt-fable-investigacion/investigacion/2026-12/m2
R=/home/impl/wt-fable-investigacion/investigacion/2026-12/scripts/registra.sh
suf="${1:-}"
for fam in M2-REPLICA M2-QL M2-CAL M2-TASA M2-BRIER M2-HORA M2-SELLADO M2-COSTES; do
  bash "$R" "$M2/preregistro.md" "$fam$suf" m2 "$M2/PREREGISTROS.tsv"
done
