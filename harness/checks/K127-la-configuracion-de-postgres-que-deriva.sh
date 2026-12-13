#!/bin/sh
# K127 · T9. Solo lectura. En pruebas K127_PROD y K127_PRODSQL sustituyen a los canales de 140.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K127-recarga.py"
