#!/bin/bash
# Corrida por lotes de T42: verifica (C1), deriva Parquet de 1 min y 1 h, grandes e histograma (C3, C4)
# e informa (C2, C6). Reanudable: verificar salta los ficheros ya comprobados con el mismo tamano y mtime (y toma
# de PREVIA, sin releer, los de una tabla anterior sin mtime si su ctime es anterior a la creacion de esa tabla)
# y derivar salta las tareas con marca _hecho; relanzar el mismo comando sigue donde se quedo.
# Solo lee /datos/historia, /datos/externo y PREVIA.
#   uso: bash investigacion/historia/corre.sh [DESDE=2020-01] [HASTA=2026-11]
#   entorno: LIQ (obligatorio: directorio de las liquidaciones por evento), PROCESOS (6), SALIDA (/datos/derivados/v2), PY (/opt/investigacion/venv/bin/python),
#            PREVIA (/datos/derivados/v1/_control/verificacion.tsv; vacio = no se usa),
#            VERIFICA_FILTRO (regex; vacio = todo el manifiesto; lo no verificado queda como hueco)
set -u -o pipefail
DESDE=${1:-2020-01}; HASTA=${2:-2026-11}
PROCESOS=${PROCESOS:-6}; SALIDA=${SALIDA:-/datos/derivados/v2}; PY=${PY:-/opt/investigacion/venv/bin/python}
EXTERNO=/datos/externo
[ -n "${LIQ:-}" ] || { echo "falta LIQ: directorio de las liquidaciones por evento (LIQ=<dir> bash $0 ...)" >&2; exit 2; }
PREVIA=${PREVIA-/datos/derivados/v1/_control/verificacion.tsv}
RAIZ_REPO=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$SALIDA/_registro" "$SALIDA/_control"
REG="$SALIDA/_registro/corre-$(date -u +%Y%m%dT%H%M%SZ).log"
exec 9> "$SALIDA/_registro/.cerrojo"
flock -n 9 || { echo "ya hay una corrida en marcha (cerrojo $SALIDA/_registro/.cerrojo)" >&2; exit 3; }
exec > >(tee -a "$REG") 2>&1
cd "$RAIZ_REPO" || exit 2
paso() { echo "$(date -u +%FT%TZ) == $*"; }

paso "inicio $DESDE..$HASTA procesos=$PROCESOS salida=$SALIDA commit=$(git rev-parse --short HEAD 2>/dev/null)"
COTA=0; [ -n "$PREVIA" ] && [ -f "$PREVIA" ] && COTA=$(stat -c %W "$PREVIA")  # 0 = sin fecha de creacion
paso "C1 verificacion (tamano y sha256 de todo el manifiesto; salta lo hecho; previa=${PREVIA:-no} cota=$COTA)"
"$PY" -m investigacion.historia.verificar --control "$SALIDA/_control" --procesos "$PROCESOS" \
  --filtro "${VERIFICA_FILTRO:-}" --previa "${PREVIA:-/dev/null}" --previa-cota "$COTA" || exit 4
paso "C3/C4 derivados"
"$PY" -m investigacion.historia.derivar --salida "$SALIDA" --control "$SALIDA/_control" \
  --externo "$EXTERNO" --liquidaciones "$LIQ" --desde "$DESDE" --hasta "$HASTA" --procesos "$PROCESOS"
rc=$?
paso "C2/C6 informe"
"$PY" -m investigacion.historia.informe --salida "$SALIDA" --externo "$EXTERNO" || rc=5
cp investigacion/historia/ESQUEMA.md "$SALIDA/ESQUEMA.md"
paso "fin rc=$rc (si rc != 0, relanzar el mismo comando: repite solo lo que falta)"
exit $rc
