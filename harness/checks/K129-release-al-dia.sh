#!/bin/sh
# K129 · T14a. Solo lectura. En pruebas se sustituyen K129_PROD y K129_PRODSQL.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K129-release.py"
