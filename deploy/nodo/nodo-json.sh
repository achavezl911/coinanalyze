#!/bin/bash
# T6 (fase 1, PR 5) · la tarea horaria del NODO que deja en 140 /var/lib/coinalyze-bot/nodo.json: el contrato v:1 que lee
# el vigia (app/bot/vigia.py, lee_nodo; fijado por tests/test_vigia_nodo.py). Ningun agente llega al nodo (P20): el nodo
# EMPUJA un fichero sin secretos (pct push a .tmp + pct exec mv: atomico, 644 root). La lanza coinalyze-nodo-json.timer.
# Lo que no puede medir lo deja en null, y el vigia lo da por SIN JUZGAR (P2); si este guion no llega, nodo_mudo a las 3 h.
#   pool     lvs del pool fino            -> pool_nodo; si no contesta en LVS_S, null
#   archivo  df del disco de archivo, el ultimo .enc y su sha256 contra su .sha256 (una vez mientras ninguno de los dos cambie)
#   fuera    null hasta PR 7
#   externo  (L50-S) el segundo disco fisico (USB) y sus dos copias: la cifrada diaria y la del archivo de mercado -> externo
#            No lee ni un byte de un .enc ni calcula sumas; y si el disco no contesta en EXTERNO_S, sigue sin el.
# Variables (el valor por defecto de POOL es INFERIDO, diseno de la fase 1 seccion E: comprobar con `lvs` en el nodo).
set -u
export LC_ALL=C  # lvs con coma decimal no es un numero JSON
POOL=${POOL:-pve/data}
ARCHIVO=${ARCHIVO:-/mnt/archivo}
COPIAS=${COPIAS:-$ARCHIVO/coinalyze-140}
CT=${CT:-140}
DESTINO=${DESTINO:-/var/lib/coinalyze-bot/nodo.json}
ESTADO=${ESTADO:-/var/lib/coinalyze-nodo-json}  # recuerda la huella del ultimo .enc cuyo sha256 cuadro
RECIENTE_S=${RECIENTE_S:-900}  # un .enc mas joven puede estar copiandose: no se comprueba aun
MERCADO=${MERCADO:-$ARCHIVO/coinalyze}  # el archivo horario (tools/archivo/archiva.sh)
EXTERNO=${EXTERNO:-/mnt/externo}
EXTERNO_COPIAS=${EXTERNO_COPIAS:-$EXTERNO/coinalyze/copias}
EXTERNO_MERCADO=${EXTERNO_MERCADO:-$EXTERNO/archivo-nodo}
EXTERNO_S=${EXTERNO_S:-120}
LVS_S=${LVS_S:-60}

num() { if [[ ${1:-} =~ ^[0-9]+([.][0-9]+)?$ ]]; then printf '%s' "$1"; else printf null; fi; }
# Lo que ata una verificacion a ESE fichero y a ESA suma (Z5-28): nombre, tamano, inodo y fecha de los dos. Si falta uno, vacia.
huella() { local a b; a=$(stat -L -c '%s:%i:%.9Y' "$1" 2>/dev/null) && b=$(stat -L -c '%s:%i:%.9Y' "$1.sha256" 2>/dev/null) && printf '%s %s %s' "$(basename "$1")" "$a" "$b"; }
str() { if [[ ${1:-} =~ ^[A-Za-z0-9._:+/-]+$ ]]; then printf '"%s"' "$1"; else printf null; fi; }

SIN_MEDIR='"montado":null,"libre_gb":null,"copias":{"n_enc":null,"ultimo_enc":null,"ultimo_ts":null,"tamano_ok":null,"suma_ok":null},"archivo":{"falta":null,"falta_ts":null,"atraso_h":null}'
fecha() { [[ ${1:-} =~ ^[0-9]+$ ]] && date -u -d "@$1" +%Y-%m-%dT%H:%M:%SZ; }
# Los ficheros de los dias $2 y $3 bajo $1, de cualquier tabla: ruta, tamano y fecha
de_los_dias() { (shopt -s nullglob; cd "$1" || exit 1; set -- ./*/"$2" ./*/"$3"
  [ $# = 0 ] || find "$@" -type f ! -name '*.tmp.*' -printf '%p\t%s\t%TY-%Tm-%TdT%TH:%TM:%TSZ\n'); }

# El disco externo, en una linea: «1 <campos>» si contesto a todo, «0 <campos>» si no. Lo que falta de verdad se dice (n_enc 0,
# suma_ok false, el atraso); lo que no se pudo leer queda en null y con un 0.
mira_externo() {
  export TZ=UTC
  local bien=1 rc f o t a b libre n="" ultimo="" ts="" tamano=null suma=null falta="" falta_ts="" atraso="" copia suyos copiados=""
  # Un proceso atrapado en un disco que no contesta no muere ni con KILL: mientras siga ahi, no se amontona otro encima
  if exec 8> "$ESTADO/externo.lock" && ! flock -n 8; then echo "0 $SIN_MEDIR"; return; fi
  mountpoint -q "$EXTERNO"; rc=$?
  if [ $rc = 126 ] || [ $rc = 127 ]; then echo "0 $SIN_MEDIR"; return; fi
  if [ $rc != 0 ] || [ ! -e "$EXTERNO/.centinela-ssd" ]; then echo "0 ${SIN_MEDIR/null/false}"; return; fi
  libre=$(df -BG --output=avail "$EXTERNO" | tail -n 1 | tr -dc '0-9'); [ -n "$libre" ] || bien=0

  # (a) las cifradas. La fecha de una copia es la del mismo fichero en el archivo: volver a copiar una vieja no la rejuvenece
  if [ -d "$EXTERNO_COPIAS" ] && ls -A "$EXTERNO_COPIAS" > /dev/null; then
    n=0
    for f in "$EXTERNO_COPIAS"/*.enc; do
      [ -f "$f" ] || continue
      n=$((n+1))
      t=$(stat -L -c %Y "$COPIAS/${f##*/}" || stat -L -c %Y "$f") || { bien=0; continue; }
      if [ -z "$ultimo" ] || [ "$t" -gt "$ts" ]; then ultimo=$f; ts=$t; fi
    done
  elif [ ! -d "$EXTERNO_COPIAS" ] && ls -A "$EXTERNO" > /dev/null; then n=0  # el disco se lee y la carpeta no esta
  else bien=0; fi
  o=$COPIAS/${ultimo##*/}
  if [ -n "$ultimo" ] && [ -f "$o" ]; then
    if ! t=$(stat -L -c %Y "$ultimo") || ! b=$(stat -L -c %s "$ultimo"); then bien=0
    elif [ $(( $(date +%s) - t )) -ge "$RECIENTE_S" ]; then
      a=$(stat -L -c %s "$o") && { if [ "$a" = "$b" ]; then tamano=true; else tamano=false; fi; }
      a=$(cat "$o.sha256")
      if [ -n "$a" ]; then
        if [ ! -e "$ultimo.sha256" ]; then suma=false
        elif b=$(cat "$ultimo.sha256"); then if [ "$a" = "$b" ]; then suma=true; else suma=false; fi
        else bien=0; fi
      fi
    fi
  fi

  # (b) lo mas viejo del archivo de mercado que no esta en la copia: las lineas que le faltan a su manifiesto y los ficheros de los
  # dos ultimos dias cerrados (rsync lleva el manifiesto antes que las carpetas: cortado a medias, el manifiesto dice que estan)
  copia=$EXTERNO_MERCADO/MANIFIESTO.tsv; o=$MERCADO/MANIFIESTO.tsv
  if [ -e "$ARCHIVO/.DISCO-ARCHIVO" ] && [ -r "$o" ]; then
    [ -e "$copia" ] || copia=/dev/null
    if [ "$(stat -L -c '%s %Y' "$o"; tail -n 1 "$o")" = "$(stat -L -c '%s %Y' "$copia"; tail -n 1 "$copia")" ]; then a=""
    else a=$(awk -F'\t' 'FILENAME == ARGV[1] { hay[$0]; next }
        !($0 in hay) && $6 ~ /^20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z$/ { print $6 "\t" $1 "/" $2 }' "$copia" "$o"); fi; rc=$?
    set -- "$(date -d '-1 day' +%Y-%m-%d)" "$(date -d '-2 days' +%Y-%m-%d)"
    if [ $rc != 0 ] || { [ -d "$EXTERNO_MERCADO" ] && ! copiados=$(de_los_dias "$EXTERNO_MERCADO" "$@"); }; then bien=0
    elif suyos=$(de_los_dias "$MERCADO" "$@"); then
      b=$(awk -F'\t' 'FILENAME == ARGV[1] { hay[$1, $2]; next }
          $3 != "" && !(($1, $2) in hay) { print substr($3, 1, 19) "Z\t" substr($1, 3) }' <(printf '%s\n' "$copiados") <(printf '%s\n' "$suyos"))
      IFS=$'\t' read -r falta_ts falta < <(printf '%s\n' "$a" "$b" | grep . | sort)
      atraso=0
      if [ -n "$falta_ts" ]; then
        atraso=$(awk -v s=$(( $(date +%s) - $(date -d "$falta_ts" +%s) )) 'BEGIN { printf "%.2f", (s > 0 ? s / 3600 : 0) }')
      fi
    fi
  fi
  printf '%s "montado":true,"libre_gb":%s,"copias":{"n_enc":%s,"ultimo_enc":%s,"ultimo_ts":%s,"tamano_ok":%s,"suma_ok":%s},"archivo":{"falta":%s,"falta_ts":%s,"atraso_h":%s}\n' \
    $bien "$(num "$libre")" "$(num "$n")" "$(str "${ultimo##*/}")" "$(str "$(fecha "$ts")")" $tamano $suma \
    "$(str "$falta")" "$(str "$falta_ts")" "$(num "$atraso")"
}

# lvs mira todos los discos, tambien uno que no conteste: con su limite (L50S-N3), y ninguno mas mientras el de antes siga ahi. Aqui
# no sirve un flock: lvs cierra los descriptores que hereda
mira_pool() { [ "$(cat "/proc/$(cat "$ESTADO/lvs.pid")/comm")" != lvs ] || return
  sh -c 'echo $$ > "$0"; exec lvs --noheadings -o lv_name,data_percent,metadata_percent "$1"' "$ESTADO/lvs.pid" "$POOL"; }
mkdir -p "$ESTADO"
read -r -t "$LVS_S" _lv data meta < <(exec 2> /dev/null; mira_pool)

libre="" n_enc="" ultimo_enc="" ultimo_ts="" sha_ok=null
if [ -e "$ARCHIVO/.DISCO-ARCHIVO" ]; then  # el testigo del disco de archivo (como archivo-coinalyze.service): sin el, df mediria /
  libre=$(df -BG --output=avail "$ARCHIVO" 2>/dev/null | tail -n 1 | tr -dc '0-9')
  n_enc=$(find "$COPIAS" -maxdepth 1 -name '*.enc' -type f 2>/dev/null | wc -l)
  ultimo=$(ls -1t "$COPIAS"/*.enc 2>/dev/null | head -n 1)
  if [ -n "$ultimo" ]; then
    ultimo_enc=$(basename "$ultimo")
    mtime=$(stat -c %Y "$ultimo")
    ultimo_ts=$(date -u -d "@$mtime" +%Y-%m-%dT%H:%M:%SZ)
    vista=$(huella "$ultimo")  # antes de leer: si cambia mientras se calcula, la hora siguiente se repite
    if [ -n "$vista" ] && [ "$(cat "$ESTADO/sha-ok" 2>/dev/null)" = "$vista" ]; then
      sha_ok=true
    elif [ -f "$ultimo.sha256" ] && [ $(( $(date +%s) - mtime )) -ge "$RECIENTE_S" ]; then
      esperado=$(awk '{print $1; exit}' "$ultimo.sha256")
      if [[ $esperado =~ ^[0-9a-f]{64}$ ]]; then
        if [ "$(sha256sum "$ultimo" | awk '{print $1}')" = "$esperado" ]; then
          sha_ok=true
          mkdir -p "$ESTADO" && printf '%s' "$vista" > "$ESTADO/sha-ok"
        else
          sha_ok=false  # no se recuerda: se vuelve a comprobar en la siguiente hora
        fi
      fi
    fi
  fi
fi

# El limite es de quien espera, no de quien mira: matar al que mira no basta si el disco no contesta. Y el que se queda mirando
# no retiene ninguna salida de este guion
read -r -t "$EXTERNO_S" bien externo < <(exec 2> /dev/null; mira_externo) || { bien=0; externo=$SIN_MEDIR; }
# visto_ts: la ultima vez que contesto a todo (o la primera que se le busco): desde cuando falta, si falta
ahora=$(date -u +%Y-%m-%dT%H:%M:%SZ); visto=$(cat "$ESTADO/externo-visto" 2>/dev/null)
if [ "$bien" = 1 ] || [[ ! $visto =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || [[ $visto > $ahora ]]; then
  visto=$ahora; printf '%s' "$visto" > "$ESTADO/externo-visto"
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf '{"v":1,"ts":"%s","pool":{"nombre":%s,"data_pct":%s,"meta_pct":%s},' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  "$(str "$POOL")" "$(num "${data:-}")" "$(num "${meta:-}")" > "$tmp"
printf '"archivo":{"libre_gb":%s,"n_enc":%s,"ultimo_enc":%s,"ultimo_ts":%s,"sha_ok":%s},"fuera":null,"externo":{"visto_ts":%s,%s}}\n' \
  "$(num "$libre")" "$(num "$n_enc")" "$(str "$ultimo_enc")" "$(str "$ultimo_ts")" "$sha_ok" "$(str "$visto")" "$externo" >> "$tmp"
pct push "$CT" "$tmp" "$DESTINO.tmp" --perms 644 && pct exec "$CT" -- mv -f "$DESTINO.tmp" "$DESTINO"
