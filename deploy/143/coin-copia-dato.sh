#!/bin/bash
# coin-copia-dato.sh [todo|velas4h|flujo-minuto|flujo-hora|libro-minuto] [AAAA-MM-DD] · operador, orden del dueno 12-09 («Si copias»).
# Copia cada dia UTC lo que 140 poda y aun no se archiva, hasta que N1, N2 y N3 de la fase 2 lo guarden en 140:
#   velas4h (ohlcv 4hour) · flujo-minuto (orderflow_celda sumada por minuto, venue y simbolo) · flujo-hora (orderflow_celda_hora tal
#   cual, con su nivel) · libro-minuto (la primera foto de cada minuto de libro_foto)
# Solo LEE 140 (prodsql, rol coinalyze_ro). Destino /mnt/k01b/copia-dato/<parte>/<parte>-<dia>.psv.gz + .sha256; columnas en LEEME.txt.
# OPE1-N2: sin dia, mira los ultimos MIRA dias y copia los que falten, el mas viejo primero. OPE1-N5: y rehace los de ORDER-FLOW que
# 140 reescribio despues de copiarlos (una reposicion de la cinta, o deshacerla). Con dia, solo ese.
# Un «ok» es un fichero escrito, leido entero otra vez y con su sha256. Lo demas es FALLA y rc 1.
set -u
export TZ=UTC
P=/srv/coinanalyze/harness/bin/prodsql; B=/mnt/k01b/copia-dato
PARTE=${1:-todo}; PEDIDO=${2:-}
AYER=$(date -u -d yesterday +%F)
fallos=0
# Cuantos dias mira cada parte contando ayer, y cuantos de ellos los tiene 140 ENTEROS seguro a las 00:50 (retencion en app/config.py):
#   libro-minuto  LIBRO_RETENTION_DAYS=3: ayer y anteayer enteros; el tercero sin sus primeros 50 min; el cuarto ya no esta salvo que
#                 la poda vaya atrasada, y se mira para decir que se perdio
#   flujo-minuto  ORDERFLOW_CELL_RETENTION_DAYS=30: 28, a mas de un dia del borde
#   flujo-hora, velas4h   400 y 1500 dias: 30, un mes con 143 parado
declare -A MIRA=([libro-minuto]=4 [flujo-minuto]=28 [flujo-hora]=30 [velas4h]=30) ENTEROS=([libro-minuto]=2 [flujo-minuto]=28 [flujo-hora]=30 [velas4h]=30)
q() { TODO=1 $P "$1"; }
falla() { echo "FALLA $1 $D: $2"; fallos=$((fallos+1)); }
mas() { date -u -d "$1 $2 day" +%F; }
sello() { (cd "${1%/*}" && sha256sum -c --status "${1##*/}.sha256") 2>/dev/null; }

# Los dias de esta parte que 140 reescribio, uno por linea: <dia>|<segundo de su ultima escritura>
reescritos() {
  local R="ts >= '$2 00:00:00+00' AND ts < '$(mas "$3" +1) 00:00:00+00'" u="SELECT ts, escrito AS w FROM orderflow_cobertura WHERE"
  case $1 in
    flujo-minuto) q "SELECT (ts AT TIME ZONE 'UTC')::date, ceil(extract(epoch FROM max(w))) FROM ($u $R) x GROUP BY 1" ;;
    # la hora se vuelve a sumar un rato despues de reponer sus minutos: cuenta lo ultimo de las dos cosas
    flujo-hora) q "SELECT (ts AT TIME ZONE 'UTC')::date, ceil(extract(epoch FROM max(w))) FROM ($u $R UNION ALL SELECT ts, hecha FROM orderflow_hora_hecha WHERE $R) x GROUP BY 1" ;;
  esac
}

# Las filas de $D en $t. Si algo falla lo dice y devuelve 1.
lee() {
  local nom=$1 h a z s0
  case $nom in
    velas4h)
      q "SELECT ts, symbol, interval, open, high, low, close, volume, buy_volume, sell_volume, delta, tx, btx FROM ohlcv WHERE interval='4hour' AND $R ORDER BY symbol, ts" > $t || { falla $nom consulta; return 1; }
      c=$(q "SELECT count(*) FROM ohlcv WHERE interval='4hour' AND $R") ;;
    flujo-minuto)
      q "SELECT date_trunc('minute', ts), venue, symbol, sum(compra_usd), sum(venta_usd), sum(compra_base), sum(venta_base), sum(compras), sum(ventas), count(*) FROM orderflow_celda WHERE $R GROUP BY 1, 2, 3 ORDER BY 1, 2, 3" > $t || { falla $nom consulta; return 1; }
      c=$(q "SELECT count(*) FROM (SELECT 1 FROM orderflow_celda WHERE $R GROUP BY date_trunc('minute', ts), venue, symbol) x") ;;
    flujo-hora)
      q "SELECT ts, venue, symbol, nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda_hora WHERE $R ORDER BY ts, venue, symbol, nivel" > $t || { falla $nom consulta; return 1; }
      c=$(q "SELECT count(*) FROM orderflow_celda_hora WHERE $R") ;;
    libro-minuto)
      : > $t; s0=$(date -u -d "$D 00:00:00" +%s)
      for h in $(seq 0 23); do
        a=$(date -u -d "@$((s0 + h * 3600))" '+%F %T'); z=$(date -u -d "@$((s0 + (h + 1) * 3600))" '+%F %T')
        q "SELECT f.ts, f.venue, f.symbol, f.ts_libro, f.compra, f.venta, f.paso, f.compra_nivel, f.compras, f.venta_nivel, f.ventas, f.alcance_compra, f.alcance_venta FROM libro_foto f JOIN (SELECT venue, symbol, min(ts) t FROM libro_foto WHERE ts >= '$a+00' AND ts < '$z+00' GROUP BY venue, symbol, date_trunc('minute', ts)) m ON f.venue = m.venue AND f.symbol = m.symbol AND f.ts = m.t WHERE f.ts >= '$a+00' AND f.ts < '$z+00' ORDER BY f.ts, f.venue, f.symbol" >> $t || { falla $nom "consulta hora $h"; return 1; }
      done
      c=$(q "SELECT count(*) FROM (SELECT 1 FROM libro_foto WHERE $R GROUP BY venue, symbol, date_trunc('minute', ts)) x") ;;
  esac
  c=$(printf '%s' "$c" | tr -d ' \n'); n=$(grep -c . $t || true)
  # la poda solo quita filas: tras copiar, la base puede tener MENOS (dia en el borde), nunca mas
  case "$c" in ''|*[!0-9]*) falla $nom "cuenta ilegible"; return 1 ;; esac
  [ "$n" -ge "$c" ] || { falla $nom "copiadas $n, la base tiene $c"; return 1; }
}

# $t comprimido junto a su sitio, leido entero otra vez y en el disco, con su sha256. Aqui no se toca nada de lo que ya habia.
escribe() {
  grep . $t | gzip -6 > $f.tmp && [ "$(gzip -dc $f.tmp | grep -c .)" = "$n" ] && touch -d "@$ini" $f.tmp || return 1
  s=$(sha256sum < $f.tmp) && printf '%s  %s\n' "${s%% *}" "${f##*/}" > $f.sha256.tmp && sync $f.tmp $f.sha256.tmp
}

# La copia de antes, con la nueva ya en su sitio y verificada: fuera. Salvo que la nueva tenga menos de 9 filas de cada 10: deshacer una
# reposicion quita algunas, pero una base que ha perdido filas se ve igual, y esa copia ya no se podria volver a hacer. Se quedan las dos.
retira() {
  local a hay eran
  [ -e $f.anterior ] || return 0
  hay=$(gzip -dc $f | grep -c .); eran=$(gzip -dc $f.anterior 2>/dev/null | grep -c .)
  if [ $((hay * 10)) -ge $((eran * 9)) ]; then rm -f $f.anterior $f.anterior.sha256; return; fi
  a=$f.mas-filas-$(date -u -r $f.anterior +%Y%m%dT%H%M%SZ)
  mv $f.anterior $a; [ ! -e $f.anterior.sha256 ] || mv $f.anterior.sha256 $a.sha256
  falla $1 "140 tiene ahora $hay filas de ese dia y la copia de antes $eran: se guardan las dos, la de antes en ${a##*/} (se dice una vez)"
}

parte() {  # $1 parte, $2 si es 1, este dia lo tiene 140 entero; $3 los de `reescritos`
  local nom=$1 entero=$2 f=$B/$1/$1-$D.psv.gz t c n s ini nota= antes= escrito
  local N R; N=$(mas "$D" +1); R="ts >= '$D 00:00:00+00' AND ts < '$N 00:00:00+00'"
  mkdir -p $B/$nom || { falla $nom "no puedo escribir en $B"; return; }
  # un corte entre poner el fichero nuevo y quitar el de antes: vale el que tenga su sha256
  if [ -e $f.anterior ]; then
    if sello $f; then retira $nom; else mv $f.anterior $f && mv $f.anterior.sha256 $f.sha256; fi
  fi
  if [ -s $f ]; then
    escrito=$(awk -F'|' -v d="$D" '$1 == d && $2 ~ /^[0-9]+$/ { print $2; exit }' <<< "${3:-}")
    if [ $entero = 0 ]; then echo "$nom $D ya copiado"; return
    elif ! sello $f; then antes="su sha256 no casaba"
    # un minuto de margen: `escrito` es el principio de su transaccion, y son los relojes de dos maquinas
    elif [ -n "$escrito" ] && [ "$escrito" -gt $(($(stat -c %Y $f) - 60)) ]; then antes="140 la reescribio despues de copiarla"
    else echo "$nom $D ya copiado"; return; fi
  fi
  t=$(mktemp -p $B .tmp.XXXXXX) || { falla $nom "no puedo escribir en $B"; return; }
  ini=$(date +%s)
  if ! lee $nom; then rm -f $t; return; fi
  if [ "$n" = 0 ]; then
    rm -f $t
    # Sin filas no hay fichero. Se avisa una vez por dia: la marca evita que un dia perdido tape los avisos de las noches siguientes.
    if [ -n "$antes" ]; then falla $nom "140 ya no tiene nada de ese dia y su copia $antes: se deja como esta"
    elif [ -e ${f%.psv.gz}.sin-filas ]; then echo "$nom $D sin copia: 140 no tiene nada de ese dia"
    else falla $nom "140 no tiene nada de ese dia y no hay copia (se dice una vez)"; date -u +%FT%TZ > ${f%.psv.gz}.sin-filas; fi
    return
  fi
  if ! escribe; then rm -f $t $f.tmp $f.sha256.tmp; falla $nom "no se pudo escribir la copia (¿disco lleno?)"; return; fi
  [ $entero = 1 ] || nota=" (140 ya poda ese dia: empieza en $(head -n 1 $t | cut -d'|' -f1))"
  rm -f $t
  if [ -n "$antes" ]; then
    nota=" (rehecha: $antes; antes $(gzip -dc $f 2>/dev/null | grep -c .) filas)$nota"
    ln -f $f $f.anterior && { [ ! -e $f.sha256 ] || ln -f $f.sha256 $f.anterior.sha256; } || { rm -f $f.tmp $f.sha256.tmp; falla $nom "no pude guardar la de antes"; return; }
  fi
  if ! { mv $f.tmp $f && mv $f.sha256.tmp $f.sha256 && sync $B/$nom && sello $f; }; then falla $nom "la copia no quedo entera"; return; fi
  rm -f ${f%.psv.gz}.sin-filas
  [ "$n" -le "$c" ] || nota="$nota (borde de la poda: la base ya tiene $c)"
  echo "$nom $D ok $n filas, $(stat -c %s $f) bytes$nota"
  retira $nom
}

D=$AYER
case $PARTE in todo) partes="libro-minuto flujo-minuto flujo-hora velas4h" ;; libro-minuto|flujo-minuto|flujo-hora|velas4h) partes=$PARTE ;;
  *) echo "FALLA no conozco la parte $PARTE"; exit 1 ;; esac
mkdir -p $B && exec 9> $B/.cerrojo && flock -w 900 9 || { echo "FALLA no puedo escribir en $B, u otra copia lleva 15 min en marcha"; exit 1; }
rm -f $B/.tmp.??????  # de una corrida que murio: con el cerrojo no hay otra
for p in $partes; do
  if [ -n "$PEDIDO" ]; then desde=$PEDIDO; hasta=$PEDIDO; else desde=$(mas "$AYER" -$((MIRA[$p] - 1))); hasta=$AYER; fi
  D=$hasta
  escritos=$(reescritos $p $desde $hasta) || { falla $p "no pude leer que dias reescribio 140"; escritos=; }
  lindero=$(mas "$AYER" -$((ENTEROS[$p] - 1))); D=$desde
  while [ ! "$D" \> "$hasta" ]; do
    if [ "$D" \< "$lindero" ]; then parte $p 0; else parte $p 1 "$escritos"; fi
    D=$(mas "$D" +1)
  done
done
[ "$fallos" = "0" ] || exit 1
