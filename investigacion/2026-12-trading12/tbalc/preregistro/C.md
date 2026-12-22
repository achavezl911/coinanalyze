# Plan C · mapas de calor (T48) y sus cinco preguntas (se registra antes de calcular nada de esto)

Que se mide: si las zonas cargadas de un mapa de volumen por precio valen mas que un nivel cualquiera. El libro por precio y tiempo no tiene muestra larga
(16 dias): su mapa se dibuja y se disena, no se calibra. El inventario por zona ya se midio en A y no se repite. Tramos, purga de 14 dias (el horizonte mas
largo de aqui), bloques de 14 dias, 10.000 replicas, semilla 32052, Holm al 5 % por familia y tramo: como en A. Los tres activos juntos, perpetuo.

## El mapa
- Cada dia a las 00:00Z, con las velas de 1 min de Binance perpetuo de los 7 dias CERRADOS anteriores. Volumen de cada minuto (compra + venta, USD) repartido
  por igual entre su minimo y su maximo. Cubo de precio = 0,05 s en ln(precio) (s = sigma diaria prevista a esa hora). Hace falta el 95 % de los minutos; si no, no hay mapa.
- Zona = 3 cubos seguidos (0,15 s). Zona mas cargada = la de mas volumen. Las 5 mas cargadas = se toman de mayor a menor, con los centros separados >= 0,30 s.
- Zona fria = la de MENOS volumen entre la mas alta y la mas baja de las 5 cargadas (sin contar las que se solapan con ellas).
- Suceso desde las 00:00Z: el lado lo da el primer cierre que esta a >= 0,25 s de un borde (si ya lo esta, es ese minuto). Toque = primer minuto posterior en que el
  precio vuelve al borde, con edad <= 14 dias. AGUANTA si despues se aleja 0,25 s por donde vino antes de pasar 0,25 s al otro lado; limite 24 h; las dos en el mismo
  minuto = no aguanta; sin resolver = fuera (se cuenta). PASA = lo contrario de aguantar.
- AZAR: 20 dias al azar del mismo activo, tramo y clase de dia (laborable o no), con la zona a la misma distancia con signo, en sigmas, del cierre de las 00:00Z. Cada
  suceso se compara con la media de sus AZAR tocados en el mismo tramo de edad (0-24 h, 1-3 d, 3-7 d, 7-14 d) y por el mismo lado. Efecto pareado.

## Familia C (3 contrastes por tramo)
- C1 La zona mas cargada aguanta mas que AZAR.  C2 |retorno a 4 h| desde el toque, en sigmas, menos AZAR.  C3 La zona fria PASA mas que AZAR.
Clase: DESCRIPTOR si pasa Holm con el mismo signo en los dos tramos; RUIDO si no. CANDIDATA exigiria ademas ventaja neta de costes.

## Familia T48-Q (5 contrastes por tramo)
- Q1 (efecto de C1 en ETH y SOL juntos) - (efecto de C1 en BTC). Se da el de cada moneda.
- Q2 «Se llena»: en la rejilla de 4 h (00, 04... Z), cuota del volumen de las 4 h previas que cayo en la zona de 3 cubos centrada en el cubo del precio actual >= p90 de sus 30 dias
  previos. Posicion abierta 24 h antes; el resultado de quedarse es el retorno de las 4 h siguientes. Con largos y cortos a la vez lo unico que puede importar es si el
  movimiento de las 24 h SIGUE: signo(ln P(t)/P(t-24h)) x ln P(t+4h)/P(t), en sigmas de 4 h. Control: las 5 rejillas del mismo activo y tramo, misma hora UTC, a +-180 dias, con la
  cuota <= mediana de sus 30 dias y el volumen de 4 h (en veces la media de sus 30 dias) mas parecido. Salir o quedarse paga la misma comision: no se resta.
  Se da aparte la posicion ganadora y la perdedora (una es el espejo de la otra) y la magnitud.
- Q3 Zona de compra (la mas cargada, tocada desde arriba): efecto con edad <= 24 h menos efecto con edad 3-14 dias. Se da por tramo de edad, y la edad desde la que el IC incluye el 0.
- Q4 Resistencia (la mas cargada, tocada desde abajo): tasa de PASAR menos AZAR. REFUTACION, dicha antes: la resistencia «existe» si para el precio al menos 5 puntos mas que un nivel al
  azar. Queda REFUTADA si el extremo alto del IC 95 % de (aguanta - AZAR) es < +5 puntos en ajuste Y en seleccion. Tambien: minutos dentro de la zona hasta resolverse, contra AZAR,
  y lo que veria quien esta dentro: probabilidad de acabar pasando tras el primer cierre por encima de la zona.
- Q5 Quitar 1, 5, 30 y 120 min seguidos al azar (20 sorteos por mapa) de los 7 dias y de 1 dia: % de las 5 zonas que ya no salen (ninguna de las nuevas con el centro a <= 1 cubo).
  Contraste: el de 120 min en el mapa de 1 dia menos el que resulta de calcular el mapa 120 min antes sin quitar nada (envejecer). Tambien: % de los cubos pisados durante el hueco que
  parecen frios (por debajo de la mitad de su volumen de verdad) si el hueco se pinta como cero.

## Prototipos (no miden nada)
Un PNG por mapa con un dia real de BTC, rotulos en castellano, hora de Ciudad de Mexico, huecos rayados con «sin dato». El dia se elige por COBERTURA y por tener hueco que ensenar, no por
lo que hizo el precio: 2026-12-19 (hueco propio de 19:02Z a 22:01Z). Mapas: libro por precio y tiempo; volumen ejecutado (compra, venta y neto); liquidaciones reales;
ordenes grandes; inventario estimado y puntos.
