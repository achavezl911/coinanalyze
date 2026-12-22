#!/usr/bin/env bash
# Interprete que indica el encargo, con prioridad baja y hilos acotados (6 nucleos como maximo en total).
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
exec nice -n 10 /opt/investigacion/venv/bin/python "$@"
