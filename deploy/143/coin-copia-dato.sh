#!/bin/bash
# coin-copia-dato.sh [todo|velas4h|flujo-minuto|flujo-hora|libro-minuto] [AAAA-MM-DD] · operador, orden del dueno 12-09 («Si copias»).
# Copia cada dia UTC lo que 140 poda y aun no se archiva, hasta que N1, N2 y N3 de la fase 2 lo guarden en 140:
#   velas4h (ohlcv 4hour, 400 d) · flujo-minuto (orderflow_celda sumada por minuto, venue y simbolo; 30 d)
#   flujo-hora (orderflow_celda_hora tal cual, con su nivel; 23 d) · libro-minuto (la primera foto de cada minuto de libro_foto; 3 d)
# Solo LEE 140 (prodsql, rol coinalyze_ro). Destino /mnt/k01b/copia-dato/<parte>/<parte>-<dia>.psv.gz + .sha256; columnas en LEEME.txt.
set -u
export TZ=UTC
P=/srv/coinanalyze/harness/bin/prodsql; B=/mnt/k01b/copia-dato
PARTE=${1:-todo}; D=${2:-$(date -u -d yesterday +%F)}
N=$(date -u -d "$D + 1 day" +%F)
R="ts >= '$D 00:00:00+00' AND ts < '$N 00:00:00+00'"
fallos=0
q() { TODO=1 $P "$1"; }
falla() { echo "FALLA $1 $D: $2"; fallos=$((fallos+1)); }
parte() {
  local nom=$1 f=$B/$1/$1-$D.psv.gz t c n h a z s0
  mkdir -p $B/$nom
  [ -s $f ] && { echo "$nom $D ya copiado"; return; }
  t=$(mktemp -p $B .tmp.XXXXXX)
  case $nom in
    velas4h)
      q "SELECT ts, symbol, interval, open, high, low, close, volume, buy_volume, sell_volume, delta, tx, btx FROM ohlcv WHERE interval='4hour' AND $R ORDER BY symbol, ts" > $t || { rm -f $t; falla $nom consulta; return; }
      c=$(q "SELECT count(*) FROM ohlcv WHERE interval='4hour' AND $R") ;;
    flujo-minuto)
      q "SELECT date_trunc('minute', ts), venue, symbol, sum(compra_usd), sum(venta_usd), sum(compra_base), sum(venta_base), sum(compras), sum(ventas), count(*) FROM orderflow_celda WHERE $R GROUP BY 1, 2, 3 ORDER BY 1, 2, 3" > $t || { rm -f $t; falla $nom consulta; return; }
      c=$(q "SELECT count(*) FROM (SELECT 1 FROM orderflow_celda WHERE $R GROUP BY date_trunc('minute', ts), venue, symbol) x") ;;
    flujo-hora)
      q "SELECT ts, venue, symbol, nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda_hora WHERE $R ORDER BY ts, venue, symbol, nivel" > $t || { rm -f $t; falla $nom consulta; return; }
      c=$(q "SELECT count(*) FROM orderflow_celda_hora WHERE $R") ;;
    libro-minuto)
      : > $t; s0=$(date -u -d "$D 00:00:00" +%s)
      for h in $(seq 0 23); do
        a=$(date -u -d "@$((s0 + h * 3600))" '+%F %T'); z=$(date -u -d "@$((s0 + (h + 1) * 3600))" '+%F %T')
        q "SELECT f.ts, f.venue, f.symbol, f.ts_libro, f.compra, f.venta, f.paso, f.compra_nivel, f.compras, f.venta_nivel, f.ventas, f.alcance_compra, f.alcance_venta FROM libro_foto f JOIN (SELECT venue, symbol, min(ts) t FROM libro_foto WHERE ts >= '$a+00' AND ts < '$z+00' GROUP BY venue, symbol, date_trunc('minute', ts)) m ON f.venue = m.venue AND f.symbol = m.symbol AND f.ts = m.t WHERE f.ts >= '$a+00' AND f.ts < '$z+00' ORDER BY f.ts, f.venue, f.symbol" >> $t || { rm -f $t; falla $nom "consulta hora $h"; return; }
      done
      c=$(q "SELECT count(*) FROM (SELECT 1 FROM libro_foto WHERE $R GROUP BY venue, symbol, date_trunc('minute', ts)) x") ;;
  esac
  c=$(printf '%s' "$c" | tr -d ' \n'); n=$(grep -c . $t || true)
  # la poda solo quita filas: tras copiar, la base puede tener MENOS (dia en el borde), nunca mas
  case "$c" in ''|*[!0-9]*) rm -f $t; falla $nom "cuenta ilegible"; return ;; esac
  [ "$n" -ge "$c" ] || { rm -f $t; falla $nom "copiadas $n, la base tiene $c"; return; }
  grep . $t | gzip -6 > $f.tmp && mv $f.tmp $f && gzip -t $f && (cd $B/$nom && sha256sum $(basename $f) > $(basename $f).sha256)
  rm -f $t
  echo "$nom $D ok $n filas, $(stat -c %s $f) bytes$([ "$n" -gt "$c" ] && echo " (borde de la poda: la base ya tiene $c)")"
}
if [ "$PARTE" = "todo" ]; then for p in libro-minuto flujo-minuto flujo-hora velas4h; do parte $p; done; else parte $PARTE; fi
[ "$fallos" = "0" ] || exit 1
