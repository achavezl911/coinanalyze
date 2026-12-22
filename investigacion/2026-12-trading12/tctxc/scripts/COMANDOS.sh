#!/usr/bin/env bash
# Reproduce cada cifra publicada en INFORME.md y RESPUESTAS.md.
#   COMANDOS.sh datos    construye antes las rejillas de 1 minuto y de 1 segundo (unos 3 GB en TCTX_DATOS; con el disco cargado, 35 min o mas)
#   COMANDOS.sh          solo calculos, con las rejillas ya hechas
# Acaba comparando todo con HASHES.tsv: tiene que decir «todos iguales».
set -euo pipefail
cd "$(dirname "$0")"
if [ "${1:-}" = "datos" ]; then
  bash py.sh base.py
  bash py.sh segundos.py
fi
bash py.sh calendario.py      # resultados/eventos.tsv
bash py.sh diag_oi.py         # diag_oi.tsv: que significa la marca de tiempo del OI
bash py.sh a_eventos.py       # a0_*, a1_*, a2_*, a3_*, a_movimiento
bash py.sh q54.py             # q54_*: preguntas T54-Q1..Q5
bash py.sh c_correl.py        # c1_* a c4_*
bash py.sh q56.py             # q56_*: preguntas T56-Q1..Q5
bash py.sh b_estacional.py    # b_*
bash py.sh robustez.py        # r_*: pruebas que solo pueden avisar o bajar una cifra
bash py.sh verifica.py        # v_*: replica con otro codigo y otra fuente (no importa nada del estudio)
bash py.sh congela.py         # preregistro/CONGELADO.tsv
bash py.sh hipotesis.py       # HIPOTESIS.tsv
bash py.sh confirma.py --ensayo
bash py.sh -m pytest -q -p no:cacheprovider --rootdir ../tests -c /dev/null ../tests
bash py.sh hashes.py --comprueba
