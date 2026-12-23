#!/usr/bin/env bash
# Lanza un guion de este encargo con el python de la investigacion, con prioridad baja y sin hilos de sobra.
set -euo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
exec nice -n 10 /opt/investigacion/venv/bin/python "$@"
