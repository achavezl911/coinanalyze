#!/bin/bash
# Cierre de m2: decisiones compuestas en HIPOTESIS.tsv y resumen a un log (no mide nada nuevo).
set -eu
S=/home/impl/wt-fable-investigacion/investigacion/2026-12/m2/scripts
L=/home/impl/logs/fable-inv/m2
mkdir -p "$L"
bash /home/impl/scripts-t42/py.sh "$S/m2_decision.py" | tee "$L/decision.log"
bash /home/impl/scripts-t42/py.sh "$S/m2_resumen.py" > "$L/resumen.log" 2>&1
wc -l "$L/resumen.log"
