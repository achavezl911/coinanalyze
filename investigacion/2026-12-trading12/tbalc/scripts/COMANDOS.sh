#!/bin/bash
# Reproduce todas las cifras publicadas, en orden. Unos 25 minutos y 1,4 GB en TBAL_DATOS. Nada sale de esta maquina.
# Cada guion exige su plan registrado (PREREGISTROS.tsv) y se niega a medir si el plan cambio.
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
export TZ=UTC OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export TBAL_DATOS="${TBAL_DATOS:-/datos/investigacion/trading12/tbalc}"
PY="nice -n 10 ${PY:-/opt/investigacion/venv/bin/python}"
mkdir -p "$TBAL_DATOS/tmp" "$TBAL_DATOS/min"

$PY "$AQUI/rejilla.py"                 # cinta publica por minuto -> TBAL_DATOS/min/*.npy

# D · una sola definicion de ballena (BALLENA.md)
$PY "$AQUI/d1_umbral.py" --usado       # D1_CONTRASTES.tsv, D1_NIVELES.tsv
$PY "$AQUI/d2_absorcion.py"            # D2_TAMANOS.tsv, D2_EJEMPLO_1M.tsv, D2_VIGENTES.tsv
$PY "$AQUI/d3_vigencia.py"             # D3_FIJOS.tsv, D3_COBERTURA.tsv

# A · ballena pasiva e inventario; T49-Q1..Q5
$PY "$AQUI/a_ballena.py"               # A0_IDENTIDAD.tsv, A_CONTRASTES.tsv
$PY "$AQUI/t49.py"                     # T49_PREGUNTAS.tsv
$PY "$AQUI/a_explora.py"               # A_EXPLORATORIO.tsv

# C · mapas de calor; T48-Q1..Q5
$PY "$AQUI/t48.py"                     # T48_MAPAS.tsv
$PY "$AQUI/mapas_datos.py"             # TBAL_DATOS/mapas.json
nice -n 10 "${PY_CAIRO:-/usr/bin/python3}" "$AQUI/mapas_png.py"  # mapas/*.png (necesita cairo)

# B · rango y micro rango
$PY "$AQUI/t39.py"                     # T39_RANGOS.tsv
$PY "$AQUI/b_ejemplo.py"               # B_EXPLORATORIO.tsv, B_EJEMPLO.tsv

$PY "$AQUI/corrige_oi.py"              # OI_CORREGIDO.tsv, y la primera version en la nota de las filas de A y B que cambiaron

# E · lo que A dejo abierto: direccion en futuros, tres huellas mas y las escaleras del libro
$PY "$AQUI/e_continua.py"              # E_CONTRASTES.tsv
$PY "$AQUI/e_escaleras.py"             # E_ESCALERAS.tsv, E_ESCALERAS_MAYORES.tsv, E_ESCALERA_CASO.tsv
$PY "$AQUI/c_tamanos.py"               # C_TAMANOS.tsv

# El tramo ya usado, una sola vez, y el registro
$PY "$AQUI/confirma.py" usado          # CONFIRMA_USADO.tsv
$PY "$AQUI/hipotesis.py" --hashes      # HIPOTESIS.tsv, HASHES.tsv
$PY -m pytest -q -p no:cacheprovider -c /dev/null --rootdir="$AQUI/.." "$AQUI/../tests"

# Con datos futuros (ver preregistro/CONGELADO.md): ampliar la cinta y, en una carpeta de datos NUEVA,
#   TBAL_FIN=2027-04-01 TBAL_DATOS=... rejilla.py ; TBAL_FIN=... confirma.py futuro
