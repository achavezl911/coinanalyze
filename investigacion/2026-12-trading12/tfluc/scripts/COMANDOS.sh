#!/usr/bin/env bash
# Reproduce TODAS las cifras publicadas, en orden, desde los insumos de solo lectura. Unos 25 minutos con 6 hilos y 5 GB.
# Hace falta: /datos/derivados/v2, /datos/externo/{binance-vision,oficiales,libro-produccion} y LIQ=carpeta de las liquidaciones publicas (dia 1 de cada mes);
# para E2 y R3, las rejillas de 1 segundo de BTC del estudio de contexto (tctx) en /datos/investigacion/trading12/tctx (TFLU_REJILLAS las cambia de sitio).
# TFLU_SALIDA = carpeta de trabajo (por omision /datos/investigacion/trading12/tfluc, ~2 GB). TFLU_TABLAS = donde deja las tablas (por omision ../tablas).
set -euo pipefail
: "${LIQ:?falta LIQ=carpeta de las liquidaciones publicas del dia 1 de cada mes}"
S=$(cd "$(dirname "$0")" && pwd)
py() { echo "== $*"; bash "$S/py.sh" "$S/$1.py" "${@:2}" > /dev/null; }

py base                      # rejilla de 1 minuto, liquidaciones una a una, profundidad publica
py libro                     # libro propio por minuto: desequilibrios y muros
py e                         # T50: E1 reparto, E3 cuando cambia, E4 impacto, E5 indicador, E6 cobertura
py e2                        # T50: E2 segundos
py eq                        # banco T50-Q1..Q5
py zonas                     # T58: zonas estimadas GC
py g                         # T58: G1 (GA, GB y GC contra liquidaciones reales) y T58-Q5
py gq                        # banco T58-Q1..Q4
py f                         # T55: F1, F3 y banco T55-Q1..Q5
py r                         # robustez R1..R5
for g in e e2 eq gq f r; do py "$g" usado; done  # tramo ya usado: solo lo que esta en preregistro/CONGELADO.tsv
py tamanos                   # lo que ocupan las capturas y lo que tarda el indicador
py hipotesis                 # HIPOTESIS.tsv: Holm, clase y motivo
py hashes                    # HASHES.tsv: insumos y ficheros publicados
bash "$S/py.sh" -m pytest -q -p no:cacheprovider "$S/../tests"
bash "$S/py.sh" "$S/confirma.py" ensayo   # la seleccion por la maquinaria del futuro: 36 de 36 cifras iguales
