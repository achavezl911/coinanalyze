#!/usr/bin/env bash
# Reproduce tablas/PRUEBAS.tsv, los fallos plantados y HASHES.tsv. Todo con el futuro inventado: no lee ningun dia real posterior al 2026-11-12.
# Entre 2 y 4 horas segun la carga; hasta 6 GB en TCONF_DATOS (por omision /datos/investigacion/trading12/tconf), que borra segun acaba.
# Hace falta lo mismo que para tfluc: /datos/derivados/v2, /datos/externo/{binance-vision,oficiales}, la base de tfluc y los segundos de tctx.
#
# La lectura de verdad no esta aqui. Es:  envoltorio.py mira 2027-09-24   (cuando se quiera)
#                                         envoltorio.py lee 2027-09-24    (una vez, desde ese dia, con la lista de huecos guardada en git)
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd)
T=$S/../tests
D=${TCONF_DATOS:-/datos/investigacion/trading12/tconf}
py() { bash "$S/../../tfluc/scripts/py.sh" "$@"; }

py -m pytest -q -p no:cacheprovider "$T/test_huecos.py" "$T/test_lectura.py"
py "$T/mutantes.py" "$D/pruebas/mutante"

py "$T/inventado.py" crudo "$D/crudo"          # ficheros de origen inventados: el base.py de verdad, una vez por cada camino
bash "$T/limpio.sh"
py "$T/compara.py"
py "$T/borra.py" crudo pruebas/crudo-limpio

py "$T/inventado.py" base "$D/inv1" 2027-09-24 # la misma base por recorte, para los escenarios con huecos
for e in limpio cinta precio segundos todo; do
  py "$T/larga.py" "$e"
  py "$T/borra.py" "pruebas/$e" "pruebas/base-$e"
done
py "$T/borra.py" inv1
py "$T/inventado.py" base "$D/inv2" 2028-12-24
for e in limpio2 oi ventana todo2; do
  py "$T/larga.py" "$e"
  py "$T/borra.py" "pruebas/$e" "pruebas/base-$e" "pruebas/$e-mano" "pruebas/base-$e-mano"
done
py "$T/borra.py" inv2 pruebas
py "$S/hashes.py"
