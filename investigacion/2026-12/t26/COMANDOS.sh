#!/bin/bash
# T26 · todo lo corrido, en orden (2026-12-17, UTC). Cada linea se lanzo una sola vez.
T26=/home/impl/wt-fable-investigacion/investigacion/2026-12/t26
PY=/home/impl/scripts-t42/py.sh
# 1. Formato y cobertura de los ficheros (no mide basis ni funding)
bash $PY $T26/scripts/t26_explora.py
# 2. Preregistro (antes de medir)
bash /home/impl/wt-fable-investigacion/investigacion/2026-12/scripts/registra.sh $T26/preregistro.md t26-estabilidad t26 $T26/PREREGISTROS.tsv
# 3. Preparacion: basis de 1 min sincrono a /datos/investigacion/fable-1216/t26/
bash $PY $T26/scripts/t26_prepara.py
# 4. Medida unica: escribe tablas_agregadas.md, HIPOTESIS.tsv, episodios_por_mes.tsv (y el detalle privado)
bash $PY $T26/scripts/t26_mide.py
