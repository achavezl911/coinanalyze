#!/bin/bash
# K92b  EL MINUTO QUE MIENTE, EN futures_trades_agg (L76B-N3).
#
# El mismo juicio de K92 -mismo guion, mismos umbrales- sobre la otra tabla que declara cobertura por segundo. K92 corre
# con spot_trades_agg y las paradas de coinalyze-ws.service; futures_trades_agg la escribe app/scalp_collector.py, en
# coinalyze-scalp.service, y sus paradas no las miraba nadie.
#
# EL TOPE DEL JOURNAL. coinalyze-scalp.service deja muchas mas lineas que el colector de contado: 3.270 en 7 dias el
# 2026-09-07, y con las 2.000 de K92 el tope mordia y salia NO MEDIDO. Aqui son 20.000; si volviera a morder, K92 lo dice.
#
# rc y mensajes: los de K92 (0 VERDE, 1 ROJO, 2 NO MEDIDO).
set -u
export K92_TABLA=futures_trades_agg K92_UNIT=coinalyze-scalp.service K92_TOPE_N=${K92_TOPE_N:-20000}
exec bash "$(dirname "${BASH_SOURCE[0]}")/K92-el-minuto-que-miente.sh"
