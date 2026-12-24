#!/bin/bash
# K136 · EL MINUTO CONTRA EL FICHERO DE SU BOLSA · CIN-1
#
# QUE JUZGA. Cada minuto de orderflow_minuto que dice 60 s contra el fichero publico de su dia: el mismo volumen (en base, a 1e-8) y,
# menos en OKX, las mismas operaciones. Las seis bolsas que publican un fichero de cada dia, con un activo por dia que va rotando: en tres
# dias, los tres. K92 y K92b comparan dos tablas nuestras entre si y no pueden ver lo que no oyo ninguna de las dos.
# El dia es ayer (UTC); si su fichero aun no ha salido, anteayer; si tampoco, esa bolsa queda SIN JUZGAR. El dia de OKX va de 16:00Z a
# 16:00Z. Un minuto con menos segundos ya lo dice, y no se mira; los de una hora sin sumar (orderflow_minuto_hecha), tampoco.
# ROJO con la bolsa, el minuto y lo que le falta. Un fichero que trae menos que lo guardado no prueba nada: SIN JUZGAR.
#
# LO QUE CUESTA. Una bajada cada vez, 5 s entre peticiones, y al primer 403, 418 o 429 no se pide nada mas esa noche. El fichero se lee
# segun llega y no toca el disco; un dia vale solo si cuadra su suma (.CHECKSUM, content-md5 o el CRC del gzip). Tope: 540 s.
#
# SUJETOS. K136_SUJETO=produccion (por defecto: bin/prodsql, solo lectura) o local (K136_BASE, dsn de psql). Para las pruebas:
# K136_AHORA, K136_FUENTES (la raiz que sustituye a las tres publicas), K136_PAUSA_S y K136_TOPE_S.
#
# rc: 0 VERDE · 1 ROJO · 2 NO MEDIDO (algo quedo sin juzgar y nada salio rojo).
set -u

REPO=${K136_REPO:-/srv/coinanalyze/repo}
PY=${K136_PY:-$REPO/.venv/bin/python}
AYUDANTE="$REPO/harness/checks/K136-fichero.py"
[ -r "$AYUDANTE" ] || { echo "NO MEDIDO: no encuentro $AYUDANTE"; exit 2; }
[ -x "$PY" ] || { echo "NO MEDIDO: sin python del arbol en $PY"; exit 2; }
case "${K136_SUJETO:-produccion}" in
  produccion) ;;
  local) [ -n "${K136_BASE:-}" ] || { echo "NO MEDIDO: K136_SUJETO=local pide K136_BASE"; exit 2; } ;;
  *) echo "NO MEDIDO: K136_SUJETO=${K136_SUJETO} no es produccion ni local"; exit 2 ;;
esac

D=$(mktemp -d) || { echo "NO MEDIDO: sin directorio temporal"; exit 2; }
trap 'rm -rf "$D"' EXIT
K136_HARNESS="${K136_HARNESS:-/srv/coinanalyze/harness}" K136_REPO="$REPO" "$PY" "$AYUDANTE" > "$D/juicio" 2>&1
rc=$?
case "$rc" in
  0|1|2) grep -q "^K136 " "$D/juicio" && { cat "$D/juicio"; exit "$rc"; } ;;
esac
# un ayudante que revienta no midio: NO MEDIDO con su ultima linea, nunca un ROJO por un traceback
echo "NO MEDIDO: el ayudante de K136 cayo con rc=$rc: $(tail -1 "$D/juicio" | cut -c1-160)"
exit 2
