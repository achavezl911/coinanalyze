#!/bin/sh
# K132 · T16e. Ningun .py de app/ sobre 2000 lineas; los congelados (K132-congelados.tsv), en su cifra. Estatico, sin red.
# El arbol: K132_REPO, si no REPO (el gate de K15 lo exporta), si no el repo del script. La lista es SIEMPRE la de junto al script.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K132-lineas.py"
