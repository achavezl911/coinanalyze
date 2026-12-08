#!/usr/bin/env bash
# DATOS B (fable-f8 F3) · Lo que root ejecuta en 143 deja de salir del arbol de trabajo /srv/coinanalyze/repo (alli se
# sacan ramas de campana) y sale de una COPIA CONGELADA de main, de root y sin escritura para nadie mas:
# /opt/coinalyze-143/<sha>, con /opt/coinalyze-143/current apuntando a la vigente. Desde esa copia instala el informe
# semanal (coinalyze-bot-semanal), el respaldo de las libretas (coinalyze-libretas), el diario de entradas
# (coinalyze-diario-cuarto y -dia, con el python del sistema: E-01), el vigia de 143 (coinalyze-vigia143, T5 B), la restauracion
# del archivo (coinalyze-k01b, T1, con su TABLESPACE si /mnt/k01b/ts existe), la copia fuera del nodo
# (coinalyze-copia-fuera, T2) y el cron de capta-healthz (K05),
# y quita del crontab de root la linea vieja de capta-healthz (dos crons escribirian dos muestras por minuto).
#
# Lo corre el OPERADOR, como root:
#   git -C /srv/coinanalyze/repo fetch origin main
#   bash /srv/coinanalyze/repo/deploy/143/instala.sh [<sha de main>]      (por omision, origin/main)
# Repetirlo con un sha mas nuevo es actualizar; con uno anterior, volver. Las copias viejas se quedan en /opt/coinalyze-143.
set -Eeuo pipefail
REPO=/srv/coinanalyze/repo
BASE=/opt/coinalyze-143
UNIT_DIR=/etc/systemd/system
CRON_FILE=/etc/cron.d/coinalyze-capta-healthz
AVISO_ENV=/etc/coinalyze-143/aviso.env
COPIA_CONF=/etc/coinalyze-copia
UNITS=(coinalyze-bot-semanal.service coinalyze-bot-semanal.timer coinalyze-libretas.service coinalyze-libretas.timer
       coinalyze-diario-cuarto.service coinalyze-diario-cuarto.timer coinalyze-diario-dia.service coinalyze-diario-dia.timer
       coinalyze-vigia143.service coinalyze-vigia143.timer coinalyze-k01b.service coinalyze-k01b.timer
       coinalyze-copia-fuera.service coinalyze-copia-fuera.timer)
K01B_TS=/mnt/k01b/ts

die(){ echo "instala.sh: $*" >&2; exit 1; }
log(){ echo "instala.sh: $*"; }
[ "$(id -u)" -eq 0 ] || die "hay que correrlo como root"

g(){ git -c safe.directory="$REPO" -C "$REPO" "$@"; }
ref=${1:-origin/main}
sha=$(g rev-parse --verify -q "$ref^{commit}") || die "no existe en $REPO: $ref"
main=$(g rev-parse --verify -q "origin/main^{commit}") || die "no hay origin/main en $REPO"
g merge-base --is-ancestor "$sha" "$main" || die "$sha no esta en origin/main"

# 1 · la copia: lo COMMITEADO (git archive), no lo que haya en el arbol de trabajo.
mkdir -p "$BASE"
chown root:root "$BASE"
chmod 755 "$BASE"
dest="$BASE/$sha"
if [ ! -d "$dest" ]; then
  tmp=$(mktemp -d "$BASE/.nueva.XXXXXX")
  g archive --format=tar "$sha" | tar -x --no-same-owner -C "$tmp"
  chown -R root:root "$tmp"
  chmod -R go-w "$tmp"
  chmod 755 "$tmp"
  mv -T "$tmp" "$dest"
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
systemctl enable --now coinalyze-bot-semanal.timer coinalyze-libretas.timer coinalyze-diario-cuarto.timer coinalyze-diario-dia.timer \
  coinalyze-vigia143.timer coinalyze-k01b.timer coinalyze-copia-fuera.timer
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
