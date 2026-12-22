#!/bin/sh
# K134 · L71 + L18. Ningun sitio nuevo de app/ o sql/ que convierta en 0 un valor que falta (K134-ausentes.tsv, congelada),
# y ninguna linea caducada en tests/saltadas-permitidas.tsv. Estatico, sin red ni base.
# El arbol: K134_REPO, si no REPO (el gate de K15 lo exporta), si no el repo del script. La lista es SIEMPRE la de junto al script.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K134-ausentes.py"
