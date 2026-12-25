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
# 3. EL MINUTO CORTO EN TODOS LOS INTERVALOS (CER-2). El 2026-12-23 a las 09:49, 09:51 y 09:55Z faltaba del 6,6 al 44,9 % en las tres monedas, y la
#    de 5min y la de 4hour sumaban eso mismo: ni 1 ni 2 lo veian. Cada vela de 1min de los ultimos 7 dias, contra lo que oyeron en ese minuto
#    nuestras dos capturas de futuros de Binance (orderflow y scalp), que son dos procesos con su propia conexion. ROJA, con su minuto, si
#    las dos oyeron sus 60 s y lo mismo (a menos del 0,1 %) y a la vela le falta mas del 1 %. Si no oyeron lo mismo no se sabe quien falla,
#    y se cuentan. En la muestra de produccion del 2026-12-07 al 14, de 28.527 minutos iguales salen 120 velas cortas y ninguna larga.
#    Desde VEL-3 la ingesta corrige sola la de 1min corta y la de 5min que la contiene (app/vela_contraste.py: cada 10 minutos, las de hace entre
#    5 min y 48 h, con las ordenes de la bolsa y solo si la prueban entera). ROJA aqui es una que no pudo: el latido ingest:velas dice cuantas
#    esperan. Las de 4hour y daily no las toca: si el maximo o el minimo de una estaba en lo que faltaba, la 1 la dice y se pone a mano.
# LO QUE NO VE NADIE: una vela vieja mal en todos los intervalos, o sin otro con que comparar. K137_DIA=AAAA-MM-DD mira ese dia en vez de ayer;
# tools/archivo/repone_velas.py compara tramos enteros, y es quien los arregla.
#
# Salida: 0 cuadra; 1 no; 2 no se pudo medir.
exec python3 -I "$(dirname "$(readlink -f "$0")")/K137-velas.py"
