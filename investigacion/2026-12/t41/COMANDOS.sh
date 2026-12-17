#!/bin/bash
# T41 · todo lo corrido, en orden (cada linea se lanzo tal cual, con las rutas escritas enteras)
T=/home/impl/wt-fable-investigacion/investigacion/2026-12/t41
PRIV=/datos/investigacion/fable-1216/t41
LOGS=/home/impl/logs/fable-inv/t41
PY="bash /home/impl/scripts-t42/py.sh"
# 0. lectura del esquema e inventario de particiones (sin cifras de operaciones)
$PY $T/scripts/lee.py /datos/derivados/v2/ESQUEMA.md
$PY $T/scripts/inventario.py
# 1. preregistro, ANTES de medir (2026-12-17T20:30:40Z, sha256 06863a20...)
bash /home/impl/wt-fable-investigacion/investigacion/2026-12/scripts/registra.sh $T/preregistro.md t41-umbrales t41 $T/PREREGISTROS.tsv
# 2. extraccion: paso 1 (agregados diarios por serie) y paso 2 (umbrales y eventos por hora), a $PRIV/p1 y $PRIV/p2
$PY $T/scripts/extrae.py paso1 > $LOGS/paso1.log 2>&1
$PY $T/scripts/extrae.py paso2 > $LOGS/paso2.log 2>&1
# 3. depuracion SIN sellado (200 replicas; salida privada, no se publica)
$PY $T/scripts/analiza.py --hasta 2025-06-30 --salida $PRIV/prueba --reps 200
bash $T/scripts/ver_todo.sh $PRIV/prueba ajuste+seleccion
#    arreglos tras la depuracion (ninguno cambia definiciones): en horas_c, los eventos M solo en dias con grupos
# 4. corrida final, CON sellado, una vez (10.000 replicas, semilla 32052)
$PY $T/scripts/analiza.py --hasta 2026-11-12 --salida $T/resultados > $LOGS/analiza_final.log 2>&1
$PY $T/scripts/ver.py $T/resultados/frecuencia.tsv "bolsa == 'binance' and mercado == 'perpetuo' and simbolo == 'BTC' and defi in ('a','b','d','e') and periodo not in ('ajuste','seleccion')" tipo,defi,periodo,n_efectivo,ev_dia,ev_p5,ev_p95,pct_dias_cero,pct_vol,pct_delta,cv_n,cv_pct,umbral_mediano
$PY $T/scripts/resumen.py $T/resultados
# 5. EXPLORATORIO (despues de ver datos): contraste con las cifras del estudio previo
$PY $T/scripts/exploratorio_previo.py
# 6. HIPOTESIS.tsv = resultados/HIPOTESIS.tsv + exploratorias y descartadas
$PY $T/scripts/finaliza.py
