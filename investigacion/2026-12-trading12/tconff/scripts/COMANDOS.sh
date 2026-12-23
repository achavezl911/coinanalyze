#!/usr/bin/env bash
# Reproduce todas las cifras de tconff y la tabla ../tconf/tablas/PRUEBAS.tsv. Con la maquina ocupada, unas tres horas; hasta 6 GB en DATOS.
# Hace falta /datos/derivados/v2, /datos/externo/{binance-vision,oficiales}, los segundos de tctx y las bases de tfluc y rep1 (solo para brazo_zonas.py).
#   COMANDOS.sh base|reglas|largas|pruebas     una etapa; sin nada, todas en orden
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd)
R=$S/../..
D=${TCONFF_DATOS:-/datos/investigacion/trading12/tconff}
export TCONFF_DATOS=$D TCONF_DATOS=$D TCONF_VISION=$D/vision TCONF_ESTUDIO=$D/estudio/base
py() { bash "$R/tfluc/scripts/py.sh" "$@"; }
borra() { py "$R/tconf/tests/borra.py" "$@"; }

base() {
  py "$S/baja_metricas.py" "$D/metrics"        # 357 ficheros, uno cada 6,5 s
  py "$S/base_propia.py"                       # tablas/BASE.tsv
}
reglas() {
  py "$S/reglas.py" oi
  py "$S/reglas.py" mes
  py "$S/brazo_zonas.py"; borra brazo0 brazo1 brazo2
  py "$S/ensayo.py" || true                    # 32 de 34: C35 y C36 cambian de sorteo (INFORME.md)
}
largas() {
  py "$R/tconf/tests/inventado.py" base "$D/inv1" 2027-09-24
  for e in limpio cinta precio segundos mes todo; do py "$R/tconf/tests/larga.py" "$e"; borra "pruebas/$e" "pruebas/base-$e"; done
  borra inv1
  py "$R/tconf/tests/inventado.py" base "$D/inv2" 2028-12-24
  for e in limpio2 oi ventana todo2; do py "$R/tconf/tests/larga.py" "$e"; borra "pruebas/$e" "pruebas/base-$e" "pruebas/$e-mano" "pruebas/base-$e-mano"; done
  borra inv2
  py "$R/tconf/tests/inventado.py" crudo "$D/crudo"
  bash "$R/tconf/tests/limpio.sh"
  py "$R/tconf/tests/compara.py"
  borra crudo pruebas
}
pruebas() {
  py -m pytest -q -p no:cacheprovider --basetemp "$D/pytest" "$S/../tests" "$R/tconf/tests"
  borra pytest
  py "$S/../tests/mutantes.py" "$D/mutante"
  py "$R/tconf/tests/mutantes.py" "$D/mutante"
}
todo() {
  if [ $# -eq 0 ]; then set -- base reglas largas pruebas; fi
  for e in "$@"; do "$e"; done
  py "$R/tconf/scripts/hashes.py"
  py "$S/hashes.py"
}
todo "$@"; exit
