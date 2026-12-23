# Plan REP-2 · cuatro estudios repetidos sobre la cinta reparada (se registra antes de correr nada)

No hay hipotesis nuevas. Se repiten las de TBAL (T49, T48, D1), TDIS (T52 y `t52a`) y TCTX (T54 y T56) con sus MISMOS programas, reglas, umbrales, periodos,
semillas y familias de Holm, leidos de su commit: TBAL b1b8e69d, TDIS 16157670, `t52a` 962cef95, TCTX b3d86f46. Lo unico que cambia es la cinta
(/datos/derivados/v2, reparada) y las lineas de `CAMBIOS.tsv`, que pone `scripts/prepara.py`; cada una tiene que casar una sola vez con el texto original.

## Brazos
1. `viejo`: la cinta de antes (v2-antes) y los programas sin tocar. Puerta: tiene que devolver las tablas publicadas, letra por letra. Si no, se para y se dice.
2. `nuevo` (el que decide): la cinta reparada, con las rejillas y el histograma rehechos en una carpeta vacia. Los meses de `_control/meses_sin_dato.tsv` salen del periodo:
   - D1 y T49 suman las tres bolsas: el mes sale para las tres, en la moneda y el mercado de esa fila. Un dia de esos meses no se juzga y ningun umbral de 7 (o 28) dias lo usa.
   - T48 solo lee el volumen de Binance perpetuo: no pierde meses. No usa los umbrales de D1 (solo el mapa 4, de ordenes grandes, los pinta); se repite igual.
   - T52, ballena: solo Binance perpetuo. SOL 2026-06 queda sin dato, y tambien las 168 horas siguientes, cuyo corte de tamano necesita esas horas.
   - TCTX: el OI sigue saliendo de los ficheros crudos. Es la mitad «sin».
3. `con` (TCTX): como `nuevo`, y el OI sale de la cinta por la fila que CIERRA en cada instante (punto 9 de la auditoria): Q3 y Q4 de T54, Q5 de T56 y el cambio de OI por hora. La
   cascada de T56-Q2 ya esperaba 5 minutos: lee la misma cinta por su marca. Donde acaba la cinta (2026-11-12) no hay OI: sin dato, no el fichero crudo.
4. Exploratorios, no deciden: `completo` (TBAL sin quitar meses, para separar lo que hace la reparacion de lo que hace quitar meses) y `estricto` (D1: el mes sale para las tres monedas).

## Que decide
- Cifra que manda: la de `nuevo`, y en TCTX la de `con` para lo que lee el OI. Clase: la que da el programa del estudio, con su Holm. Cambia de clase = la clase del programa es otra.
- Se escribe vieja y nueva de TODA cifra, n y clase. Lo que cambia de clase va primero. No se busca otro umbral ni otro corte si algo deja de pasar.
- El tramo ya usado (2025-07 en adelante): es la misma mirada ya hecha, con la cinta corregida, y solo de lo que ya se habia mirado (D1 V3-V1; F2 y F3 de TBAL; de T52, las contradicciones y los avisos por
  semana; de TCTX, las celdas que su programa ya miraba). Se rotula «tramo ya usado». No decide nada.
- Holm: el de cada familia original. No se anade ninguna familia.

## Lo que no se repite y por que
T39 y TDIV: ninguno lee `histograma` ni `grandes`. Se dira que parte de la cinta lee cada uno y cuanto cambio esa parte en sus tramos, contado, sin volver a medirlos.
Tampoco T53, T57 ni T51 (TDIS), ni eventos, correlacion y adelanto (TCTX: precio y volumen de las velas publicas).

## Pruebas que deciden
- Dos corridas de `nuevo` y `con` desde carpetas vacias: mismos bytes en todas las tablas.
- Basura despues de T: con 20 T al azar por familia (umbrales de D1, puntos y Q de T49, mapas de T48, avisos de T52, avisos y OI de TCTX), cambiar todo lo posterior a T por numeros al azar no mueve nada
  de lo que se sabia en T.
- Tres cifras nuevas de cada estudio contadas por otro programa que no importa nada (`scripts/cuenta2.py`), elegidas AQUI, antes de verlas:
  - D1: cuota media de V3 en BTC spot, ajuste (y sus dias); efecto V3-V1 en L, spot, ajuste (y n); umbral U de BTC perpetuo que regia el 2026-11-12.
  - T49/T48: puntos por dia y moneda en spot, ajuste (T49-Q2); cuota de compras grandes en minimos y fuera, fin de semana, spot, seleccion (T49-Q5); parte de las veces que aguanta la zona mas cargada en BTC, ajuste, con su n (T48-Q1).
  - T52: numero de avisos de ballena por moneda en ajuste y seleccion; numero de saltos de OI por moneda en los mismos tramos; retorno medio a 24 h desde el lado del aviso de ballena, en sigmas, ajuste (DIR).
  - TCTX (`con`): horas de subida junta y sola de SOL con OI, y parte de ellas en que el OI cae (T56-Q5); parte de todas las horas en que cae el OI de SOL; error quitado por el perfil horario del OI de BTC en seleccion (B).
  Coincide = misma cuenta exacta en los n y diferencia relativa por debajo de 1 en 1.000 en lo demas.
