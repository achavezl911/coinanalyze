#!/bin/bash
# Corrida por lotes de T42: verifica (C1), deriva Parquet de 1 min y 1 h, grandes e histograma (C3, C4)
# e informa (C2, C6). Reanudable: verificar salta los ficheros ya comprobados y derivar las tareas con marca
# _hecho; relanzar el mismo comando sigue donde se quedo. Solo lee /datos/historia y /datos/externo.
#   uso: bash investigacion/historia/corre.sh [DESDE=2020-01] [HASTA=2026-11]
#   entorno: PROCESOS (6), SALIDA (/datos/derivados/v1), PY (/opt/investigacion/venv/bin/python),
#            VERIFICA_FILTRO (regex; vacio = todo el manifiesto; lo no verificado queda como hueco)
set -u -o pipefail
DESDE=${1:-2020-01}; HASTA=${2:-2026-11}
PROCESOS=${PROCESOS:-6}; SALIDA=${SALIDA:-/datos/derivados/v1}; PY=${PY:-/opt/investigacion/venv/bin/python}
EXTERNO=/datos/externo; LIQ=$EXTERNO/tardis-gratis
RAIZ_REPO=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$SALIDA/_registro" "$SALIDA/_control"
REG="$SALIDA/_registro/corre-$(date -u +%Y%m%dT%H%M%SZ).log"
exec 9> "$SALIDA/_registro/.cerrojo"
flock -n 9 || { echo "ya hay una corrida en marcha (cerrojo $SALIDA/_registro/.cerrojo)" >&2; exit 3; }
exec > >(tee -a "$REG") 2>&1
cd "$RAIZ_REPO" || exit 2
paso() { echo "$(date -u +%FT%TZ) == $*"; }

paso "inicio $DESDE..$HASTA procesos=$PROCESOS salida=$SALIDA commit=$(git rev-parse --short HEAD 2>/dev/null)"
paso "C1 verificacion (tamano y sha256 de todo el manifiesto; salta lo hecho)"
"$PY" -m investigacion.historia.verificar --control "$SALIDA/_control" --procesos "$PROCESOS" \
  --filtro "${VERIFICA_FILTRO:-}" || exit 4
paso "C3/C4 derivados"
"$PY" -m investigacion.historia.derivar --salida "$SALIDA" --control "$SALIDA/_control" \
  --externo "$EXTERNO" --liquidaciones "$LIQ" --desde "$DESDE" --hasta "$HASTA" --procesos "$PROCESOS"
rc=$?
paso "C2/C6 informe"
"$PY" -m investigacion.historia.informe --salida "$SALIDA" --externo "$EXTERNO" || rc=5
cp investigacion/historia/ESQUEMA.md "$SALIDA/ESQUEMA.md"
paso "fin rc=$rc (si rc != 0, relanzar el mismo comando: repite solo lo que falta)"
exit $rc
