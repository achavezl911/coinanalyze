#!/usr/bin/env bash
# Lanza un guion de este encargo con el python de la investigacion: prioridad baja, un hilo por biblioteca de algebra
# (con mas de uno cambia el ultimo digito de una suma) y sin dejar __pycache__ en el arbol.
set -euo pipefail
export TZ=UTC PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
exec nice -n 10 /opt/investigacion/venv/bin/python "$@"
