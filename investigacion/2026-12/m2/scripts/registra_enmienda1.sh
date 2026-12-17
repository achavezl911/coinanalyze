#!/bin/bash
# Enmienda 1 del preregistro de m2 (antes de abrir el sellado): se registran el preregistro enmendado y la eleccion congelada.
set -eu
M2=/home/impl/wt-fable-investigacion/investigacion/2026-12/m2
R=/home/impl/wt-fable-investigacion/investigacion/2026-12/scripts/registra.sh
bash "$R" "$M2/preregistro.md" "M2-SELLADO-enmienda1(+S-CAL-VAR)" m2 "$M2/PREREGISTROS.tsv"
bash "$R" "$M2/tablas/eleccion.json" "M2-SELLADO-eleccion-congelada" m2 "$M2/PREREGISTROS.tsv"
bash "$R" "$M2/scripts/m2_mide.py" "M2-SELLADO-codigo" m2 "$M2/PREREGISTROS.tsv"
