#!/bin/sh
# K128 · T13. Solo lectura. K128_PROD y K128_PRODSQL sustituyen los canales del JSON y de las filas en pruebas.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K128-huecos.py"
