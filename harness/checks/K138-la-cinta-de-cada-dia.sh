#!/bin/bash
# K138 · LA CINTA DE CADA DIA · CIN-3
#
# QUE JUZGA. Que la corrida diaria que repone los minutos cortos del order-flow (coinalyze-cinta.timer, scripts/orderflow_diaria.py) corre y
# arregla. ROJO si esta encendida y no ha acabado ninguna en 30 h, o si a un minuto de las seis bolsas con fichero le siguen faltando
# segundos con su dia cerrado hace 72 h o mas: la corrida ya no los pide. Dice cuales son de un fichero que no salio en ese plazo. Los
# minutos se cuentan en la base, no en lo que dice la corrida.
# K136 mira los que dicen 60 s y no los tienen; este, los que ya dicen que son cortos.
# Apagada es VERDE, y lo dice: la enciende el operador (coin-op cinta-diaria --enciende).
#
# SUJETOS. K138_SUJETO=produccion (por defecto: bin/prodsql, solo lectura) o local (K138_BASE, dsn de psql). K138_AHORA, para las pruebas.
# El interruptor y el latido estan en 140 y los publica la vigia en bot_estado: si ella no pasa o no puede leerlos, NO MEDIDO.
#
# rc: 0 VERDE · 1 ROJO · 2 NO MEDIDO.
set -u

REPO=${K138_REPO:-/srv/coinanalyze/repo}
PY=${K138_PY:-$REPO/.venv/bin/python}
AYUDANTE="$REPO/harness/checks/K138-diaria.py"
[ -r "$AYUDANTE" ] || { echo "NO MEDIDO: no encuentro $AYUDANTE"; exit 2; }
[ -x "$PY" ] || { echo "NO MEDIDO: sin python del arbol en $PY"; exit 2; }
case "${K138_SUJETO:-produccion}" in
  produccion) ;;
  local) [ -n "${K138_BASE:-}" ] || { echo "NO MEDIDO: K138_SUJETO=local pide K138_BASE"; exit 2; } ;;
  *) echo "NO MEDIDO: K138_SUJETO=${K138_SUJETO} no es produccion ni local"; exit 2 ;;
esac

salida=$(K138_HARNESS="${K138_HARNESS:-/srv/coinanalyze/harness}" K138_REPO="$REPO" "$PY" "$AYUDANTE" 2>&1)
rc=$?
case "$rc" in
  0|1|2) grep -q "^K138 " <<<"$salida" && { printf '%s\n' "$salida"; exit "$rc"; } ;;
esac
# un ayudante que revienta no midio: NO MEDIDO con su ultima linea, nunca un ROJO por un traceback
echo "NO MEDIDO: el ayudante de K138 cayo con rc=$rc: $(tail -1 <<<"$salida" | cut -c1-160)"
exit 2
