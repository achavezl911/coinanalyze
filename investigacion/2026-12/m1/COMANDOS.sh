#!/bin/bash
# M1 · todo lo corrido, en orden (2026-12-17, UTC). Reproduce HIPOTESIS.tsv y tablas.md.
set -eu
M1=/home/impl/wt-fable-investigacion/investigacion/2026-12/m1
PY=/home/impl/scripts-t42/py.sh
LOG=/home/impl/logs/fable-inv/m1
mkdir -p "$LOG"
# 0. Sonda de estructura (columnas, fechas, filas; ninguna metrica). Corrida ANTES del preregistro.
bash "$PY" "$M1/scripts/00_sonda.py" > "$LOG/00_sonda.log" 2>&1
# 1. Preregistro (20:18:32Z, sha256 29f83878...; ver PREREGISTROS.tsv). No repetir: ya esta anotado.
# bash /home/impl/wt-fable-investigacion/investigacion/2026-12/scripts/registra.sh "$M1/preregistro.md" F1-F5 m1 "$M1/PREREGISTROS.tsv"
# 2. Series diarias de RV (BV y cinta v2 de Binance y Bybit) -> /datos/investigacion/fable-1216/m1/*.npz
bash "$PY" "$M1/scripts/01_series.py" > "$LOG/01_series.log" 2>&1
# 3. Medida de F1-F5 (una sola corrida; la segunda es identica y solo guarda el log) -> HIPOTESIS.tsv, tablas.md
bash "$PY" "$M1/scripts/02_mide.py" > "$LOG/02_mide.log" 2>&1
