#!/bin/bash
set -eu
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TZ=UTC
export TMPDIR=/home/revisor/privado
umask 077
B=/opt/investigacion/venv/bin/python
P=/home/revisor/privado
I=$(echo /home/revisor/insumos/*-1216)
# 2026-12-17T21:21:16Z lectura de encargo, guiones, SQL, diseño y esquema
# 2026-12-17T21:21:52Z revisión de formatos y manifiestos
git rev-parse --short=8 HEAD
git show 0653b3fd:app/orderflow.py | sed -n '1566,1597p;1663,1712p'
# En la repetición verificar registros originales, sin volver a fecharlos.
verifica() { awk -F '\t' -v nom="$1" '$2==nom{print $3"  "$2}' PREREGISTROS.tsv | sha256sum -c -; }
# 2026-12-17T21:22:22Z
verifica preregistro/W1.md
# 2026-12-17T21:22:27Z
$B -m pip freeze > entorno.txt
$B -u scripts/original.py > "$P/original.txt"
# 2026-12-17T21:23:22Z
# intento sin salida, ICU al conectar. $B scripts/corte.py > "$P/corte.txt"
# 2026-12-17T21:23:39Z
# intento sin salida, API de relación. $B -u scripts/corte.py > "$P/corte.txt"
# 2026-12-17T21:23:52Z
$B -u scripts/corte.py > "$P/corte.txt"
# 2026-12-17T21:24:33Z
# control de signo del ajuste corregido en la segunda pasada. $B -u scripts/replica.py > "$P/replica.txt"
# 2026-12-17T21:25:36Z
verifica preregistro/W2.md
# 2026-12-17T21:25:36Z
verifica preregistro/W3.md
# 2026-12-17T21:25:36Z
verifica preregistro/W4.md
# 2026-12-17T21:25:36Z
$B -u scripts/replica.py > "$P/replica.txt"
# 2026-12-17T21:26:13Z
$B -u scripts/m1.py > "$P/m1.txt"
# 2026-12-17T21:26:57Z
$B -u scripts/m2.py > "$P/m2.txt"
# 2026-12-17T21:27:36Z
verifica preregistro/W5-mercados.md
# 2026-12-17T21:27:37Z
verifica preregistro/W5-T26.md
# 2026-12-17T21:27:37Z
verifica preregistro/W5-T41.md
# 2026-12-17T21:27:42Z
$B scripts/constantes.py && sha256sum MULTIPLICADORES.tsv
# 2026-12-17T21:28:18Z
echo '577ee313dd8a2608f36b35d209dbc6ebbef97c1bbee2d7eb2a4b3f4db18fb669  MULTIPLICADORES.tsv' | sha256sum -c -
$B -u scripts/t46.py > "$P/t46.txt"
# 2026-12-17T21:29:02Z
$B -u scripts/mercados.py > "$P/mercados.txt"
# 2026-12-17T21:30:00Z
$B -u scripts/t41.py > "$P/t41.txt"
# 2026-12-17T21:30:58Z
verifica preregistro/W1-complemento.md
# 2026-12-17T21:31:39Z
# sin pagos comunes en último tramo. $B -u scripts/complemento.py > "$P/complemento.txt"
# 2026-12-17T21:31:47Z
# prima no disponible en toda la cesta. $B scripts/t26.py
# 2026-12-17T21:31:55Z
# ruta relativa del insumo. $B -u scripts/complemento.py > "$P/complemento.txt"
# 2026-12-17T21:32:08Z
# cálculo inicial, IC de mediana incorporados al final. $B scripts/t26.py
# 2026-12-17T21:32:13Z
$B -u scripts/complemento.py > "$P/complemento.txt"
# 2026-12-17T21:34:22Z
# primera tabla parcial, integrada al final. $B scripts/tabla_r.py
# 2026-12-17T21:35:03Z
$B -m pytest -q -p no:cacheprovider pruebas && $B scripts/margenes.py > "$P/margenes.txt"
# 2026-12-17T21:36:19Z
# primer resumen parcial, integrado al final. $B scripts/sintesis.py
# 2026-12-17T21:37:13Z
$B scripts/margenes34a.py
# 2026-12-17T21:37:32Z
# error de comillas. $B scripts/calidad.py > "$P/calidad.txt"
# 2026-12-17T21:37:39Z
# segundo intento, mismas comillas. $B scripts/calidad.py > "$P/calidad.txt"
# 2026-12-17T21:37:43Z
$B scripts/calidad.py > "$P/calidad.txt"
# 2026-12-17T21:38:21Z
$B scripts/intervalos.py && $B scripts/tabla_r.py # síntesis inicial ampliada al final
# 2026-12-17T21:39:07Z
$B scripts/t26.py && $B scripts/sintesis.py
# 2026-12-17T21:39:48Z
$B scripts/verifica.py
# 2026-12-17T21:43:58Z
$B scripts/huellas.py
awk -F '\t' 'NR>1 {print $3"  /home/revisor/privado/"$1}' HASHES.tsv | sha256sum -c --quiet -
awk -F '\t' 'NR>1 {print $3"  "$2}' PREREGISTROS.tsv | sha256sum -c -
$B -m pytest -c /dev/null -q -p no:cacheprovider pruebas
$B scripts/verifica.py
