#!/bin/sh
# coin-liq-evento.sh [AAAA-MM-DD] · operador, orden del dueno 12-09 («Si» a salvar las liquidaciones por evento, C2):
# 140 poda liquidations_realtime (LIQ_REALTIME_RETENTION_DAYS, 400; eran 30) y no las archiva. Esto copia cada dia UTC a
# /mnt/k01b/liq-evento (psv gz + sha256). Solo LEE 140 (prodsql, rol coinalyze_ro). Se retira cuando PR 1 de la fase 2 las conserve.
# OPE1-N2: sin dia, mira los ultimos 30 (un mes con 143 parado) y copia los que falten. Con dia, solo ese.
# Un «ok» es un fichero escrito, leido entero otra vez y con su sha256. Lo demas es FALLA y rc 1.
set -u
export TZ=UTC
P=/srv/coinanalyze/harness/bin/prodsql; O=/mnt/k01b/liq-evento
MIRA=30
fallos=0
falla() { echo "FALLA $D: $1"; fallos=$((fallos+1)); }

dia() {
  N=$(date -u -d "$D + 1 day" +%F)
  F=$O/liq-evento-$D.psv.gz
  [ -s "$F" ] && [ -s "$F.sha256" ] && { echo "$D ya copiado"; return; }
  R="ts >= '$D 00:00:00+00' AND ts < '$N 00:00:00+00'"
  TODO=1 $P "SELECT ts, symbol, exchange, side, notional_usd, price, qty, event_id, avg_price FROM liquidations_realtime WHERE $R ORDER BY ts, exchange, event_id" > "$T" || { falla consulta; return; }
  n=$(grep -c . "$T" || true)
  c=$(TODO=1 $P "SELECT count(*) FROM liquidations_realtime WHERE $R" | tr -d ' \n')
  case "$c" in ''|*[!0-9]*) falla "cuenta ilegible"; return ;; esac
  # la poda solo quita filas: tras copiar, la base puede tener MENOS (dia en el borde de la retencion), nunca mas
  [ "$n" -ge "$c" ] || { falla "copiadas $n, la base tiene $c"; return; }
  if [ "$n" = 0 ]; then  # sin filas no hay fichero, y se avisa una vez por dia: un dia perdido no tapa los avisos de las noches siguientes
    if [ -e "$O/liq-evento-$D.sin-filas" ]; then echo "$D sin copia: 140 no tiene nada de ese dia"
    else falla "140 no tiene nada de ese dia y no hay copia (se dice una vez)"; date -u +%FT%TZ > "$O/liq-evento-$D.sin-filas"; fi
    return
  fi
  if ! { grep . "$T" | gzip -9 > "$F.tmp" && [ "$(gzip -dc "$F.tmp" | grep -c .)" = "$n" ] && s=$(sha256sum < "$F.tmp") &&
         printf '%s  %s\n' "${s%% *}" "$F" > "$F.sha256.tmp" && sync "$F.tmp" "$F.sha256.tmp" &&
         mv "$F.tmp" "$F" && mv "$F.sha256.tmp" "$F.sha256" && sync "$O" && sha256sum -c --status "$F.sha256"; }; then
    rm -f "$F.tmp" "$F.sha256.tmp"; falla "no se pudo escribir la copia (¿disco lleno?)"; return
  fi
  rm -f "$O/liq-evento-$D.sin-filas"
  nota=""; [ "$n" -gt "$c" ] && nota=" (dia en el borde de la poda: la base ya tiene $c)"
  echo "$D ok $n filas, $(stat -c %s "$F") bytes$nota"
}

AYER=$(date -u -d yesterday +%F); D=${1:-$AYER}
mkdir -p $O && exec 9> $O/.cerrojo && flock -w 900 9 || { echo "FALLA no puedo escribir en $O, u otra copia lleva 15 min en marcha"; exit 1; }
rm -f $O/.tmp.??????  # de una corrida que murio: con el cerrojo no hay otra
T=$(mktemp -p $O .tmp.XXXXXX) || { echo "FALLA no puedo escribir en $O"; exit 1; }
trap 'rm -f "$T"' EXIT
if [ $# -gt 0 ]; then dia; else
  i=$((MIRA - 1))
  while [ $i -ge 0 ]; do D=$(date -u -d "$AYER -$i day" +%F); dia; i=$((i-1)); done
fi
[ "$fallos" = "0" ] || exit 1
