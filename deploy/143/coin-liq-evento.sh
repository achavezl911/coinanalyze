#!/bin/sh
# coin-liq-evento.sh [AAAA-MM-DD] · operador, orden del dueno 12-09 («Si» a salvar las liquidaciones por evento, C2):
# 140 poda liquidations_realtime a los 30 dias y no las archiva. Esto copia UN dia UTC a /mnt/k01b/liq-evento
# (psv gz + sha256). Solo LEE 140 (prodsql, rol coinalyze_ro). Se retira cuando PR 1 de la fase 2 las conserve.
set -eu
export TZ=UTC
P=/srv/coinanalyze/harness/bin/prodsql; O=/mnt/k01b/liq-evento
D=${1:-$(date -u -d yesterday +%F)}
N=$(date -u -d "$D + 1 day" +%F)
F=$O/liq-evento-$D.psv.gz
mkdir -p $O
[ -s $F ] && { echo "$D ya copiado"; exit 0; }
R="ts >= '$D 00:00:00+00' AND ts < '$N 00:00:00+00'"
T=$(mktemp -p $O .tmp.XXXXXX); trap 'rm -f "$T"' EXIT
TODO=1 $P "SELECT ts, symbol, exchange, side, notional_usd, price, qty, event_id, avg_price FROM liquidations_realtime WHERE $R ORDER BY ts, exchange, event_id" > $T
n=$(grep -c . $T || true)
c=$(TODO=1 $P "SELECT count(*) FROM liquidations_realtime WHERE $R" | tr -d ' \n')
# la poda solo quita filas: tras copiar, la base puede tener MENOS (dia en el borde de los 30 d), nunca mas
[ "$n" -ge "$c" ] || { echo "FALLA $D: copiadas $n, la base tiene $c"; exit 1; }
grep . $T | gzip -9 > $F.tmp && mv $F.tmp $F
gzip -t $F
sha256sum $F > $F.sha256
nota=""; [ "$n" -gt "$c" ] && nota=" (dia en el borde de la poda: la base ya tiene $c)"
echo "$D ok $n filas, $(stat -c %s $F) bytes$nota"
