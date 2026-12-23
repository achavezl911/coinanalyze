#!/usr/bin/env bash
# limpio.sh: la lectura de 2027-09-24 con el futuro inventado y sin huecos, por confirma.py solo y por el envoltorio, pasando los dos por el base.py de verdad.
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
D=${TCONF_DATOS:-/datos/investigacion/trading12/tconf}
C=$D/pruebas/crudo-limpio
bash "$T/caja.sh" "$C"
printf 'clase\ttipo\tmoneda\tmercado\tdesde\thasta\tfuente\n' > "$C/tconf/huecos/2027-09-24.tsv"
for t in cinta precio oi libro; do printf 'revisado\t%s\t*\t*\t2026-11-13\t2027-09-24\tfuturo inventado, sin huecos\n' "$t" >> "$C/tconf/huecos/2027-09-24.tsv"; done
git -C "$C" add -A tconf
git -C "$C" -c user.name=pruebas -c user.email=pruebas@localhost commit -qam lista
export PYTHONPATH=$T/crudo CRUDO=$D/crudo TFLU_REJILLAS=$D/crudo/s1
py() { bash "$C/tfluc/scripts/py.sh" "$T/lanza.py" "$C" "$@"; }
echo "== envoltorio mira"; time TCONF_DATOS=$C/datos py 2027-10-01 envoltorio mira 2027-09-24
echo "== envoltorio lee"; time TCONF_DATOS=$C/datos py 2027-10-01 envoltorio lee 2027-09-24
mv "$C/tfluc/preregistro/LEIDO.tsv" "$C/LEIDO-envoltorio.tsv"
echo "== confirma.py solo"; time TFLU_SALIDA=$C/solo/tfluc py 2027-10-01 confirma lee 2027-09-24
