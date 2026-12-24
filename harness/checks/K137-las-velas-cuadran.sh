#!/bin/sh
# K137 · VEL-1. Las velas guardadas cuadran entre ellas, y las de ayer con el fichero publico de la bolsa.
#
# POR QUE EXISTE. 1.907 velas de 5min de agosto de 2026 llevaban solo su quinto minuto (la mediana, el 15 % del volumen) y las de 4hour y daily
# de los mismos dias estaban bien: la base se contradijo meses y nadie lo dijo. K04 y K37 miran las filas que faltan, no lo que dicen.
#
# 1. SIN SALIR DE CASA: la vela fina suma la gruesa. Volumen y volumen comprador suman, a menos del 1 %; el maximo y el minimo son los
#    suyos, la misma cifra; la primera apertura y el ultimo cierre, a menos del 0,05 %. Es la vara de repone_velas.py: lo que el pone o deja no lo
#    contradice. Las sanas coinciden exactas (105.930 parejas de produccion, corte del 2026-12-15). Parejas: 5min con 4hour y con daily, y 4hour
#    con daily, enteras; 1min con 5min, los ultimos 8 dias. Solo si estan todas las finas.
# 2. LO QUE ESO NO VE: si todos los intervalos vienen del mismo proveedor, se equivocan a la vez. Por eso, las daily y 4hour de ayer contra el
#    fichero de velas de 1 minuto que publica la bolsa: una llamada por moneda. Maximo, minimo y cierre, la misma cifra; la apertura, a menos del 0,05 % (la bolsa
#    reparte de otra manera la orden que cae en el cambio de minuto); los volumenes, a menos del 1 %: al proveedor se le escapa algo de volumen uno de
#    cada dos dias (la mediana, el 0,02 %) y se dice sin poner rojo.
# LO QUE NO VE NADIE: una vela vieja mal en todos los intervalos, o sin otro con que comparar. K137_DIA=AAAA-MM-DD mira ese dia en vez de ayer;
# tools/archivo/repone_velas.py compara tramos enteros, y es quien los arregla.
#
# Salida: 0 cuadra; 1 no; 2 no se pudo medir.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K137-velas.py"
