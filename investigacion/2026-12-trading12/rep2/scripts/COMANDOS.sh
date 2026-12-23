#!/usr/bin/env bash
# Reproduce cada cifra publicada de REP-2, en este orden. Unas 5 h con seis hilos y la maquina cargada. No sale a la red.
# Hace falta: /datos/derivados/v2 (reparada) y v2-antes, /datos/externo/binance-vision y las rejillas viejas de /datos/investigacion/trading12.
# Disco: unos 4,4 GB en REP2_DATOS, y 1,6 GB mas mientras dura la segunda corrida.
set -euo pipefail
S="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py() { bash "$S/py.sh" "$S/$1" "${@:2}"; }
export REP2_ARBOL="${REP2_ARBOL:-/home/impl/scripts-rep2/arbol}" REP2_DATOS="${REP2_DATOS:-/datos/investigacion/trading12/rep2}"

py prepara.py arboles                       # programas de cada commit + CAMBIOS.tsv
py prepara.py cinta-vieja                   # la cinta de antes, por enlaces

# 1. La puerta: la cinta de antes devuelve lo publicado
for e in tbalc tdisc t52a tctxc; do bash "$S/corre.sh" viejo "$e"; done
py compara.py puerta                        # PUERTA.tsv

# 2. Lo que decide
for e in tbalc tdisc t52a tctxc; do bash "$S/corre.sh" nuevo "$e"; done
bash "$S/corre.sh" con tctxc
py compara.py tablas                        # CONTRASTES.tsv, CIFRAS.tsv, TABLAS.tsv, nuevas/
py insumos.py                               # INSUMOS.tsv, SUMAS_TCTX.tsv, HISTOGRAMA.tsv

# 3. Exploratorio
bash "$S/corre.sh" estricto tbalc
bash "$S/corre.sh" completo tbalc
py hipotesis.py                             # HIPOTESIS.tsv

# 4. Pruebas
py cuenta2.py                               # CUENTA2.tsv
for f in d1 t49 t48 t52 tctx; do py basura.py "$f"; done
bash "$S/segunda.sh"                        # desde carpetas vacias, en arbol2
py compara.py bytes "$REP2_ARBOL" "${REP2_ARBOL2:-/home/impl/scripts-rep2/arbol2}"   # DOS_CORRIDAS.tsv
bash "$S/py.sh" -m pytest -q --basetemp=/dev/shm/rep2-pt -p no:cacheprovider "$S/../tests"
rm -rf /dev/shm/rep2-pt

# 5. El informe
py informe.py                               # las tablas de INFORME.md
py huellas.py                               # HASHES.tsv
