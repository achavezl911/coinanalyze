#!/bin/bash
# Resumen de las tablas de una corrida: ver_todo.sh <dir de salida> <periodo>
D="$1"; PER="$2"
V="bash /home/impl/scripts-t42/py.sh /home/impl/wt-fable-investigacion/investigacion/2026-12/t41/scripts/ver.py"
PRI="(bolsa == 'binance' or mercado == 'perpetuo')"
echo "## s_frente_m"; $V $D/s_frente_m.tsv "periodo == '$PER' and defi in ('a','d','e') and $PRI" bolsa,mercado,simbolo,defi,n_efectivo,ev_dia_S,ev_dia_M,razon_ev_M_S,pct_vol_S,pct_vol_M,umbral_S,umbral_M
echo "## horas_c"; $V $D/horas_c.tsv "periodo == '$PER' and $PRI" bolsa,mercado,simbolo,variante,pct_ausente,pct_no_medible_lt50k,pct_absurdo_lt10k,pct_absurdo_gt10M,umbral_p5,umbral_p50,umbral_p95,pct_medibles_sin_evento,ev_dia_equiv,concordancia_c1_su_hora,concordancia_a_su_hora
echo "## cordura"; $V $D/cordura.tsv "periodo == '$PER'" -
echo "## bybit"; $V $D/bybit_sin_grupos.tsv - -
echo "## lado nulo"; $V $D/lado_nulo.tsv - -
echo "## estabilidad"; $V $D/estabilidad_umbral.tsv "periodo == '$PER' and tipo == 'grupo_1ms' and defi in ('d','dg','e') and $PRI" bolsa,mercado,simbolo,defi,semanas,pct_semanas_con_cambio,cv_umbral,salto_max_factor,umbral_min,umbral_mediano,umbral_max
echo "## criterios M"; $V $D/criterios.tsv "periodo == '$PER' and tipo == 'grupo_1ms' and defi in ('a','b','d','dg','e') and $PRI" bolsa,mercado,simbolo,defi,n_efectivo,pct_medible,pct_dias_cero,ev_dia,pct_vol,cv_n,cv_pct,razon_anual_pct_vol,razon_anual_ev_dia
