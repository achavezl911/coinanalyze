#!/usr/bin/env bash
# K125 · LAS UNIDADES QUE DERIVAN (T4 A, PR 8; P12: la maquina sale del repo)
#
# SUJETO   lo instalado en systemd de 140 frente al release que corre (/opt/coinalyze/current), segun el
#          manifiesto deploy/140/unidades.txt (el del release; si el release es de antes de PR 8, el del repo).
# VERDE    cada fichero del manifiesto instalado tiene el sha256 del suyo en el release; ninguna unidad del
#          manifiesto carga un drop-in que no venga de el (system.control, set-property, uno a mano); y las que
#          traen un 10-restart.conf dicen Restart=on-failure en `systemctl show` (el drop-in esta recargado).
# ROJO     cualquiera de las tres, con la lista.
# NOMED    140 no contesto (sin la marca FIN: bin/prod da rc 0 tambien con el ssh caido), o no hay manifiesto.
#
# POR QUE. Hasta PR 8 el desplegador no instalaba unidades: ensure_units solo reescribia rutas con sed, y lo
# instalado derivo del repo (H8: orderflow con la unidad del 10-17 y su tope de 384M en system.control). Desde
# PR 8 install_units las instala del release; este check mira que asi sigue.
#
# LA PUERTA DE INYECCION VA MARCADA: K125_PROD sustituye a bin/prod (el control le da un 140 de mentira).
# CONTROL: harness/checks/K125-control.bash.
set -uo pipefail
_REPO_LLAMANTE=${REPO:-}
B=/srv/coinanalyze/harness
[ -r "$B/env" ] && . "$B/env"
REPO=${_REPO_LLAMANTE:-${REPO:-/srv/coinanalyze/repo}}
PROD=${K125_PROD:-$B/bin/prod}
MARCA=""; [ -n "${K125_PROD:-}" ] && MARCA=" [140 INYECTADO por K125_PROD, no leido de 140]"
CUR=/opt/coinalyze/current
UD=/etc/systemd/system
MAN=deploy/140/unidades.txt

# 1 · el manifiesto del release, o el del repo si el release no lo trae
out=$(TODO=1 "$PROD" "echo INICIO; readlink -f $CUR; cat $CUR/$MAN; echo FIN" 2>/dev/null)
if ! printf '%s\n' "$out" | grep -xF FIN >/dev/null; then
  echo "NO MEDIDO: 140 no contesto (sin FIN) leyendo $CUR/$MAN: nada se afirma de sus unidades.$MARCA"; exit 2
fi
rel=$(printf '%s\n' "$out" | sed -n '2p')
man=$(printf '%s\n' "$out" | grep -E '^deploy/[^ ]+ +[^ ]+$')
origen="release ${rel##*/}"
if [ -z "$man" ]; then
  [ -r "$REPO/$MAN" ] || { echo "NO MEDIDO: ni el release ni el repo traen $MAN.$MARCA"; exit 2; }
  man=$(grep -E '^deploy/[^ ]+ +[^ ]+$' "$REPO/$MAN"); origen="repo (el release ${rel##*/} no trae $MAN)"
fi
mapfile -t SRC < <(printf '%s\n' "$man" | awk '{print $1}')
mapfile -t DST < <(printf '%s\n' "$man" | awk '{print $2}')
mapfile -t UNI < <(printf '%s\n' "${DST[@]}" | sed 's#\.d/.*##' | sort -u)

# 2 · los sha de los dos lados y lo que systemd cree de cada unidad
cmd="echo INICIO; sha256sum"
for i in "${!SRC[@]}"; do cmd+=" $UD/${DST[$i]} $CUR/${SRC[$i]}"; done
cmd+="; echo SHOW; systemctl show -p Id,Restart,DropInPaths,NeedDaemonReload ${UNI[*]}; echo FIN"
out=$(TODO=1 "$PROD" "$cmd" 2>/dev/null)
if ! printf '%s\n' "$out" | grep -xF FIN >/dev/null; then
  echo "NO MEDIDO: 140 no contesto (sin FIN) a sha256sum/systemctl show.$MARCA"; exit 2
fi
declare -A SHA
while read -r h p; do [[ "$h" =~ ^[0-9a-f]{64}$ ]] && SHA[$p]=$h; done < <(printf '%s\n' "$out" | sed '/^SHOW$/q')
show=$(printf '%s\n' "$out" | sed -n '/^SHOW$/,/^FIN$/p')
if ! printf '%s\n' "$show" | grep '^Id=' >/dev/null; then
  echo "NO MEDIDO: systemctl show no devolvio ninguna unidad.$MARCA"; exit 2
fi

malas=()
for i in "${!SRC[@]}"; do
  a=${SHA[$UD/${DST[$i]}]:-}; b=${SHA[$CUR/${SRC[$i]}]:-}
  if [ -z "$b" ]; then malas+=("${DST[$i]}: no esta en el release")
  elif [ -z "$a" ]; then malas+=("${DST[$i]}: no instalado")
  elif [ "$a" != "$b" ]; then malas+=("${DST[$i]}: instalado ${a:0:12} release ${b:0:12}")
  fi
done
# Un bloque de show por unidad; el orden de las lineas es el de systemd, no el de -p.
while IFS=$'\t' read -r id restart recarga drop; do
  # El fichero es el del release y systemd sigue con el de antes (CTL1): nadie hizo daemon-reload
  [ "$recarga" != yes ] || malas+=("$id: systemd corre con la unidad de antes (falta daemon-reload)")
  for p in $drop; do
    printf '%s\n' "${DST[@]}" | grep -xF "${p#$UD/}" >/dev/null && [ "${p#$UD/}" != "$p" ] \
      || malas+=("$id: drop-in fuera del manifiesto $p")
  done
  if printf '%s\n' "${DST[@]}" | grep -xF "$id.d/10-restart.conf" >/dev/null && [ "$restart" != on-failure ]; then
    malas+=("$id: Restart=$restart")
  fi
done < <(printf '%s\n' "$show" | awk -F= '
  /^Id=/ {id=substr($0,4)} /^Restart=/ {r=substr($0,9)} /^DropInPaths=/ {d=substr($0,13)} /^NeedDaemonReload=/ {n=substr($0,18)}
  /^$|^FIN$/ { if (id!="") print id "\t" (r==""?"-":r) "\t" (n==""?"-":n) "\t" d; id=""; r=""; d=""; n="" }')

n=${#SRC[@]}
if [ "${#malas[@]}" -gt 0 ]; then
  echo "ROJO: ${#malas[@]} derivas en las unidades de 140 frente al $origen ($n ficheros del manifiesto):" \
       "$(printf '%s; ' "${malas[@]}" | cut -c1-900)$MARCA"
  exit 1
fi
echo "las unidades de 140 son las del $origen: $n ficheros del manifiesto con su sha256, ningun drop-in ajeno" \
     "y Restart=on-failure donde el repo lo pone (sha256sum y systemctl show por bin/prod)$MARCA"
exit 0
