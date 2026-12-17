#!/bin/bash
# Todo lo corrido en el modulo mercados-t32, en orden (2026-12-17, UTC). PY envuelve el python del entorno de investigacion.
PY="bash /home/impl/scripts-t42/py.sh"
M=/home/impl/wt-fable-investigacion/investigacion/2026-12/mercados-t32
R="bash /home/impl/wt-fable-investigacion/investigacion/2026-12/scripts/registra.sh"

# 0. Lectura de documentacion (no mide): esquema, series y columnas de un Parquet
$PY $M/scripts/lee_doc.py esquema
$PY $M/scripts/lee_doc.py series      # no hay filas de velas en series.tsv: la cobertura se calcula en construye.py
$PY $M/scripts/lee_doc.py parquet

# 1. Preregistro ANTES de medir (20:19:20Z)
$R $M/preregistro.md A-B-C1-C2-C3-D1-D2-D3 mercados-t32 $M/PREREGISTROS.tsv

# 2. Extraccion de rejillas de 1 min por serie (no mide; salida privada en /datos/investigacion/fable-1216/mercados-t32)
$PY $M/scripts/construye.py

# 3. Fase 1 · desarrollo (datos cortados en 2025-07-01). Una corrida de cada una; no hubo que repetir.
$PY $M/scripts/mide_ab.py --fase desarrollo
$PY $M/scripts/mide_cd.py --fase desarrollo
$PY $M/scripts/ensambla.py --fase desarrollo      # Holm por familia; escribe tablas/a_confirmar.tsv

# 4. Lista congelada de lo que pasa a confirmacion, registrada ANTES de abrir el sellado (20:25:59Z)
$R $M/tablas/a_confirmar.tsv lista-congelada-antes-del-sellado mercados-t32 $M/PREREGISTROS.tsv

# 5. Fase 2 · SELLADO, UNA corrida de cada una
$PY $M/scripts/mide_ab.py --fase sellado
$PY $M/scripts/mide_cd.py --fase sellado
$PY $M/scripts/ensambla.py --fase sellado         # decision final y HIPOTESIS.tsv

# 6. Resumen para redactar (no mide)
$PY $M/scripts/resumen.py
