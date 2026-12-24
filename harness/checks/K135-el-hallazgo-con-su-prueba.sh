#!/bin/sh
# K135 · L70. Cada hallazgo cerrado (o curado: con su prueba, y sin ver aun en produccion) de docs/HALLAZGOS.tsv nombra una prueba que existe y que no se salta; los abiertos y
# los descartados dicen por que, y los limites, donde estan escritos. Estatico, sin red y sin correr ninguna prueba.
# El arbol: K135_REPO, si no REPO (el gate de K15 lo exporta), si no el repo del script. Registro y pruebas salen de ese arbol.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K135-hallazgos.py"
