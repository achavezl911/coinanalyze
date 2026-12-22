#!/bin/bash
# Repite todas las cifras publicadas de TDIS (T53, T57, T52, T51). Unos 20 minutos con 4 hilos y 5 GB de memoria.
# Escribe la base en /datos/investigacion/trading12/tdisc (1,5 GB) y las tablas en ../tablas. Solo lee los datos de entrada.
# Otra carpeta: TDISC_SALIDA=<carpeta> bash COMANDOS.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
corre() { echo "== $*"; bash ./py.sh "$@"; }

corre base.py                  # velas, contado, OI, funding y liquidaciones propias, minuto a minuto
corre t53.py                   # colas y T53-Q1..Q5     -> T53_*.tsv
corre t57.py                   # funding y T57-Q1..Q5   -> T57_*.tsv
corre t52.py avisos            # todos los avisos       -> avisos.parquet y rangos.parquet
corre t52.py                   # T52 y T52-Q1..Q5       -> T52_*.tsv
corre t51.py                   # rejilla y T51-Q1..Q5   -> T51_*.tsv
corre explora.py               # comprobaciones exploratorias -> X_T5*.tsv, X_contrastes.tsv
corre tiempo.py                # coste en directo       -> X_tiempo.tsv
corre confirma.py ensayo       # la maquina de confirmar sobre lo ya publicado -> CONFIRMA_ensayo*.tsv
[ -f ../tablas/CONFIRMA_usado.tsv ] || corre confirma.py usado   # UNA mirada; ya hecha el 2026-12-22 -> CONFIRMA_usado*.tsv
corre segunda_colas.py         # segunda cuenta con otro codigo: tiene que dar lo de T53_contrastes.tsv
corre segunda_carry.py         # idem, T57_carry.tsv a 7 dias
corre registro.py            # HIPOTESIS.tsv y HASHES.tsv
echo "== pruebas (la del SQL pide TEST_DATABASE_URL)"
bash ./py.sh -m pytest -q -p no:cacheprovider ../tests
