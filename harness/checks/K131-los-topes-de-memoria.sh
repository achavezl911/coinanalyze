#!/bin/sh
# K131 · T8b. Estático, sin red. K131_ARBOL sustituye a la raíz del repo del script (las pruebas plantan un árbol).
exec python3 -I "$(dirname "$(readlink -f "$0")")/K131-topes.py"
