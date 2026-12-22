#!/usr/bin/env bash
# Lanza un guion de este encargo con el python de la investigacion, con prioridad baja y como mucho 6 hilos.
set -euo pipefail
export OMP_NUM_THREADS=6 OPENBLAS_NUM_THREADS=6 MKL_NUM_THREADS=6 PYTHONDONTWRITEBYTECODE=1
exec nice -n 10 /opt/investigacion/venv/bin/python "$@"
