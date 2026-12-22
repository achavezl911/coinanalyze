# Plan A · ballena pasiva e inventario por zona (T49) y sus cinco preguntas (se registra antes de calcular nada de esto)

Punto, Q, zona y episodio: los de D2 (`scripts/puntos.py`), sin tocar nada. P(t) = cierre de Binance del mismo mercado. s = sigma diaria prevista
(M1; EWMA antes de sus 365 dias). Lado +1 = compra pasiva, -1 = venta pasiva; en -1 todo se lee en espejo. Todo suceso se fecha al CIERRE de su
ventana: esa es la hora a la que un sistema en vivo podia darlo. Tramos: ajuste 2020-01..2023-12, seleccion 2024-01..2025-06; purga de 7 dias al final
de cada tramo. El tramo usado NO se mira en este plan, salvo A4 (libro propio, que solo existe ahi). Los tres activos juntos, perpetuo y spot por separado.
Remuestreo de bloques de 14 dias (mayor que el horizonte mas largo, 7 dias + 1), 10.000 replicas, semilla 32052; Holm al 5 % por familia y tramo.
n efectivo = varianza de la muestra / varianza remuestreada de la media.

## A0 · primero: ¿es la absorcion de siempre con otro nombre? (no entra en Holm; es una puerta)
- Absorcion de produccion (app/bot/seguimiento.py:48-49, 341-348): |delta 5 min| >= p95 de los 30 dias previos y signo(delta) x movimiento de
  5 min <= 0,1 ATR (14 velas de 15 min). Se rehace con el mismo flujo que los puntos, para comparar reglas y no fuentes.
- Se mide: % de puntos que tambien son absorcion con el mismo lado en la misma ventana; % de absorciones que son punto.
- Y contra el estimador que fallo (cuadrante OI-precio): % de puntos de perpetuo en los que el signo del delta coincide con el del precio.
- PUERTA: si >= 80 % de los puntos son absorcion, el detector ES la absorcion con un corte mas alto. Entonces la direccion NO se vuelve a medir como
  hipotesis principal (ya se midio: +1,6 +- 3,3 pb) y quedan solo las preguntas nuevas: magnitud, inventario, huellas y las cinco del banco.

## Familia A (11 contrastes por tramo)
Controles: AZAR = para cada episodio, 20 instantes al azar del mismo activo y tramo, misma hora UTC y misma clase de dia (laborable o fin de semana), con
la zona puesta a las mismas distancias en sigmas de su cierre. FLUJO = las 5 ventanas del mismo activo y tramo, a +-180 dias, con |D| >= Q y el
precio SIGUIENDO al flujo, de |D|/Q mas parecido. Efecto = suceso menos la media de sus controles (pareado).
- A1 (2: perp, spot) La zona aguanta: tras alejarse 0,25 s del borde y volver a tocarlo antes de 7 dias, ¿vuelve a alejarse 0,25 s antes de pasar 0,25 s al otro
  lado de la zona (limite 24 h; las dos en el mismo minuto = no aguanta)? Contra AZAR.
- A2 (2) El inventario suma: aguante con inventario estimado >= 50 % al volver, menos aguante con < 50 %, menos lo mismo en AZAR.
  Inventario = USD del episodio (con lo que se le sumo hasta ese momento) menos los USD de los puntos del lado contrario, posteriores, con la zona entera
  por encima. Es una resta de cifras anonimas, no el saldo de nadie. En AZAR, el mismo tamano en veces Q.
- A3 (2) Magnitud contra FLUJO: |ln P(t+4h)/P(t)| / (s x raiz(4/24)).  A4m (2) Lo mismo contra AZAR.
- A5 (1) OI en contratos de Binance (perpetuo): cambio en % de la ventana del punto (del OI conocido justo antes al publicado 5 min despues del
  cierre) contra FLUJO, para la compra pasiva y la venta pasiva juntas. Se informa aparte el punto de venta pasiva por encima de un inventario vivo.
- A6 (2: BTC perp, BTC spot) Huella por tamano de bloque: en cada hora, el tamano base exacto mas repetido (>= 5 veces) entre las compras agresivas de
  >= 50 mil USD de Binance; ¿aparece en las VENTAS agresivas de las 6 h siguientes mas que el tamano mas repetido de la misma hora del dia anterior?
  Si son el mismo tamano, esa hora no cuenta. Meses: los impares de cada tramo desde 2021-01 (coste de lectura). Discrimina si gana al control en los dos tramos.
  Limite logico, sin medir: en la cinta el tamano es del AGRESOR; el de la ballena pasiva solo se ve en el libro.
- A4 (descriptivo, EXPLORATORIO, 2026-12-06..12-21) Ordenes repuestas con el libro propio por minuto: vendido a mercado en la ventana / profundidad de compra que
  habia en la zona al empezar, y profundidad al acabar / al empezar; contra ventanas con |D| parecido en que el precio cedio. Con n < 30, SIN CALIBRAR. La cadencia de
  reposicion por debajo de un minuto no se puede ver con una foto por minuto.
Clase: DESCRIPTOR si pasa Holm con el mismo signo en ajuste y seleccion; RUIDO si no; SIN CALIBRAR con n < 30. CANDIDATA exigiria ventaja neta de costes.

## Familia T49-Q (5 contrastes por tramo; el primario es el de perpetuo, salvo Q5)
- Q1 Efecto = lado x ln P(t+4h)/P(t) / (s x raiz(4/24)), menos AZAR. Contraste: efecto en el tercil movido menos el del tercil en calma (cortes con los 365 dias
  previos). Se dan los tres terciles, perp y spot, y en pb.
- Q2 Puntos de mentira. (a) FLUJO BARAJADO: el retorno de cada ventana se cambia por el de otra del mismo activo, mes, hora UTC y quintil de volumen; mismo Q. (b) LADOS
  AL AZAR: el signo de cada D se sortea. 20 barajadas. Contraste: puntos por dia reales menos los de (a). Lo que demostraria casualidad: que los reales no
  superen a los de mentira ni en numero ni en lo que pasa despues.
- Q3 Desde 2023-01 (tres bolsas en los dos mercados). Se calla una bolsa 24 h desde cada punto-6 h: puntos que se pierden, puntos inventados y zonas que pasan a
  «mitad repartida» o dejan de estarlo a las 24 h sin que haya cambiado nada. Q no cambia (ya estaba publicado). Contraste: puntos perdidos al callar una bolsa menos
  los perdidos al encoger D en la misma proporcion de volumen. Media de las tres bolsas.
- Q4 P(el inventario estimado baja del 50 % antes de que el precio llegue a +1 s por encima de la zona), en compras pasivas, limite 7 dias, contra AZAR. Tambien +2 s.
- Q5 Spot, horario (v2/histograma, ordenes M de compra >= U). Minimo = hora cuyo minimo esta a <= 0,25 s del minimo de las 24 h previas. Cuota = USD de compras grandes /
  USD operados. Franjas: fin de semana (sabado y domingo UTC); madrugada (00-06 h de Ciudad de Mexico = 06-12Z, laborables); EE. UU. (14-20Z, laborables). Contraste:
  ln(cuota en minimos / cuota fuera) en fin de semana y madrugada juntos menos lo mismo en horario de EE. UU., los tres activos.
