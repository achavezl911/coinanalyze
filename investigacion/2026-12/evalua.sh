#!/bin/bash
# EVALUACION CONGELADA DE T46 (investigacion/2026-12/CONGELADO.md). El operador la corre UNA vez el 20 dic, sin tocar nada:
#
#     bash investigacion/2026-12/evalua.sh /datos/externo/muestra-intacta
#
# Lee los zip de velas de 1 min y de funding tal cual (busca <SIMBOLO>-1m-*.zip y <SIMBOLO>-fundingRate-*.zip bajo el
# directorio, a cualquier profundidad). Escribe RESULTADO.md, resultado.json, manifiesto_entrada.tsv y el detalle por
# operacion (privado) en el directorio de salida (2.o argumento; por omision $HOME/evalua-t46-salida). Se niega a correr
# si el codigo no es el congelado o si ya hay un RESULTADO.md en la salida.
# El 3.er argumento (lista de simbolos) existe SOLO para la prueba previa con BTC/ETH/SOL; el operador no lo usa.
set -eu
[ $# -ge 1 ] || { echo "uso: bash evalua.sh <directorio de la muestra> [directorio de salida]" >&2; exit 2; }
MUESTRA="$1"
SALIDA="${2:-$HOME/evalua-t46-salida}"
SIMBOLOS="${3:-}"
AQUI="$(cd "$(dirname "$0")" && pwd)"
[ -d "$MUESTRA" ] && [ -r "$MUESTRA" ] || { echo "no puedo leer el directorio de la muestra: $MUESTRA" >&2; exit 2; }
PY=/opt/investigacion/venv/bin/python
[ -x "$PY" ] || PY="$(command -v python3)"
"$PY" -c "import numpy" || { echo "falta numpy en $PY" >&2; exit 2; }
( cd "$AQUI" && sha256sum --quiet -c CONGELADO.sha256 ) || { echo "EL CODIGO NO ES EL CONGELADO (CONGELADO.sha256 no cuadra): no se evalua." >&2; exit 3; }
cd "$AQUI/scripts"
exec "$PY" evalua.py "$MUESTRA" "$SALIDA" "$SIMBOLOS"
