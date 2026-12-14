#!/usr/bin/env bash
# CONTROL de K125: el check contra un 140 de mentira (K125_PROD). Un bin/prod falso reescribe /etc/systemd/system y
# /opt/coinalyze/current hacia un arbol temporal y sirve `systemctl show` desde un fichero, con la forma de la salida
# real de 140 (Restart=, MemoryMax=, Id=, DropInPaths=; un bloque por unidad, separados por linea en blanco).
#   ROJO   la tabla del operador (orderflow distinto, drop-in en system.control, Restart=no, drop-in que falta)
#   VERDE  todo igual; tambien con un release de antes de PR 8 (manifiesto del repo, y lo dice)
#   NOMED  140 que no contesta (las dos llamadas)
set -uo pipefail
K=/srv/coinanalyze/harness/checks/K125-las-unidades-que-derivan.sh
REPO_SRC=${REPO:-/srv/coinanalyze/repo}
T=$(mktemp -d /tmp/k125-control.XXXXXX); trap 'rm -rf "$T"' EXIT
ok=0; total=0

cat > "$T/prod" <<'EOF'
#!/usr/bin/env bash
# 140 de mentira: el arbol de $F en lugar de /etc/systemd/system y /opt/coinalyze/current; show, de un fichero
[ -e "$F/mudo" ] && exit 0
[ -e "$F/mudo2" ] && [[ $1 == *sha256sum* ]] && exit 0
c=${1//\/etc\/systemd\/system/$F/etc}; c=${c//\/opt\/coinalyze\/current/$F/cur}
c=$(printf '%s' "$c" | sed -E "s#systemctl show [^;]*#cat $F/show.txt#")
bash -c "$c" 2>/dev/null | sed "s#$F/etc#/etc/systemd/system#g; s#$F/cur#/opt/coinalyze/current#g"
exit 0
EOF
chmod +x "$T/prod"

# El 140 de mentira: el release es el arbol deploy/ del repo; lo instalado, una copia por el manifiesto.
monta() {
  F=$T/$1; rm -rf "$F"; mkdir -p "$F/releases/$(printf 'a%.0s' {1..40})" "$F/etc"
  ln -s "releases/$(printf 'a%.0s' {1..40})" "$F/cur"
  cp -a "$REPO_SRC/deploy" "$F/cur/"
  while read -r s d; do mkdir -p "$F/etc/$(dirname "$d")"; cp "$REPO_SRC/$s" "$F/etc/$d"; done \
    < <(grep -E '^deploy/' "$REPO_SRC/deploy/140/unidades.txt")
  : > "$F/show.txt"
  for u in coinalyze-api coinalyze-orderflow postgresql@17-main nginx; do bloque "$u.service" on-failure ""; done
  bloque coinalyze-backup.service no "/etc/systemd/system/coinalyze-backup.service.d/10-current.conf /etc/systemd/system/coinalyze-backup.service.d/20-tope.conf"
}
bloque() { printf 'Restart=%s\nMemoryMax=infinity\nId=%s\nDropInPaths=%s\n\n' "$2" "$1" "$3" >> "$F/show.txt"; }
quita() { awk -v u="$1" 'BEGIN{RS="";ORS="\n\n"} $0 !~ ("Id=" u "\n") {print}' "$F/show.txt" > "$F/s"; mv "$F/s" "$F/show.txt"; }

comprueba() { # nombre rc_esperado patron_esperado
  local n=$1 want=$2 pat=$3 out rc
  total=$((total+1))
  out=$(F=$F K125_PROD=$T/prod REPO=$REPO_SRC bash "$K" 2>&1); rc=$?
  if [ "$rc" = "$want" ] && printf '%s\n' "$out" | grep -E -- "$pat" >/dev/null \
     && printf '%s\n' "$out" | grep -F 'INYECTADO por K125_PROD' >/dev/null; then
    ok=$((ok+1)); echo "pasa  $n (rc=$rc)"
  else
    echo "FALLA $n: rc=$rc (quiero $want, /$pat/): $(printf '%s' "$out" | cut -c1-400)"
  fi
}

# 1 · todo igual: VERDE
monta igual
comprueba "todo igual" 0 '^las unidades de 140 son las del release .*18 ficheros'
# 2 · la tabla del operador: orderflow distinto, 50-MemoryMax en system.control, pg/nginx Restart=no y sin drop-in
monta operador
echo "MemoryMax=256M" >> "$F/etc/coinalyze-orderflow.service"
rm "$F/etc/postgresql@17-main.service.d/10-restart.conf" "$F/etc/nginx.service.d/10-restart.conf"
quita coinalyze-orderflow.service; quita postgresql@17-main.service; quita nginx.service
bloque coinalyze-orderflow.service on-failure "/etc/systemd/system.control/coinalyze-orderflow.service.d/50-MemoryMax.conf"
bloque postgresql@17-main.service no ""; bloque nginx.service no ""
comprueba "tabla del operador" 1 '^ROJO: 6 derivas.*orderflow.service: instalado [0-9a-f]{12} release.*10-restart.conf: no instalado.*system\.control.*Restart=no'
# 3 · solo el drop-in de system.control (los sha iguales)
monta control
quita coinalyze-orderflow.service
bloque coinalyze-orderflow.service on-failure "/etc/systemd/system.control/coinalyze-orderflow.service.d/50-MemoryMax.conf"
comprueba "solo system.control" 1 '^ROJO: 1 derivas.*drop-in fuera del manifiesto /etc/systemd/system.control'
# 4 · solo Restart=no (drop-in instalado sin daemon-reload)
monta sinrecarga
quita nginx.service; bloque nginx.service no ""
comprueba "drop-in sin recargar" 1 '^ROJO: 1 derivas.*nginx.service: Restart=no'
# 5 · un fichero del manifiesto que el release no trae
monta sinfuente
rm "$F/cur/deploy/140/nginx.service.d/10-restart.conf"
comprueba "falta en el release" 1 'nginx.service.d/10-restart.conf: no esta en el release'
# 6 · release de antes de PR 8: manda el manifiesto del repo, y lo dice
monta viejo
rm "$F/cur/deploy/140/unidades.txt"
comprueba "release sin manifiesto" 0 'son las del repo \(el release .* no trae deploy/140/unidades.txt\)'
# 7 · 140 mudo (primera llamada) y mudo a mitad (segunda)
monta mudo; touch "$F/mudo"
comprueba "140 mudo" 2 '^NO MEDIDO: 140 no contesto'
monta mudo2; touch "$F/mudo2"
comprueba "140 mudo a mitad" 2 '^NO MEDIDO: 140 no contesto \(sin FIN\) a sha256sum'

echo "$ok de $total pasan"
[ "$ok" = "$total" ]
