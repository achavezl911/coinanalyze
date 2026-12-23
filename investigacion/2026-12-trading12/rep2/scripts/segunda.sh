#!/usr/bin/env bash
# La segunda corrida de los brazos que deciden, desde carpetas vacias. Cada rejilla se borra al acabar su estudio (el disco es de todos);
# quedan las tablas, que compara.py bytes compara con las de la primera.
set -euo pipefail
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export REP2_ARBOL="${REP2_ARBOL2:-/home/impl/scripts-rep2/arbol2}" REP2_DATOS="${REP2_DATOS2:-/datos/investigacion/trading12/rep2/r2}"
case "$REP2_DATOS" in */rep2/r2) ;; *) echo "carpeta rara para borrar: $REP2_DATOS"; exit 1 ;; esac
mkdir -p "$REP2_DATOS"
bash "$AQUI/py.sh" "$AQUI/prepara.py" arboles
bash "$AQUI/corre.sh" nuevo tbalc
rm -rf "$REP2_DATOS/nuevo/tbalc"
bash "$AQUI/corre.sh" nuevo tdisc
bash "$AQUI/corre.sh" nuevo t52a
rm -rf "$REP2_DATOS/nuevo/tdisc"
bash "$AQUI/corre.sh" nuevo tctxc
bash "$AQUI/corre.sh" con tctxc
rm -rf "$REP2_DATOS"
echo "segunda corrida hecha"
