# Plan B · rango y micro rango (T39) (se registra antes de calcular nada de esto)

Ya medido y no se repite: en rangos de 48 h (ancho <= 1,2 sigmas) la «acumulacion» por delta de spot no anticipo la salida mas alla de la posicion del precio dentro del rango, y sin
rendimiento a 48 h (#41). Aqui se prueba otra cosa: un rango con ida y vuelta, que EXISTE desde que se confirma, con seis etiquetas y un control por posicion. Precio y sigma: los de A.

## Definicion (una sola, dos tamanos)
- Se mira a cada hora en punto t, con las L horas previas: micro rango L = 24 h; rango L = 7 dias. (El ejemplo que pidio el dueno dura entre dos y tres dias: cae entre los dos.)
- alto y bajo = extremos de esas L horas (velas de 1 min de Binance perpetuo); ancho A = ln(alto/bajo). Hay rango si A <= 1,2 x s x raiz(L/24) y si el precio ha ido y vuelto: con los cierres de 5 min,
  la serie de visitas al tercio de arriba y al de abajo cambia de lado al menos 3 veces. Hace falta el 95 % de los minutos.
- Se CONFIRMA en t: hasta t no existe. Desde ahi alto y bajo quedan fijos. SALE en el primer cierre de 1 min mas alla de un borde en 0,10 x A. Limite 5 x L; sin salida = fuera (se cuenta).
- Uno a la vez por activo y tamano; el siguiente se busca con una ventana de L horas que empieza despues de la salida del anterior. Asi las muestras no comparten datos.
- Posicion x = (ln P(t) - ln bajo) / A.

## Etiquetas (+1 compra, -1 venta), con datos de [t-L, t]
E1 signo del neto agresor de spot (tres bolsas). E2 el de perpetuo. E3 compra pasiva menos venta pasiva en USD de los puntos de A (perpetuo y spot). E4 cambio del OI en contratos x signo de E2
(posiciones nuevas a favor del agresor; si el OI baja, en contra). E5 funding: -signo(media del funding de la ventana - mediana de los 30 dias previos). E6 inventario estimado vivo de
A dentro del rango, compra menos venta. CONJUNTO = signo de la suma de las que hay, con 4 o mas; empate = sin etiqueta. Liquidaciones: solo hay propias desde
2026-11-09: SIN CALIBRAR, no entran.

## Medida y control
- Acierto = la salida es por el lado de la etiqueta. CONTROL POR POSICION: frecuencia con que los 20 rangos del mismo tamano y tramo de x mas parecida (sin contar el propio) salieron por ese
  mismo lado. Efecto pareado = acierto - control. Quien compra cerca del techo «acierta» la salida hacia arriba solo por estar cerca.
- Dinero: entrar en t a favor de la etiqueta y cerrar en la salida: lado x ln(P_salida/P(t)), en pb, bruto y neto (11 + 1,5 pb + funding; estres +2). Contra 0 y contra la misma cuenta con el lado del control.
- Tramos como en A. Purga al final de cada tramo: 5 dias (micro) y 35 dias (rango). Bloques: 14 dias (micro) y 42 dias (rango). 10.000 replicas, semilla 32052.

## Familia B (10 contrastes por tramo, Holm al 5 %)
- B1 a B6: E1 a E6 en el micro rango. B7: CONJUNTO en el micro rango. B8: CONJUNTO en el rango de 7 dias.
- B9 (micro) y B10 (rango): ¿el rango confirmado dura mas que una banda cualquiera? ln(horas hasta la salida) menos la media de 20 instantes al azar del mismo activo, tramo y hora UTC con la banda a las mismas
  distancias en sigmas.
Clase: CANDIDATA solo si ademas el neto medio es > 0 con IC que no toca el 0 en los dos tramos; DESCRIPTOR si pasa Holm con el mismo signo en los dos; RUIDO si no; SIN CALIBRAR con n < 30.
Aparte y EXPLORATORIO: el ejemplo del dueno (2026-12-06 12:00Z a 12-09 07:30Z) con el flujo propio.
