#!/bin/bash
# Corrida por lotes de T42: verifica (C1), deriva Parquet de 1 min y 1 h, grandes e histograma (C3, C4)
# e informa (C2, C6). Reanudable: verificar salta los ficheros ya comprobados con el mismo tamano y mtime (y toma
# de PREVIA, sin releer, los de una tabla anterior sin mtime si su ctime es anterior a la creacion de esa tabla)
# y derivar salta las tareas con marca _hecho; relanzar el mismo comando sigue donde se quedo.
# Y contrasta cada dia con las velas que publica la bolsa (C7): lo que falla (tambien un minuto sin dato con volumen en la
# vela) se rehace con el fichero diario de Binance; un dia de OKX o Bybit que falla o no casa del todo con su vela de 1 h se
# mira ademas con la de 1 min. Si despues sigue fallando, rc 6 y los dias quedan en _control/dias_no_validos.tsv.
# Al final, el precio de la vela publicada para los minutos sin dato (precio_vela, aparte de la cinta).
# Solo lee /datos/historia, /datos/externo y PREVIA. C7 baja de la red ficheros publicos de las bolsas.
#   uso: bash investigacion/historia/corre.sh [DESDE=2020-01] [HASTA=2026-11]
#   entorno: LIQ (obligatorio: directorio de las liquidaciones por evento), PROCESOS (6), SALIDA (/datos/derivados/v2), PY (/opt/investigacion/venv/bin/python),
#            PREVIA (/datos/derivados/v1/_control/verificacion.tsv; vacio = no se usa),
#            VELAS ($SALIDA/_velas) y COMPLEMENTO ($SALIDA/_complemento): lo que baja C7,
#            VERIFICA_FILTRO (regex; vacio = todo el manifiesto; lo no verificado queda como hueco)
set -u -o pipefail
DESDE=${1:-2020-01}; HASTA=${2:-2026-11}
PROCESOS=${PROCESOS:-6}; SALIDA=${SALIDA:-/datos/derivados/v2}; PY=${PY:-/opt/investigacion/venv/bin/python}
EXTERNO=/datos/externo
[ -n "${LIQ:-}" ] || { echo "falta LIQ: directorio de las liquidaciones por evento (LIQ=<dir> bash $0 ...)" >&2; exit 2; }
VELAS=${VELAS:-$SALIDA/_velas}; COMPLEMENTO=${COMPLEMENTO:-$SALIDA/_complemento}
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
paso "C7 velas publicadas"
"$PY" -m investigacion.historia.velas --velas "$VELAS" --locales "$EXTERNO/binance-vision/klines" \
  --desde "$DESDE" --hasta "$HASTA" || exit 4
mkdir -p "$COMPLEMENTO"; [ -f "$COMPLEMENTO/_manifiesto.tsv" ] || : > "$COMPLEMENTO/_manifiesto.tsv"
deriva() {
  "$PY" -m investigacion.historia.derivar --salida "$SALIDA" --control "$SALIDA/_control" --externo "$EXTERNO" \
    --liquidaciones "$LIQ" --velas "$VELAS" --complemento "$COMPLEMENTO" --procesos "$PROCESOS" "$@"
}
contrasta() {
  "$PY" -m investigacion.historia.contraste --derivados "$SALIDA" --velas "$VELAS" --complemento "$COMPLEMENTO" \
    --salida "$SALIDA/_control" --desde "$DESDE-01" --hasta "$(ultimo_dia)" --procesos "$PROCESOS" "$@"
}
ultimo_dia() { date -u -d "$HASTA-01 +1 month -1 day" +%F; }
paso "C3/C4 derivados"
deriva --desde "$DESDE" --hasta "$HASTA"
rc=$?
paso "C7 contraste con las velas, dia a dia"
contrasta --baja-diarios "$COMPLEMENTO"; mal=$?
MALOS="$SALIDA/_control/dias_no_validos.tsv"; MINUTO="$SALIDA/_control/dias_por_minuto.tsv"
if [ "$(wc -l < "$MINUTO")" -gt 1 ]; then  # la primera linea es la cabecera
  paso "C7 velas de 1 min de los dias de $MINUTO, y se contrasta otra vez"
  "$PY" -m investigacion.historia.velas --velas "$VELAS" --minutos "$MINUTO" || rc=5
  contrasta --baja-diarios "$COMPLEMENTO"; mal=$?
fi
if [ "$mal" != 0 ]; then
  paso "C7 se rehacen los meses de $MALOS"
  deriva --tareas "$MALOS" || rc=5
  contrasta || { rc=6; echo "quedan dias no validos: $MALOS" >&2; }
fi
paso "precio publicado de los minutos sin dato"
"$PY" -m investigacion.historia.precio_vela --derivados "$SALIDA" --locales "$EXTERNO/binance-vision/klines" || rc=5
paso "C2/C6 informe"
"$PY" -m investigacion.historia.informe --salida "$SALIDA" --externo "$EXTERNO" || rc=5
cp investigacion/historia/ESQUEMA.md "$SALIDA/ESQUEMA.md"
paso "fin rc=$rc (si rc != 0, relanzar el mismo comando: repite solo lo que falta)"
exit $rc
