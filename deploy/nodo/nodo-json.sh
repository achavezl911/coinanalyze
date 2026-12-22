#!/bin/bash
# T6 (fase 1, PR 5) · la tarea horaria del NODO que deja en 140 /var/lib/coinalyze-bot/nodo.json: el contrato v:1 que lee
# el vigia (app/bot/vigia.py, lee_nodo; fijado por tests/test_vigia_nodo.py). Ningun agente llega al nodo (P20): el nodo
# EMPUJA un fichero sin secretos (pct push a .tmp + pct exec mv: atomico, 644 root). La lanza coinalyze-nodo-json.timer.
# Lo que no puede medir lo deja en null, y el vigia lo da por SIN JUZGAR (P2); si este guion no llega, nodo_mudo a las 3 h.
#   pool     lvs del pool fino            -> pool_nodo
#   archivo  df del disco de archivo, el ultimo .enc y su sha256 contra su .sha256 (una vez mientras ninguno de los dos cambie)
#   fuera    null hasta PR 7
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

num() { if [[ ${1:-} =~ ^[0-9]+([.][0-9]+)?$ ]]; then printf '%s' "$1"; else printf null; fi; }
# Lo que ata una verificacion a ESE fichero y a ESA suma (Z5-28): nombre, tamano, inodo y fecha de los dos. Si falta uno, vacia.
huella() { local a b; a=$(stat -L -c '%s:%i:%.9Y' "$1" 2>/dev/null) && b=$(stat -L -c '%s:%i:%.9Y' "$1.sha256" 2>/dev/null) && printf '%s %s %s' "$(basename "$1")" "$a" "$b"; }
str() { if [[ ${1:-} =~ ^[A-Za-z0-9._:+/-]+$ ]]; then printf '"%s"' "$1"; else printf null; fi; }

read -r _lv data meta < <(lvs --noheadings -o lv_name,data_percent,metadata_percent "$POOL" 2>/dev/null)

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

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf '{"v":1,"ts":"%s","pool":{"nombre":%s,"data_pct":%s,"meta_pct":%s},' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  "$(str "$POOL")" "$(num "${data:-}")" "$(num "${meta:-}")" > "$tmp"
printf '"archivo":{"libre_gb":%s,"n_enc":%s,"ultimo_enc":%s,"ultimo_ts":%s,"sha_ok":%s},"fuera":null}\n' \
  "$(num "$libre")" "$(num "$n_enc")" "$(str "$ultimo_enc")" "$(str "$ultimo_ts")" "$sha_ok" >> "$tmp"
pct push "$CT" "$tmp" "$DESTINO.tmp" --perms 644 && pct exec "$CT" -- mv -f "$DESTINO.tmp" "$DESTINO"
