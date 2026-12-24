#!/bin/bash
# K92c  LAS OPERACIONES QUE FALTAN CON LA CONEXION ABIERTA, EN EL ORDER-FLOW (CIN-2).
#
# K92 y K92b miran si un minuto cortado por una parada dice menos de 60 s. Esto mira lo contrario: la conexion no se corta y la
# bolsa -o la red- deja de traer un tramo. El 2026-12-15 a las 06:21Z faltaron tres segundos de BTC en okx_swap y nadie lo supo
# hasta comparar con su fichero diario. Ahora app/orderflow.py lo ve en los numeros de las operaciones, declara el hueco y cuenta
# los tramos de las ultimas 24 h, por venue y moneda, en el detalle de su latido: saltos_24h=okx_swap/ETH:4,okx_spot/BTC:1 (los
# cinco que mas), o 0.
#
# ROJO si alguno pasa de K92C_MAX (3, el SALTOS_MAX de app/orderflow_cobertura.py). En los 42 dias comparados con los ficheros
# de las bolsas (2026-11-11 a 12-22) el peor dia de una moneda tuvo 3 minutos asi (okx_swap ETH, 12-15); lo normal es ninguno.
# De mas no es que un minuto mienta -los suyos ya estan declarados y se reponen-: es que ese canal pierde mas que nunca.
#
# rc: 0 VERDE, 1 ROJO, 2 NO MEDIDO (sin latido, con uno de mas de K92C_VIEJO_S, o de un release que aun no lo cuenta).
set -uo pipefail
B=/srv/coinanalyze/harness; . "$B/env"
MAX=${K92C_MAX:-3}
VIEJO=${K92C_VIEJO_S:-600}

# Con 500 letras el detalle esta cortado: si el corte cae dentro de la cuenta, su ultima cifra no vale y no se lee.
FILA=$("$B/bin/prodsql" "SELECT floor(extract(epoch FROM now() - updated_at))::bigint,
  coalesce(substring(detail || CASE WHEN length(detail) < 500 THEN ' ' ELSE '' END FROM 'saltos_24h=([^ ]+) '), '-')
  FROM pipeline_heartbeat WHERE service = 'orderflow'" 2>&1) || { echo "NO MEDIDO: la base no contesta: ${FILA:0:200}"; exit 2; }
[ -n "$FILA" ] || { echo "NO MEDIDO: pipeline_heartbeat no tiene la fila orderflow"; exit 2; }
EDAD=${FILA%%|*}; SALTOS=${FILA#*|}
[[ $EDAD =~ ^-?[0-9]+$ ]] || { echo "NO MEDIDO: respuesta que no se entiende: ${FILA:0:200}"; exit 2; }
[ "$EDAD" -le "$VIEJO" ] || { echo "NO MEDIDO: el ultimo latido de orderflow es de hace $EDAD s (tope $VIEJO)"; exit 2; }
[ "$SALTOS" != - ] || { echo "NO MEDIDO: el latido de orderflow no dice saltos_24h (release sin CIN-2, o detalle cortado)"; exit 2; }
if [ "$SALTOS" = 0 ]; then
  echo "VERDE: en 24 h no falta ningun tramo con la conexion abierta"; exit 0
fi
[[ $SALTOS =~ ^[a-z_]+/[A-Z0-9]+:[0-9]+(,[a-z_]+/[A-Z0-9]+:[0-9]+)*$ ]] || { echo "NO MEDIDO: saltos_24h no se entiende: ${SALTOS:0:200}"; exit 2; }
MAL=
IFS=, read -ra PARES <<< "$SALTOS"
for P in "${PARES[@]}"; do
  [ "$((10#${P##*:}))" -le "$MAX" ] || MAL="$MAL $P"
done
if [ -n "$MAL" ]; then
  echo "ROJO: mas de $MAX tramos sin oir en 24 h con la conexion abierta:$MAL. Cuales y cuantas operaciones: data_gap, feed orderflow, motivo «con ella abierta faltan»"
  exit 1
fi
echo "VERDE: tramos sin oir en 24 h con la conexion abierta, ninguno por encima de $MAX: $SALTOS"
