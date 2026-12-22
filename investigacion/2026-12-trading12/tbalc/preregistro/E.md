# Plan E · lo que A dejo abierto en la ballena pasiva (continuacion; se registra antes de calcular nada de esto)

Por que existe este plan. (1) La PUERTA de A pedia que >= 80 % de los puntos fueran absorcion de produccion. En spot se cumple (88 % ajuste, 84 % seleccion, los tres activos juntos);
en futuros NO (42 % y 39 %). Que los puntos cumplan «su regla de precio» no es una medida: r <= 0 implica r <= 0,1 ATR por construccion. Asi que en futuros la direccion no se podia dar
por medida, y se mide aqui. (2) De las cuatro huellas del encargo (tamano de bloque, cadencia, grupos de 1 ms, bolsa) A solo midio la primera, contra el tamano de ayer; al mirarla hacia
atras se vio que ese control es flojo: el buen control es el pasado. Aqui se miden las otras tres con ese control desde el principio.
Lo que YA se habia visto al escribir esto: el efecto con signo a 4 h de TODOS los puntos por tercil y sin separar (T49_PREGUNTAS.tsv: nada claro), y la huella de tamano de bloque «despues
menos antes» (A_EXPLORATORIO.tsv). No se habia mirado: los puntos que no son absorcion, 24 h, grupos de 1 ms, cadencia ni bolsa.

Punto, Q, zona, episodio, sigma, AZAR, tramos, purga de 7 dias, bloques de 14 dias, 10.000 replicas, semilla 32052: los de A, sin tocar nada. El tramo usado no se mira.

## Familia E (8 contrastes por tramo, Holm al 5 %)
- E1 (perp) Episodios cuyo primer punto NO es absorcion de produccion en la misma ventana y con el mismo lado: lado x ln P(t+4h)/P(t) / (s x raiz(4/24)), menos AZAR.
- E2 (perp) Todos los episodios: lo mismo a 24 h, menos AZAR.
  Dinero en los dos: neto de 11 + 1,5 pb + funding; estres +2. CANDIDATA exige ademas neto > 0 con IC que no toca el 0 en ajuste y seleccion. Horizontes de 15-60 min: excluidos, no se miran.
- Huellas. La idea: si quien compra es quien luego vende, su huella sale en las ventas de DESPUES mas que en las de ANTES. Si sale igual antes, es algo corriente a esa hora.
  y = signo(veces en las ventas de las 6 h siguientes - veces en las ventas de las 6 h previas); los empates cuentan 0. BTC en Binance, meses impares de cada tramo desde 2021-01, como A6.
  - E3 (perp) y E4 (spot) GRUPOS DE 1 ms: el total exacto de una orden que barrio varios precios (grupo de 1 ms sin ninguna ejecucion suelta igual en el mismo ms y lado) mas repetido entre
    las compras de la hora, con >= 3 repeticiones. Vez = grupo compuesto de venta con ese mismo total.
  - E5 (perp) y E6 (spot) TAMANO + CADENCIA: origen de A6 (tamano exacto de ejecucion mas repetido entre las compras de la hora, >= 5 veces); cadencia c = mediana de los intervalos entre esas
    compras; hace falta c >= 1 s. Vez = dos ventas seguidas de ese tamano separadas entre 0,8 c y 1,25 c.
  - E7 (perp) y E8 (spot) BOLSA: en cada punto con las tres bolsas, la bolsa dominante = la de mayor D_v x signo(D) / (mediana de |D_v| en los 7 dias previos). y = 1 si el primer punto
    contrario de los 7 dias siguientes con la zona entera al otro lado tiene la misma bolsa dominante, menos lo mismo con el ultimo de los 7 dias previos. Hacen falta los dos. Tres activos.
Discrimina si > 0 con Holm < 0,05 en ajuste Y seleccion. Si no, el inventario queda como resta anonima (decision 3 del encargo) y no se prueba otra huella ni otro corte.

## Aparte, EXPLORATORIO (libro propio, 2026-12-06..12-21; SIN CALIBRAR pase lo que pase)
ESCALERAS: al revisar el mapa del libro del 19 de diciembre se ven ocho o mas ordenes de compra de unos 7 M USD iguales y a la misma distancia (Binance spot). Es la unica huella del lado PASIVO.
Definicion para contarlas: en un minuto, una bolsa y un lado, >= 5 niveles guardados de >= U (el de su moneda y mercado, 2026-11-12) con el tamano en monedas dentro de un 8 %. Episodio = minutos
con escalera separados <= 10. Se cuenta: episodios por dia, bolsa, cuanto duran, USD, y como acaban: el precio llego al primer escalon (posible ejecucion) o desaparecio antes (retirada).
