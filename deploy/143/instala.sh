#!/usr/bin/env bash
# DATOS B (fable-f8 F3) · Lo que root ejecuta en 143 deja de salir del arbol de trabajo /srv/coinanalyze/repo (alli se
# sacan ramas de campana) y sale de una COPIA CONGELADA de main, de root y sin escritura para nadie mas:
# /opt/coinalyze-143/<sha>, con /opt/coinalyze-143/current apuntando a la vigente. Desde esa copia instala el informe
# semanal (coinalyze-bot-semanal: instalado pero APAGADO desde 2026-12-21, ver el disable del paso 2), el respaldo de
# las libretas (coinalyze-libretas), el diario de entradas
# (coinalyze-diario-cuarto y -dia, con el python del sistema: E-01), el vigia de 143 (coinalyze-vigia143, T5 B), la restauracion
# del archivo (coinalyze-k01b, T1, con su TABLESPACE si /mnt/k01b/ts existe), la copia fuera del nodo
# (coinalyze-copia-fuera, T2), verify cada noche (coinalyze-verify-noche, T18b), las dos copias diarias de lo que 140 poda
# (coin-copia-dato y coin-liq-evento, CER-2) y el cron de capta-healthz (K05),
# y quita del crontab de root la linea vieja de capta-healthz (dos crons escribirian dos muestras por minuto).
#
# DE DONDE SALE LA COPIA (T18b). NO del repo de devops (/srv/coinanalyze/repo): alli devops mueve origin/main, los
# objetos y el arbol a su gusto. Root tiene su CLON PROPIO, $ROOT_GIT (root 700), y lo trae el mismo de $ORIGEN (el repo
# publico, sin credenciales). El sha tiene que estar en ESE main; la copia es un clon de ese clon con el sha sacado, y
# se compara su arbol con <sha>^{tree} antes de servir. Su .venv lo construye root ahi mismo desde los requirements de
# ese sha (verify corre como root con el, y nunca con el .venv de devops). Todo root:root, sin escritura para nadie mas.
# Y su harness/panel/node_modules (el jsdom de K31, K72 y K99, que sin el salian NO MEDIDO cada noche; MED-6 item 17): de
# package-lock.json de ese sha, con `npm ci --ignore-scripts` y SIN ser root ($PANEL_USER). Nunca de la carpeta de devops.
#
# Lo corre el OPERADOR, como root (la primera vez, desde el clon propio; despues, desde la copia vigente):
#   bash /opt/coinalyze-143/current/deploy/143/instala.sh [<sha de main>]      (por omision, origin/main)
# Con el repo PRIVADO (sin credencial): un bundle de git en un camino de root y el sha COMPLETO, que es el ancla de
# confianza (lo lee el operador fuera de 143, en GitHub; las refs y etiquetas del bundle no cuentan):
#   bash instala.sh <sha de 40> --bundle /root/main-<sha>.bundle
# No sirve para un 143 SIN RED: el .venv de una copia nueva lo construye pip, y su node_modules npm, y necesitan salida
# a internet. Sin ella falla diciendolo y deja la copia anterior como estaba.
# El fetch nunca pregunta (GIT_TERMINAL_PROMPT=0): sin acceso, rc 1 y lo dice.
# Repetirlo con un sha mas nuevo es actualizar; con uno anterior, volver. Las copias viejas se quedan en /opt/coinalyze-143.
set -Eeuo pipefail
ORIGEN=https://github.com/achavezl911/coinanalyze.git
ROOT_GIT=/var/lib/coinalyze-143/main.git
PY=/usr/bin/python3
BASE=/opt/coinalyze-143
UNIT_DIR=/etc/systemd/system
CRON_FILE=/etc/cron.d/coinalyze-capta-healthz
AVISO_ENV=/etc/coinalyze-143/aviso.env
COPIA_CONF=/etc/coinalyze-copia
UNITS=(coinalyze-bot-semanal.service coinalyze-bot-semanal.timer coinalyze-libretas.service coinalyze-libretas.timer
       coinalyze-diario-cuarto.service coinalyze-diario-cuarto.timer coinalyze-diario-dia.service coinalyze-diario-dia.timer
       coinalyze-vigia143.service coinalyze-vigia143.timer coinalyze-k01b.service coinalyze-k01b.timer
       coinalyze-copia-fuera.service coinalyze-copia-fuera.timer
       coinalyze-verify-noche.service coinalyze-verify-noche.timer
       coin-copia-dato.service coin-copia-dato.timer coin-liq-evento.service coin-liq-evento.timer)
K01B_TS=/mnt/k01b/ts
PANEL_USER=nobody

die(){ echo "instala.sh: $*" >&2; exit 1; }
log(){ echo "instala.sh: $*"; }
[ "$(id -u)" -eq 0 ] || die "hay que correrlo como root"
export GIT_TERMINAL_PROMPT=0
ref=${1:-} bundle=
if [ "${2:-}" = --bundle ]; then
  bundle=${3:?--bundle necesita el fichero}
  [ $# -eq 3 ] || die "uso: instala.sh <sha de 40> --bundle <fichero>"
  [[ $ref =~ ^[0-9a-f]{40}$ ]] || die "con --bundle hace falta el sha COMPLETO de 40 caracteres (no $ref)"
elif [ $# -gt 1 ]; then
  die "uso: instala.sh [<sha de main>] | instala.sh <sha de 40> --bundle <fichero>"
fi
de_root(){  # <ruta>: ella y su cadena hasta /, de root (o de quien corre) y sin escritura de grupo ni otros (salvo +t)
  local p u m
  p=$(readlink -e -- "$1") || return 1
  while :; do
    read -r u m < <(stat -c '%u %a' -- "$p") || return 1
    [ "$u" = 0 ] || [ "$u" = "$(id -u)" ] || return 1
    if (( 8#$m & 8#022 )); then [ -d "$p" ] && (( 8#$m & 8#1000 )) || return 1; fi
    [ "$p" = / ] && return 0
    p=$(dirname -- "$p")
  done
}

# 0 · el clon propio de root, al dia con main de $ORIGEN.
if [ ! -d "$ROOT_GIT" ]; then
  install -d -m 700 "$(dirname "$ROOT_GIT")"
  git init -q --bare "$ROOT_GIT"
fi
chown -R root:root "$ROOT_GIT"
chmod 700 "$ROOT_GIT"
G(){ git -C "$ROOT_GIT" "$@"; }
if [ -n "$bundle" ]; then
  # el commit tiene que VENIR en el bundle (alcanzable desde alguna de sus refs); se guarda en refs/heads/instala/<sha>
  de_root "$bundle" && [ -f "$bundle" ] || die "el bundle $bundle no esta en un camino de root (o no existe)"
  G bundle verify -q "$bundle" >/dev/null 2>&1 || die "$bundle no es un bundle valido para $ROOT_GIT"
  G for-each-ref --format='delete %(refname)' refs/bundle/ | G update-ref --stdin
  G fetch -q --no-tags "$bundle" '+refs/*:refs/bundle/*' || die "no pude leer $bundle"
  dentro=$(G for-each-ref --contains "$ref" --format=x refs/bundle/ 2>/dev/null | head -1) || dentro=
  G for-each-ref --format='delete %(refname)' refs/bundle/ | G update-ref --stdin
  [ -n "$dentro" ] && G cat-file -e "$ref^{commit}" || die "$ref no esta en $bundle"
  sha=$ref
  G update-ref "refs/heads/instala/$sha" "$sha"  # para que el clon de la copia lo traiga
  log "sin red: $sha desde $bundle"
else
  G fetch -q "$ORIGEN" +refs/heads/main:refs/heads/main \
    || die "no pude traer main de $ORIGEN (sin red; con el repo privado: instala.sh <sha de 40> --bundle <fichero>)"
  main=$(G rev-parse --verify -q "main^{commit}") || die "no hay main en $ROOT_GIT"
  ref=${ref:-$main}
  [ "$ref" = origin/main ] && ref=$main  # en el clon de root, origin/main es su main
  sha=$(G rev-parse --verify -q "$ref^{commit}") && G merge-base --is-ancestor "$sha" "$main" \
    || die "$ref no esta en origin/main ($ORIGEN, main=$main)"
fi
arbol=$(G rev-parse "$sha^{tree}")

# 1 · la copia: un clon del de root con $sha sacado (verify y K93 leen la historia), su arbol comprobado, y su .venv.
copia_buena(){  # <dir>: el arbol sacado es el de $sha, sin cambios, y trae su .venv y el jsdom de su panel
  [ "$(git -C "$1" rev-parse -q --verify 'HEAD^{tree}' 2>/dev/null)" = "$arbol" ] &&
    [ -z "$(git -C "$1" status --porcelain 2>/dev/null)" ] && [ -x "$1/.venv/bin/python" ] &&
    [ -f "$1/harness/panel/node_modules/jsdom/package.json" ]
}
mkdir -p "$BASE"
chown root:root "$BASE"
chmod 755 "$BASE"
dest="$BASE/$sha"
if ! copia_buena "$dest"; then
  tmp=$(mktemp -d "$BASE/.nueva.XXXXXX")
  panel=
  trap 'rm -rf -- "$tmp" ${panel:+"$panel"}' EXIT  # si algo falla (pip o npm sin red), no queda la copia a medias
  git clone -q --no-checkout "$ROOT_GIT" "$tmp"
  git -C "$tmp" -c advice.detachedHead=false checkout -q --detach "$sha"
  [ "$(git -C "$tmp" rev-parse 'HEAD^{tree}')" = "$arbol" ] && [ -z "$(git -C "$tmp" status --porcelain)" ] \
    || die "la copia de $sha no es su arbol ($arbol)"
  "$PY" -m venv "$tmp/.venv"
  PIP_NO_CACHE_DIR=1 "$tmp/.venv/bin/pip" install --disable-pip-version-check -q -r "$tmp/requirements.lock" \
    || die "pip: requirements.lock de $sha"
  # como el .venv de devops (pip install -e '.[dev]'), sin -e: el paquete y lo de [dev] dentro del .venv, de este sha
  PIP_NO_CACHE_DIR=1 "$tmp/.venv/bin/pip" install --disable-pip-version-check -q "$tmp[dev]" || die "pip: $sha[dev]"
  rm -rf "$tmp/build" "$tmp"/*.egg-info
  # el jsdom del panel, en un directorio de $PANEL_USER que solo tiene package.json y el lock; root solo lo recoge
  command -v npm >/dev/null || die "no hay npm en 143: sin el, la copia no trae harness/panel/node_modules (K31, K72, K99)"
  panel=$(mktemp -d "$BASE/.panel.XXXXXX")
  install -m 644 "$tmp/harness/panel/package.json" "$tmp/harness/panel/package-lock.json" "$panel/"
  chown -R "$PANEL_USER" "$panel"
  runuser -u "$PANEL_USER" -- env -i PATH="$PATH" HOME="$panel" npm_config_cache="$panel/.npm" \
    timeout 600 npm ci --prefix "$panel" --ignore-scripts --no-audit --no-fund --loglevel=error \
    || die "npm ci: harness/panel de $sha (sin red?). La copia anterior sigue como estaba"
  mv -T "$panel/node_modules" "$tmp/harness/panel/node_modules"
  chown -R root:root "$tmp"
  chmod -R go-w "$tmp"
  chmod 755 "$tmp"
  copia_buena "$tmp" || die "la copia de $sha no quedo limpia tras el .venv y node_modules"
  rm -rf -- "$panel"
  [ -e "$dest" ] && mv -T "$dest" "$(mktemp -u "$BASE/.vieja.$sha.XXXXXX")"
  mv -T "$tmp" "$dest"
  trap - EXIT
fi
ln -sfn "$sha" "$BASE/.current.nuevo"
mv -T "$BASE/.current.nuevo" "$BASE/current"
log "copia congelada: $dest (current -> $sha)"

# 2 · las unidades, desde la copia.
for u in "${UNITS[@]}"; do
  src="$dest/deploy/143/$u"
  [ -f "$src" ] || src="$dest/deploy/systemd/$u"
  [ -f "$src" ] || die "la copia no trae $u"
  install -m 644 "$src" "$UNIT_DIR/$u"
done
systemctl daemon-reload
systemctl enable --now coinalyze-libretas.timer coinalyze-diario-cuarto.timer coinalyze-diario-dia.timer \
  coinalyze-vigia143.timer coinalyze-k01b.timer coinalyze-copia-fuera.timer coinalyze-verify-noche.timer \
  coin-copia-dato.timer coin-liq-evento.timer
# 2026-12-21 (dueno): informe semanal APAGADO hasta que el bot quede arreglado (el rol de lectura no lee bot_* ni debe;
# L12 cancelada). Sus dos ficheros se siguen instalando (UNITS); para encenderlo, devolver coinalyze-bot-semanal.timer al
# enable de arriba y quitar este disable. Idempotente: si ya esta apagado no hace nada, y una reinstalacion no lo enciende.
systemctl disable --now coinalyze-bot-semanal.timer
log "coinalyze-bot-semanal.timer APAGADO (orden del dueno 2026-12-21: hasta que el bot quede arreglado)"
log "unidades instaladas: ${UNITS[*]}"
# El vigia de 143 lee /etc/coinalyze-143/aviso.env (SIN «-»): sin el, cada pasada queda en failed (P19). Se dice aqui.
[ -f "$AVISO_ENV" ] || log "AVISO: falta $AVISO_ENV (TELEGRAM_BOT_TOKEN, TELEGRAM_OUTPUT_CHAT_ID; 600 root): coinalyze-vigia143 quedara en failed"
# La copia fuera del nodo (T2) lee destino.conf y ftp.cred (los pone el operador; 700/600 root): sin ellos cada pasada
# queda SIN JUZGAR con el paso, y K126 tambien. Aqui solo se dice; el contenido no se lee.
for f in destino.conf ftp.cred; do
  [ -f "$COPIA_CONF/$f" ] || log "AVISO: no hay $COPIA_CONF/$f: coinalyze-copia-fuera y K126 saldran SIN JUZGAR"
done

# 2b · el TABLESPACE de K01b (T1). Idempotente: si ya hay uno sobre $K01B_TS no hace nada. Sin el montaje lo dice y sigue:
# K01b saldra SIN JUZGAR con la orden. El directorio lo deja el dueno con el montaje (postgres 700); aqui no se crea.
if [ -d "$K01B_TS" ]; then
  ts=$(psql -X -A -t -d postgres -c "SELECT spcname FROM pg_tablespace WHERE pg_tablespace_location(oid)='$K01B_TS'" | sed -n 1p) || ts=""
  if [ -n "$ts" ]; then
    log "TABLESPACE $ts ya esta sobre $K01B_TS"
  elif psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "CREATE TABLESPACE k01b LOCATION '$K01B_TS'"; then
    log "TABLESPACE k01b creado sobre $K01B_TS"
  else
    log "AVISO: no pude crear el TABLESPACE k01b sobre $K01B_TS (dueno postgres, 700 y vacio?): K01b saldra SIN JUZGAR"
  fi
else
  log "AVISO: no existe $K01B_TS (el dueno aun no ha montado /mnt/k01b): sin TABLESPACE, K01b saldra SIN JUZGAR"
fi

# 3 · el cron de capta-healthz, desde la copia; fuera la linea vieja del crontab de root.
printf '%s\n' "# DATOS B: capta-healthz (K05) desde la copia congelada de main; lo instala deploy/143/instala.sh" \
  "* * * * * root $BASE/current/harness/bin/capta-healthz" > "$CRON_FILE.nuevo"
chmod 644 "$CRON_FILE.nuevo"
mv -T "$CRON_FILE.nuevo" "$CRON_FILE"
viejo=$(mktemp)
trap 'rm -f "$viejo" "$viejo.sin"' EXIT
if crontab -l -u root > "$viejo" 2>/dev/null && grep -q 'harness/bin/capta-healthz' "$viejo"; then
  grep -v 'harness/bin/capta-healthz' "$viejo" > "$viejo.sin" || true
  crontab -u root "$viejo.sin"
  log "quitada del crontab de root: $(grep 'harness/bin/capta-healthz' "$viejo" | tr '\n' ' ')"
fi
log "cron: $CRON_FILE"
log "OK $sha"
