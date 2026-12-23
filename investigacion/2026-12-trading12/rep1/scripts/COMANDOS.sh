#!/usr/bin/env bash
# Reproduce TODAS las cifras de rep1 desde la cinta. Con la maquina libre, una hora escasa; 6 hilos, 5 GB y ~5 GB de disco en REP_DATOS.
# Hace falta: /datos/derivados/v2 (la reparada), /datos/derivados/v2-antes (la de antes) y /datos/externo/{binance-vision,oficiales}.
#   COMANDOS.sh            todo, en orden
#   COMANDOS.sh antes|medir|usado|cierra|segunda|pruebas     una etapa
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd)
export REP_DATOS=${REP_DATOS:-/datos/investigacion/trading12/rep1}
corre() { local b=$1; shift; echo "== $(date -u +%H:%M:%SZ) $b $*"; REP_BRAZO=$b bash "$S/py.sh" "$S/$1.py" "${@:2}"; }

antes() {                       # la maquinaria es la misma: la cinta de antes da las cifras publicadas
  corre antes cinta
  corre antes mide
  corre antes repro
  corre antes mide usado        # aqui el congelado ya es el nuevo: solo se compara lo que sigue en el
  corre antes fuera
  corre antes frases subidas
}
medir() {                       # la cinta reparada: el brazo que decide y los dos que van al lado
  corre nuevo cinta
  corre nuevo iguales
  corre nuevo mide
  corre foto mide foto
  corre mes90 mide
}
usado() { corre nuevo mide usado; corre mes90 mide usado; }   # despues de escribir ../tfluc/preregistro/CONGELADO.tsv
cierra() {
  for b in nuevo mes90; do corre "$b" fuera; corre "$b" frases subidas; done
  for b in antes nuevo; do corre "$b" zonas_cambian calcula; done
  corre nuevo zonas_cambian
  corre nuevo fuera junta
  corre nuevo exploratorio
  corre nuevo compara clases    # «compara congela» reescribe el congelado: se hizo UNA vez, antes de abrir el tramo usado
  corre nuevo compara_oi
  corre nuevo frases
  bash "$S/py.sh" "$S/contra.py" "$REP_DATOS/tablas/nuevo"
  corre nuevo tablas_dueno      # las tablas de RESPUESTAS.md, por pantalla: tests/test_piezas.py exige que coincidan
  corre nuevo huellas
}
segunda() {                     # otra vez entera, desde la cinta: los mismos bytes
  export REP_VUELTA=-2
  medir
  usado
  unset REP_VUELTA
  corre nuevo bytes
}
pruebas() { bash "$S/py.sh" -m pytest -q -p no:cacheprovider "$S/../tests"; }

todo() {
  if [ $# -eq 0 ]; then set -- antes medir usado cierra segunda pruebas; fi
  for e in "$@"; do "$e"; done
}
todo "$@"; exit                 # en la misma linea: si alguien edita este fichero mientras corre, bash ya no lee mas
