#!/bin/sh
# K127 · T9. Solo lectura. En pruebas K127_PRODSQL sustituye al canal de 140.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K127-recarga.py"
